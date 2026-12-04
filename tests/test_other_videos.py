from PySide6.QtWidgets import QPushButton
import httpx

from lumen import media_libraries
from lumen.other_videos import browse_other_videos
from lumen.server import LanServer
from lumen.ui import MainWindow
from test_core import add_work
from test_pc_stability import until


def add_video(library, root, filename, title, added, *, work_id=None):
    if work_id is None:
        work_id = add_work(library, title, 'other', local=False)
    with library.db:
        library.db.execute('UPDATE works SET added=? WHERE id=?', (added, work_id))
        file_id = library.db.execute(
            'INSERT INTO files(work_id,path,digest,root,duration,position) VALUES(?,?,?,?,?,?)',
            (work_id, str(root / '片段' / filename), 'frame-' + str(work_id), str(root), 123, 30),
        ).lastrowid
    return work_id, file_id


def test_folder_previews_search_natural_order_and_scope(library, tmp_path):
    alpha, beta = tmp_path / 'Alpha', tmp_path / 'Beta'
    work, first = add_video(library, alpha, '第 2 集.mp4', 'Shared', '2026-04-01')
    _, copy = add_video(library, beta, '异地副本.mp4', 'Shared', '2026-04-01', work_id=work)
    _, second = add_video(library, alpha, '第 10 集.mkv', 'Tenth', '2026-04-02')
    _, latest = add_video(library, alpha, '海岸.mp4', 'Coast', '2026-04-03')
    scope = media_libraries.save(library, '旅行', 'other', {'roots': [{'path': str(alpha)}]})
    for file_id in (first, second, latest):
        with library.db:
            media_libraries.attach(library, file_id, scope['id'])

    combined = browse_other_videos(library, {})
    assert [(group['name'], group['location']) for group in combined['items']] == [('片段', 'Alpha'), ('片段', 'Beta')]
    assert combined['items'][0]['id'] != combined['items'][1]['id']
    assert combined['items'][1]['videos'][0]['file_id'] == copy

    filters = {'media_library_id': scope['id']}
    overview = browse_other_videos(library, filters)
    folder, = overview['items']
    assert folder['count'] == 3
    assert [video['file_id'] for video in folder['videos']] == [latest]
    search = browse_other_videos(library, {**filters, 'query': '第 2 集'})
    assert [video['file_id'] for video in search['items'][0]['videos']] == [first]
    videos = browse_other_videos(library, filters, folder_id=folder['id'])
    assert [video['file_id'] for video in videos['items']] == [latest, first, second]
    all_videos = browse_other_videos(library, filters, mode='all', offset=1, limit=1)
    assert all_videos['total'] == 3
    assert all_videos['items'][0]['file_id'] == second
    assert not browse_other_videos(library, filters, folder_id=combined['items'][1]['id'])['items']


def test_desktop_other_overview_opens_folder_and_plays_the_exact_file(qapp, tmp_path, monkeypatch):
    from lumen.other_videos_ui import VideoFrame

    window = MainWindow(tmp_path / 'library')
    try:
        work, file_id = add_video(window.library, tmp_path / 'Alpha', '旅行 2.mp4', 'Journey', '2026-04-01')
        _, copy = add_video(window.library, tmp_path / 'Beta', '旅行 2 备份.mp4', 'Journey', '2026-04-01', work_id=work)
        _, older = add_video(window.library, tmp_path / 'Beta', '早些时候.mp4', 'Earlier', '2026-03-31')
        played = []
        monkeypatch.setattr(window, 'play_file', lambda file: played.append(file['id']))
        window.resize(1000, 720)
        window.show()
        window.navigate('other')
        qapp.processEvents()
        page = window.other_videos
        assert page.isVisible()
        assert len(page.tiles) == 2
        tile = page.tiles[1]
        frame, = tile.findChildren(VideoFrame)
        margins = tile.layout().contentsMargins()
        assert frame.width() == tile.width() - margins.left() - margins.right()
        assert abs(frame.height() - frame.width() * 9 / 16) <= 1
        first_play = next(
            button for button in page.tiles[0].findChildren(QPushButton) if button.text() == '继续')
        first_play.click()
        assert played == [file_id]
        next(button for button in page.tiles[1].findChildren(QPushButton)
             if button.accessibleName().startswith('打开文件夹')).click()
        assert page.snapshot['mode'] == 'folder'
        assert {item['file_id'] for item in page.snapshot['items']} == {copy, older}
        page.display.click()
        assert page.rows
        page.back.click()
        assert page.snapshot['mode'] == 'folders'
        window.tabs.setCurrentIndex(1)
        assert page.snapshot['mode'] == 'all'
        window.search.setText('备份')
        window.search_all()
        assert [item['file_id'] for item in page.snapshot['items']] == [copy]
    finally:
        window.close()


def test_lan_other_videos_returns_relative_locations_and_authenticates(library, tmp_path):
    _, file_id = add_video(library, tmp_path / 'Travel', '滨海.mp4', 'Beach', '2026-04-03')
    server = LanServer(library.directory, host='127.0.0.1', port=0, discovery_port=0)
    server.start()
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{server.port}', trust_env=False) as client:
            route = '/api/other-videos'
            assert client.get(route).status_code == 401
            client.headers['Authorization'] = 'Bearer ' + server.token
            reply = client.get(route)
            assert str(tmp_path) not in reply.text
            folder, = reply.json()['items']
            assert folder['location'] == 'Travel'
            video, = client.get(route, params={'folder': folder['id']}).json()['items']
            assert video['file_id'] == file_id
            assert video['thumbnail'] == f'/api/files/{file_id}/thumbnail'
            assert client.get(route, params={'folder': str(tmp_path)}).status_code == 400
    finally:
        server.stop()


def test_desktop_generates_visible_preview_after_fast_import(qapp, tmp_path, video_factory):
    window = MainWindow(tmp_path / 'library')
    try:
        source = video_factory('Uncached clip.mp4')
        window.library.import_folder(source.parent, 'other', fast=True)
        window.resize(1000, 720)
        window.show()
        window.navigate('other')
        page = window.other_videos
        assert len(page._frames) == 1
        frame, _ = next(iter(page._frames.values()))
        assert frame.path is None
        until(qapp, lambda: bool(frame.path))
        assert frame.path.endswith('.jpg')
    finally:
        window.close()
