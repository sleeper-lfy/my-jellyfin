from collections import Counter
from threading import Event, get_ident

from PySide6.QtCore import QTimer, Qt

from lumen import artwork, browse, home
from lumen.ui import MainWindow
from test_pc_stability import until


def test_import_refresh_prepares_only_home_shelf_images_while_ui_remains_responsive(
        qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path / 'library')
    window.synchronous_small_catalog = False
    window.show()
    gui_thread = get_ident()
    started, release = Event(), Event()
    calls = Counter()
    threads = set()
    timer_fired = []
    works = [{'id': i, 'kind': 'movie', 'title': str(i), 'files': [], 'sources': [], 'metadata': {}}
             for i in range(1, 150)]
    works[0]['files'] = [{'id': 9, 'path': 'part-two.mp4'}]
    works[0]['_resume'] = {'file_id': 9, 'name': 'Episode 2', 'position': 6, 'duration': 12,
                           'remaining': 6, 'label': '继续 Episode 2'}

    def cover(_library, work, landscape):
        threads.add(get_ident())
        calls[work['id'], landscape] += 1
        started.set()
        release.wait(3)
        return None

    def frame(_library, work, file):
        threads.add(get_ident())
        assert file['id'] == work['_resume']['file_id']
        return str(tmp_path / 'episode-frame.jpg')

    def load(_library, request):
        return {'home': works, 'recommendations': works[:30], 'media_libraries': []}

    monkeypatch.setattr(browse, 'load_view', load)
    monkeypatch.setattr(artwork, 'card_cover_path', cover)
    monkeypatch.setattr(home, 'file_thumbnail_path', frame)
    try:
        window.refresh()
        until(qapp, started.is_set)
        QTimer.singleShot(0, lambda: timer_fired.append(True))
        until(qapp, lambda: timer_fired)
        assert window._browse_job is not None
        release.set()
        until(qapp, lambda: window._browse_job is None)
        assert threads and gui_thread not in threads
        assert calls == {(i, wide): 1 for i in range(1, 25) for wide in (True, False)}
        assert window.home_page.tiles['movie'].subtitle == '149 部作品'
        resume = window.home_page.sections['继续观看'][1].item(0).data(Qt.ItemDataRole.UserRole)
        assert resume['_cover'] == str(tmp_path / 'episode-frame.jpg')
        assert resume['_filename'] == 'part-two.mp4'
    finally:
        release.set()
        until(qapp, lambda: window._browse_job is None)
        window.close()
