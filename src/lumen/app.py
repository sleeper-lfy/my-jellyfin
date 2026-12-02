import argparse
import logging
import os
import sqlite3
import sys
from .core import data_directory


def main():
    # Worker and tray entry points must run before importing any Qt module.
    if '--background-worker' in sys.argv:
        from .background_worker import main as worker
        return worker([value for value in sys.argv[1:] if value != '--background-worker'])
    if '--image-worker' in sys.argv:
        from .image_worker import main as worker
        return worker()
    if '--browser-http-worker' in sys.argv:
        from .browser_http_worker import main as worker
        worker()
        return
    if '--plugin-worker' in sys.argv:
        from .js_worker import run as worker
        worker()
        return
    parser = argparse.ArgumentParser(description='Lumen · 私人光影库')
    parser.add_argument('--data-dir', help='Override the local data directory')
    parser.add_argument('--serve', action='store_true', help='Run the authenticated LAN server without the desktop UI')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8097)
    parser.add_argument('--verify-mpv', action='store_true', help='Verify the bundled libmpv and shader resources')
    parser.add_argument('--smoke', action='store_true', help='Render all main pages and exit (for CI)')
    parser.add_argument('--background', action='store_true', help='Start the lightweight desktop owner in the tray')
    parser.add_argument('--background-no-tray', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--desktop-child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--foreground', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.background_no_tray and (args.serve or args.smoke or args.verify_mpv or args.desktop_child or args.foreground):
        parser.error('--background-no-tray cannot be combined with another execution mode')
    if args.smoke:
        os.environ['LUMEN_SMOKE'] = '1'
    if args.data_dir:
        os.environ['LUMEN_DATA_DIR'] = args.data_dir
    directory = data_directory()
    directory.mkdir(parents=True, exist_ok=True)
    from .logging_setup import configure_logging
    managed = not args.serve and not args.smoke and not args.verify_mpv and not args.desktop_child and not args.foreground and (sys.platform == 'win32' or args.background or args.background_no_tray)
    configure_logging(directory, 'background.log' if managed else 'diagnostics.log')
    if managed:
        from .desktop_runtime import run_desktop
        return run_desktop(directory, background=args.background or args.background_no_tray, tray=not args.background_no_tray)
    if args.verify_mpv:
        import json
        from pathlib import Path
        from PySide6.QtCore import QCoreApplication
        from .mpv_backend import MpvMedia
        app = QCoreApplication(sys.argv[:1])
        media = MpvMedia(headless=True)
        try:
            media.set_enhancement(True)
            shaders = media.engine.glsl_shaders
            if len(shaders) != 1 or not Path(shaders[0]).is_file():
                raise RuntimeError('Bundled shader missing')
            (directory / 'mpv-check.json').write_text(json.dumps({'version': media.engine.mpv_version, 'shader': True}), encoding='utf-8')
        finally:
            media.shutdown()
        return 0
    if args.serve:
        from .server import LanServer
        import signal
        import threading
        from .desktop_runtime import RuntimeLock
        service_lock = RuntimeLock(directory)
        if not service_lock.acquire():
            print("Lumen is already using this data directory.", file=sys.stderr)
            return 1
        service = LanServer(directory,args.host,args.port)
        service.start()
        stop = threading.Event()
        signal.signal(signal.SIGINT,lambda *_:stop.set())
        signal.signal(signal.SIGTERM,lambda *_:stop.set())
        print(f'Lumen LAN listening on port {service.port}; use the access key from desktop Settings.',flush=True)
        try:
            stop.wait()
        finally:
            service.stop()
            service_lock.close()
        return 0
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer, QLockFile
    from .ui import MainWindow
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    from .diagnostics import UiWatchdog
    watchdog=UiWatchdog(directory,app)
    app.aboutToQuit.connect(watchdog.stop)
    from PySide6.QtGui import QIcon
    from pathlib import Path
    icon_root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[2]))
    app.setWindowIcon(QIcon(str(icon_root/'assets'/'lumen.ico')))
    app.setApplicationName('Lumen')
    app.setOrganizationName('Lumen')
    lock = QLockFile(str(directory / 'app.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(None, 'Lumen 已运行', '同一数据目录只允许一个应用实例，请切换到已打开的窗口。')
        return 1
    desktop_client = None
    try:
        if args.desktop_child:
            from .desktop_client import GuiRuntimeClient
            desktop_client = GuiRuntimeClient(directory)
        window = MainWindow(directory, desktop_client=desktop_client) if desktop_client else MainWindow(directory)
        window.shutdownFinished.connect(app.quit)
        if desktop_client:
            desktop_client.attach(window)
    except (ValueError, OSError, sqlite3.Error) as error:
        logging.exception('Cannot open library')
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.critical(None, '资料库未能打开', str(error) + '\n\n请使用匹配版本的客户端或恢复备份。升级前备份保存在数据目录的 backups 文件夹。')
        watchdog.stop()
        if desktop_client: desktop_client.stop()
        lock.unlock()
        return 1
    if not window._closing:
        window.show()
        if sys.platform=='win32' and getattr(sys,'frozen',False) and not args.smoke:
            QTimer.singleShot(15000,lambda:window.updater().startup())
    if args.smoke:
        def check():
            for section in ['home','movie','series','vr','fans','other','discover','stats']:
                window.navigate(section)
                for index in range(window.tabs.count()):
                    window.tabs.setCurrentIndex(index)
                    app.processEvents()
            window.navigate('home')
            def capture_and_close():
                if window._browse_job is not None or window._browse_pending is not None:
                    QTimer.singleShot(20,capture_and_close)
                    return
                window.grab().save(str(directory / 'smoke.png'))
                # A rejected close waits for its workers; Qt quits when the
                # final window actually closes rather than destroying threads.
                window.close()
            QTimer.singleShot(0,capture_and_close)
        QTimer.singleShot(100, check)
    result = 0 if getattr(window, '_shutdown_complete', False) else app.exec()
    watchdog.stop()
    if desktop_client: desktop_client.stop()
    lock.unlock()
    return result
