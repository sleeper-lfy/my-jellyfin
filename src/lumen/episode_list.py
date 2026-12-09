"""Compact, page-scrolled episode rows for the desktop series detail view."""
from contextlib import closing

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRect, QSize, QTimer, Qt, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QWheelEvent
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from . import design_tokens as tokens
from .artwork import capture_file_thumbnail, episode_thumbnail_path
from .background import run_background
from .catalog_widgets import VideoFileList
from .components import icon
from .core import Library
from .home import paint_artwork
from .images import image_cache

FILE_ROLE = Qt.ItemDataRole.UserRole
FILE_SIZE_ROLE = FILE_ROLE + 2
TWO_COLUMN_WIDTH = 960
ROW_HEIGHT = 88
ROW_GAP = 10
THUMBNAIL_SIZE = QSize(112, 63)


def _clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes:02d}:{seconds:02d}'


def _row_rect(cell):
    return cell.adjusted(0, 0, -ROW_GAP, -ROW_GAP)


def _thumbnail_rect(row):
    return QRect(QPoint(row.x() + tokens.SPACE_8, row.y() + (row.height() - THUMBNAIL_SIZE.height()) // 2),
                 THUMBNAIL_SIZE)


class EpisodeFileList(VideoFileList):
    def __init__(self, details):
        super().__init__()
        self.details = details
        self.setAccessibleName('剧集')
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(EpisodeDelegate(self))

        self._columns = 1
        self.visible_episodes = []
        self.thumbnail_paths = {}
        self._scroll = None
        self._thumbnail_job = None
        self._loading_file = None
        self._reflow = QTimer(self, singleShot=True)
        self._reflow.timeout.connect(self.reflow)
        self._thumbnails = QTimer(self, singleShot=True, interval=30)
        self._thumbnails.timeout.connect(self.load_visible_thumbnail)
        self.currentItemChanged.connect(self.keep_keyboard_selection_visible)
        image_cache().changed.connect(self.repaint_thumbnails)

    def attach_scroll(self, scroll):
        self._scroll = scroll
        self._scroll_viewport = scroll.viewport()
        self._scroll_viewport.installEventFilter(self)
        scroll.verticalScrollBar().valueChanged.connect(self.queue_thumbnails)
        self.queue_thumbnails()

    def set_season(self, season):
        self.visible_episodes = []
        for row in range(self.count()):
            item = self.item(row)
            visible = season is None or item.data(FILE_ROLE)['season'] == season
            item.setHidden(not visible)
            if visible:
                self.visible_episodes.append(item)
        if self._thumbnail_job and season is not None and self._loading_file['season'] != season:
            self._thumbnail_job.requestInterruption()
        self.reflow()
        self.setCurrentRow(self.row(self.visible_episodes[0]) if self.visible_episodes else -1)

    def reflow(self):
        width = self.viewport().width()
        self._columns = 2 if width >= TWO_COLUMN_WIDTH else 1
        # Leave a few pixels for QListView's wrap boundary. The delegate draws
        # the gutter inside each cell, including at the right edge.
        cell = QSize(max(1, (width - tokens.SPACE_8) // self._columns), ROW_HEIGHT)
        if self.gridSize() != cell:
            self.setGridSize(cell)
        height = (len(self.visible_episodes) + self._columns - 1) // self._columns * ROW_HEIGHT
        if self.height() != height or self.minimumHeight() != height:
            self.setFixedHeight(height)
        # Qt lays out the resized cells lazily. Compute them before the next
        # pointer/keyboard event can target an old position.
        self.doItemsLayout()
        self.position_row_actions()
        self.queue_thumbnails()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width() and hasattr(self, '_reflow'):
            self._reflow.start(0)

    def eventFilter(self, target, event):
        if target is getattr(self, '_scroll_viewport', None) and event.type() == QEvent.Type.Resize:
            self.queue_thumbnails()
        return super().eventFilter(target, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.queue_thumbnails()

    def hideEvent(self, event):
        self._thumbnails.stop()
        if self._thumbnail_job:
            self._thumbnail_job.requestInterruption()
        super().hideEvent(event)

    def wheelEvent(self, event):
        # The surrounding detail page owns scrolling through episodes and metadata.
        if self._scroll is None:
            event.ignore()
            return
        viewport = self._scroll_viewport
        wheel = QWheelEvent(QPointF(viewport.mapFromGlobal(event.globalPosition().toPoint())), event.globalPosition(),
                            event.pixelDelta(), event.angleDelta(), event.buttons(), event.modifiers(), event.phase(),
                            event.inverted(), event.source(), event.pointingDevice())
        QCoreApplication.sendEvent(viewport, wheel)
        event.setAccepted(wheel.isAccepted())

    def keep_keyboard_selection_visible(self, current, _previous):
        if current is None or not self.hasFocus() or self._scroll is None:
            return
        bounds = self.visualItemRect(current)
        center = self.viewport().mapTo(self._scroll.widget(), bounds.center())
        self._scroll.ensureVisible(center.x(), center.y(), 0, ROW_HEIGHT // 2)

    def row_menu_rect(self, rect):
        row = _row_rect(rect)
        return QRect(row.right() - self.more.width() - tokens.SPACE_4,
                     row.center().y() - self.more.height() // 2,
                     self.more.width(), self.more.height())

    def is_play_click(self, event):
        if event.button() != Qt.MouseButton.LeftButton or event.modifiers() & (
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            return False
        point = event.position().toPoint()
        item = self.itemAt(point)
        return item is not None and _thumbnail_rect(_row_rect(self.visualItemRect(item))).contains(point)

    def mouseReleaseEvent(self, event):
        point = event.position().toPoint()
        item = self.itemAt(point)
        if event.button() == Qt.MouseButton.LeftButton and item and self.row_menu_rect(self.visualItemRect(item)).contains(point):
            self.moreRequested.emit(point)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    @Slot()
    def repaint_thumbnails(self):
        self.viewport().update()

    def queue_thumbnails(self, *_):
        if self._scroll is not None and self.isVisible() and not self._thumbnail_job and not self._thumbnails.isActive():
            self._thumbnails.start()

    def load_visible_thumbnail(self):
        window = self.details.window
        if not self.isVisible() or window._closing or self._thumbnail_job:
            return
        viewport = self._scroll.viewport()
        top = self.viewport().mapTo(viewport, QPoint()).y()
        first = max(0, -top // ROW_HEIGHT) * self._columns
        last = max(0, (viewport.height() - top + ROW_HEIGHT - 1) // ROW_HEIGHT) * self._columns
        for item in self.visible_episodes[first:last]:
            file = item.data(FILE_ROLE)
            if file['id'] not in self.thumbnail_paths:
                self.load_thumbnail(file)
                break

    def load_thumbnail(self, file):
        work = self.details.work
        directory = self.details.library.directory

        def read(job):
            with closing(Library(directory, initialize=False, timeout=2)) as library:
                path = episode_thumbnail_path(library, work, file)
                if path is None:
                    path = capture_file_thumbnail(library, file, job.isInterruptionRequested)
                return str(path)

        self._loading_file = file
        self._thumbnail_job = run_background(self.details.window, read, self.thumbnail_ready, self.thumbnail_failed)
        self._thumbnail_job.finished.connect(self.thumbnail_finished)

    @Slot(object)
    def thumbnail_ready(self, path):
        self.thumbnail_paths[self._loading_file['id']] = path
        self.repaint_thumbnails()

    @Slot(str)
    def thumbnail_failed(self, _message):
        # An offline file still has its normal row and file actions.
        self.thumbnail_ready(None)

    @Slot()
    def thumbnail_finished(self):
        self._thumbnail_job = None
        self._loading_file = None
        self.queue_thumbnails()


class EpisodeDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def paint(self, painter, option, index):
        file = index.data(FILE_ROLE)
        title, _, progress = index.data(FILE_ROLE + 1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        row = _row_rect(option.rect)
        thumbnail = _thumbnail_rect(row)
        menu = self.view.row_menu_rect(option.rect)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = tokens.ACCENT_SURFACE if selected else tokens.HOVER if hovered else tokens.SURFACE
        painter.setBrush(QColor(background))
        painter.setPen(QColor(tokens.ACCENT_TEXT if focused else tokens.ACCENT) if selected or focused else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(row.adjusted(0, 0, -1, -1), tokens.CONTROL_RADIUS, tokens.CONTROL_RADIUS)
        self.paint_thumbnail(painter, thumbnail, file, progress, selected or hovered)

        glyph = QRect(menu.center().x() - 8, menu.center().y() - 8, tokens.ICON_SIZE, tokens.ICON_SIZE)
        icon('more', tokens.TEXT_SECONDARY).paint(painter, glyph)
        start = thumbnail.right() + tokens.SPACE_12 + 1
        body = QRect(start, row.top() + tokens.SPACE_4 + 3, menu.left() - start - tokens.SPACE_8, tokens.BODY_LINE)
        self.paint_caption(painter, body, option.font, file, title, index.data(FILE_SIZE_ROLE), progress)
        painter.restore()

    def paint_thumbnail(self, painter, rect, file, progress, show_play):
        shape = paint_artwork(painter, rect, self.view.thumbnail_paths.get(file['id']),
                              self.view.devicePixelRatioF(), 'video')
        painter.save()
        painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        if progress and not file['completed']:
            track = QRect(rect.left(), rect.bottom() - 2, rect.width(), 3)
            played = QRect(track)
            played.setWidth(round(track.width() * progress))
            painter.fillRect(track, QColor(15, 20, 27, 175))
            painter.fillRect(played, QColor(tokens.ACCENT))
        if show_play:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(12, 20, 29, tokens.POSTER_BADGE_ALPHA))
            painter.drawEllipse(rect.center(), 14, 14)
            glyph = QRect(rect.center().x() - 8, rect.center().y() - 8, tokens.ICON_SIZE, tokens.ICON_SIZE)
            icon('play', tokens.TEXT_PRIMARY, True).paint(painter, glyph)
        painter.restore()

    def paint_caption(self, painter, body, base_font, file, title, size, progress):
        if body.width() <= 0:
            return
        alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        font = QFont(base_font)
        font.setPixelSize(tokens.BODY)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_PRIMARY))
        painter.drawText(body, alignment, painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, body.width()))

        font.setPixelSize(tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        body.translate(0, tokens.BODY_LINE - 1)
        body.setHeight(tokens.AUXILIARY_LINE)
        duration = _clock(file['duration']) if file['duration'] > 0 else '时长待补充'
        watching = file['position'] > 0 and not file['completed']
        position = min(file['position'], file['duration']) if progress is not None else file['position']
        time = f'看至 {_clock(position)} / {duration}' if watching else duration
        text = f'{time}  ·  {size}' if size else time
        painter.setPen(QColor(tokens.ACCENT_TEXT if watching else tokens.TEXT_SECONDARY))
        painter.drawText(body, alignment, painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, body.width()))
        if file['completed']:
            offset = painter.fontMetrics().horizontalAdvance(text) + tokens.SPACE_12
            check = QRect(body.x() + offset, body.y() + tokens.SPACE_4, 12, 12)
            watched = body.adjusted(offset + tokens.SPACE_16, 0, 0, 0)
            if watched.width() >= painter.fontMetrics().horizontalAdvance('已看完'):
                icon('check', tokens.SUCCESS).paint(painter, check)
                painter.setPen(QColor(tokens.SUCCESS))
                painter.drawText(watched, alignment, '已看完')

        if overview := file.get('overview'):
            body.translate(0, tokens.AUXILIARY_LINE)
            painter.setPen(QColor(tokens.TEXT_TERTIARY))
            summary = ' '.join(overview.split())
            painter.drawText(body, alignment, painter.fontMetrics().elidedText(summary, Qt.TextElideMode.ElideRight, body.width()))
