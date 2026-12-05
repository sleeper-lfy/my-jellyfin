"""File-level thumbnail wall on the desktop Fans author page."""
from contextlib import closing
from html import escape
from pathlib import Path
from sqlite3 import Error as DatabaseError
from subprocess import SubprocessError

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, QTimer, Qt, Slot
from PySide6.QtGui import QColor, QFont, QImageIOHandler, QImageReader, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QHeaderView, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSizePolicy, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import design_tokens as tokens
from .artwork import capture_file_thumbnail, file_thumbnail_path
from .background import run_background
from .components import ActionButton, ElidedLabel, icon
from .core import Library
from .fans import FansDirectories, file_modified_day
from .home import paint_artwork
from .images import image_cache
from .series import natural_key

PAGE_SIZE = 24


def _title(file):
    return file.get('title') or Path(file['path']).stem


def _clock(duration):
    minutes, seconds = divmod(int(duration), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'


def _cover_ratio(ratio):
    return min(2.4, max(9 / 16, ratio)) if ratio else 16 / 9


class FansCover(QAbstractButton):
    def __init__(self, file):
        super().__init__()
        self.setObjectName('fansVideoCover')
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.path = None
        self.ratio = 16 / 9
        self.set_file(file)
        image_cache().changed.connect(self.update)

    def set_file(self, file):
        self.file = file
        self.continuing = not file['completed'] and file['position'] > 0
        self.setAccessibleName(('继续播放 ' if self.continuing else '播放 ') + _title(file))
        self.setToolTip(file['path'])
        self.update()

    def sizeHint(self):
        return QSize(280, 158)

    def heightForWidth(self, width):
        return round(width / self.ratio)

    def set_ratio(self, ratio):
        self.ratio = _cover_ratio(ratio)
        self.setFixedHeight(self.heightForWidth(self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.setFixedHeight(self.heightForWidth(event.size().width()))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            self.click()
            event.accept()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = self.rect()
        shape = paint_artwork(painter, bounds, self.path, self.devicePixelRatioF(), 'video', contain=True)
        painter.setClipPath(shape)
        font = QFont(self.font())
        font.setPixelSize(tokens.AUXILIARY)
        painter.setFont(font)
        duration = self.file['duration']
        inset = tokens.SPACE_8
        badge_height = tokens.SPACE_24
        bottom = bounds.bottom() - inset - badge_height + 1
        painter.setPen(Qt.PenStyle.NoPen)
        shadow = QColor(tokens.OVERLAY)
        shadow.setAlpha(tokens.POSTER_BADGE_ALPHA)
        painter.setBrush(shadow)
        if duration > 0:
            text = _clock(duration)
            width = painter.fontMetrics().horizontalAdvance(text) + tokens.SPACE_12
            badge = QRect(bounds.right() - width - inset + 1, bottom, width, badge_height)
            painter.drawRoundedRect(badge, tokens.SPACE_4, tokens.SPACE_4)
            painter.setPen(QColor(tokens.TEXT_PRIMARY))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
        if self.continuing or self.underMouse() or self.hasFocus():
            text = '继续播放' if self.continuing else '播放'
            width = painter.fontMetrics().horizontalAdvance(text) + tokens.ICON_SIZE + tokens.SPACE_16
            badge = QRect(inset, bottom, width, badge_height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(badge, tokens.SPACE_4, tokens.SPACE_4)
            glyph = QRect(badge.left() + tokens.SPACE_4, bottom + tokens.SPACE_4, tokens.ICON_SIZE, tokens.ICON_SIZE)
            icon('play', tokens.ACCENT_TEXT, True).paint(painter, glyph)
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.drawText(badge.adjusted(tokens.ICON_SIZE + tokens.SPACE_8, 0, 0, 0),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        progress = min(1, self.file['position'] / duration) if duration > 0 else 0
        if self.file['completed']:
            progress = 1
        if progress > 0:
            painter.fillRect(0, bounds.bottom() - tokens.SPACE_4 + 1, round(bounds.width() * progress),
                             tokens.SPACE_4, QColor(tokens.ACCENT))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.drawPath(shape)


class FansVideoCard(QWidget):
    def __init__(self, wall, file):
        super().__init__()
        self.setObjectName('fansVideoCard')
        self.file = file
        self.cover = FansCover(file)
        self.cover.clicked.connect(lambda: wall.play(self.file))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.cover)
        title_row = QHBoxLayout()
        title_row.setSpacing(tokens.SPACE_4)
        title = ElidedLabel(_title(file))
        font = title.font()
        font.setWeight(QFont.Weight.Medium)
        title.setFont(font)
        title_row.addWidget(title, 1)
        more = ActionButton('视频操作 · ' + _title(file), 'more').icon_only('视频操作 · ' + _title(file))
        more.setObjectName('detailMore')
        more.clicked.connect(lambda: wall.open_menu(self.file, more.mapToGlobal(QPoint(0, more.height()))))
        title_row.addWidget(more)
        layout.addLayout(title_row)
        self.date = QLabel()
        self.date.setObjectName('secondaryText')
        self.date.setToolTip('文件修改日期')
        self.date.setFixedHeight(tokens.AUXILIARY_LINE)
        path = ElidedLabel(wall.directories.label(wall.directories.file_folders[file['id']]))
        path.setObjectName('secondaryText')
        path.setFixedHeight(tokens.AUXILIARY_LINE)
        details = QHBoxLayout()
        details.addWidget(path, 1)
        details.addWidget(self.date)
        layout.addLayout(details)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda point: wall.open_menu(self.file, self.mapToGlobal(point)))

    def show_metadata(self, result):
        self.cover.path, date, ratio = result
        self.date.setText(date)
        self.cover.set_ratio(ratio)
        self.cover.update()


class FansVideoWall(QWidget):
    def __init__(self, window, work, file_menu):
        super().__init__()
        self.window = window
        self.work = work
        self.directories = FansDirectories(work)
        self.file_menu = file_menu
        self.selected_id = None
        self.folder_id = ''
        self.limit = PAGE_SIZE
        self.cards = {}
        self._metadata = {}
        self._job = None
        self._viewport = None
        self._scroll = None
        self._anchor = None
        self.setObjectName('fansVideoWall')

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_12)
        scope = QHBoxLayout()
        self.toggle_folders = QPushButton('文件夹')
        self.toggle_folders.setCheckable(True)
        self.toggle_folders.setChecked(True)
        scope.addWidget(self.toggle_folders)
        self.breadcrumb = QLabel()
        self.breadcrumb.setObjectName('fansFolderPath')
        self.breadcrumb.setWordWrap(True)
        self.breadcrumb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.breadcrumb.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse |
                                               Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.breadcrumb.linkActivated.connect(lambda key: self.select_folder('' if key == 'all' else key))
        scope.addWidget(self.breadcrumb, 1)
        self.folder_count = QLabel()
        self.folder_count.setObjectName('secondaryText')
        scope.addWidget(self.folder_count)
        self.scope = QComboBox()
        self.scope.setObjectName('fansFolderScope')
        self.scope.setAccessibleName('文件夹显示范围')
        self.scope.addItem('含子目录', True)
        self.scope.addItem('仅本层', False)
        self.scope.currentIndexChanged.connect(self.filter_changed)
        scope.addWidget(self.scope)
        layout.addLayout(scope)

        body = QHBoxLayout()
        body.setSpacing(tokens.SPACE_16)
        self.tree = QTreeWidget()
        self.tree.setObjectName('fansFolderTree')
        self.tree.setAccessibleName('作者文件夹')
        self.tree.setHeaderLabels(['文件夹', '视频'])
        self.tree.setFixedWidth(182)
        self.tree.setMaximumHeight(480)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.currentItemChanged.connect(self.tree_selected)
        self.toggle_folders.toggled.connect(self.tree.setVisible)
        body.addWidget(self.tree, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(body)

        content = QWidget()
        content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        presentation = QVBoxLayout(content)
        presentation.setContentsMargins(0, 0, 0, 0)
        presentation.setSpacing(tokens.SPACE_12)
        body.addWidget(content, 1)
        tools = QHBoxLayout()
        tools.setSpacing(tokens.SPACE_8)
        self.search = QLineEdit()
        self.search.setObjectName('fansVideoSearch')
        self.search.setPlaceholderText('搜索此作者的视频')
        self.search.setAccessibleName('搜索此作者的视频')
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(0)
        self.search.setMaximumWidth(300)
        self.search.textChanged.connect(self.filter_changed)
        tools.addWidget(self.search, 1)
        tools.addStretch(1)
        self.sort = QComboBox()
        self.sort.setObjectName('fansVideoSort')
        self.sort.setAccessibleName('作者视频排序')
        self.sort.addItem('最近入库', 'added')
        self.sort.addItem('文件名', 'title')
        self.sort.currentIndexChanged.connect(self.filter_changed)
        tools.addWidget(self.sort)
        presentation.addLayout(tools)

        self.panel = QWidget()
        self.panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.grid = QHBoxLayout(self.panel)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(tokens.SPACE_16)
        self.lanes = []
        for _ in range(4):
            lane = QWidget()
            lane.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            stack = QVBoxLayout(lane)
            stack.setContentsMargins(0, 0, 0, 0)
            stack.setSpacing(tokens.SPACE_16)
            stack.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(lane, 1)
            self.lanes.append((lane, stack))
        self.panel.installEventFilter(self)
        presentation.addWidget(self.panel)
        self.empty = QLabel()
        self.empty.setObjectName('secondaryText')
        presentation.addWidget(self.empty)
        self.more = QPushButton('加载更多')
        self.more.clicked.connect(self.load_more)
        presentation.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)
        presentation.addStretch()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.load_visible_metadata)
        self._anchor_timer = QTimer(self)
        self._anchor_timer.setSingleShot(True)
        self._anchor_timer.timeout.connect(self.restore_anchor)
        self.populate_tree()
        self.rebuild()

    def attach_scroll(self, scroll):
        self._scroll = scroll
        self._viewport = scroll.viewport()
        self._viewport.installEventFilter(self)
        scroll.verticalScrollBar().valueChanged.connect(self.queue_metadata)
        if self._anchor is not None:
            self._anchor_timer.start(0)
        self.queue_metadata()

    def state(self):
        return (self.search.text(), self.sort.currentData(), self.limit, self.selected_id,
                self.folder_id, self.scope.currentIndex(), self.toggle_folders.isChecked(),
                {key for key, item in self.tree_items.items() if item.isExpanded()}, self.scroll_anchor())

    def restore(self, state):
        query, sort, self.limit, self.selected_id, folder, scope, folders_open, expanded, self._anchor = state
        self.search.blockSignals(True)
        self.sort.blockSignals(True)
        self.scope.blockSignals(True)
        self.search.setText(query)
        self.sort.setCurrentIndex(max(0, self.sort.findData(sort)))
        self.scope.setCurrentIndex(scope)
        self.search.blockSignals(False)
        self.sort.blockSignals(False)
        self.scope.blockSignals(False)
        self.toggle_folders.setChecked(folders_open)
        for key in expanded & self.tree_items.keys():
            self.tree_items[key].setExpanded(True)
        self.set_folder(folder if folder in self.tree_items else '')
        self.rebuild()

    def populate_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.tree_items = {}
        pending = [('', self.tree)]
        while pending:
            folder_id, parent = pending.pop()
            folder = self.directories.folders[folder_id]
            item = QTreeWidgetItem(parent, [folder['name'], str(folder['count'])])
            item.setData(0, Qt.ItemDataRole.UserRole, folder_id)
            item.setToolTip(0, self.directories.label(folder_id) if folder_id else folder['name'])
            item.setIcon(0, icon('folder' if folder_id else 'library', tokens.TEXT_SECONDARY))
            self.tree_items[folder_id] = item
            pending.extend((key, item) for key in reversed(self.directories.children.get(folder_id, [])))
        self.tree_items[''].setExpanded(True)
        self.tree.blockSignals(False)
        self.toggle_folders.setVisible(len(self.tree_items) > 1)
        self.tree.setVisible(len(self.tree_items) > 1 and self.toggle_folders.isChecked())
        self.set_folder('')

    def tree_selected(self, current, _previous):
        if current is not None:
            self.select_folder(current.data(0, Qt.ItemDataRole.UserRole))

    def select_folder(self, folder_id):
        if folder_id != self.folder_id and folder_id in self.tree_items:
            self.scope.blockSignals(True)
            self.scope.setCurrentIndex(0)
            self.scope.blockSignals(False)
            self.set_folder(folder_id)
            self.tree_items[folder_id].setExpanded(True)
            self.filter_changed()

    def set_folder(self, folder_id):
        self.folder_id = folder_id
        path = self.directories.ancestors(folder_id)
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(self.tree_items[folder_id])
        for folder in path[:-1]:
            self.tree_items[folder['id']].setExpanded(True)
        self.tree.blockSignals(False)
        links = [f'<a style="color:{tokens.ACCENT_TEXT}" href="{item["id"] or "all"}">{escape(item["name"])}</a>'
                 for item in path[:-1]]
        self.breadcrumb.setText(' › '.join([*links, escape(path[-1]['name'])]))
        self.breadcrumb.setToolTip(self.directories.label(folder_id) if folder_id else '全部视频')
        self.scope.setVisible(bool(folder_id))
        self.folder_count.setVisible(bool(folder_id))
        self.search.setPlaceholderText('搜索此目录的视频' if folder_id else '搜索此作者的视频')
        self.search.setAccessibleName(self.search.placeholderText())

    def scroll_anchor(self):
        if self._viewport is None:
            return None
        visible = [(card.mapTo(self._viewport, QPoint()).y(), file_id) for file_id, card in self.cards.items()
                   if QRect(card.mapTo(self._viewport, QPoint()), card.size()).intersects(self._viewport.rect())]
        if visible:
            y, file_id = min(visible)
            return file_id, y
        return None

    def restore_anchor(self):
        anchor, self._anchor = self._anchor, None
        if anchor and self._scroll is not None and (card := self.cards.get(anchor[0])):
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.value() + card.mapTo(self._viewport, QPoint()).y() - anchor[1])

    def selected_file(self):
        return self.cards[self.selected_id].file if self.selected_id in self.cards else next(
            (card.file for card in self.cards.values()), None)

    def play(self, file):
        self.selected_id = file['id']
        self.window.play_file(file)

    def open_menu(self, file, position):
        self.selected_id = file['id']
        menu = self.file_menu(file)
        menu.exec(position)
        menu.deleteLater()

    def refresh_progress(self, work):
        before = [(file['id'], file['path']) for file in self.work['files']]
        after = [(file['id'], file['path']) for file in work['files']]
        if before != after or self.work['metadata'].get('fans_roots') != work['metadata'].get('fans_roots'):
            state = self.state()
            self.work = work
            self.directories = FansDirectories(work)
            self.populate_tree()
            self.restore(state)
            if self._anchor is not None:
                self._anchor_timer.start(0)
            return
        self.work = work
        for file in work['files']:
            if card := self.cards.get(file['id']):
                card.file = file
                card.cover.set_file(file)

    def filter_changed(self, *_):
        self.limit = PAGE_SIZE
        self._anchor = None
        self._anchor_timer.stop()
        if self._scroll is not None:
            bar = self._scroll.verticalScrollBar()
            bar.setValue(min(bar.value(), self.mapTo(self._viewport, QPoint()).y() + bar.value()))
        self.rebuild()

    def load_more(self):
        self.limit += PAGE_SIZE
        self.rebuild()

    def rebuild(self):
        query = self.search.text().strip().casefold()
        locations = self.directories.locations(self.folder_id, not self.folder_id or self.scope.currentData())
        files = [file for file in self.work['files']
                 if self.directories.file_folders[file['id']] in locations and (not query or
                    query in _title(file).casefold() or query in Path(file['path']).name.casefold() or
                    query in self.directories.label(self.directories.file_folders[file['id']]).casefold())]
        if self.sort.currentData() == 'title':
            files.sort(key=lambda file: (natural_key(Path(file['path']).name), file['id']))
        else:
            files.sort(key=lambda file: file['id'], reverse=True)
        for card in self.cards.values():
            card.hide()
            card.deleteLater()
        for _, stack in self.lanes:
            while stack.count():
                stack.takeAt(0)
        self.cards = {}
        for file in files[:self.limit]:
            card = FansVideoCard(self, file)
            if file['id'] in self._metadata:
                card.show_metadata(self._metadata[file['id']])
            self.cards[file['id']] = card
        self.empty.setText('没有找到匹配的视频' if query else '此文件夹没有视频' if self.folder_id else '此作者还没有视频')
        self.panel.setVisible(bool(files))
        self.empty.setVisible(not files)
        self.folder_count.setText(f'{len(files)} 个视频')
        self.more.setVisible(len(files) > self.limit)
        self.more.setText(f'加载更多 · {min(len(files), self.limit)} / {len(files)}')
        self.reflow()
        self.queue_metadata()

    def reflow(self):
        columns = max(1, min(4, (self.panel.width() + tokens.SPACE_16) // (288 + tokens.SPACE_16)))
        width = max(1, (self.panel.width() - tokens.SPACE_16 * (columns - 1)) // columns)
        heights = [0] * columns
        for index, (lane, stack) in enumerate(self.lanes):
            while stack.count():
                stack.takeAt(0)
            lane.setVisible(index < columns)
        for card in self.cards.values():
            index = min(range(columns), key=heights.__getitem__)
            self.lanes[index][1].addWidget(card)
            card.show()
            heights[index] += card.cover.heightForWidth(width) + tokens.SPACE_16 + tokens.AUXILIARY_LINE + tokens.CONTROL_HEIGHT

    def eventFilter(self, target, event):
        if event.type() == QEvent.Type.Resize:
            if target is self.panel and event.size().width() != event.oldSize().width():
                self.reflow()
                self.queue_metadata()
            elif target is self._viewport:
                self.queue_metadata()
        return super().eventFilter(target, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.queue_metadata()

    def hideEvent(self, event):
        self._timer.stop()
        if self._job:
            self._job.requestInterruption()
        super().hideEvent(event)

    def queue_metadata(self, *_):
        if self._viewport is not None and self.isVisible() and not self._job and not self._timer.isActive():
            self._timer.start(30)

    def load_visible_metadata(self):
        if not self.isVisible() or self.window._closing or self._job:
            return
        viewport = self._viewport
        for file_id, card in self.cards.items():
            bounds = QRect(card.cover.mapTo(viewport, QPoint()), card.cover.size())
            if file_id not in self._metadata and bounds.intersects(viewport.rect()):
                self._read_metadata(card.file)
                return

    def _read_metadata(self, file):
        work = self.work
        directory = self.window.library.directory

        def read(job):
            date = file_modified_day(file['path'])
            try:
                with closing(Library(directory, initialize=False)) as library:
                    path = file_thumbnail_path(library, work, file, allow_work_artwork=False)
                    if path is None:
                        path = capture_file_thumbnail(library, file, job.isInterruptionRequested)
            except (OSError, ValueError, RuntimeError, DatabaseError, SubprocessError):
                path = None
            ratio = 0
            if path:
                reader = QImageReader(str(path))
                size = reader.size()
                if size.isValid() and size.width() > 0 and size.height() > 0:
                    rotated = reader.transformation().value & QImageIOHandler.Transformation.TransformationRotate90.value
                    ratio = size.height() / size.width() if rotated else size.width() / size.height()
            return file['id'], str(path) if path else None, date, ratio

        self._job = run_background(self.window, read, self.show_metadata, self.metadata_failed)
        self._job.file_id = file['id']
        self._job.finished.connect(self.metadata_finished)

    @Slot(object)
    def show_metadata(self, result):
        file_id, path, date, ratio = result
        self._metadata[file_id] = path, date, ratio
        if card := self.cards.get(file_id):
            changed = card.cover.ratio != _cover_ratio(ratio)
            if changed and self._anchor is None:
                self._anchor = self.scroll_anchor()
            card.show_metadata((path, date, ratio))
            if changed:
                self.reflow()
                if self._anchor is not None:
                    self._anchor_timer.start(0)

    @Slot(str)
    def metadata_failed(self, _):
        self.show_metadata((self._job.file_id, None, '', 0))

    @Slot()
    def metadata_finished(self):
        self._job = None
        self.queue_metadata()
