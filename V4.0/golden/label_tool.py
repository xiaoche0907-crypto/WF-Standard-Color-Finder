# -*- coding: utf-8 -*-
"""Golden Dataset 人工标注辅助工具（独立 PySide6，不写生产规则）。

启动：python "V4.0/golden/label_tool.py"
只读 golden_dev_150.csv、固定快照 case、候选快照与钉钉缩略图缓存；
默认不展示算法推荐、分数、排名或自动勾选结论。
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / 'V4.0' / 'golden' / 'golden_dev_150.csv'
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
ENGINE = ROOT / 'V4.0' / 'data' / 'engine_current.jsonl'
TEST_RECORDS = ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data' / 'test_records.json'
OUT_CSV = ROOT / 'V4.0' / 'golden' / 'golden_dev_150_annotations.csv'
OUT_JSON = ROOT / 'V4.0' / 'golden' / 'golden_dev_150_annotations.json'
IMAGE_DIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / '标准色查询助手' / 'dd_images'

LABELS = {
    'correct': '有正确卡',
    'no_card': '无正确卡',
    'pending': '证据不足 / 无法确认',
}


class LabelStore:
    def __init__(self):
        self.rows = []
        self.cases = {}
        self.engine = {}
        self.records = {}
        with GOLDEN.open('r', encoding='utf-8-sig', newline='') as f:
            self.rows = list(csv.DictReader(f))
            self.fields = list(self.rows[0].keys())
        with CASES.open('r', encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                self.cases[r['request_id']] = r
        with ENGINE.open('r', encoding='utf-8') as f:
            for line in f:
                try:
                    d = json.loads(line)
                    self.engine[str(d.get('i'))] = d
                except Exception:
                    pass
        if TEST_RECORDS.exists():
            data = json.loads(TEST_RECORDS.read_text(encoding='utf-8'))
            for rec in data.get('records', []):
                rid = rec.get('rid')
                if rid:
                    self.records[rid] = rec
        self.state = self._load_state()
        self._apply_state()

    def _apply_state(self):
        labels = (self.state.get('labels') or {}) if isinstance(self.state, dict) else {}
        for r in self.rows:
            item = labels.get(r['request_id']) or {}
            for key in ('expected_status', 'expected_record_ids', 'reviewer',
                        'review_reason', 'review_status', 'labeled_at'):
                if item.get(key) not in (None, ''):
                    r[key] = str(item[key])

    def _load_state(self):
        if OUT_JSON.exists():
            try:
                data = json.loads(OUT_JSON.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {'labels': {}, 'updated_at': ''}

    def save(self):
        labels = {}
        for r in self.rows:
            rid = r['request_id']
            labels[rid] = {
                'expected_status': r.get('expected_status') or 'pending',
                'expected_record_ids': r.get('expected_record_ids') or '',
                'reviewer': r.get('reviewer') or '',
                'review_reason': r.get('review_reason') or '',
                'review_status': r.get('review_status') or 'pending',
                'labeled_at': r.get('labeled_at') or '',
            }
        self.state['labels'] = labels
        self.state['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        OUT_JSON.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding='utf-8')
        with OUT_CSV.open('w', encoding='utf-8-sig', newline='') as f:
            fields = self.fields + ['labeled_at']
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in self.rows:
                out = {k: r.get(k, '') for k in fields}
                out['labeled_at'] = r.get('labeled_at', '')
                w.writerow(out)

    def candidates(self, row):
        case = self.cases.get(row['request_id']) or {}
        idx = str(case.get('index') or '')
        line = self.engine.get(idx) or {}
        cands = []
        for c in line.get('cand') or []:
            rid = c.get('rid') or ''
            if not rid:
                continue
            # 中性展示：不带 rank/score/auto，不按算法顺序给暗示。
            cands.append({
                'rid': rid,
                'code': c.get('code') or '',
                'fabric_name': c.get('fabric_name') or '',
                'color': c.get('color') or '',
                'manufacturer': c.get('brand') or '',
                'source': c.get('src') or '',
            })
        return sorted(cands, key=lambda x: x['rid'])

    def image_for(self, rid):
        paths = []
        for pat in (f'o_*_{rid}.*', f't_*_{rid}.*'):
            paths += glob.glob(str(IMAGE_DIR / pat))
        return paths[0] if paths else ''

    def record_for(self, rid):
        return self.records.get(rid) or {}

    def next_unlabeled(self, start=0):
        for i in range(start, len(self.rows)):
            if (self.rows[i].get('review_status') or 'pending') == 'pending':
                return i
        for i in range(0, start):
            if (self.rows[i].get('review_status') or 'pending') == 'pending':
                return i
        return start

    def first_candidate_index(self):
        for i, row in enumerate(self.rows):
            if (row.get('review_status') or 'pending') == 'pending' and self.candidates(row):
                return i
        return self.next_unlabeled(0)


class CandidateCard(QtWidgets.QFrame):
    def __init__(self, rid, meta, image_path, parent=None):
        super().__init__(parent)
        self.rid = rid
        self.setObjectName('candidateCard')
        self.setStyleSheet('#candidateCard{background:#FFFFFF;border:1px solid #DDE2E8;border-radius:8px;}')
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        self.check = QtWidgets.QCheckBox(rid)
        self.check.setStyleSheet('font-weight:600;color:#1F2937;')
        img = QtWidgets.QLabel()
        img.setFixedSize(76, 76)
        img.setAlignment(QtCore.Qt.AlignCenter)
        img.setStyleSheet('background:#F3F5F8;border:1px solid #E5E9F0;border-radius:5px;color:#8A94A6;')
        pm = QtGui.QPixmap(image_path)
        if not pm.isNull():
            img.setPixmap(pm.scaled(74, 74, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
        else:
            img.setText('无缩略图')
        detail = QtWidgets.QVBoxLayout()
        detail.setSpacing(2)
        l1 = QtWidgets.QLabel(f"面料：{meta.get('fabric_name') or '—'}    色号：{meta.get('code') or '—'}")
        l1.setStyleSheet('color:#334155;font-size:12px;')
        l2 = QtWidgets.QLabel(f"颜色：{meta.get('color') or '—'}    来源：{meta.get('source') or '—'}")
        l2.setStyleSheet('color:#667085;font-size:12px;')
        self.source = QtWidgets.QLabel('原图来源：' + (meta.get('source') or '本地缓存'))
        self.source.setStyleSheet('color:#98A2B3;font-size:11px;')
        detail.addWidget(l1)
        detail.addWidget(l2)
        detail.addWidget(self.source)
        lay.addWidget(self.check)
        lay.addWidget(img)
        lay.addLayout(detail, 1)
        self.check.toggled.connect(self._toggle)

    def _toggle(self, checked):
        self.setStyleSheet(
            '#candidateCard{background:%s;border:1px solid %s;border-radius:8px;}' %
            ('#EEF7F1' if checked else '#FFFFFF', '#86B89B' if checked else '#DDE2E8'))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.store = LabelStore()
        self.i = self.store.first_candidate_index()
        self.setWindowTitle('Golden Dataset 标注台 · 独立工具')
        self.resize(1240, 820)
        self.setStyleSheet('''
            QWidget{font-family:"Segoe UI","Microsoft YaHei UI","Microsoft YaHei";}
            QMainWindow{background:#F5F7FA;}
            QLabel#title{font-size:20px;font-weight:700;color:#162033;}
            QLabel#muted{color:#7A8699;font-size:12px;}
            QLabel#raw{background:#FFF;border:1px solid #DDE2E8;border-radius:8px;padding:12px;color:#263244;}
            QTextEdit, QLineEdit{background:#FFF;border:1px solid #DDE2E8;border-radius:6px;padding:6px;}
            QPushButton{background:#FFF;border:1px solid #C9D2DE;border-radius:6px;padding:7px 14px;color:#263244;}
            QPushButton:hover{background:#F2F6FB;}
            QPushButton#primary{background:#1F6FEB;border-color:#1F6FEB;color:#FFF;font-weight:600;}
            QPushButton#primary:hover{background:#175FD0;}
            QPushButton#danger{color:#9B2C2C;border-color:#E8B4B4;}
        ''')
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(18, 14, 18, 14)
        top = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel('Golden Dataset 人工标注台')
        title.setObjectName('title')
        self.progress = QtWidgets.QLabel('')
        self.progress.setObjectName('muted')
        top.addWidget(title)
        top.addSpacing(16)
        top.addWidget(self.progress)
        top.addStretch(1)
        btn_save = QtWidgets.QPushButton('保存并导出 CSV')
        btn_save.clicked.connect(self.save)
        top.addWidget(btn_save)
        root.addLayout(top)

        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        root.addWidget(split, 1)
        left = QtWidgets.QWidget()
        left_l = QtWidgets.QVBoxLayout(left)
        right = QtWidgets.QWidget()
        right_l = QtWidgets.QVBoxLayout(right)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([470, 750])

        self.req_title = QtWidgets.QLabel('')
        self.req_title.setStyleSheet('font-size:16px;font-weight:700;color:#162033;')
        left_l.addWidget(self.req_title)
        self.meta = QtWidgets.QLabel('')
        self.meta.setObjectName('muted')
        self.meta.setWordWrap(True)
        left_l.addWidget(self.meta)
        raw_label = QtWidgets.QLabel('原始色单')
        raw_label.setStyleSheet('font-weight:600;color:#475467;margin-top:8px;')
        left_l.addWidget(raw_label)
        self.raw = QtWidgets.QLabel('')
        self.raw.setObjectName('raw')
        self.raw.setWordWrap(True)
        self.raw.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        left_l.addWidget(self.raw)
        left_l.addSpacing(10)
        self.hide_note = QtWidgets.QLabel('算法推荐、分数、排名和自动勾选结论已隐藏。请只依据原始色单与候选原图判断。')
        self.hide_note.setStyleSheet('background:#FFF7E6;border:1px solid #F3D38A;border-radius:6px;padding:8px;color:#7A5A0A;font-size:12px;')
        self.hide_note.setWordWrap(True)
        left_l.addWidget(self.hide_note)
        left_l.addStretch(1)
        left_l.addWidget(QtWidgets.QLabel('快捷键：1 有正确卡 · 2 无正确卡 · 3 无法确认 · N 下一条 · P 上一条'))
        self.shortcut_note = left_l.itemAt(left_l.count() - 1).widget()
        self.shortcut_note.setObjectName('muted')
        self.shortcut_note.setWordWrap(True)

        cand_head = QtWidgets.QHBoxLayout()
        cand_title = QtWidgets.QLabel('候选标准卡（中性顺序，无算法推荐）')
        cand_title.setStyleSheet('font-size:15px;font-weight:700;color:#162033;')
        cand_head.addWidget(cand_title)
        cand_head.addStretch(1)
        self.cand_count = QtWidgets.QLabel('')
        self.cand_count.setObjectName('muted')
        cand_head.addWidget(self.cand_count)
        right_l.addLayout(cand_head)
        self.cand_scroll = QtWidgets.QScrollArea()
        self.cand_scroll.setWidgetResizable(True)
        self.cand_scroll.setStyleSheet('QScrollArea{border:none;background:#F5F7FA;}')
        self.cand_scroll.viewport().setStyleSheet('background:#F5F7FA;')
        self.cand_host = QtWidgets.QWidget()
        self.cand_host.setStyleSheet('background:#F5F7FA;')
        self.cand_layout = QtWidgets.QVBoxLayout(self.cand_host)
        self.cand_layout.setSpacing(8)
        self.cand_layout.addStretch(1)
        self.cand_scroll.setWidget(self.cand_host)
        right_l.addWidget(self.cand_scroll, 1)

        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(QtWidgets.QLabel('审核人'))
        self.reviewer = QtWidgets.QLineEdit()
        self.reviewer.setPlaceholderText('填写审核人')
        self.reviewer.setFixedWidth(140)
        bottom.addWidget(self.reviewer)
        bottom.addWidget(QtWidgets.QLabel('理由'))
        self.reason = QtWidgets.QLineEdit()
        self.reason.setPlaceholderText('例如：色号一致、厂家一致、原图一致')
        bottom.addWidget(self.reason, 1)
        right_l.addLayout(bottom)

        actions = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel('')
        self.status.setStyleSheet('color:#475467;')
        actions.addWidget(self.status)
        actions.addStretch(1)
        b_prev = QtWidgets.QPushButton('上一条 (P)')
        b_prev.clicked.connect(lambda: self.move(-1))
        b_next = QtWidgets.QPushButton('下一条 (N)')
        b_next.clicked.connect(lambda: self.move(1))
        b_correct = QtWidgets.QPushButton('有正确卡 (1)')
        b_correct.setObjectName('primary')
        b_correct.clicked.connect(lambda: self.label('correct'))
        b_no = QtWidgets.QPushButton('无正确卡 (2)')
        b_no.setObjectName('danger')
        b_no.clicked.connect(lambda: self.label('no_card'))
        b_unc = QtWidgets.QPushButton('无法确认 (3)')
        b_unc.clicked.connect(lambda: self.label('pending'))
        actions.addWidget(b_prev)
        actions.addWidget(b_next)
        actions.addWidget(b_unc)
        actions.addWidget(b_no)
        actions.addWidget(b_correct)
        right_l.addLayout(actions)

        self.checks = {}
        self.current_candidates = []
        self.shortcuts = []
        for key, fn in (('1', lambda: self.label('correct')), ('2', lambda: self.label('no_card')),
                        ('3', lambda: self.label('pending')), ('N', lambda: self.move(1)),
                        ('P', lambda: self.move(-1))):
            sc = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            sc.activated.connect(fn)
            self.shortcuts.append(sc)
        self.render()

    def _row(self):
        return self.store.rows[self.i]

    def render(self):
        self.checks = {}
        r = self._row()
        self.req_title.setText(f'{self.i + 1} / {len(self.store.rows)}  ·  {r["request_id"]}')
        self.meta.setText(
            f'厂家：{r.get("manufacturer_name") or "—"}    面料：{r.get("fabric_name") or "—"}\n'
            f'色号：{r.get("standard_color_code") or "—"}    颜色：{r.get("color_name") or "—"}    '
            f'花型：{r.get("pattern_type") or "—"}    快照：{r.get("snapshot_version") or "—"}')
        self.raw.setText(r.get('raw_input') or '（原始色单为空）')
        self.reviewer.setText(r.get('reviewer') or '')
        self.reason.setText(r.get('review_reason') or '')
        self.status.setText(f'当前标签：{LABELS.get(r.get("expected_status") or "pending", "未标注")}')
        cands = self.store.candidates(r)
        self.current_candidates = cands
        self.cand_count.setText(f'{len(cands)} 条')
        while self.cand_layout.count() > 1:
            item = self.cand_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        preselect = {x.strip() for x in (r.get('expected_record_ids') or '').split(',') if x.strip()}
        for c in cands:
            meta = self.store.record_for(c['rid'])
            card = CandidateCard(c['rid'], c, self.store.image_for(c['rid']))
            card.check.setChecked(c['rid'] in preselect)
            self.checks[c['rid']] = card.check
            self.cand_layout.insertWidget(self.cand_layout.count() - 1, card)
        done = sum(1 for x in self.store.rows if (x.get('review_status') or 'pending') != 'pending')
        self.progress.setText(f'已标注 {done} / {len(self.store.rows)}    未标注 {len(self.store.rows) - done}')

    def selected_rids(self):
        return [rid for rid, c in self.checks.items() if c.isChecked()]

    def label(self, status):
        r = self._row()
        rids = self.selected_rids()
        if status == 'correct' and not rids:
            QtWidgets.QMessageBox.warning(self, '缺少正确卡', '请先勾选至少一条真实正确记录 ID，再标记“有正确卡”。')
            return
        if status != 'correct':
            rids = []
            for c in self.checks.values():
                c.setChecked(False)
        r['expected_status'] = status
        r['review_status'] = status
        r['expected_record_ids'] = ','.join(rids)
        r['reviewer'] = self.reviewer.text().strip()
        r['review_reason'] = self.reason.text().strip()
        r['labeled_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.store.save()
        self.move(1)

    def save(self):
        self.store.save()
        self.status.setText(f'已保存：{OUT_CSV.name} / {OUT_JSON.name}')
        done = sum(1 for x in self.store.rows if (x.get('review_status') or 'pending') != 'pending')
        self.progress.setText(f'已标注 {done} / {len(self.store.rows)}    未标注 {len(self.store.rows) - done}')

    def move(self, delta):
        self.store.save()
        self.i = max(0, min(len(self.store.rows) - 1, self.i + delta))
        self.render()


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setFont(QtGui.QFont('Microsoft YaHei UI', 10))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
