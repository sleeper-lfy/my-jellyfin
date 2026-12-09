import httpx
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QContextMenuEvent, QImage
from PySide6.QtWidgets import QApplication, QPushButton

from lumen import media_libraries
from lumen.other_videos import browse_other_videos
from lumen.server import LanServer
from lumen.ui import MainWindow
from test_core import add_work
from test_pc_stability import spin, until


def add_video(library, root, filename, title, added, *, work_id=None, folder='片段'):
    if work_id is None:
        work_id = add_work(library, title, 'other', local=False)
    with library.db:
        library.db.execute('UPDATE works SET added=? WHERE id=?', (added, work_id))
        file_id = library.db.execute(
            'INSERT INTO files(work_id,path,digest,root,duration,position) VALUES(?,?,?,?,?,?)',
            (work_id, str(root / folder / filename), 'frame-' + str(work_id), str(root), 123, 30),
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
        first_play = next(button for button in page.tiles[0].findChildren(QPushButton)
                          if button.accessibleName() == '继续播放示例')
        first_play.click()
        assert played == [file_id]
        next(button for button in page.tiles[1].findChildren(QPushButton)
             if button.accessibleName().startswith('打开文件夹')).click()
        assert page.snapshot['mode'] == 'mixed'
        assert [part['name'] for part in page.snapshot['breadcrumbs']] == ['片段']
        assert {item['file_id'] for item in page.snapshot['items']} == {copy, older}
        file_card = next(card for card in page.tiles if card.property('fileId') == copy)
        frame = file_card.findChild(VideoFrame)
        frame.click()
        page.step_playback(copy, 1)
        assert played == [file_id, copy, older]
        opened = []
        inspected = []
        monkeypatch.setattr(window, 'play_file_in_window', lambda video: opened.append(video['id']))
        monkeypatch.setattr(window, 'open_details', lambda work_id: inspected.append(work_id))
        more = next(button for button in file_card.findChildren(QPushButton)
                    if button.accessibleName().startswith('视频操作'))
        actions = {action.text(): action for action in more.menu().actions()}
        actions['在新窗口播放'].trigger()
        actions['查看媒体详情'].trigger()
        assert opened == [copy] and inspected == [work]
        context = []
        monkeypatch.setattr(page, 'video_menu', lambda _, point, video: context.append(video['file_id']))
        point = frame.rect().center()
        QApplication.sendEvent(frame, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, frame.mapToGlobal(point)))
        assert context == [copy]
        page.display.click()
        assert page.rows
        page.back.click()
        assert page.snapshot['mode'] == 'mixed' and not page.snapshot['folder_id']
        window.tabs.setCurrentIndex(1)
        assert page.snapshot['mode'] == 'all'
        window.search.setText('备份')
        window.search_all()
        assert [item['file_id'] for item in page.snapshot['items']] == [copy]
    finally:
        window.close()


def test_mixed_browsing_keeps_levels_and_searches_descendants_without_duplicate_roots(library, tmp_path):
    alpha = tmp_path / 'Alpha'
    direct_work, direct = add_video(library, alpha, '素材 2.mp4', '根目录视频', '2026-04-02', folder='')
    city_work, city_clip = add_video(library, alpha, '河畔.mp4', '分组视频', '2026-04-01', folder='城市影像')
    year_work, year_clip = add_video(library, alpha / '城市影像', '高处看云.mp4', '当年视频', '2026-04-10', folder='2025')
    night_work, night_clip = add_video(library, alpha, '老街雨夜.mp4', '夜景视频', '2026-03-01',
                                      folder='城市影像/2025/夜景素材')
    _, other = add_video(library, tmp_path / 'Beta', '素材 10.mp4', '别处的视频', '2026-04-03', folder='')
    scope = media_libraries.save(library, '旅行', 'other', {'roots': [{'path': str(alpha)}]})
    with library.db:
        for file_id in (direct, city_clip, year_clip, night_clip):
            media_libraries.attach(library, file_id, scope['id'])

    def browse(filters=None, **options):
        return browse_other_videos(library, filters or {}, mode='mixed', desktop=True, **options)

    top = browse({'media_library_id': scope['id']})
    city, direct_card = top['items']
    assert top['folder_count'] == 1 and top['video_count'] == 1 and top['breadcrumbs'] == []
    assert city['name'] == '城市影像' and city['child_count'] == 1 and city['count'] == 3
    assert [video['file_id'] for video in city['videos']] == [city_clip]
    assert city['preview_path'] == '河畔' and direct_card['file_id'] == direct
    assert top['play_order'] == [[(direct_work, direct)], [(city_work, city_clip)]]

    year, _ = browse(folder_id=city['id'])['items']
    assert year['name'] == '2025' and year['count'] == 2
    inside = browse(folder_id=year['id'])
    assert [part['name'] for part in inside['breadcrumbs']] == ['城市影像', '2025']
    assert inside['play_order'] == [[(year_work, year_clip)], [(night_work, night_clip)]]
    assert {item['kind'] for item in inside['items']} == {'folder', 'video'}
    night = next(item for item in inside['items'] if item['kind'] == 'folder')
    assert browse(folder_id=night['id'])['breadcrumbs'][-1]['name'] == '夜景素材'

    result, = browse({'query': '老街'})['items']
    assert result['preview_path'] == '2025 / 夜景素材 / 老街雨夜'
    assert result['count'] == 1 and result['videos'][0]['file_id'] == night_clip
    assert not browse({'query': '无结果'}, folder_id=night['id'])['items']
    assert browse({'query': '无结果'}, folder_id=night['id'])['breadcrumbs'][-1]['name'] == '夜景素材'
    sorted_items = browse(order='name')['items']
    assert [item['file_id'] for item in sorted_items if item['kind'] == 'video'] == [direct, other]
    assert browse(order='name', offset=1, limit=1)['items'] == sorted_items[1:2]


def test_mixed_page_keeps_navigation_state_and_reflows_portrait_thumbnails(qapp, tmp_path):
    from lumen.artwork import file_thumbnail_target
    from lumen.other_videos_ui import MAX_COVER_HEIGHT, VideoFrame

    window = MainWindow(tmp_path / 'library')
    try:
        root = tmp_path / 'Media'
        deep_work, _ = add_video(window.library, root, '夜景素材.mp4', '城市夜景', '2026-04-02', folder='城市/2025/夜景')
        add_video(window.library, root, '本层素材.mp4', '城市日景', '2026-04-01', folder='城市/2025')
        for number in range(30):
            work, _ = add_video(window.library, root, f'素材 {number}.mp4', f'素材 {number}', '2026-03-01', folder='')
            size = [(320, 180), (160, 320), (256, 256), (360, 110)][number % 4]
            frame = QImage(*size, QImage.Format.Format_RGB32)
            frame.fill(QColor('teal'))
            file = window.library.work(work)['files'][0]
            assert frame.save(str(file_thumbnail_target(window.library, file)))
        window.resize(1440, 900)
        window.show()
        window.navigate('other')
        page = window.other_videos
        window.search.setText('素材')
        window.filters = {'year_min': 2024}
        window.refresh()
        spin(qapp)
        assert window.tabs.tabText(0) == '混合浏览'
        assert len({card.mapTo(page.scroll.viewport(), QPoint()).x() for card in page.tiles}) == 4
        assert len({card.mapTo(page.scroll.viewport(), QPoint()).y() for card in page.tiles}) > 5
        assert all(len(tile.findChildren(VideoFrame)) == 1 for tile in page.tiles)
        assert page.more.isVisible() and len(page.tiles) == 24
        page.more.click()
        spin(qapp)
        assert len(page.tiles) == 31 and not page.more.isVisible()
        portrait = next(frame for frame, _ in page._frames.values() if frame.ratio == .5)
        assert portrait.height() == MAX_COVER_HEIGHT
        scroll = page.scroll.verticalScrollBar()
        scroll.setValue(220)
        assert scroll.value() == 220

        page.tiles[0].findChild(VideoFrame).click()
        page.tiles[0].findChild(VideoFrame).click()
        assert [part['name'] for part in page.breadcrumbs] == ['城市', '2025']
        assert {item['kind'] for item in page.snapshot['items']} == {'video', 'folder'}
        page.tiles[0].findChild(VideoFrame).click()
        assert page.breadcrumbs[-1]['name'] == '夜景'
        assert page.snapshot['items'][0]['work_id'] == deep_work

        window.search.setText('找不到的视频')
        window.filters = {'year_min': 2025}
        window.refresh()
        spin(qapp)
        assert not page.tiles and page.breadcrumbs[-1]['name'] == '夜景'
        root_link = next(button for button in page.findChildren(QPushButton) if button.accessibleName() == '返回 全部目录'
                         and button.isVisible())
        root_link.click()
        spin(qapp)
        assert not page.breadcrumbs and scroll.value() == 220
        assert len(page.tiles) == 31
        assert window.search.text() == '素材' and window.filters == {'year_min': 2024}

        window.resize(970, 720)
        spin(qapp)
        assert len({card.mapTo(page.scroll.viewport(), QPoint()).x() for card in page.tiles}) < 4
        page.display.click()
        spin(qapp)
        assert page.rows and len({card.mapTo(page.scroll.viewport(), QPoint()).x() for card in page.tiles}) == 1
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
