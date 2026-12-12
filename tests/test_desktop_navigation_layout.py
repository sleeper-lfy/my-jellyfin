"""Exercise responsive layouts and the scope of the desktop navigation actions."""
import pytest
from PySide6.QtCore import Qt,QPoint,QPointF,QRect
from PySide6.QtGui import QColor,QIcon,QPainter,QPixmap,QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFrame,QLabel,QPushButton,QMessageBox,QStyleOptionViewItem
from lumen import design_tokens as tokens
from lumen.catalog_widgets import ActorTile, Synopsis
from lumen.ui import MainWindow
from test_core import add_work


def settle(app):
    for _ in range(6):app.processEvents()


def actions(menu):
    result=[]
    for action in menu.actions():
        result.append(action.text())
        if action.menu():result.extend(actions(action.menu()))
    return result


def test_narrow_desktop_keeps_controls_readable_and_detail_actions_inside_viewport(qapp,tmp_path):
    window=MainWindow(tmp_path/'responsive')
    identifier=add_work(window.library,'长标题验证：从海岸到森林的旅程与那些尚未讲完的故事',metadata={
        'overview':'沿着海岸穿过清晨港口，寻找风景与日常的故事。'*30,
        'tags':['纪录片','自然风光','旅行','四季变化','独立摄影','海岸线','森林','更多标签'],
        'actors':[{'name':'演员姓名测试'+str(i),'gender':'female'} for i in range(12)]})
    try:
        window.library.set_setting('poster_width',300)
        window.resize(1024,700);window.show();window.navigate('movie');settle(qapp)
        assert window.drawer.isVisible() and not window.job_area.isVisible()
        for index in range(window.toolbar.count()):
            control=window.toolbar.itemAt(index).widget()
            if control and control.isVisible():
                assert control.width()>=control.minimumSizeHint().width()
                assert control.geometry().right()<=window.browse_page.width()
        window.open_details(identifier,fetch=False);settle(qapp)
        page=window.detail_page;scroll=window.details_scroll
        assert scroll.horizontalScrollBar().maximum()==0
        for control in (page.favorite_action,page.watchlist_action,page.rating_action):
            right=control.mapTo(page,QPoint(control.width(),0)).x()
            assert right<=scroll.viewport().width()
        assert page.files_heading.y()<page.actor_links.y()
        assert page.files_heading.y()<scroll.viewport().height()
        assert page.poster.width()<=210
        assert '>展开</a>' in page.findChild(Synopsis).text()
        assert any('展开全部 12 位演员'==button.text() for button in page.findChildren(QPushButton))
    finally:window.close()


def test_detail_menu_scope_and_named_queue_entry(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'scope');identifier=add_work(window.library,'Scope')
    seen=[];monkeypatch.setattr('lumen.catalog_ui.queue_editor',lambda parent:seen.append('queue'))
    try:
        window.show();window.open_details(identifier,fetch=False);settle(qapp)
        menu=window.detail_page.management_menu
        assert [action.text() for action in menu.actions() if action.menu()]==['播放与观看','资料与图片','文件与版本']
        text=actions(menu)
        assert '版本对比 / 默认播放…' in text and '导出 NFO 与图片…' in text
        assert '图片大小…' not in text and '全局显示大小…' not in text
        queue=next(button for button in window.findChildren(QPushButton) if button.accessibleName()=='电脑播放队列')
        queue.click();assert seen==['queue']
        notified=[];monkeypatch.setattr(QMessageBox,'information',lambda *args:notified.append(args[2]))
        window.export_nfo();assert notified and '当前影片' in notified[0]
    finally:window.close()


def test_detail_hero_leaves_room_for_files_and_actor_credits(qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path / 'detail-hero')
    overview = '山海之间的日出与星河，让观众看到不同时间和距离下的自然风景。' * 10
    work_id = add_work(window.library, '星海长镜头', metadata={
        'overview': overview, 'actors': [{'name': '林舟', 'gender': 'female'}],
    })
    with window.library.db:
        window.library.db.execute('UPDATE files SET duration=6000, position=2220 WHERE work_id=?', (work_id,))
    window.library.update_personal(work_id, favorite=True, watchlist=True, rating=8)
    try:
        window.resize(1280, 800)
        window.show()
        window.open_details(work_id, fetch=False)
        settle(qapp)
        page, scroll = window.detail_page, window.details_scroll
        viewport = scroll.viewport()
        assert page.poster.size().toTuple() == (200, 300)
        assert page.hero.geometry().bottom() < 360
        assert page.poster.mapTo(page, QPoint()).y() == 32
        assert page.play_action.height() == 40 and '剩余 63 分钟' in page.play_action.text()
        for control in (page.favorite_action, page.watchlist_action, page.rating_action):
            assert control.size().toTuple() == (tokens.DETAIL_PREFERENCE_WIDTH, 32)
            assert control.objectName() == 'detailSecondary'
        assert page.rating_action.property('rated') and page.rating_action.text() == '8 分'
        assert page.more_action.size().toTuple() == (32, 32)
        assert page.more_action.toolTip() == '更多操作'
        assert page.more_action.menu() is page.management_menu
        assert page.files_heading.isVisible()
        row = page.files.visualItemRect(page.files.item(0))
        row_at_viewport = QRect(page.files.viewport().mapTo(viewport, row.topLeft()), row.size())
        assert viewport.rect().contains(row_at_viewport)

        synopsis = page.findChild(Synopsis)
        assert synopsis.text().count('<br/>') == 2
        assert synopsis.font().pixelSize() == 14
        assert synopsis.palette().windowText().color() == QColor(tokens.TEXT_SECONDARY)
        assert synopsis.text().endswith('>展开</a>')
        synopsis.linkActivated.emit('synopsis')
        settle(qapp)
        assert synopsis.expanded and synopsis.text().endswith('>收起</a>')
        assert synopsis.text().count('<br/>') > 2
        synopsis.linkActivated.emit('synopsis')
        settle(qapp)
        assert not synopsis.expanded and synopsis.text().count('<br/>') == 2
        assert page.hero.geometry().bottom() < 360

        monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Cancel)
        watch_menu = page.management_menu.actions()[0].menu()
        assert watch_menu is page.playback_menu
        reset = next(action for action in watch_menu.actions() if action.text() == '整部重置进度')
        reset.trigger()
        assert window.library.work(work_id)['files'][0]['position'] == 2220

        assert page.layout().contentsMargins().bottom() == 48
        actor = page.actor_links.findChild(ActorTile)
        scroll.ensureWidgetVisible(actor)
        settle(qapp)
        assert actor.iconSize().toTuple() == (56, 56) and actor.text() == '林舟'
        assert actor.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        assert viewport.rect().contains(QRect(actor.mapTo(viewport, QPoint()), actor.size()))
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        settle(qapp)
        footer = page.refresh_resources
        assert viewport.height() - footer.mapTo(viewport, QPoint(0, footer.height())).y() >= 48
    finally:
        window.close()


def test_catalog_grid_slider_and_selection_keep_existing_actions(qapp, tmp_path):
    window = MainWindow(tmp_path / 'catalog-grid')
    try:
        for index in range(24):
            add_work(window.library, f'影像纪行 {index}')
        window.resize(1280, 800)
        window.show()
        window.navigate('movie')
        settle(qapp)
        for width in (1024, 1280, 1920):
            window.resize(width, 800)
            settle(qapp)
            viewport = window.cards.viewport()
            row = [window.cards.visualItemRect(window.cards.item(i)) for i in range(window.cards.count())]
            first_row = [rect for rect in row if rect.y() == row[0].y()]
            assert len(first_row) == viewport.width() // tokens.POSTER_WIDTH
            assert viewport.width() - first_row[-1].right() <= len(first_row) + 1
            assert not window.cards.horizontalScrollBar().isVisible()
            assert window.list_more.geometry().right() == window.toolbar.geometry().right()
        window.catalog_size.setValue(240)
        settle(qapp)
        assert window.library.setting('poster_width') == 240
        assert window.catalog_size.value() == 240

        window.cards.setFocus()
        pos = window.cards.visualItemRect(window.cards.item(0)).center()
        QTest.mouseClick(window.cards.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, pos)
        assert window.batch_select.isChecked() and len(window.cards.selectedItems()) == 1
        QTest.keyClick(window.cards, Qt.Key.Key_Escape)
        window.batch_select.setChecked(True)
        window.cards.setFocus()
        for row, modifier in ((0, Qt.KeyboardModifier.NoModifier), (2, Qt.KeyboardModifier.ShiftModifier)):
            pos = window.cards.visualItemRect(window.cards.item(row)).center()
            QTest.mouseClick(window.cards.viewport(), Qt.MouseButton.LeftButton, modifier, pos)
        assert len(window.cards.selectedItems()) == 3
        QTest.keyClick(window.cards, Qt.Key.Key_Escape)
        assert not window.batch_select.isChecked()
        assert '打开智能片单…' in actions(window.list_menu)
    finally:
        window.close()


def test_personal_navigation_and_batch_export_have_explicit_targets(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'personal');a=add_work(window.library,'First');b=add_work(window.library,'Second')
    window.library.update_personal(a,watchlist=True);window.library.update_personal(b,favorite=True)
    try:
        window.show();window.open_watchlist();settle(qapp)
        assert [item['id'] for item in window.current_items]==[a]
        assert window.nav_buttons['watchlist'].isChecked()
        window.open_favorites();assert [item['id'] for item in window.current_items]==[b]
        window.navigate('movie');settle(qapp)
        assert not window.batch_bar.isVisible()
        window.batch_select.setChecked(True);settle(qapp)
        assert window.batch_bar.isVisible() and not window.batch_export.isEnabled()
        window.cards.item(0).setSelected(True);settle(qapp)
        target=window.cards.item(0).data(Qt.ItemDataRole.UserRole)['id'];exports=[]
        monkeypatch.setattr(window,'export_nfo',lambda ids:exports.append(ids))
        window.batch_export.click();assert exports==[[target]] and window.batch_count.text()=='已选 1 部'
        window.navigate('series');settle(qapp)
        assert not window.batch_select.isChecked() and not window.batch_bar.isVisible() and window.drawer.isVisible()
    finally:window.close()


def test_home_shelves_are_ordered_and_view_all_preserves_navigation(qapp,tmp_path):
    window=MainWindow(tmp_path/'home');add_work(window.library,'Category sample')
    try:
        window.resize(1024,700);window.show();window.navigate('home');settle(qapp)
        home = window.home_page
        assert window.tabs.isHidden()
        assert [home.layout.itemAt(index).widget() for index in range(4)] == [
            home.sections['继续观看'][0], home.sections['最近入库'][0],
            home.media_section, home.sections['最新电影'][0],
        ]
        assert home.layout.spacing() == tokens.SPACE_32
        assert all(tile.width() >= tokens.MIN_SHORTCUT_WIDTH for tile in home.tiles.values())
        assert len({tile.y() for tile in home.tiles.values()}) > 1
        assert not window.view_mode.isVisible()
        home.sections['最近入库'][0].more.click()
        assert window.subtab == 2 and window.heading.text() == '最近入库' and window.tabs.isHidden()
        assert window.current_items[0]['title'] == 'Category sample'
        window.back_navigation()
        assert home.isVisible() and window.subtab == 0 and window.heading.text() == '首页'
    finally:window.close()


def test_desktop_shell_uses_compact_navigation_and_search_shortcut(qapp,tmp_path):
    window = MainWindow(tmp_path/'shell')
    window.resize(1280, 800)
    window.show()
    window.activateWindow()
    settle(qapp)
    try:
        header = window.findChild(QFrame, 'header')
        assert not any(button.text() == '管理' for button in header.findChildren(QPushButton))
        assert {button.text() for button in header.findChildren(QPushButton)} >= {'队列', '任务'}
        assert len(window.nav_buttons) == 15
        assert all(button.height() == 36 and button.symbol for button in window.nav_buttons.values())
        assert [label.text() for label in window.drawer.group_labels] == ['媒体库', '我的', '管理']
        assert all(label.font().letterSpacing() == 104 for label in window.drawer.group_labels)
        assert all(label.contentsMargins().top() == 16 for label in window.drawer.group_labels)
        brand = header.findChild(QLabel, 'brand')
        first = window.nav_buttons['home']
        text_left = tokens.SPACE_12 + tokens.ICON_SIZE + tokens.NAV_ICON_GAP
        assert brand.mapTo(window, QPoint()).x() == first.mapTo(window, QPoint(text_left, 0)).x()
        assert window.nav_buttons['home'].isChecked()
        window.search.setText('海岸')
        QTest.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
        assert window.search.hasFocus() and window.search.selectedText() == '海岸'
        window.findChild(QPushButton, 'sidebarToggle').click()
        settle(qapp)
        assert window.drawer.width() == tokens.SIDEBAR_COLLAPSED_WIDTH
        assert window.nav_buttons['movie'].geometry().right() < window.drawer.viewport().width()
        assert window.nav_buttons['movie'].toolTip() == '电影'
        window.nav_buttons['movie'].click()
        assert window.section == 'movie' and window.nav_buttons['movie'].isChecked()
    finally:window.close()


@pytest.mark.parametrize('width,height', [(1280,800), (1920,1080)])
def test_home_scrollbars_reserve_the_gutter_and_keep_all_shelves_reachable(qapp,tmp_path,width,height):
    window = MainWindow(tmp_path/'shelves')
    try:
        for i in range(12):
            title = f'影片 {i} ' + '很长的片名' * 8
            work = add_work(window.library, title)
            with window.library.db:
                window.library.db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?)',
                                          (work, 'local-nfo', '本地 NFO', str(i), '', '', None, 8.3))
        with window.library.db:
            window.library.db.execute('UPDATE files SET position=240')
        window.resize(width,height)
        window.show()
        window.navigate('home')
        settle(qapp)
        home = window.home_page
        vertical = home.verticalScrollBar()
        section, shelf = home.sections['继续观看']
        assert vertical.width() == 8 and vertical.maximum() > 0
        scrollbar_left = vertical.mapTo(window, QPoint()).x()
        assert scrollbar_left + vertical.width() == width
        viewport = home.viewport()
        assert viewport.mapTo(window, QPoint(viewport.width(), 0)).x() == scrollbar_left
        shelf_right = shelf.mapTo(window, QPoint(shelf.width(), 0)).x()
        assert scrollbar_left - shelf_right == 24
        title_row_right = window.import_control.mapTo(window, QPoint(window.import_control.width(), 0)).x()
        assert shelf_right == title_row_right
        assert not section.previous.isEnabled() and section.next.isEnabled()
        for arrow in (section.previous, section.next):
            assert arrow.size().toTuple() == (28, 28)
            normal = arrow.icon().pixmap(arrow.iconSize(), QIcon.Mode.Normal).toImage()
            disabled = arrow.icon().pixmap(arrow.iconSize(), QIcon.Mode.Disabled).toImage()
            pixels = [(x, y) for x in range(normal.width()) for y in range(normal.height())]
            x, y = max(pixels, key=lambda point: normal.pixelColor(*point).alpha())
            assert normal.pixelColor(x, y).name() == tokens.ACCENT.lower()
            assert disabled.pixelColor(x, y).alpha() == pytest.approx(normal.pixelColor(x, y).alpha() * .3, abs=2)
        bar = shelf.horizontalScrollBar()
        assert bar.maximum() > 0 and not bar.isVisible()

        def wheel(pixels, angles, phase):
            viewport = shelf.viewport()
            point = viewport.rect().center()
            event = QWheelEvent(QPointF(point), QPointF(viewport.mapToGlobal(point)), pixels, angles,
                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, phase, False)
            qapp.sendEvent(viewport, event)

        wheel(QPoint(), QPoint(0,-120), Qt.ScrollPhase.NoScrollPhase)
        assert bar.value() > 0 and section.previous.isEnabled()
        offset = bar.value()
        wheel(QPoint(-40,0), QPoint(), Qt.ScrollPhase.ScrollUpdate)
        assert bar.value() == offset + 40
        for _ in range(shelf.count()):
            if section.next.isEnabled():section.next.click()
        last = shelf.card_regions(shelf.visualItemRect(shelf.item(shelf.count() - 1)))[0]
        assert last.right() < shelf.viewport().width()
        assert not section.next.isEnabled()
        wheel(QPoint(), QPoint(0,-120), Qt.ScrollPhase.NoScrollPhase)
        assert vertical.value() > 0
        for _ in range(shelf.count()):
            if section.previous.isEnabled():section.previous.click()
        assert bar.value() == 0

        _, recent = home.sections['最近入库']
        cell = recent.visualItemRect(recent.item(0))
        artwork = recent.card_regions(cell)[0]
        if width == 1280:
            assert artwork.width() == tokens.RECENT_POSTER_WIDTH
        else:
            assert artwork.width() >= 1.3 * tokens.RECENT_POSTER_WIDTH
        assert abs(artwork.height() - artwork.width() * 3 / 2) <= 1
        assert recent.frosted_favorite and not recent.score_in_title
        vertical.setValue(0)

        class CaptionPainter(QPainter):
            def drawText(self, bounds, flags, text):
                if bounds.top() > artwork.bottom():
                    captions.append((QRect(bounds), text, self.font().pixelSize(), self.pen().color()))
                super().drawText(bounds, flags, text)

        captions = []
        canvas = QPixmap(cell.size())
        painter = CaptionPainter(canvas)
        option = QStyleOptionViewItem()
        option.rect = cell
        option.font = recent.font()
        recent.itemDelegate().paint(painter, option, recent.indexFromItem(recent.item(0)))
        painter.end()
        [(title_bounds, title, _, _), (meta_bounds, metadata, font_size, color)] = captions
        assert title.endswith('…') and title_bounds.bottom() < meta_bounds.top()
        assert (metadata, font_size, color) == ('2024 · ★8.3', 12, QColor(tokens.TEXT_SECONDARY))
        assert recent.viewport().mapTo(viewport, meta_bounds.bottomLeft()).y() < viewport.height()
        assert all(not row.horizontalScrollBar().isVisible() for row in home.rows)
        for panel in (home.media_section, home.sections['最新电影'][0]):
            home.ensureWidgetVisible(panel)
            settle(qapp)
            assert panel.isVisible() and panel.visibleRegion().boundingRect().height() > 0
    finally:window.close()


def test_saved_list_restores_sort_controls_and_first_toggle_preserves_scope(qapp,tmp_path,monkeypatch):
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QListWidget
    window=MainWindow(tmp_path/'list-sort')
    a=add_work(window.library,'Alpha',metadata={'tags':['keep'],'released':'2024-11-27'})
    b=add_work(window.library,'Bravo',metadata={'tags':['keep'],'released':'2024-01-03'})
    add_work(window.library,'Outside',metadata={'tags':['outside']})
    for identifier in (a,b):window.library.update_personal(identifier,favorite=True)
    saved={'kinds':['movie'],'tags_all':['keep'],'favorite':True,'sort':'title','descending':False}
    with window.library.db:window.library.db.execute('INSERT INTO lists VALUES (?,?)',('Saved scope',json.dumps(saved)))
    played=[];monkeypatch.setattr(window,'play_work',lambda work_id,random=False:played.append(work_id))
    try:
        window.show()
        def choose():
            dialog=qapp.activeModalWidget();choices=dialog.findChild(QListWidget,'smartListChoices');choices.setCurrentRow(0)
            dialog.findChild(QPushButton,'openSmartList').click()
        QTimer.singleShot(0,choose);window.load_list();settle(qapp)
        assert [item['id'] for item in window.current_items]==[a,b]
        assert window.catalog_sort.currentData()=='title' and window.catalog_direction.text()=='升序'
        window.flip_catalog_sort();settle(qapp)
        assert [item['id'] for item in window.current_items]==[b,a]
        assert window.catalog_direction.text()=='降序'
        window.catalog_sort.setCurrentIndex(window.catalog_sort.findData('year'));settle(qapp)
        assert window.catalog_sort.currentText()=='上映 / 首播日期'
        assert [item['id'] for item in window.current_items]==[a,b]
        window.flip_catalog_sort();settle(qapp)
        assert [item['id'] for item in window.current_items]==[b,a]
        assert window.filters['tags_all']==['keep'] and window.filters['favorite']
        window.ordered_action.click()
        assert window.library.setting("queue")["ids"]==[b,a] and played==[b]
        window.shuffle();assert set(window.library.setting('queue')['ids'])=={a,b} and played
        assert json.loads(window.library.db.execute('SELECT filters FROM lists').fetchone()[0])==saved
    finally:window.close()


def test_random_list_uses_complete_results_beyond_rendered_page(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'all-results')
    wanted={add_work(window.library,f'Movie {i:03}',metadata={'tags':['included']}) for i in range(75)}
    for i in range(5):add_work(window.library,f'Outside {i}',metadata={'tags':['outside']})
    monkeypatch.setattr(window,'play_work',lambda *args,**kwargs:None)
    try:
        window.show();window.navigate('movie');window.filters={'tags_all':['included']};window.refresh();settle(qapp)
        assert len(window.current_items)==75 and window.cards.count()==60
        window.shuffle();assert set(window.library.setting('queue')['ids'])==wanted
        assert window.library.setting('queue')['filters']['tags_all']==['included']
    finally:window.close()


def test_random_recommendations_and_continue_match_visible_result_scope(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'derived-scope')
    a=add_work(window.library,'Allowed one');b=add_work(window.library,'Allowed two')
    disliked=add_work(window.library,'Disliked');window.library.update_personal(disliked,disliked=True)
    add_work(window.library,'Other video',kind='other');add_work(window.library,'Author',kind='fans')
    monkeypatch.setattr(window,'play_work',lambda *args,**kwargs:None)
    try:
        window.show();window.navigate('recommend');settle(qapp)
        assert {item['id'] for item in window.current_items}=={a,b}
        window.shuffle();assert set(window.library.setting('queue')['ids'])=={a,b}
        series=add_work(window.library,'Next episode',kind='series')
        movie_path=tmp_path/'resuming.mp4';movie_path.write_bytes(b'fixture')
        first=tmp_path/'episode-one.mp4';first.write_bytes(b'fixture')
        second=tmp_path/'episode-two.mp4';second.write_bytes(b'fixture')
        with window.library.db:
            window.library.db.execute('UPDATE files SET path=?,position=100 WHERE work_id=?',(str(movie_path),a))
            window.library.db.execute('UPDATE files SET path=?,completed=1 WHERE work_id=?',(str(first),series))
            window.library.db.execute('INSERT INTO files(work_id,path,digest,root,duration,season,episode) VALUES (?,?,?,?,?,?,?)',
                (series,str(second),'second-episode',str(tmp_path),1000,1,2))
        window.navigate('home');window.tabs.setCurrentIndex(1);settle(qapp)
        assert {item['id'] for item in window.current_items}=={a,series}
        window.shuffle();assert set(window.library.setting('queue')['ids'])=={a,series}
    finally:window.close()


def test_filtering_continue_keeps_resume_scope_and_unstarted_next_episode(qapp,tmp_path):
    import time
    from PySide6.QtTest import QTest
    window=MainWindow(tmp_path/'continue-filter')
    resuming=add_work(window.library,'Resume',metadata={'tags':['Keep']})
    fresh=add_work(window.library,'Not started',metadata={'tags':['Keep']})
    outside=add_work(window.library,'Other resume',metadata={'tags':['Other']})
    series=add_work(window.library,'Series next',kind='series',metadata={'tags':['Keep']})
    try:
        with window.library.db:
            for identifier in (resuming,fresh,outside,series):
                path=tmp_path/f'{identifier}.mp4';path.write_bytes(b'fixture')
                window.library.db.execute('UPDATE files SET path=?,position=?,completed=? WHERE work_id=?',
                    (str(path),100 if identifier in (resuming,outside) else 0,int(identifier==series),identifier))
            next_path=tmp_path/'next.mp4';next_path.write_bytes(b'fixture')
            window.library.db.execute('INSERT INTO files(work_id,path,digest,root,duration,season,episode) VALUES (?,?,?,?,?,?,?)',
                (series,str(next_path),'scope-next',str(tmp_path),1000,1,2))
        window.show();window.navigate('home');window.tabs.setCurrentIndex(1);settle(qapp)
        assert {item['id'] for item in window.current_items}=={resuming,outside,series}
        window.filter_dialog();dialog=window._filter_dialog
        dialog.fields['tags_all'].setEditText('Keep');dialog.accept();settle(qapp)
        assert window.section=='home' and window.subtab==1
        assert {item['id'] for item in window.current_items}=={resuming,series}
        assert window.effective_filters()['continue'] and window.filters['tags_all']==['Keep']
        deadline=time.monotonic()+5
        while window._auxiliary_jobs and time.monotonic()<deadline:QTest.qWait(10)
        assert not window._auxiliary_jobs
    finally:window.close()
