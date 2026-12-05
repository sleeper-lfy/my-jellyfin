"""File-level thumbnail wall on the desktop Fans author page."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
from sqlite3 import Error as DatabaseError
from subprocess import SubprocessError

from PySide6.QtCore import QPoint, QRect, QSize, QTimer, Qt, Slot
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from . import design_tokens as tokens
from .artwork import capture_file_thumbnail, file_thumbnail_path
from .background import run_background
from .components import ActionButton, ElidedLabel, icon
from .core import Library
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
        return round(width * 9 / 16)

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
        shape = paint_artwork(painter, bounds, self.path, self.devicePixelRatioF(), 'video')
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
        layout.addWidget(self.date)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda point: wall.open_menu(self.file, self.mapToGlobal(point)))

    def show_metadata(self, result):
        self.cover.path, date = result
        self.date.setText(date)
        self.cover.update()


class FansVideoWall(QWidget):
    def __init__(self, window, work, file_menu):
        super().__init__()
        self.window = window
        self.work = work
        self.file_menu = file_menu
        self.selected_id = None
        self.limit = PAGE_SIZE
        self.cards = {}
        self._metadata = {}
        self._job = None
        self._viewport = None
        self.setObjectName('fansVideoWall')

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_12)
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
        layout.addLayout(tools)

        self.grid = QGridLayout()
        self.grid.setSpacing(tokens.SPACE_16)
        layout.addLayout(self.grid)
        self.empty = QLabel()
        self.empty.setObjectName('secondaryText')
        layout.addWidget(self.empty)
        self.more = QPushButton('加载更多')
        self.more.clicked.connect(self.load_more)
        layout.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.load_visible_metadata)
        self.rebuild()

    def attach_scroll(self, scroll):
        self._viewport = scroll.viewport()
        scroll.verticalScrollBar().valueChanged.connect(self.queue_metadata)
        self.queue_metadata()

    def state(self):
        return self.search.text(), self.sort.currentData(), self.limit, self.selected_id

    def restore(self, state):
        query, sort, self.limit, self.selected_id = state
        self.search.blockSignals(True)
        self.sort.blockSignals(True)
        self.search.setText(query)
        self.sort.setCurrentIndex(max(0, self.sort.findData(sort)))
        self.search.blockSignals(False)
        self.sort.blockSignals(False)
        self.rebuild()

    def selected_file(self):
        files = self.work['files']
        return next((file for file in files if file['id'] == self.selected_id), files[0] if files else None)

    def play(self, file):
        self.selected_id = file['id']
        self.window.play_file(file)

    def open_menu(self, file, position):
        self.selected_id = file['id']
        menu = self.file_menu(file)
        menu.exec(position)
        menu.deleteLater()

    def refresh_progress(self, work):
        self.work = work
        for file in work['files']:
            if card := self.cards.get(file['id']):
                card.file = file
                card.cover.set_file(file)

    def filter_changed(self, *_):
        self.limit = PAGE_SIZE
        self.rebuild()

    def load_more(self):
        self.limit += PAGE_SIZE
        self.rebuild()

    def rebuild(self):
        query = self.search.text().strip().casefold()
        files = [file for file in self.work['files']
                 if not query or query in _title(file).casefold() or query in Path(file['path']).name.casefold()]
        if self.sort.currentData() == 'title':
            files.sort(key=lambda file: (natural_key(_title(file)), file['id']))
        else:
            files.sort(key=lambda file: file['id'], reverse=True)
        for card in self.cards.values():
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = {}
        for file in files[:self.limit]:
            card = FansVideoCard(self, file)
            if file['id'] in self._metadata:
                card.show_metadata(self._metadata[file['id']])
            self.cards[file['id']] = card
        self.empty.setText('没有找到匹配的视频' if query else '此作者还没有视频')
        self.empty.setVisible(not files)
        self.more.setVisible(len(files) > self.limit)
        self.more.setText(f'加载更多 · {min(len(files), self.limit)} / {len(files)}')
        self.reflow()
        self.queue_metadata()

    def reflow(self):
        columns = max(1, min(4, (self.width() + tokens.SPACE_16) // (304 + tokens.SPACE_16)))
        for column in range(4):
            self.grid.setColumnStretch(column, int(column < columns))
        for index, card in enumerate(self.cards.values()):
            self.grid.removeWidget(card)
            self.grid.addWidget(card, index // columns, index % columns)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.reflow()
            self.queue_metadata()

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
            try:
                date = datetime.fromtimestamp(Path(file['path']).stat().st_mtime).date().isoformat()
            except (OSError, OverflowError, ValueError):
                date = ''
            try:
                with closing(Library(directory, initialize=False)) as library:
                    path = file_thumbnail_path(library, work, file, allow_work_artwork=False)
                    if path is None:
                        path = capture_file_thumbnail(library, file, job.isInterruptionRequested)
            except (OSError, ValueError, RuntimeError, DatabaseError, SubprocessError):
                path = None
            return file['id'], str(path) if path else None, date

        self._job = run_background(self.window, read, self.show_metadata, self.metadata_failed)
        self._job.file_id = file['id']
        self._job.finished.connect(self.metadata_finished)

    @Slot(object)
    def show_metadata(self, result):
        file_id, path, date = result
        self._metadata[file_id] = path, date
        if card := self.cards.get(file_id):
            card.show_metadata((path, date))

    @Slot(str)
    def metadata_failed(self, _):
        self.show_metadata((self._job.file_id, None, ''))

    @Slot()
    def metadata_finished(self):
        self._job = None
        self.queue_metadata()
