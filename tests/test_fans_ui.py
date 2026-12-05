import time
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog,QListWidget,QDialogButtonBox,QLineEdit
from lumen.ui import MainWindow
from lumen.fans_wall import FansVideoWall
from lumen.import_ui import ImportDialog
from lumen.library_tools_ui import LibraryTools
from test_core import add_work


def settle(app, window):
    deadline = time.monotonic() + 8
    while True:
        app.processEvents()
        wall = window.detail_page.files if window.detail_page is not None else None
        thumbnail_pending = isinstance(wall, FansVideoWall) and wall._timer.isActive()
        if not (window.jobs or window._auxiliary_jobs or window._browse_job is not None
                or window._browse_pending is not None or thumbnail_pending):
            return
        assert time.monotonic() < deadline, 'Fans UI still has pending background work'
        QTest.qWait(10)


def reveal_thumbnail(window, cover):
    window.details_scroll.ensureWidgetVisible(cover, 0, 0)
    deadline = time.monotonic() + 8
    while cover.path is None and time.monotonic() < deadline:
        QTest.qWait(20)
    assert cover.path is not None, cover.toolTip()


def test_fans_navigation_import_monitor_and_detail_never_offer_film_scraping(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'fans-ui')
    work_id=add_work(window.library,'Sample author',kind='fans',metadata={'creator':'Sample author','fans_roots':['/media/author']})
    try:
        window.show();window.navigate('home')
        assert window.home_page.tiles['fans'].subtitle=='1 位作者'
        window.home_page.tiles['fans'].click()
        assert window.section=='fans' and len(window.current_items)==1 and window.heading.text()=='Fans'
        form=ImportDialog(window);assert form.kind.findData('fans')>=0
        form.kind.setCurrentIndex(form.kind.findData('fans'));assert '第一层作者' in form.message.text();form.close()
        window.library.set_setting('watched_folders',[{'path':'/media/fans','kind':'fans','enabled':True}])
        tools=LibraryTools(window);assert 'Fans' in tools.list.item(0).text();tools.close()
        window.open_details(work_id,fetch=False);detail=window.detail_page
        actions=[action.text() for group in detail.management_menu.actions() for action in (group.menu().actions() if group.menu() else [group])]
        assert '合并同作者文件夹…' in actions
        assert '刮削匹配…' not in actions and '从 NFO 补充图片…' not in actions
        assert detail.refresh_resources.isHidden() and detail.resources_heading.isHidden()
        window.library.set_setting('partition:fans',{'plugin':'must-not-run'})
        window.auto_scrape_import('/media/fans','fans');assert not window.jobs
    finally:window.close();settle(qapp,window)


def test_fans_merge_dialog_merges_logical_author_and_preserves_file_ids(qapp,tmp_path,monkeypatch):
    monkeypatch.setattr('lumen.merge_ui.MergePreview.exec',lambda self:1)
    window=MainWindow(tmp_path/'fans-merge-ui')
    target=add_work(window.library,'Author one',kind='fans',metadata={'creator':'Author one','fans_roots':['/media/one']})
    source=add_work(window.library,'Author one alternative',kind='fans',metadata={'creator':'Author one alternative','fans_roots':['/media/two']})
    original_ids={file['id'] for work in window.library.query({'kinds':['fans']}) for file in work['files']}
    try:
        window.show();window.navigate('fans');window.open_details(target,fetch=False)
        window.detail_page.merge_fans_folders();settle(qapp,window)
        dialog=next(dialog for dialog in window.findChildren(QDialog) if dialog.windowTitle()=='合并同作者文件夹')
        choices=dialog.findChild(QListWidget,'fansMergeChoices');assert choices.count()==1
        assert choices.item(0).data(Qt.ItemDataRole.UserRole)==source
        choices.item(0).setCheckState(Qt.CheckState.Checked)
        dialog.findChild(QLineEdit,'fansMergeCreator').setText('Unified author')
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click();settle(qapp,window)
        works=window.library.query({'kinds':['fans']});assert len(works)==1 and works[0]['id']==target
        assert works[0]['metadata']['creator']=='Unified author'
        assert {file['id'] for file in works[0]['files']}==original_ids
        assert window.detail_page.work_id==target
    finally:window.close();settle(qapp,window)


def test_fans_video_wall_uses_file_thumbnails_and_restores_search(qapp, tmp_path, monkeypatch, video_factory):
    window = MainWindow(tmp_path / 'fans-wall')
    author = add_work(window.library, '林野影像', kind='fans', local=False)
    try:
        records = {}
        for number, color in ((2, 'blue'), (10, 'red'), (11, 'green')):
            video = video_factory(f'片段 {number}.mp4', color)
            digest = f'fans-wall-{number}'
            thumbnail = window.library.directory / 'cache' / f'{digest}.jpg'
            picture = QImage(320, 180, QImage.Format.Format_RGB32)
            picture.fill(QColor(color))
            if number != 11:
                assert picture.save(str(thumbnail))
            with window.library.db:
                file_id = window.library.db.execute(
                    'INSERT INTO files(work_id,path,root,digest,duration,position) VALUES(?,?,?,?,?,?)',
                    (author, str(video), str(video.parent), digest, 4, 2 if number == 10 else 0),
                ).lastrowid
            records[number] = file_id, str(thumbnail)

        played = []
        monkeypatch.setattr(window, 'play_file', lambda file: played.append(file['id']))
        window.resize(1400, 880)
        window.show()
        window.navigate('fans')
        window.open_item(window.cards.item(0))
        detail = window.detail_page
        wall = detail.files
        assert wall.objectName() == 'fansVideoWall'
        assert detail.findChild(QListWidget, 'videoFiles') is None
        settle(qapp, window)
        assert list(wall.cards) == [records[n][0] for n in (11, 10, 2)]
        for file_id, thumbnail in records.values():
            card = wall.cards[file_id]
            reveal_thumbnail(window, card.cover)
            assert card.cover.path == thumbnail and card.date.text()
            assert abs(card.cover.height() - card.cover.width() * 9 / 16) <= 1

        resume = wall.cards[records[10][0]].cover
        window.details_scroll.ensureWidgetVisible(resume, 0, 0)
        assert resume.accessibleName().startswith('继续播放')
        QTest.mouseClick(resume, Qt.MouseButton.LeftButton)
        QTest.keyClick(resume, Qt.Key.Key_Return)
        assert played == [records[10][0], records[10][0]]
        assert detail.selected_video_file()['id'] == records[10][0]
        assert '打开所在文件夹' in [action.text() for action in detail.file_menu(detail.selected_video_file()).actions()]

        wall.sort.setCurrentIndex(wall.sort.findData('title'))
        assert list(wall.cards) == [records[n][0] for n in (2, 10, 11)]
        wall.search.setText('10')
        assert list(wall.cards) == [records[10][0]]
        window.reload_details(author)
        updated = window.detail_page.files
        assert updated.search.text() == '10' and updated.sort.currentData() == 'title'
        assert list(updated.cards) == [records[10][0]]
        window.back_details()
        assert window.detail_page is None and window.section == 'fans'
    finally:
        window.close()
        settle(qapp, window)


def test_fans_wall_filters_nested_folders_and_uses_image_geometry(qapp, tmp_path):
    window = MainWindow(tmp_path / 'data')
    root = tmp_path / '林野影像'
    author = add_work(window.library, root.name, 'fans', metadata={'fans_roots': [str(root)]}, local=False)
    records = {}
    try:
        for subpath, size in [('旅行/日本/横屏.mp4', (320, 180)), ('旅行/日本/京都/竖屏.mp4', (180, 320)),
                              ('旅行/日本/京都/方图.mp4', (240, 240)), ('日常/超宽.mp4', (640, 160))]:
            path = root / subpath
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            digest = f'frame-{len(records)}'
            image = QImage(*size, QImage.Format.Format_RGB32)
            image.fill(QColor('darkcyan'))
            assert image.save(str(window.library.directory / 'cache' / f'{digest}.jpg'))
            with window.library.db:
                records[path.stem] = window.library.db.execute(
                    'INSERT INTO files(work_id,path,root,digest,duration) VALUES(?,?,?,?,?)',
                    (author, str(path), str(root), digest, 12),
                ).lastrowid
        window.resize(1520, 1120)
        window.show()
        window.navigate('fans')
        window.open_details(author, fetch=False)
        wall = window.detail_page.files
        settle(qapp, window)
        for name, ratio in {'竖屏': 9 / 16, '横屏': 16 / 9, '方图': 1, '超宽': 2.4}.items():
            cover = wall.cards[records[name]].cover
            reveal_thumbnail(window, cover)
            assert cover.ratio == ratio
            assert abs(cover.width() / ratio - cover.height()) < 1

        japan = next(item for item in wall.tree_items.values() if item.text(0) == '日本')
        assert japan.text(1) == '3' and japan.parent().text(0) == '旅行'
        wall.tree.setCurrentItem(japan)
        assert set(wall.cards) == {records[name] for name in ('横屏', '竖屏', '方图')}
        assert '旅行' in wall.breadcrumb.text() and '日本' in wall.breadcrumb.text()
        wall.scope.setCurrentIndex(1)
        assert list(wall.cards) == [records['横屏']]
        window.reload_details(author)
        wall = window.detail_page.files
        assert wall.scope.currentIndex() == 1 and list(wall.cards) == [records['横屏']]
        wall.breadcrumb.linkActivated.emit('all')
        assert set(wall.cards) == set(records.values())
    finally:
        window.close()
        settle(qapp, window)
