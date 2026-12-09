"""Desktop mixed browsing for miscellaneous videos."""
from collections import Counter
from copy import deepcopy
from sqlite3 import Error as DatabaseError
from subprocess import SubprocessError
from time import monotonic

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QThread, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import design_tokens as tokens
from .components import ActionButton, ElidedLabel, FlowLayout, icon
from .core import ImportCancelled, Library
from .home import paint_artwork
from .images import image_aspect_ratio, image_cache
from .other_videos import PAGE_SIZE

CARD_WIDTH = 252
MAX_COVER_HEIGHT = 236
CARD_PADDING = tokens.SPACE_8


def _time(seconds):
    seconds = int(seconds or 0)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'


def _name(text, style=''):
    widget = ElidedLabel(text)
    if style:
        widget.setObjectName(style)
    widget.setToolTip(text)
    return widget


class VideoFrame(QAbstractButton):
    def __init__(self, record, compact, action, *, folder=False):
        super().__init__()
        self.path = record['thumbnail']
        self.ratio = record.get('aspect_ratio', 0) or 16 / 9
        self.compact = compact
        self.folder = folder
        self.duration = record['duration']
        self.progress = (min(1, record['position'] / self.duration)
                         if self.duration and record['position'] > 0 and not record['completed'] else 0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(action)
        if compact:
            self.setFixedSize(128, 72)
        image_cache().changed.connect(self.update)

    def set_cover_width(self, width):
        if not self.compact:
            height = max(72, min(MAX_COVER_HEIGHT, round(width / self.ratio)))
            self.setFixedHeight(height)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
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
        if not self.folder:
            if self.duration:
                time = _time(self.duration)
                width = painter.fontMetrics().horizontalAdvance(time) + tokens.SPACE_12
                badge = QRect(bounds.right() - width - 6, bounds.bottom() - 27, width, 20)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(14, 19, 26, tokens.POSTER_BADGE_ALPHA))
                painter.drawRoundedRect(badge, tokens.SPACE_4, tokens.SPACE_4)
                painter.setPen(QColor(tokens.TEXT_PRIMARY))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, time)
            if self.underMouse() or self.hasFocus():
                center = bounds.center()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(14, 19, 26, tokens.POSTER_BADGE_ALPHA))
                painter.drawEllipse(center, 15, 15)
                icon('play', tokens.TEXT_PRIMARY, True).paint(painter, QRect(center.x() - 8, center.y() - 8, 16, 16))
            if self.progress:
                painter.fillRect(0, self.height() - 3, self.width(), 3, QColor(14, 19, 26, 180))
                painter.fillRect(0, self.height() - 3, round(self.width() * self.progress), 3, QColor(tokens.ACCENT))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.drawPath(shape)


class FrameRead(QThread):
    def __init__(self, directory, scope, record, parent):
        super().__init__(parent)
        self.directory, self.scope, self.record = directory, scope, record
        self.path = None
        self.ratio = 0

    def run(self):
        from .artwork import capture_file_thumbnail, file_thumbnail_path
        library = None
        try:
            library = Library(self.directory, initialize=False)
            work = library.work(self.record['work_id'], self.scope)
            file = next((file for file in work['files'] if file['id'] == self.record['file_id']), None)
            if file:
                path = file_thumbnail_path(library, work, file)
                if not path:
                    path = capture_file_thumbnail(library, file, self.isInterruptionRequested)
                self.path = str(path)
                self.ratio = image_aspect_ratio(path)
        except ImportCancelled:
            pass
        except (OSError, ValueError, RuntimeError, DatabaseError, SubprocessError):
            pass
        finally:
            if library:
                library.close()


class OtherVideosPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setObjectName('otherVideosPage')
        self.tiles = []
        self.snapshot = None
        self.rows = False
        self._frames = {}
        self._pending_scroll = None
        self._frame_retry = {}
        self._frame_job = None
        self._frame_timer = QTimer(self, singleShot=True)
        self._frame_timer.timeout.connect(self.read_visible_frame)
        self.reset()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        self.back = ActionButton('返回上一级', 'chevron-left', self.show_parent).icon_only()
        header.addWidget(self.back, 0, Qt.AlignmentFlag.AlignTop)
        self.breadcrumb = FlowLayout(spacing=tokens.SPACE_4)
        header.addLayout(self.breadcrumb, 1)
        self.order = QComboBox()
        self.order.setAccessibleName('其他视频排序')
        self.order.addItem('最近入库', 'recent')
        self.order.addItem('按名称', 'name')
        self.order.currentIndexChanged.connect(self.change_order)
        header.addWidget(self.order, 0, Qt.AlignmentFlag.AlignTop)
        self.display = QPushButton()
        self.display.clicked.connect(self.change_display)
        header.addWidget(self.display, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        body = QWidget()
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 0, tokens.SPACE_8, tokens.SPACE_8)

        self.waterfall = QWidget()
        columns = QHBoxLayout(self.waterfall)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(tokens.SPACE_12)
        self.lanes = []
        for _ in range(4):
            lane = QWidget()
            lane.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            stack = QVBoxLayout(lane)
            stack.setContentsMargins(0, 0, 0, 0)
            stack.setSpacing(tokens.SPACE_12)
            stack.setAlignment(Qt.AlignmentFlag.AlignTop)
            columns.addWidget(lane, 1, Qt.AlignmentFlag.AlignTop)
            self.lanes.append((lane, stack))
        content.addWidget(self.waterfall)

        self.message = _name('', 'secondaryText')
        content.addWidget(self.message)
        self.more = QPushButton('加载更多')
        self.more.clicked.connect(self.load_more)
        content.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)
        content.addStretch()
        self.scroll.setWidget(body)
        self.scroll.viewport().installEventFilter(self)
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(self.queue_frame)
        bar.rangeChanged.connect(self.apply_scroll_position)
        bar.actionTriggered.connect(self.cancel_scroll_restore)
        layout.addWidget(self.scroll, 1)

    def reset(self):
        if self._frame_job:
            self._frame_job.requestInterruption()
        self.folder_id = ''
        self.breadcrumbs = []
        self.limit = PAGE_SIZE
        self._folder_states = {}
        self._restore_scroll = 0
        self._pending_scroll = None

    def show_parent(self):
        self.show_folder(self.breadcrumbs[-2]['id'] if len(self.breadcrumbs) > 1 else '')

    def show_folder(self, folder_id):
        if folder_id == self.folder_id:
            return
        if self._frame_job:
            self._frame_job.requestInterruption()
        if self.snapshot and self.snapshot.get('folder_id') == self.folder_id:
            self._folder_states[self.folder_id] = (
                self.limit, self.scroll.verticalScrollBar().value(), self.window.search.text(), deepcopy(self.window.filters))
        ancestors = [item['id'] for item in self.breadcrumbs]
        returning = not folder_id or folder_id in ancestors
        if not folder_id:
            self.breadcrumbs = []
        elif returning:
            self.breadcrumbs = self.breadcrumbs[:ancestors.index(folder_id) + 1]
        else:
            folder = next((item for item in self.snapshot['items'] if item.get('id') == folder_id), None)
            if folder is not None:
                self.breadcrumbs = [*self.breadcrumbs, folder]
        self.folder_id = folder_id
        self.limit = PAGE_SIZE
        self._restore_scroll = 0
        if returning and folder_id in self._folder_states:
            self.limit, self._restore_scroll, query, filters = self._folder_states[folder_id]
            self.window.filters = deepcopy(filters)
            self.window.search.setText(query)
        self.window.refresh()

    def load_more(self):
        self.limit += PAGE_SIZE
        self.window.refresh()

    def _display_key(self):
        return f'other_video_layout:{self.window.media_library_id}'

    def _order_key(self):
        return f'other_video_order:{self.window.media_library_id}'

    def sort_order(self):
        return self.window.library.setting(self._order_key(), 'recent')

    def change_order(self):
        self.window.library.set_setting(self._order_key(), self.order.currentData())
        self._restore_scroll = 0
        self.window.refresh()

    def change_display(self):
        if self.snapshot is None:
            return
        self.window.library.set_setting(self._display_key(), 'grid' if self.rows else 'list')
        self.render(self.snapshot)

    def step_playback(self, file_id, direction):
        for group in (self.snapshot or {}).get('play_order', []):
            for index, (_, item_id) in enumerate(group):
                if item_id == file_id:
                    if 0 <= (target := index + direction) < len(group):
                        self.window.play_other_video(*group[target])
                    return

    def render_breadcrumb(self, snapshot):
        while self.breadcrumb.count():
            widget = self.breadcrumb.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        mixed = snapshot['mode'] == 'mixed'
        self.back.setVisible(mixed and bool(self.folder_id))
        if mixed and snapshot['breadcrumbs'] is not None:
            self.breadcrumbs = snapshot['breadcrumbs']
        path = ([{'id': '', 'name': '全部目录', 'location': ''}, *self.breadcrumbs] if mixed else
                [{'id': '', 'name': '全部视频', 'location': ''}])
        for index, part in enumerate(path):
            if index:
                separator = QLabel('›')
                separator.setObjectName('secondaryText')
                self.breadcrumb.addWidget(separator)
            if index == len(path) - 1:
                stop = QLabel()
                stop.setTextFormat(Qt.TextFormat.PlainText)
                stop.setObjectName('homeSectionTitle')
            else:
                stop = QPushButton()
                stop.setObjectName('quietAction')
                stop.setAccessibleName('返回 ' + part['name'])
                stop.clicked.connect(lambda checked=False, key=part['id']: self.show_folder(key))
                if not index:
                    stop.setIcon(icon('folder'))
            caption = stop.fontMetrics().elidedText(part['name'], Qt.TextElideMode.ElideMiddle, 158)
            stop.setText(caption.replace('&', '&&') if isinstance(stop, QPushButton) else caption)
            stop.setToolTip(' / '.join(filter(None, (part['location'], part['name']))))
            self.breadcrumb.addWidget(stop)

    def render(self, snapshot):
        self.snapshot = snapshot
        self.rows = self.window.library.setting(self._display_key(), 'grid') == 'list'
        self.display.setText('瀑布流' if self.rows else '列表')
        self.order.blockSignals(True)
        self.order.setCurrentIndex(max(0, self.order.findData(self.sort_order())))
        self.order.blockSignals(False)
        self.render_breadcrumb(snapshot)

        position = self.scroll.verticalScrollBar().value() if self._restore_scroll is None else self._restore_scroll
        self._restore_scroll = None
        self._pending_scroll = None
        for card in self.tiles:
            card.hide()
            card.deleteLater()
        self._frames.clear()
        items = snapshot['items']
        names = Counter(item['name'] for item in items if item.get('kind') == 'folder')
        self.tiles = [self.folder_card(item, names[item['name']] > 1) if item.get('kind') == 'folder'
                      else self.video_card(item, snapshot['mode'] == 'all') for item in items]
        self.message.setText('没有找到相关视频' if not items else '')
        self.message.setVisible(not items)
        self.more.setText(f"加载更多 · {len(items)} / {snapshot['total']}")
        self.more.setVisible(len(items) < snapshot['total'])
        self.reflow()
        self._pending_scroll = position
        self.apply_scroll_position()
        self.queue_frame()

    def apply_scroll_position(self, *_):
        if self._pending_scroll is not None:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(self._pending_scroll)
            if bar.value() == self._pending_scroll:
                self._pending_scroll = None

    def cancel_scroll_restore(self, _):
        self._pending_scroll = None

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and event.size().width() != event.oldSize().width() and self.tiles:
            self.reflow(preserve_position=True)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.queue_frame()
        if event.type() == QEvent.Type.Hide and self._frame_job:
            self._frame_job.requestInterruption()
        return super().eventFilter(watched, event)

    def queue_frame(self, *_):
        if not self._frame_job and self.isVisible() and not self._frame_timer.isActive():
            self._frame_timer.start(80)

    def read_visible_frame(self):
        if self._frame_job or not self.isVisible() or self.window._closing or self.window.section != 'other':
            return
        viewport = self.scroll.viewport()
        for file_id, (frame, record) in self._frames.items():
            if (frame.path or self._frame_retry.get(file_id, 0) > monotonic() or
                    not QRect(frame.mapTo(viewport, QPoint()), frame.size()).intersects(viewport.rect())):
                continue
            job = self._frame_job = FrameRead(self.window.library.directory, self.window.media_library_id, record, self)
            self.window._auxiliary_jobs.add(job)
            job.finished.connect(lambda: self.frame_finished(job, file_id))
            job.start()
            break

    def frame_finished(self, job, file_id):
        self.window._auxiliary_jobs.discard(job)
        self._frame_job = None
        current = self._frames.get(file_id)
        if job.path and current and current[1] is job.record and job.scope == self.window.media_library_id:
            frame, _ = current
            frame.path = job.path
            if job.ratio and frame.ratio != job.ratio:
                frame.ratio = job.ratio
                self.reflow(preserve_position=True)
            frame.update()
        if not job.path and not job.isInterruptionRequested():
            if len(self._frame_retry) >= 256:
                self._frame_retry.pop(next(iter(self._frame_retry)))
            self._frame_retry[file_id] = monotonic() + 60
        job.deleteLater()
        if self.window._closing:
            QTimer.singleShot(0, self.window, self.window.close)
        else:
            self.queue_frame()

    def reflow(self, preserve_position=False):
        viewport = self.scroll.viewport()
        anchor = None
        if preserve_position and self._pending_scroll is None and self.scroll.verticalScrollBar().value():
            visible = [(card.mapTo(viewport, QPoint()).y(), index, card) for index, card in enumerate(self.tiles)
                       if QRect(card.mapTo(viewport, QPoint()), card.size()).intersects(viewport.rect())]
            anchor = min(visible) if visible else None
        available = max(1, viewport.width() - tokens.SPACE_8)
        gap = tokens.SPACE_12
        columns = 1 if self.rows else max(1, min(len(self.lanes), (available + gap) // CARD_WIDTH))
        width = (available - gap * (columns - 1)) // columns
        heights = [0] * columns
        for index, (lane, stack) in enumerate(self.lanes):
            while stack.count():
                stack.takeAt(0)
            lane.setVisible(index < columns)
        for card in self.tiles:
            column = min(range(columns), key=heights.__getitem__)
            card.findChild(VideoFrame).set_cover_width(width - CARD_PADDING * 2)
            self.lanes[column][1].addWidget(card)
            heights[column] += card.sizeHint().height() + gap
        if anchor is not None:
            y, _, card = anchor
            snapshot = self.snapshot
            QTimer.singleShot(0, self, lambda: self.restore_position(snapshot, card, y))

    def restore_position(self, snapshot, card, y):
        if self.snapshot is snapshot and card in self.tiles:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + card.mapTo(self.scroll.viewport(), QPoint()).y() - y)

    def card_layout(self, name):
        card = QFrame()
        card.setObjectName(name)
        card.setStyleSheet(f'QFrame#{name} {{ background: {tokens.SURFACE}; border-radius: {tokens.CARD_RADIUS}px; }}')
        layout = QHBoxLayout(card) if self.rows else QVBoxLayout(card)
        layout.setContentsMargins(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING)
        layout.setSpacing(tokens.SPACE_8)
        return card, layout

    def add_cover(self, layout, video, callback, *, folder=False, title=''):
        frame = VideoFrame(video, self.rows, callback, folder=folder)
        frame.setAccessibleName(title)
        frame.setToolTip(title)
        self._frames[video['file_id']] = frame, video
        layout.addWidget(frame)
        return frame

    def folder_card(self, folder, duplicate_name):
        video, = folder['videos']
        card, layout = self.card_layout('otherFolderCard')
        card.setProperty('folderId', folder['id'])
        open_folder = lambda: self.show_folder(folder['id'])
        title = '打开文件夹 · ' + folder['name']
        frame = self.add_cover(layout, video, open_folder, folder=True, title=title)
        content = QVBoxLayout()
        content.setSpacing(0)
        header = QHBoxLayout()
        name = ActionButton(folder['name'], 'folder', open_folder, inactive=tokens.ACCENT_TEXT)
        name.setText(name.fontMetrics().elidedText(folder['name'], Qt.TextElideMode.ElideMiddle, 156).replace('&', '&&'))
        name.setAccessibleName(title)
        name.setToolTip(' / '.join(filter(None, (folder['location'], folder['name']))))
        header.addWidget(name, 0, Qt.AlignmentFlag.AlignLeft)
        header.addStretch()
        play = ActionButton('继续播放示例' if video['position'] and not video['completed'] else '播放示例',
                            'play', lambda: self.play(video)).icon_only()
        header.addWidget(play)
        header.addWidget(ActionButton(title, 'chevron-right', open_folder).icon_only())
        content.addLayout(header)
        if duplicate_name:
            content.addWidget(_name(folder['location'], 'secondaryText'))
        count = f"共 {folder['count']} 个视频"
        if folder['child_count']:
            count = f"{folder['child_count']} 个子文件夹 · " + count
        content.addWidget(_name(count, 'secondaryText'))
        content.addWidget(_name('示例 · ' + folder['preview_path'], 'secondaryText'))
        layout.addLayout(content, 1 if self.rows else 0)
        self.bind_video_menu(card, frame, video)
        return card

    def video_card(self, video, show_folder):
        card, layout = self.card_layout('otherVideoCard')
        card.setProperty('fileId', video['file_id'])
        continuing = video['position'] and not video['completed']
        frame = self.add_cover(layout, video, lambda: self.play(video),
                               title=('继续播放 · ' if continuing else '播放 · ') + video['title'])
        content = QVBoxLayout()
        content.setSpacing(0)
        header = QHBoxLayout()
        title = _name(video['title'])
        font = title.font()
        font.setWeight(QFont.Weight.Medium)
        title.setFont(font)
        header.addWidget(title, 1)
        more = ActionButton('视频操作 · ' + video['title'], 'more').icon_only()
        more.setMenu(self.make_video_menu(more, video))
        header.addWidget(more)
        content.addLayout(header)
        meta = []
        if show_folder:
            meta.extend(value for value in (' / '.join(filter(None, (video['folder_location'], video['folder_name']))),
                                            video['added']) if value)
        if continuing:
            meta.append(f"已看 {_time(video['position'])}")
        elif video['completed']:
            meta.append('已看完')
        if not video['duration']:
            meta.append('时长未知')
        if meta:
            content.addWidget(_name(' · '.join(meta), 'secondaryText'))
        layout.addLayout(content, 1 if self.rows else 0)
        self.bind_video_menu(card, frame, video)
        return card

    def play(self, video, *, new_window=False):
        self.window.play_other_video(video['work_id'], video['file_id'], new_window=new_window)

    def make_video_menu(self, parent, video):
        menu = QMenu(parent)
        menu.addAction('继续播放' if video['position'] and not video['completed'] else '播放', lambda: self.play(video))
        menu.addAction('在新窗口播放', lambda: self.play(video, new_window=True))
        menu.addAction('查看媒体详情', lambda: self.window.open_details(video['work_id']))
        return menu

    def bind_video_menu(self, card, frame, video):
        for control in (card, frame):
            control.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            control.customContextMenuRequested.connect(lambda point, target=control: self.video_menu(target, point, video))

    def video_menu(self, target, point, video):
        menu = self.make_video_menu(target, video)
        menu.exec(target.mapToGlobal(point))
        menu.deleteLater()
