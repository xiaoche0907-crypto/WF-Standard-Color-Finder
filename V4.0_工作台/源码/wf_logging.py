# -*- coding: utf-8 -*-
"""本地日志与崩溃捕获。

日志目录：%LOCALAPPDATA%\\WF标准色查询助手\\logs\\
  app.log    运行日志（滚动，2MB x 3）
  update.log 更新日志（滚动，2MB x 3）
  crash.log  崩溃日志（异常堆栈 / faulthandler / 原生致命错误）

设计原则：日志模块本身绝不允许把主程序带崩，任何写日志失败都静默降级。
"""
import logging
import logging.handlers
import os
import sys
import threading
import time
import traceback

APP_NAME = 'WF标准色查询助手'
LOG_DIR = os.path.join(os.environ.get('LOCALAPPDATA', ''), APP_NAME, 'logs')

_ready = False
_fault_file = None
_paths = {}

FMT = '%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s'


def _make_handler(path, level):
    h = logging.handlers.RotatingFileHandler(
        path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding='utf-8')
    h.setLevel(level)
    h.setFormatter(logging.Formatter(FMT))
    return h


def log_dir():
    return LOG_DIR


def paths():
    return dict(_paths)


def _open_fault_file():
    global _fault_file
    try:
        _fault_file = open(_paths['crash'], 'a', encoding='utf-8', buffering=1)
    except Exception:
        _fault_file = None


def setup(version='', ui_label=''):
    """初始化日志，返回日志目录；重复调用安全。"""
    global _ready
    if _ready:
        return LOG_DIR
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        _paths.update({
            'dir': LOG_DIR,
            'app': os.path.join(LOG_DIR, 'app.log'),
            'update': os.path.join(LOG_DIR, 'update.log'),
            'crash': os.path.join(LOG_DIR, 'crash.log'),
        })

        root = logging.getLogger()
        root.setLevel(logging.INFO)
        for h in list(root.handlers):
            root.removeHandler(h)
        root.addHandler(_make_handler(_paths['app'], logging.INFO))

        upd = logging.getLogger('wf.update')
        upd.setLevel(logging.INFO)
        upd.propagate = False
        for h in list(upd.handlers):
            upd.removeHandler(h)
        upd.addHandler(_make_handler(_paths['update'], logging.INFO))

        _open_fault_file()
        _install_hooks()
        _ready = True
        log = logging.getLogger('wf.app')
        log.info('=' * 72)
        log.info('启动 %s %s', version, ui_label)
        log.info('exe        = %s', sys.executable)
        log.info('frozen     = %s', getattr(sys, 'frozen', False))
        log.info('python     = %s', sys.version.replace('\n', ' '))
        log.info('cwd        = %s', os.getcwd())
        log.info('log_dir    = %s', LOG_DIR)
        log.info('platform   = %s', sys.platform)
    except Exception:
        pass
    return LOG_DIR


def get(name='wf.app'):
    if not _ready:
        setup()
    return logging.getLogger(name)


def update():
    if not _ready:
        setup()
    return logging.getLogger('wf.update')


def _install_hooks():
    # 1) faulthandler：原生崩溃 / 段错误写 crash.log
    try:
        import faulthandler
        if _fault_file is not None:
            faulthandler.enable(file=_fault_file, all_threads=True)
    except Exception:
        pass

    # 2) 主线程未捕获异常
    def excepthook(tp, val, tb):
        try:
            text = ''.join(traceback.format_exception(tp, val, tb))
            with open(_paths['crash'], 'a', encoding='utf-8') as f:
                f.write('\n[%s] 未捕获异常\n%s\n' % (
                    time.strftime('%Y-%m-%d %H:%M:%S'), text))
            logging.getLogger('wf.app').error('未捕获异常\n%s', text)
        except Exception:
            pass
        try:
            sys.__excepthook__(tp, val, tb)
        except Exception:
            pass

    sys.excepthook = excepthook

    # 3) 子线程未捕获异常
    def threadhook(args):
        try:
            text = ''.join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback))
            with open(_paths['crash'], 'a', encoding='utf-8') as f:
                f.write('\n[%s] 线程异常 %s\n%s\n' % (
                    time.strftime('%Y-%m-%d %H:%M:%S'),
                    getattr(args.thread, 'name', '?'), text))
        except Exception:
            pass
        try:
            threading.__excepthook__(args)
        except Exception:
            pass

    try:
        threading.excepthook = threadhook
    except Exception:
        pass

    # 4) Qt 自身告警也进 app.log，便于排查资源/线程问题
    try:
        from PySide6 import QtCore

        def qt_handler(mode, ctx, message):
            try:
                logging.getLogger('wf.qt').warning('%s', message)
            except Exception:
                pass
        QtCore.qInstallMessageHandler(qt_handler)
    except Exception:
        pass


def open_log_dir():
    """打开日志目录（给“查看日志”按钮用）。"""
    try:
        os.startfile(LOG_DIR)  # noqa: S606 - 用户主动点击
        return True
    except Exception:
        return False


def tail(path, lines=200):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return ''.join(f.readlines()[-lines:])
    except Exception:
        return ''
