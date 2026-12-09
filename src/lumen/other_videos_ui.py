"""Desktop folder previews and the file-level miscellaneous video catalog."""
from sqlite3 import Error as DatabaseError
from subprocess import SubprocessError
from time import monotonic

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QThread, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QMenu, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from . import design_tokens as tokens
from .components import ElidedLabel, icon
from .core import ImportCancelled, Library
from .home import paint_artwork
from .images import image_cache
from .other_videos import PAGE_SIZE


def _time(seconds):
    seconds = int(seconds or 0)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'


def _name(text, style=''):
    label = ElidedLabel(text)
    if style:
        label.setObjectName(style)
    label.setToolTip(text)
    return label


class VideoFrame(QWidget):
    def __init__(self, path, compact, progress):
        super().__init__()
        self.path = path
        self.compact = compact
        self.progress = progress
        if compact:
            self.setFixedSize(128, 72)
        else:
            policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            policy.setHeightForWidth(True)
            self.setSizePolicy(policy)
        image_cache().changed.connect(self.update)

    def sizeHint(self):
        return QSize(160, 90)

    def heightForWidth(self, width):
        return round(width * 9 / 16)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.compact and event.size().width() != event.oldSize().width():
            self.setFixedHeight(self.heightForWidth(event.size().width()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_artwork(painter, self.rect(), self.path, self.devicePixelRatioF(), 'video', contain=True)
        if self.progress:
            painter.fillRect(0, self.height() - tokens.SPACE_4, round(self.width() * self.progress),
                             tokens.SPACE_4, QColor(tokens.ACCENT))


class FrameRead(QThread):
    def __init__(self, directory, scope, record, parent):
        super().__init__(parent)
        self.directory, self.scope, self.record = directory, scope, record
        self.path = None

    def run(self):
        from .artwork import capture_file_thumbnail, file_thumbnail_path
        library = None
        try:
            library = Library(self.directory, initialize=False)
            work = library.work(self.record['work_id'], self.scope)
            file = next((file for file in work['files'] if file['id'] == self.record['file_id']), None)
            if file:
                self.path = str(file_thumbnail_path(library, work, file)
                                or capture_file_thumbnail(library, file, self.isInterruptionRequested))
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
        self.folder_id = ''
        self.limit = PAGE_SIZE
        self.tiles = []
        self.snapshot = None
        self._overview_state = (PAGE_SIZE, 0, '')
        self._restore_scroll = None
        self._columns = 0
        self._frames = {}
        self._frame_retry = {}
        self._frame_job = None
        self._frame_timer = QTimer(self)
        self._frame_timer.setSingleShot(True)
        self._frame_timer.timeout.connect(self.read_visible_frame)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        self.back = QPushButton('文件夹总览')
        self.back.setIcon(icon('chevron-left', tokens.ACCENT))
        self.back.clicked.connect(lambda: self.show_folder(''))
        header.addWidget(self.back)
        self.heading = _name('', 'homeSectionTitle')
        header.addWidget(self.heading, 1)
        self.display = QPushButton()
        self.display.clicked.connect(self.change_display)
        header.addWidget(self.display)
        layout.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        body = QWidget()
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 0, tokens.SPACE_8, tokens.SPACE_8)
        self.grid = QGridLayout()
        self.grid.setSpacing(tokens.SPACE_12)
        content.addLayout(self.grid)
        self.message = _name('', 'secondaryText')
        content.addWidget(self.message)
        self.more = QPushButton('加载更多')
        self.more.clicked.connect(self.load_more)
        content.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)
        content.addStretch()
        self.scroll.setWidget(body)
        self.scroll.viewport().installEventFilter(self)
        self.scroll.verticalScrollBar().valueChanged.connect(self.queue_frame)
        layout.addWidget(self.scroll, 1)

    def reset(self):
        self.folder_id = ''
        self.limit = PAGE_SIZE
        self._overview_state = (PAGE_SIZE, 0, '')
        self._restore_scroll = 0

    def show_folder(self, folder_id):
        if folder_id:
            self._overview_state = self.limit, self.scroll.verticalScrollBar().value(), self.window.search.text()
            self._restore_scroll = 0
            self.limit = PAGE_SIZE
        else:
            self.limit, self._restore_scroll, query = self._overview_state
            self.window.search.setText(query)
        self.folder_id = folder_id
        self.window.refresh()

    def load_more(self):
        self.limit += PAGE_SIZE
        self.window.refresh()

    def _display_key(self):
        return f'other_video_layout:{self.window.media_library_id}'

    def change_display(self):
        self.window.library.set_setting(self._display_key(), 'grid' if self.rows else 'list')
        self.render(self.snapshot)

    def step_playback(self, file_id, direction):
        for group in (self.snapshot or {}).get('play_order', []):
            for index, (_, item_id) in enumerate(group):
                if item_id == file_id:
                    if 0 <= (target := index + direction) < len(group):
                        self.window.play_other_video(*group[target])
                    return

    def render(self, snapshot):
        self.snapshot = snapshot
        folder = snapshot['folder']
        mode = snapshot['mode']
        overview = mode == 'folders'
        self.rows = not overview and self.window.library.setting(self._display_key(), 'grid') == 'list'
        self.back.setVisible(mode == 'folder')
        self.heading.setText('文件夹总览' if overview else (folder['name'] if folder else '当前文件夹' if mode == 'folder' else '全部视频'))
        self.display.setText('缩略图' if self.rows else '列表')
        self.display.setVisible(not overview)

        position = self.scroll.verticalScrollBar().value() if self._restore_scroll is None else self._restore_scroll
        self._restore_scroll = None
        for card in self.tiles:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self._frames.clear()
        items = snapshot['items']
        self.tiles = [self.folder_card(item) if overview else self.video_card(item, self.rows, not folder)
                      for item in items]
        self.message.setText('没有找到相关视频' if not items else '')
        self.message.setVisible(not items)
        self.more.setText(f"加载更多 · {len(items)} / {snapshot['total']}")
        self.more.setVisible(len(items) < snapshot['total'])
        self.reflow()
        self.queue_frame()
        QTimer.singleShot(0, self, lambda: self.scroll.verticalScrollBar().setValue(position)
                          if self.snapshot is snapshot else None)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and event.size().width() != event.oldSize().width() and self.tiles:
            self.reflow()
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
        if job.path and file_id in self._frames:
            frame, _ = self._frames[file_id]
            frame.path = job.path
            frame.update()
        if not job.path and not job.isInterruptionRequested():
            if len(self._frame_retry) >= 256:
                self._frame_retry.pop(next(iter(self._frame_retry)))
            self._frame_retry[file_id] = monotonic() + 60
        job.deleteLater()
        self.queue_frame()

    def reflow(self):
        width = self.scroll.viewport().width()
        columns = 1 if self.rows else max(1, min(4, width // 310))
        for column in range(self._columns):
            self.grid.setColumnStretch(column, 0)
        self._columns = columns
        for column in range(columns):
            self.grid.setColumnStretch(column, 1)
        for index, card in enumerate(self.tiles):
            self.grid.removeWidget(card)
            self.grid.addWidget(card, index // columns, index % columns)

    def folder_card(self, folder):
        card = QFrame()
        card.setObjectName('otherFolderCard')
        card.setStyleSheet(f'QFrame#otherFolderCard {{ background: {tokens.SURFACE}; border-radius: {tokens.CARD_RADIUS}px; }}')
        layout = QVBoxLayout(card)
        layout.setContentsMargins(tokens.SPACE_12, tokens.SPACE_8, tokens.SPACE_12, tokens.SPACE_12)
        header = QHBoxLayout()
        name = QPushButton()
        name.setText(name.fontMetrics().elidedText(folder['name'], Qt.TextElideMode.ElideRight, 170))
        name.setAccessibleName('打开文件夹 · ' + folder['name'])
        name.setIcon(icon('folder', tokens.ACCENT))
        name.setToolTip(' / '.join(filter(None, (folder['location'], folder['name']))))
        name.setMaximumWidth(320)
        name.clicked.connect(lambda: self.show_folder(folder['id']))
        header.addWidget(name, 1)
        count = QPushButton(f"{folder['count']} 个视频 ›")
        count.setAccessibleName('查看全部 · ' + folder['name'])
        count.clicked.connect(lambda: self.show_folder(folder['id']))
        header.addWidget(count)
        layout.addLayout(header)
        if folder['location']:
            layout.addWidget(_name(folder['location'], 'secondaryText'))
        layout.addWidget(self.video_card(folder['videos'][0], False, False))
        return card

    def video_card(self, video, compact, show_folder):
        card = QWidget()
        card.setObjectName('otherVideoCard')
        card.setProperty('fileId', video['file_id'])
        layout = QHBoxLayout(card) if compact else QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, tokens.SPACE_4)
        layout.setSpacing(tokens.SPACE_4)
        continuing = video['position'] and not video['completed']
        progress = min(1, video['position'] / video['duration']) if continuing and video['duration'] else 0
        frame = VideoFrame(video['thumbnail'], compact, progress)
        self._frames[video['file_id']] = frame, video
        layout.addWidget(frame)
        content = QVBoxLayout()
        content.setSpacing(tokens.SPACE_4)
        content.addWidget(_name(video['title']))
        meta = [_time(video['duration']) if video['duration'] else '时长未知']
        if show_folder:
            meta.extend(value for value in (video['folder_name'], video['added']) if value)
        if continuing:
            meta.append(f"已看 {_time(video['position'])}")
        content.addWidget(_name(' · '.join(meta), 'secondaryText'))
        layout.addLayout(content, 1)
        play = QPushButton('继续' if continuing else '播放')
        play.setIcon(icon('play', tokens.ACCENT))
        play.setAccessibleName(play.text() + ' · ' + video['title'])
        play.clicked.connect(lambda: self.window.play_other_video(video['work_id'], video['file_id']))
        layout.addWidget(play, 0, Qt.AlignmentFlag.AlignLeft)
        card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        card.customContextMenuRequested.connect(lambda point: self.video_menu(card, point, video['work_id'],video['file_id']))
        return card

    def video_menu(self, card, point, work_id,file_id):
        menu = QMenu(card)
        menu.addAction('在新窗口播放',lambda:self.window.play_other_video(work_id,file_id,new_window=True))
        menu.addAction('查看媒体详情', lambda: self.window.open_details(work_id))
        menu.exec(card.mapToGlobal(point))
