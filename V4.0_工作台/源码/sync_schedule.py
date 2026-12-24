"""工作台钉钉色库调度。只在指定的本地时钟分钟内触发，不追补错过的时段。"""
from datetime import datetime
import os

from PySide6 import QtCore

import core
import dd

HOURS = (9, 18)
TIMES = '、'.join(f'{hour:02d}:00' for hour in HOURS)


def current_slot(now=None):
    now = now or datetime.now()
    if now.hour in HOURS and now.minute == 0:
        return now.strftime('%Y-%m-%d %H:%M')
    return ''


def reuse_images(items, old_records):
    old = {(r.get('sheet_id'), r.get('rid')): r for r in old_records}
    for item in items:
        previous = old.get((item.get('sheet_id'), item.get('rid')))
        if not previous or previous.get('url') != item.get('url'):
            continue
        if previous.get('thumb') and os.path.isfile(previous['thumb']):
            item['thumb'] = previous['thumb']
        if dd.cached_original(previous):
            for key in ('path', 'quality', 'original_sha256', 'size'):
                item[key] = previous[key]


class LibrarySync(QtCore.QThread):
    """手动和定时同步使用同一流程。完整读取后才替换本地索引。"""
    stage = QtCore.Signal(str)
    progress = QtCore.Signal(int, int, str)

    def __init__(self, cookies, scheduled, parent):
        super().__init__(parent)
        self.cookies = cookies
        self.scheduled = scheduled
        self.error = ''
        self.count = 0
        self.missing = 0

    def stop(self):
        self.requestInterruption()

    def run(self):
        try:
            version = dd.fetch_version(self.cookies)
            if not version:
                raise RuntimeError('文档版本为空，请检查钉钉登录状态。')
            items = []
            for name, sid in dd.ALL_SHEETS:
                if self.isInterruptionRequested():
                    return
                self.stage.emit(f'正在读取「{name}」…')
                rows = dd.fetch_sheet_rows(self.cookies, sid, version)
                items.extend(dd.sheet_items(name, sid, rows))
            if not items:
                raise RuntimeError('没有读到任何带图的标准色，请确认文档权限。')
            data = dd.load_index() or {}
            reuse_images(items, data.get('records') or [])
            if self.isInterruptionRequested():
                return
            self.stage.emit(f'共 {len(items)} 条，正在下载缩略图…')
            dd.download_thumbs(items, self.cookies, progress=self.progress.emit,
                               stop=self.isInterruptionRequested)
            if self.isInterruptionRequested():
                return
            self.missing = sum(1 for r in items if r.get('url') and not r.get('thumb'))
            core.heal_test_fields(items)
            dd.save_index(items)
            self.count = len(items)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            if getattr(exc, 'code', None) in (401, 403):
                self.failure_hint = '请手动同步并重新登录钉钉'
            elif isinstance(exc, RuntimeError):
                self.failure_hint = self.error.splitlines()[0][:100]
            else:
                self.failure_hint = f'请检查网络和本地目录后手动同步（{type(exc).__name__}）'
