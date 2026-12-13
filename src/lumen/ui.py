from __future__ import annotations
import json
import os
from html import escape
from pathlib import Path
import time
import threading
import uuid
from PySide6.QtCore import (Qt, QSize, QThread, Signal, QTimer, QUrl, QRect, QPoint, QItemSelectionModel,
                            QEasingCurve, QEvent, QModelIndex, QPersistentModelIndex, QVariantAnimation)
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtGui import (QPixmap, QIcon, QColor, QPainter, QFont, QDesktopServices, QPixmapCache,
                           QLinearGradient, QPainterPath, QKeySequence, QShortcut)
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
 QBoxLayout, QGridLayout, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
 QMessageBox, QInputDialog, QListWidget, QListWidgetItem, QAbstractItemView,
 QSplitter, QTabBar, QScrollArea, QPlainTextEdit, QTableWidget, QTableWidgetItem,
 QHeaderView, QStackedWidget, QProgressBar, QStyledItemDelegate, QStyle, QMenu, QCompleter, QSizePolicy, QSlider)
from .core import Library, thumbnail, tool, set_tool_directory, ImportCancelled, check_cancelled
from .media_libraries import BUILTIN_SCOPE
from .plugins import Plugins
from .files import plan_move, execute_move
from .import_ui import accept_path_drop
from .player import Player
from .presentation import display_title, rating_text
from .media_date import release_fields, release_label
from .theme import STYLE
from .components import ActionButton,FlowLayout,chip,icon,ElidedLabel,motion_allowed
from .catalog_widgets import (
    ActorTile, CatalogState, CatalogToolbar, DetailPreview, DetailSection, StillPreviewDelegate,
    Synopsis, VideoFileList, ViewMode, avatar_pixmap, detail_backdrop,
)
from .desktop_shell import HeaderSearch, Sidebar
from . import design_tokens as theme_tokens

KINDS = {'movie': '电影', 'series': '电视剧', 'vr': 'VR电影', 'fans': 'Fans', 'other': '其他'}
FFTOOLS_JOB = 'fftools-download'
INSPECT_JOB = 'library-inspection'


def button(text, callback, primary=False):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    if primary:
        widget.setObjectName('primary')
    return widget


def label(text, name=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    return widget


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def update_poster_items(cards,records,preserve=True):
    """Reconcile existing rows without a blank model or lost scroll/selection."""
    def key(record):return ('work',record['id']) if 'id' in record else ('actor',record.get('name'))
    bar=cards.verticalScrollBar() if cards.isWrapping() else cards.horizontalScrollBar()
    position=bar.value();current=cards.currentItem();selected=key(current.data(Qt.ItemDataRole.UserRole)) if current else None
    existing={key(cards.item(i).data(Qt.ItemDataRole.UserRole)):cards.item(i) for i in range(cards.count())}
    anchor=None;offset=0
    if preserve and position:
        for i in range(cards.count()):
            item=cards.item(i);rect=cards.visualItemRect(item)
            if rect.intersects(cards.viewport().rect()):
                anchor=key(item.data(Qt.ItemDataRole.UserRole));offset=rect.top() if cards.isWrapping() else rect.left();break
    updates=cards.updatesEnabled()
    if updates:cards.setUpdatesEnabled(False)
    blocked=bar.blockSignals(True)
    try:
        for index,record in enumerate(records):
            identifier=key(record);item=existing.get(identifier)
            if item is None:item=QListWidgetItem();cards.insertItem(index,item)
            elif cards.row(item)!=index:cards.insertItem(index,cards.takeItem(cards.row(item)))
            if item.data(Qt.ItemDataRole.UserRole)!=record:item.setData(Qt.ItemDataRole.UserRole,record)
            item.setToolTip(display_title(record)+'\n'+'\n'.join(record.get('reasons',[])))
        while cards.count()>len(records):cards.takeItem(cards.count()-1)
        cards.doItemsLayout()
        wanted=existing.get(selected) if preserve else None
        if wanted is not None and cards.row(wanted)>=0:cards.setCurrentItem(wanted)
        elif not preserve:cards.setCurrentRow(-1)
        bar.setValue(position if preserve else 0)
        item=existing.get(anchor)
        if item is not None and cards.row(item)>=0:
            rect=cards.visualItemRect(item);bar.setValue(bar.value()+(rect.top() if cards.isWrapping() else rect.left())-offset)
    finally:
        bar.blockSignals(blocked)
        if updates:cards.setUpdatesEnabled(True)


class Job(QThread):
    admitted = Signal()
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object, object, str)

    def __init__(self, directory, function, parent=None):
        super().__init__(parent)
        self.directory, self.function = directory, function
        self.paused=threading.Event()
        self.budget=None
        self.background=False;self.resource='disk'
        self.ui_progress = None
        self.waiting_for_slot = True
        self.individual_pause = threading.Event()
        self.yield_to_user = threading.Event()
        self.game_monitor = getattr(function, 'game_monitor', None)
        self.parked = False
        self.heartbeat = time.monotonic()

    def should_park(self):
        return (self.individual_pause.is_set() or self.yield_to_user.is_set() or
                (self.game_monitor is not None and self.game_monitor()))

    def cancelled(self):
        self.heartbeat=time.monotonic()
        if self.budget and self.should_park():
            self.budget.release()
            self.parked=True
            while self.should_park() and not self.isInterruptionRequested():time.sleep(.1)
            self.budget.acquire(self.isInterruptionRequested,resource=self.resource,background=self.background)
            self.parked=False
            self.heartbeat=time.monotonic()
        if self.budget:self.budget.checkpoint(self.isInterruptionRequested)
        while self.paused.is_set() and not self.isInterruptionRequested():time.sleep(.1)
        return self.isInterruptionRequested()

    def run(self):
        library = None
        acquired=False
        try:
            if self.budget:
                self.budget.acquire(self.isInterruptionRequested,resource=self.resource,background=self.background);acquired=True
            self.waiting_for_slot = False
            self.admitted.emit()
            library=Library(self.directory)
            library.parent_task_id=getattr(self,'task_identifier',None)
            latest = emitted = None
            next_update = 0.0
            def report(done, total, message):
                nonlocal latest, emitted, next_update
                if self.cancelled():raise ImportCancelled('任务已停止')
                latest = (done, total, message)
                current = time.monotonic()
                # Each file in a batch can report 100%. Only finishing the whole
                # job should bypass the limit on queued GUI notifications.
                if current >= next_update:
                    self.progress.emit(*latest)
                    emitted = latest
                    next_update = current + 0.1
            # A media subprocess must finish (or be cancelled) before yielding
            # its CPU/disk lease; pausing its polling loop would leave it running.
            def cancellable():return self.cancelled()
            cancellable.process_cancelled=self.isInterruptionRequested
            def yield_requested():
                self.heartbeat=time.monotonic()
                return self.should_park() or self.paused.is_set() or (
                    self.budget and (self.budget.paused or self.background and self.budget.playback))
            cancellable.yield_requested=yield_requested
            report.cancelled=cancellable
            library.cancelled=cancellable
            if self.cancelled():raise ImportCancelled('任务已停止')
            result=self.function(library, report)
            if latest is not None and latest != emitted:
                self.progress.emit(*latest)
            self.done.emit(result)
        except ImportCancelled:
            self.done.emit({"cancelled":True})
        except Exception as exc:
            self.failed.emit(str(exc))
            __import__('logging').exception('Background job failed')
        finally:
            try:
                if library:library.close()
            finally:
                if acquired:self.budget.release()


def poster_regions(rect, caption_height=theme_tokens.CARD_CAPTION_HEIGHT):
    inset = theme_tokens.SPACE_8
    image = rect.adjusted(inset, inset, -inset, -inset - caption_height)
    edge = theme_tokens.CONTROL_HEIGHT
    left = image.right() + 1 - inset - edge
    top = image.top() + inset
    return image, {
        'favorite': QRect(left, top, edge, edge),
        'watchlist': QRect(left, top + edge + theme_tokens.SPACE_4, edge, edge),
    }


class PosterList(QListWidget):
    favoriteRequested=Signal(int)
    watchlistRequested=Signal(int)
    actorPortraitDropped=Signal(object,str)
    caption_height = theme_tokens.CARD_CAPTION_HEIGHT
    score_in_title = False
    frosted_favorite = False
    compact_caption = False
    def __init__(self, play, parent=None):
        super().__init__(parent)
        self.play = play
        self._hovered_index = QPersistentModelIndex()
        self._previous_hovered = QPersistentModelIndex()
        self._hover_start = self._previous_hover_start = 0.0
        self._hover_animation = QVariantAnimation(self)
        self._hover_animation.setDuration(theme_tokens.MOTION_MS)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_animation.setStartValue(0.0)
        self._hover_animation.setEndValue(1.0)
        self._hover_animation.setCurrentTime(theme_tokens.MOTION_MS)
        self._hover_animation.valueChanged.connect(self._update_hover_rects)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

    def portrait_drop_path(self,event):
        urls=event.mimeData().urls()
        if not self.property('actorPortraitDrop') or len(urls)!=1 or not urls[0].isLocalFile():return None
        path=urls[0].toLocalFile()
        return path if Path(path).suffix.lower() in {'.jpg','.jpeg','.png','.webp','.bmp','.gif','.tif','.tiff','.avif'} else None

    def dragEnterEvent(self,event):
        if self.portrait_drop_path(event):accept_path_drop(event)
        elif event.mimeData().hasUrls():self.window().dragEnterEvent(event)
        else:super().dragEnterEvent(event)

    def dragMoveEvent(self,event):
        item=self.itemAt(event.position().toPoint())
        data=item.data(Qt.ItemDataRole.UserRole) if item else {}
        if self.portrait_drop_path(event) and data and 'work_ids' in data:
            if accept_path_drop(event):self.setCurrentItem(item)
        elif event.mimeData().hasUrls():self.window().handle_media_drag(event, self.viewport())
        else:event.ignore()

    def dropEvent(self,event):
        path=self.portrait_drop_path(event);item=self.itemAt(event.position().toPoint())
        data=item.data(Qt.ItemDataRole.UserRole) if item else {}
        if path and data and 'work_ids' in data:
            if accept_path_drop(event):
                self.actorPortraitDropped.emit(data,path)
        elif not path and event.mimeData().hasUrls():
            self.window().handle_media_drop(event, self.viewport())
        else:event.ignore()

    def dragLeaveEvent(self, event):
        window = self.window()
        if hasattr(window, 'clear_drop_hint'):
            window.clear_drop_hint()
        super().dragLeaveEvent(event)

    def wheelEvent(self,event):
        if not self.isWrapping():
            from .scrolling import route_vertical_wheel
            if route_vertical_wheel(self,event):return
        super().wheelEvent(event)

    def mouseMoveEvent(self,event):
        item=self.itemAt(event.position().toPoint());tip=''
        self._set_poster_hover(self.indexAt(event.position().toPoint()))
        if item:
            data=item.data(Qt.ItemDataRole.UserRole) or {}
            if data.get('kind'):
                _,areas=self.card_regions(self.visualItemRect(item))
                for key,area in areas.items():
                    if area.contains(event.position().toPoint()):tip=('取消' if data.get(key) else '加入')+('收藏' if key=='favorite' else '想看')
        self.setToolTip(tip)
        super().mouseMoveEvent(event)

    def viewportEvent(self, event):
        if event.type() in (QEvent.Type.Leave, QEvent.Type.Hide) and hasattr(self, '_hover_animation'):
            self._set_poster_hover(QModelIndex())
        return super().viewportEvent(event)

    def card_regions(self, rect):
        return poster_regions(rect, self.caption_height)

    def cell_width(self, preferred):
        return preferred

    def hover_progress(self, index):
        progress = float(self._hover_animation.currentValue())
        if index == self._hovered_index:
            return self._hover_start + (1.0 - self._hover_start) * progress
        if index == self._previous_hovered:
            return self._previous_hover_start * (1.0 - progress)
        return 0.0

    def _update_hover_rects(self, *_):
        for index in (self._previous_hovered, self._hovered_index):
            if index.isValid():
                self.viewport().update(self.visualRect(QModelIndex(index)))

    def _set_poster_hover(self, index):
        if index == self._hovered_index:
            return
        self._update_hover_rects()
        self._hover_start = self.hover_progress(index) if index.isValid() else 0.0
        self._previous_hover_start = self.hover_progress(self._hovered_index) if self._hovered_index.isValid() else 0.0
        self._previous_hovered = self._hovered_index
        self._hovered_index = QPersistentModelIndex(index)
        self._hover_animation.stop()
        if motion_allowed():
            self._hover_animation.start()
        else:
            self._hover_animation.setCurrentTime(theme_tokens.MOTION_MS)
        self._update_hover_rects()

    def mouseReleaseEvent(self, event):
        if self.property('batchMode'):
            super().mouseReleaseEvent(event);return
        item = self.itemAt(event.position().toPoint())
        if item and event.button() == Qt.MouseButton.LeftButton:
            data = item.data(Qt.ItemDataRole.UserRole) or {}
            rect,actions=self.card_regions(self.visualItemRect(item))
            if data.get('kind'):
                for key,area in actions.items():
                    if area.contains(event.position().toPoint()):
                        (self.favoriteRequested if key=='favorite' else self.watchlistRequested).emit(data['id'])
                        return
            center = rect.center()
            point = event.position().toPoint()
            radius = theme_tokens.POSTER_PLAY_RADIUS
            if data.get('files') and abs(point.x()-center.x()) < radius and abs(point.y()-center.y()) < radius:
                self.play(data['id'])
                return
        super().mouseReleaseEvent(event)


class StillGallery(QListWidget):
    def wheelEvent(self,event):
        from .scrolling import route_vertical_wheel
        if not route_vertical_wheel(self,event):super().wheelEvent(event)


class CatalogPosters(PosterList):
    downloadRequested = Signal(int, bool)
    batchRequested = Signal()

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton and not self.property('batchMode')
                and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
                and self.itemAt(event.position().toPoint())):
            self.batchRequested.emit()
        super().mousePressEvent(event)

    def download_regions(self, rect):
        image, _ = self.card_regions(rect)
        bar = QRect(image.left() + theme_tokens.SPACE_8, image.bottom() - theme_tokens.CONTROL_HEIGHT - theme_tokens.SPACE_8,
                    image.width() - theme_tokens.SPACE_16, theme_tokens.CONTROL_HEIGHT)
        arrow = QRect(bar.right() - theme_tokens.CONTROL_HEIGHT + 1, bar.y(), theme_tokens.CONTROL_HEIGHT, bar.height())
        return bar, arrow

    def mouseReleaseEvent(self, event):
        point = event.position().toPoint()
        item = self.itemAt(point)
        if item and event.button() == Qt.MouseButton.LeftButton and not self.property('batchMode'):
            data = item.data(Qt.ItemDataRole.UserRole) or {}
            bar, arrow = self.download_regions(self.visualItemRect(item))
            if data.get('_download') and bar.contains(point):
                self.downloadRequested.emit(data['id'], arrow.contains(point))
                return
        super().mouseReleaseEvent(event)

    def cell_width(self, preferred):
        available = self.viewport().width()
        if available < theme_tokens.SPACE_48:
            return preferred
        columns = max(1, available // preferred)
        # QListView wraps a cell whose extent reaches the viewport's trailing pixel.
        return (available - 1) // columns

    def selectionCommand(self, index, event=None):
        if (self.property('batchMode') and index.isValid() and event is not None and
                event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) and
                event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.NoModifier):
            if event.type() == QEvent.Type.MouseButtonPress:
                return QItemSelectionModel.SelectionFlag.Toggle
            return QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)

    def keyPressEvent(self, event):
        if self.currentItem() and event.key() == Qt.Key.Key_D and not self.property('batchMode'):
            data = self.currentItem().data(Qt.ItemDataRole.UserRole) or {}
            if data.get('_download') and event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.AltModifier):
                self.downloadRequested.emit(data['id'], bool(event.modifiers() & Qt.KeyboardModifier.AltModifier))
                event.accept()
                return
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem()
                and not self.property('batchMode')):
            self.itemClicked.emit(self.currentItem())
            event.accept()
            return
        super().keyPressEvent(event)


class PosterDelegate(QStyledItemDelegate):
    def __init__(self,parent):
        super().__init__(parent)
        from .images import image_cache
        image_cache().changed.connect(parent.viewport().update)

    def paint(self, painter, option, index):
        data = index.data(Qt.ItemDataRole.UserRole) or {}
        view = self.parent()
        catalog = isinstance(view, CatalogPosters)
        image_rect, actions = view.card_regions(option.rect)
        if image_rect.isEmpty():
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        progress = self.parent().hover_progress(index)
        center = image_rect.center()
        shape = QPainterPath()
        shape.addRoundedRect(image_rect, theme_tokens.CARD_RADIUS, theme_tokens.CARD_RADIUS)

        # Scaling only the cover keeps the cell, hit areas, and caption fixed.
        painter.save()
        painter.setClipRect(option.rect)
        if progress:
            scale = 1 + theme_tokens.POSTER_SCALE * progress
            painter.translate(center.x(), center.y() - theme_tokens.POSTER_LIFT * progress)
            painter.scale(scale, scale)
            painter.translate(-center.x(), -center.y())
            shadow = QColor(theme_tokens.OVERLAY)
            shadow.setAlpha(round(theme_tokens.POSTER_SHADOW_ALPHA * progress))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            shadow_rect = image_rect.adjusted(-theme_tokens.SPACE_4, 0, theme_tokens.SPACE_4, theme_tokens.SPACE_4)
            painter.drawRoundedRect(shadow_rect, theme_tokens.CARD_RADIUS, theme_tokens.CARD_RADIUS)
        painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        painter.fillRect(image_rect, QColor(theme_tokens.ELEVATED))
        cover = data.get('_cover') or data.get('thumbnail') or data.get('photo_cache')
        from .images import image_cache
        ratio = self.parent().devicePixelRatioF()
        target_size = image_rect.size() * ratio
        pixmap = image_cache().request(cover, target_size)
        image = QPixmap()
        image_origin = QPoint()
        title = display_title(data)
        if not pixmap.isNull():
            image = pixmap.scaled(target_size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                  Qt.TransformationMode.SmoothTransformation)
            image.setDevicePixelRatio(ratio)
            image_origin = QPoint(round(image_rect.x() + (image_rect.width() - image.width() / ratio) / 2),
                                  round(image_rect.y() + (image_rect.height() - image.height() / ratio) / 2))
            painter.drawPixmap(image_origin, image)
        elif catalog:
            gradient = QLinearGradient(image_rect.topLeft(), image_rect.bottomRight())
            gradient.setColorAt(0, QColor(theme_tokens.ACCENT_SURFACE))
            gradient.setColorAt(1, QColor(theme_tokens.ELEVATED))
            painter.fillRect(image_rect, gradient)
            font = QFont(option.font)
            font.setPixelSize(theme_tokens.SPACE_48)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            painter.setPen(QColor(theme_tokens.TEXT_SECONDARY))
            painter.drawText(image_rect, Qt.AlignmentFlag.AlignCenter, title.strip()[:1].upper() or '·')
        else:
            font = QFont(option.font)
            font.setPixelSize(theme_tokens.SECTION_TITLE)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            painter.setPen(QColor(theme_tokens.TEXT_TERTIARY))
            inset = theme_tokens.SPACE_12
            painter.drawText(image_rect.adjusted(inset, inset, -inset, -inset),
                             Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, title or '暂无封面')
        if progress:
            scrim = QColor(theme_tokens.OVERLAY)
            scrim.setAlpha(round(theme_tokens.POSTER_SCRIM_ALPHA * progress))
            painter.fillRect(image_rect, scrim)
        painter.restore()

        if hover and data.get('files'):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme_tokens.ACCENT))
            painter.drawEllipse(center, theme_tokens.SPACE_24, theme_tokens.SPACE_24)
            size = theme_tokens.SPACE_24
            icon('play', theme_tokens.ON_ACCENT, True).paint(
                painter, QRect(center.x() - size // 2, center.y() - size // 2, size, size))
        files = data.get('files', [])
        unfinished = data.get('_resume') or next(
            (file for file in files if file.get('position', 0) > 0 and not file.get('completed')), None)
        if unfinished and unfinished.get('duration'):
            fraction = min(1, unfinished['position'] / unfinished['duration'])
            bar_height = theme_tokens.SPACE_4
            bar = QRect(image_rect.x(), image_rect.bottom() - bar_height + 1, image_rect.width(), bar_height)
            painter.save()
            painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
            painter.fillRect(bar, QColor(theme_tokens.OVERLAY))
            bar.setWidth(round(bar.width() * fraction))
            painter.fillRect(bar, QColor(theme_tokens.ACCENT))
            painter.restore()
        font = QFont(option.font)
        font.setPixelSize(theme_tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        if data.get('kind') == 'series' and files:
            badge = QRect(image_rect.x() + theme_tokens.SPACE_8, image_rect.y() + theme_tokens.SPACE_8,
                          theme_tokens.SPACE_48, theme_tokens.SPACE_24)
            background = QColor(theme_tokens.OVERLAY)
            background.setAlpha(theme_tokens.POSTER_BADGE_ALPHA)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            radius = min(theme_tokens.PILL_RADIUS, badge.height() / 2)
            painter.drawRoundedRect(badge, radius, radius)
            painter.setPen(QColor(theme_tokens.TEXT_PRIMARY))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, f'{len(files)} 集')
        if data.get('kind'):
            for key, name in [('favorite', 'heart'), ('watchlist', 'bookmark')]:
                active = bool(data.get(key))
                if hover or active:
                    if catalog or key == 'favorite' and view.frosted_favorite:
                        self.draw_frosted_plate(painter, actions[key], image, image_origin, ratio)
                    padding = (theme_tokens.CONTROL_HEIGHT - theme_tokens.ICON_SIZE) // 2
                    area = actions[key].adjusted(padding, padding, -padding, -padding)
                    icon(name, theme_tokens.ACCENT_TEXT if active else theme_tokens.TEXT_PRIMARY, active).paint(painter, area)
        if catalog and data.get('_download') and not view.property('batchMode'):
            busy = view.window().discovery_downloads.busy_text(data['id'])
            if busy or hover or focused or data['_download'] == '检查并入库':
                bar, arrow = view.download_regions(option.rect)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme_tokens.ELEVATED))
                painter.drawRoundedRect(bar, theme_tokens.CONTROL_RADIUS, theme_tokens.CONTROL_RADIUS)
                main = bar.adjusted(theme_tokens.SPACE_4, 0, -arrow.width(), 0)
                text = painter.fontMetrics().elidedText(busy or data['_download'], Qt.TextElideMode.ElideRight, main.width())
                painter.setPen(QColor(theme_tokens.ACCENT_TEXT))
                painter.drawText(main, Qt.AlignmentFlag.AlignCenter, text)
                inset = theme_tokens.SPACE_8
                icon('chevron', theme_tokens.ACCENT_TEXT).paint(painter, arrow.adjusted(inset, inset, -inset, -inset))
        if selected or focused:
            painter.setPen(QColor(theme_tokens.ACCENT_TEXT))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(image_rect, theme_tokens.CARD_RADIUS, theme_tokens.CARD_RADIUS)

        compact = view.compact_caption
        gap = theme_tokens.SPACE_4 if compact else theme_tokens.SPACE_8
        title_height = theme_tokens.AUXILIARY_LINE if compact else theme_tokens.BODY_LINE
        caption = QRect(image_rect.x(), image_rect.bottom() + gap, image_rect.width(), title_height)
        source = next((entry for entry in data.get('sources', []) if entry.get('rating') is not None), None)
        title_bounds = self.draw_score(painter, caption, source['rating']) if source and view.score_in_title else caption
        title_font = QFont(option.font)
        title_font.setPixelSize(theme_tokens.CARD_TITLE)
        title_font.setWeight(QFont.Weight.Medium)
        painter.setFont(title_font)
        painter.setPen(QColor(theme_tokens.TEXT_PRIMARY))
        alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(title_bounds, alignment,
                         painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, title_bounds.width()))
        painter.setFont(font)
        painter.setPen(QColor(theme_tokens.TEXT_SECONDARY if compact or view.score_in_title else theme_tokens.TEXT_TERTIARY))
        subtitle = data.get('_subtitle') or data.get('_release_label') or release_label(data)
        caption.moveTop(caption.bottom() + 1)
        caption.setHeight(theme_tokens.AUXILIARY_LINE - theme_tokens.SPACE_4 if compact else theme_tokens.AUXILIARY_LINE)
        if source and compact:
            score = f"★{source['rating']:.1f}"
            subtitle = f'{subtitle} · {score}' if subtitle else score
        elif source and not view.score_in_title:
            caption = self.draw_score(painter, caption, source['rating'])
        painter.drawText(caption, alignment,
                         painter.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, caption.width()))
        if data.get('kind') and data.get('rating') is not None:
            caption.moveTop(caption.bottom() + 1)
            caption.setWidth(image_rect.width())
            painter.setPen(QColor(theme_tokens.TEXT_SECONDARY))
            painter.drawText(caption, alignment, f"我的评分  {data['rating']}")
        painter.restore()

    @staticmethod
    def draw_frosted_plate(painter, area, image, origin, ratio):
        bounds = area.adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addEllipse(bounds)
        painter.save()
        painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        if not image.isNull():
            region = QRect((bounds.topLeft() - origin) * ratio, bounds.size() * ratio)
            sample = image.copy(region).scaled(theme_tokens.SPACE_4, theme_tokens.SPACE_4,
                                                Qt.AspectRatioMode.IgnoreAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation)
            sample.setDevicePixelRatio(1)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(bounds, sample, sample.rect())
        tint = QColor(theme_tokens.OVERLAY)
        tint.setAlpha(theme_tokens.POSTER_SCRIM_ALPHA)
        painter.fillPath(shape, tint)
        painter.restore()

    @staticmethod
    def draw_score(painter, caption, rating):
        painter.save()
        font = QFont(painter.font())
        font.setPixelSize(theme_tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(theme_tokens.TEXT_SECONDARY))
        value = f'{rating:.1f}'
        score_width = painter.fontMetrics().horizontalAdvance(value)
        score = QRect(caption.right() - score_width + 1, caption.top(), score_width, caption.height())
        size = theme_tokens.AUXILIARY
        star = QRect(score.left() - theme_tokens.SPACE_4 - size, score.top() + (score.height() - size) // 2, size, size)
        icon('star', theme_tokens.TEXT_SECONDARY, True).paint(painter, star)
        painter.drawText(score, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, value)
        painter.restore()
        remaining = QRect(caption)
        remaining.setRight(star.left() - theme_tokens.SPACE_8)
        return remaining

    def sizeHint(self, option, index):
        data = index.data(Qt.ItemDataRole.UserRole) or {}
        width = data.get('_card_width', theme_tokens.THUMBNAIL_WIDTH if data.get('_landscape') else theme_tokens.POSTER_WIDTH)
        width = self.parent().cell_width(width)
        inset = theme_tokens.SPACE_8 * 2
        aspect = 9 / 16 if data.get('_landscape') else 3 / 2
        return QSize(width, round((width - inset) * aspect) + inset + self.parent().caption_height)


class TagCompleter(QCompleter):
    def __init__(self, combo):
        super().__init__(combo.model(), combo)
        self.combo = combo

    def splitPath(self, path):
        return [path.replace('，', ',').rsplit(',', 1)[-1].strip()]

    def pathFromIndex(self,index):
        return self.combo.completed_text(super().pathFromIndex(index))


class FilterCombo(QComboBox):
    """Editable, contains-matching dropdown; tag fields also accept comma lists."""
    def __init__(self, values, text='', multiple=False):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.addItem('')
        self.addItems([str(value) for value in values])
        self.setEditText(str(text))
        self.multiple = multiple
        self.entered = str(text)
        if multiple: self.setCompleter(TagCompleter(self))
        self.lineEdit().textEdited.connect(self.remember)
        self.textActivated.connect(self.chosen)
        self.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.completer().popup().setObjectName('filterSuggestions')
        self.completer().popup().setMaximumWidth(600)
        self.lineEdit().setPlaceholderText('输入搜索或下拉选择' + ('，可多选' if multiple else ''))
        self.setMaxVisibleItems(10)
        self.setMinimumContentsLength(10)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.lineEdit().setClearButtonEnabled(True)

    def remember(self, value):
        self.entered = value

    def completed_text(self,value):
        if not value:return ''
        if ',' in value:return value
        parts=[part.strip() for part in self.entered.replace('，',',').split(',')]
        if parts and self.findText(parts[-1])<0:parts.pop()
        values=[part for part in parts if part]
        if value not in values:values.append(value)
        return ', '.join(values)

    def setEditText(self,text):
        self.entered=str(text)
        super().setEditText(str(text))

    def chosen(self,value):
        if self.multiple:self.setEditText(self.completed_text(value))
        self.entered=self.currentText()

    def text(self):
        return self.currentText().strip()

    def value(self):
        return int(self.text()) if self.text().isdigit() else 0


def filter_tokens(filters):
    tokens=[]
    kinds=filters.get('kinds')
    if kinds is not None and set(kinds)!=set(KINDS):tokens.append(('kinds',None,'分类：'+' / '.join(KINDS[kind] for kind in kinds if kind in KINDS)))
    if filters.get('query'):tokens.append(('query',None,'搜索：'+filters['query']))
    for key,prefix in [('tags_all',''),('tags_any','任一：'),('tags_not','排除：')]:
        for value in filters.get(key,[]):tokens.append((key,value,prefix+value))
    if filters.get('actor'):tokens.append(('actor',None,filters['actor']))
    low,high=filters.get('year_min'),filters.get('year_max')
    if low or high:tokens.append(('years',None,str(low) if low==high else f"{low or '最早'} — {high or '至今'}"))
    if filters.get('favorite'):tokens.append(('favorite',None,'已收藏'))
    if filters.get('disliked'):tokens.append(('disliked',None,'不喜欢'))
    if filters.get('watch_state'):tokens.append(('watch_state',None,{'unwatched':'未开始','progress':'观看中','completed':'已完成'}.get(filters['watch_state'],'')))
    if filters.get('watched'):tokens.append(('watched',None,'已观看' if filters['watched']=='yes' else '未观看'))
    if filters.get('watchlist'):tokens.append(('watchlist',None,'想看'))
    if filters.get('folder'):tokens.append(('folder',None,'目录：'+Path(filters['folder']).name))
    for key,title in [('rating_min','评分 ≥ '),('rating_max','评分 ≤ ')]:
        if filters.get(key):tokens.append((key,None,title+str(filters[key])))
    return tokens


class FilterDialog(QDialog):
    def __init__(self, filters, parent=None, options=None):
        super().__init__(parent)
        self.setObjectName('filterPanel')
        self.setWindowTitle('筛选媒体库')
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint,True)
        self.resize(500,740)
        self.original=dict(filters)
        options=options or {}
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
        header=QHBoxLayout();header.setContentsMargins(24,20,16,8)
        title=QVBoxLayout();title.addWidget(label('筛选媒体库','panelTitle'));title.addWidget(label('组合条件，找到想看的那一部','subtitle'))
        header.addLayout(title,1);header.addWidget(ActionButton('关闭筛选','close',self.reject).icon_only())
        outer.addLayout(header)
        self.facet_status=label('','subtitle');self.facet_status.setContentsMargins(24,0,24,0);self.facet_status.hide();outer.addWidget(self.facet_status)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content=QWidget();layout=QVBoxLayout(content);layout.setContentsMargins(24,12,24,20);layout.setSpacing(10);scroll.setWidget(content);outer.addWidget(scroll,1)
        self.scroll=scroll
        def field(title,control,parent=layout):
            column=QVBoxLayout();column.setSpacing(5);column.addWidget(label(title,'filterLabel'));column.addWidget(control);parent.addLayout(column)
        self.query=QLineEdit(filters.get('query',''));self.query.setClearButtonEnabled(True);self.query.setPlaceholderText('标题、别名或文件路径')
        self.types={};layout.addWidget(label('媒体分类','filterLabel'));scopes=QHBoxLayout();scopes.setSpacing(6)
        for kind,title in KINDS.items():
            control=QPushButton(title);control.setObjectName('scopeChip');control.setCheckable(True);control.setChecked(kind in filters.get('kinds',KINDS));self.types[kind]=control;scopes.addWidget(control)
        layout.addLayout(scopes)
        self.fields={'tags_all':FilterCombo(options.get('tags',[]),', '.join(filters.get('tags_all',[])),multiple=True)}
        field('标签',self.fields['tags_all'])
        self.selected_tags=QWidget();self.tag_flow=FlowLayout(self.selected_tags);layout.addWidget(self.selected_tags)
        self.fields['tags_all'].currentTextChanged.connect(self.update_tags)
        self.actor=FilterCombo(options.get('actors',[]),filters.get('actor',''));field('演员',self.actor)
        self.numbers={};years=QHBoxLayout()
        for key,title in [('year_min','起始年份'),('year_max','截止年份')]:
            control=FilterCombo(options.get('years',[]),filters.get(key) or '');self.numbers[key]=control;field(title,control,years)
        layout.addLayout(years)
        self.watched=QComboBox()
        for title,value in [('全部观看状态',''),('未开始','unwatched'),('观看中','progress'),('已完成','completed')]:self.watched.addItem(title,value)
        self.watched.setCurrentIndex(max(0,self.watched.findData(filters.get('watch_state',''))))
        status_row=QHBoxLayout();field('观看状态',self.watched,status_row)
        self.favorite=ActionButton('仅看已收藏','heart',checked=bool(filters.get('favorite')));self.favorite.setObjectName('favoriteAction');field('收藏',self.favorite,status_row);layout.addLayout(status_row)
        self.disliked=ActionButton('仅看不喜欢','ban',checked=bool(filters.get('disliked')));self.disliked.setObjectName('dislikedFilter');field('不喜欢',self.disliked)
        self.disliked.toggled.connect(lambda checked:self.favorite.setChecked(False) if checked else None)
        self.favorite.toggled.connect(lambda checked:self.disliked.setChecked(False) if checked else None)
        self.advanced_toggle=ActionButton('高级条件','chevron',lambda:self.show_advanced(not self.advanced.isVisible()))
        layout.addWidget(self.advanced_toggle)
        self.advanced=QFrame();self.advanced.setObjectName('advancedFilters');advanced=QVBoxLayout(self.advanced);advanced.setContentsMargins(12,12,12,12);advanced.setSpacing(12)
        field('关键词',self.query,advanced)
        for key,title in [('tags_any','包含任一标签'),('tags_not','排除标签')]:
            control=FilterCombo(options.get('tags',[]),', '.join(filters.get(key,[])),multiple=True);self.fields[key]=control;field(title,control,advanced)
        ratings=QHBoxLayout()
        for key,title in [('rating_min','最低个人评分'),('rating_max','最高个人评分')]:
            control=QSpinBox();control.setRange(0,10);control.setSpecialValueText('不限');control.setValue(filters.get(key) or 0);self.numbers[key]=control;field(title,control,ratings)
        advanced.addLayout(ratings)
        self.folder=QLineEdit(filters.get('folder',''));self.folder.setClearButtonEnabled(True);self.folder.setPlaceholderText('仅搜索指定文件夹')
        directory=QHBoxLayout();directory.addWidget(self.folder,1);directory.addWidget(ActionButton('选择目录','folder',self.choose_folder).icon_only())
        advanced.addWidget(label('目录范围','filterLabel'));advanced.addLayout(directory)
        layout.addWidget(self.advanced);layout.addStretch(1)
        self.show_advanced(any(filters.get(key) for key in ['tags_any','tags_not','rating_min','rating_max','folder']))
        footer=QFrame();footer.setObjectName('filterFooter');actions=QHBoxLayout(footer);actions.setContentsMargins(24,14,24,14)
        actions.addWidget(ActionButton('重置','close',self.reset));actions.addStretch();apply=button('应用筛选',self.accept,True);apply.setMinimumWidth(160);apply.setMinimumHeight(42);actions.addWidget(apply);outer.addWidget(footer)
        self.update_tags()

    def set_options(self,options):
        for control,values in [*((control,options.get('tags',[])) for control in self.fields.values()),
                               (self.actor,options.get('actors',[])),
                               *((self.numbers[key],options.get('years',[])) for key in ('year_min','year_max'))]:
            text=control.currentText();control.blockSignals(True)
            control.clear();control.addItem('');control.addItems([str(value) for value in values]);control.setEditText(text)
            control.blockSignals(False)
        self.update_tags();self.facet_status.hide()

    def showEvent(self,event):
        super().showEvent(event)
        parent=self.parentWidget()
        if parent is not None:
            window=parent.window();origin=window.mapToGlobal(QPoint(0,0));width=min(500,window.width());height=max(420,window.height()-68)
            self.setGeometry(origin.x()+window.width()-width,origin.y()+68,width,height)

    def show_advanced(self,visible):
        self.advanced.setVisible(bool(visible));self.advanced_toggle.setText('收起高级条件' if visible else '高级条件')

    def update_tags(self,*_):
        clear(self.tag_flow)
        values=list(dict.fromkeys(value.strip() for value in self.fields['tags_all'].text().replace('，',',').split(',') if value.strip()))
        for value in values:
            self.tag_flow.addWidget(chip(value,lambda checked=False,value=value:self.remove_tag(value),True))
        self.selected_tags.setVisible(bool(values))

    def remove_tag(self,value):
        values=[part.strip() for part in self.fields['tags_all'].text().replace('，',',').split(',') if part.strip() and part.strip()!=value]
        self.fields['tags_all'].setEditText(', '.join(values))

    def reset(self):
        self.original.pop('watchlist',None)
        self.query.clear();self.actor.setEditText('');self.folder.clear();self.favorite.setChecked(False);self.disliked.setChecked(False);self.watched.setCurrentIndex(0)
        for field in self.fields.values():field.setEditText('')
        for field in self.numbers.values():
            if isinstance(field,FilterCombo):field.setEditText('')
            else:field.setValue(0)
        for control in self.types.values():control.setChecked(True)
        self.show_advanced(False)

    def accept(self):
        for key in ('year_min','year_max'):
            field=self.numbers[key]
            if field.text() and not 1800<=field.value()<=2200:
                QMessageBox.information(self,'年份','请选择或输入 1800–2200 的年份，留空表示不限。');return
        if self.numbers['year_min'].value() and self.numbers['year_max'].value() and self.numbers['year_min'].value()>self.numbers['year_max'].value():
            QMessageBox.information(self,'年份','起始年份不能晚于截止年份。');return
        if self.numbers['rating_min'].value() and self.numbers['rating_max'].value() and self.numbers['rating_min'].value()>self.numbers['rating_max'].value():
            QMessageBox.information(self,'评分','最低评分不能高于最高评分。');return
        if not any(control.isChecked() for control in self.types.values()):
            QMessageBox.information(self,'媒体分类','请至少选择一个分类。');return
        super().accept()

    def choose_folder(self):
        from .dialogs import existing_directory
        path=existing_directory(self,'选择目录范围',self.folder.text())
        if path:self.folder.setText(path)

    def filters(self):
        return {'query':self.query.text().strip(),'kinds':[key for key,control in self.types.items() if control.isChecked()],
                **{key:list(dict.fromkeys(part.strip() for part in field.text().replace('，',',').split(',') if part.strip())) for key,field in self.fields.items()},
                **{key:field.value() for key,field in self.numbers.items() if field.value()},
                'watch_state':self.watched.currentData(),'folder':self.folder.text().strip(),'actor':self.actor.text(),
                **({'watchlist':True} if self.original.get('watchlist') else {}),
                **({'disliked':True} if self.disliked.isChecked() else {}),
                **({'favorite':True} if self.favorite.isChecked() else {})}


class MetadataLinks(QWidget):
    linkActivated=Signal(str)


class CoverImage(QLabel):
    activated=Signal()
    stepped=Signal(int)

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip('点击放大封面 · 左右方向键切图 · 滚轮缩放 / 拖动查看')
        self.setAccessibleName('放大封面')

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit();event.accept();return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Left,Qt.Key.Key_Right):
            self.stepped.emit(-1 if event.key()==Qt.Key.Key_Left else 1);event.accept();return
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space):
            self.activated.emit();event.accept();return
        super().keyPressEvent(event)


class Details(QWidget):
    def __init__(self, window, work_id):
        super().__init__(window)
        self.window, self.library, self.work_id = window, window.library, work_id
        self.media_library_id=getattr(window,'media_library_id',None)
        self.work = self.library.work(work_id,self.media_library_id) if self.media_library_id is not None else self.library.work(work_id)
        w = self.work
        self.is_fans = w['kind'] == 'fans'
        self.is_series = w['kind'] == 'series'
        heading_text = display_title(w)
        self.setWindowTitle(heading_text)
        self.resize(1050, 800)
        self.poster_path=self.library.setting(f'artwork_{work_id}',{}).get('poster') or w['thumbnail']
        self.backdrop_path = None
        self.backdrop = QPixmap()
        outer = QVBoxLayout(self)
        top_padding = theme_tokens.SPACE_16 if self.is_fans else theme_tokens.SPACE_24 if self.is_series else theme_tokens.DETAIL_HERO_TOP_PADDING
        outer.setContentsMargins(theme_tokens.SPACE_24, top_padding,
                                 theme_tokens.SPACE_24, theme_tokens.SPACE_48)
        outer.setSpacing(theme_tokens.SPACE_12 if self.is_fans else 20 if self.is_series else theme_tokens.SPACE_32)
        if self.is_fans:
            back = ActionButton('Fans 作者文件夹' if window.section == 'fans' else '返回', 'chevron-left', self.accept)
            outer.addWidget(back, alignment=Qt.AlignmentFlag.AlignLeft)
        self.setMinimumWidth(0)
        hero = self.hero = QWidget()
        top = self.header_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, hero)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme_tokens.SPACE_24)
        poster = self.poster = CoverImage()
        self.poster_width_limit = theme_tokens.EPISODE_POSTER_WIDTH if self.is_series else theme_tokens.DETAIL_POSTER_WIDTH
        poster_width = min(self.poster_width_limit, self.library.setting('poster_width', theme_tokens.POSTER_WIDTH) + theme_tokens.SPACE_16)
        if self.is_fans:
            size = theme_tokens.DETAIL_AVATAR_SIZE
            poster.setFixedSize(size, size)
        else:
            poster.setFixedSize(poster_width, round(poster_width*1.5))
        poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        poster.setScaledContents(False)
        poster.setObjectName('fansAuthorAvatar' if self.is_fans else 'detailCover')
        poster.setText(w['title'].strip()[:1].upper())
        poster.activated.connect(self.view_cover)
        poster.stepped.connect(self.step_cover)
        top.addWidget(poster,0,Qt.AlignmentFlag.AlignTop)
        info_panel = self.hero_text = QWidget()
        if not self.is_fans:
            info_panel.setMaximumWidth(theme_tokens.DETAIL_TEXT_WIDTH)
        info = QVBoxLayout(info_panel)
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(theme_tokens.SPACE_12)
        heading = DetailPreview(heading_text, 2, 'detailTitle')
        heading.setToolTip(heading_text)
        heading.setAccessibleName(heading_text)
        heading.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        heading.setFocusPolicy(Qt.FocusPolicy.StrongFocus);info.addWidget(heading)
        if self.is_fans:
            facts = [f"{len(w['files'])} 个视频"]
        else:
            facts = [release_label(w) or '日期待补充', KINDS[w['kind']]]
            duration = max((file['duration'] for file in w['files']), default=0)
            if duration:facts.append(f'{duration/60:.0f} 分钟')
        source=next((source for source in w['sources'] if source.get('rating') is not None),None)
        if source:facts.append(f"★ {source['rating']:.1f}")
        facts_label = label(' · '.join(facts), 'secondaryText')
        facts_label.setWordWrap(True)
        info.addWidget(facts_label)
        actions = FlowLayout(spacing=theme_tokens.SPACE_8) if self.is_fans else QHBoxLayout()
        actions.setSpacing(theme_tokens.SPACE_8)
        play = self.play_action = button('播放', lambda: window.play_work(work_id), True)
        self.sync_play_action()
        play.setIcon(icon('play',theme_tokens.ON_ACCENT,True))
        play.setFixedHeight(theme_tokens.PRIMARY_HEIGHT)
        actions.addWidget(play)
        if window.section == 'discover' and w['kind'] in {'movie', 'vr', 'series'}:
            from .discovery_download_ui import DownloadButton
            self.hero_download = DownloadButton(window, w)
            if w['files']:
                info.addWidget(self.hero_download, alignment=Qt.AlignmentFlag.AlignLeft)
            else:
                play.hide()
                actions.addWidget(self.hero_download)
        self.favorite_action=ActionButton('已收藏' if w['favorite'] else '收藏','heart',checked=bool(w['favorite']),
                                          inactive=theme_tokens.TEXT_SECONDARY)
        self.favorite_action.clicked.connect(lambda value:self.personal(favorite=value))
        self.watchlist_action=ActionButton('已想看' if w['watchlist'] else '想看','bookmark',checked=bool(w['watchlist']),
                                           inactive=theme_tokens.TEXT_SECONDARY)
        self.watchlist_action.clicked.connect(lambda value:self.personal(watchlist=value))
        self.rating_action = ActionButton('评分', 'star', self.choose_rating)
        self.rating_action.setVisible(w['kind']!='other')
        self.rating_action.setToolTip('我的评分')
        self.rating_action.setAccessibleName('我的评分')
        for control in (self.favorite_action, self.watchlist_action, self.rating_action):
            control.setObjectName('detailSecondary')
            control.setFixedSize(theme_tokens.DETAIL_PREFERENCE_WIDTH, theme_tokens.CONTROL_HEIGHT)
            actions.addWidget(control)
        self.sync_rating_action()
        more = self.more_action = ActionButton('更多操作','more').icon_only('更多操作')
        more.setObjectName('detailMore')
        self.management_menu=QMenu(more)
        playback = self.playback_menu = QMenu('播放与观看', self.management_menu)
        self.management_menu.addMenu(playback)
        if w['files']:playback.addAction('在新窗口播放',lambda:window.play_work_in_window(work_id))
        playback.addAction('从头播放',lambda:window.catalog_restart(work_id))
        playback.addAction('加入电脑播放队列',lambda:window.library.edit_queue([*window.library.setting('queue',{'ids':[]})['ids'],work_id]))
        playback.addSeparator()
        playback.addAction('整部标记已看',lambda:window.catalog_watch(work_id,'completed'))
        playback.addAction('整部重置进度',lambda:self.set_watched('unwatched'))
        self.dislike_action=playback.addAction(icon('ban'),'不感兴趣');self.dislike_action.setCheckable(True);self.dislike_action.setChecked(bool(w['disliked']));self.dislike_action.triggered.connect(lambda value:self.personal(disliked=value))
        metadata = QMenu('资料与图片', self.management_menu)
        self.management_menu.addMenu(metadata)
        if w['kind'] in {'movie','series','vr'}:
            metadata.addAction(icon('search'),'刮削匹配…',self.scrape)
            metadata.addAction('编辑资料 / 锁定…',self.edit)
            metadata.addAction('导出 NFO 与图片…',lambda:window.export_nfo([work_id]))
            metadata.addSeparator()
        if w['kind']!='fans':
            metadata.addAction('从 NFO 补充图片…',lambda:window.import_nfo_artwork(work_id))
            metadata.addAction('刮削演员头像…',self.scrape_actor_photo)
        metadata.addAction('重新截取封面…',self.recapture)
        metadata.addAction('选择海报 / 缩略图…',self.choose_artwork)
        metadata.addAction('恢复默认海报 / 缩略图',self.reset_artwork)
        files_menu = QMenu('文件与版本', self.management_menu)
        self.management_menu.addMenu(files_menu)
        files_menu.addAction(icon('folder'),'整理文件…',self.organize)
        if w['kind'] in {'movie','vr'}:files_menu.addAction('版本对比 / 默认播放…',lambda:window.compare_versions([work_id]))
        if w['files']:files_menu.addAction('扫描本地文件变化…',self.refresh_files)
        if w['kind'] in {'movie','series','vr'}:files_menu.addAction('合并重复作品…',self.merge_duplicate)
        if w['kind']=='fans':files_menu.addAction('合并同作者文件夹…',self.merge_fans_folders)
        if w['kind'] in {'movie','series','vr','fans'}:
            from .merge_ui import show_merge_history
            files_menu.addAction('合并记录 / 撤销…',lambda:show_merge_history(self))
        self.management_menu.addSeparator()
        self.management_menu.addAction('仅移出媒体库…',lambda:window.remove_catalog_work(work_id))
        if w['files']:self.management_menu.addAction('删除本地文件…',lambda:window.delete_work_files(work_id))
        more.setMenu(self.management_menu);actions.addWidget(more)
        if not self.is_fans:
            actions.addStretch()
        metadata_info=QVBoxLayout();metadata_info.setSpacing(theme_tokens.SPACE_32)
        def links(entries, field):
            # Keep the navigation signal available for keyboard and assistive actions.
            actors = field == 'actor'
            values = [entry['name'] for entry in entries] if actors else entries
            widget=MetadataLinks()
            column=QVBoxLayout(widget)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(theme_tokens.SPACE_12)
            heading_row = QHBoxLayout()
            heading_row.addWidget(label('主演' if actors else '标签', 'detailSectionTitle'), 1)
            editable = w['kind'] in {'movie','series','vr'}
            if editable:
                from .metadata_ui import edit_metadata_lists
                key = 'actors' if actors else 'tags'
                edit = ActionButton('编辑演员' if actors else '编辑标签', 'more',
                                    lambda: edit_metadata_lists(window, work_id, key))
                edit.setObjectName('editWork'+key.title())
                edit.setProperty('detailSectionAction', True)
                heading_row.addWidget(edit)
            column.addLayout(heading_row)
            flow = FlowLayout(spacing=theme_tokens.SPACE_8)
            column.addLayout(flow)
            controls=[]
            limit=6 if actors else 8
            for index,value in enumerate(values):
                if actors:
                    control = ActorTile(value, entries[index].get('photo_cache'))
                    control.clicked.connect(lambda checked=False,index=index:widget.linkActivated.emit(str(index)))
                else:
                    control = chip(value,lambda checked=False,index=index:widget.linkActivated.emit(str(index)))
                flow.addWidget(control);controls.append(control)
                control.setVisible(index<limit)
            if len(values)>limit:
                expand=chip(f'展开全部 {len(values)} 位演员' if field=='actor' else f'展开全部 {len(values)} 个标签');expand.setCheckable(True)
                def toggle(checked):
                    for index,control in enumerate(controls):control.setVisible(checked or index<limit)
                    expand.setText('收起' if checked else (f'展开全部 {len(values)} 位演员' if field=='actor' else f'展开全部 {len(values)} 个标签'))
                expand.toggled.connect(toggle);flow.addWidget(expand)
            widget.linkActivated.connect(lambda index:window.search_metadata(field,values[int(index)]))
            metadata_info.addWidget(widget);widget.setVisible(bool(values) or editable);return widget
        self.tag_links=links(w['metadata'].get('tags',[]),'tags_all')
        self.actor_links=links(w['metadata'].get('actors',[]),'actor')
        if not self.is_fans:
            description = ('保留原始目录结构。' if w['kind'] == 'other'
                           else w['metadata'].get('overview') or '暂无简介，可通过刮削补充。')
            info.addWidget(Synopsis(description))
        info.addLayout(actions)
        info.addStretch()
        recommended=next((item for item in window.current_items if item.get('id')==work_id and item.get('reasons')),None)
        if recommended:
            reasons=label('推荐原因：'+'；'.join(recommended['reasons']),'subtitle');reasons.setWordWrap(True);info.addWidget(reasons)
        top.addWidget(info_panel, 1)
        if not self.is_fans:
            top.addStretch()
        outer.addWidget(hero)
        if self.is_fans:
            from .fans_wall import FansVideoWall
            self.files = FansVideoWall(window, w, self.file_menu)
            outer.addWidget(self.files)
        else:
            self.add_video_file_list(outer)
        outer.addLayout(metadata_info)
        bookmarks = QVBoxLayout()
        bookmarks.setSpacing(theme_tokens.SPACE_12)
        bookmark_row=QHBoxLayout();self.bookmark_heading=label('时间点书签','detailSectionTitle');self.bookmark_heading.setToolTip('双击书签跳转');bookmark_row.addWidget(self.bookmark_heading,1)
        self.add_bookmark_action=ActionButton('添加时间点书签','bookmark',self.add_bookmark);self.add_bookmark_action.setVisible(bool(w['files']));bookmark_row.addWidget(self.add_bookmark_action);bookmarks.addLayout(bookmark_row)
        self.bookmark_empty=label('还没有时间点书签，可在此添加，或播放时点击“书签”。','insetHint');self.bookmark_empty.setWordWrap(True);bookmarks.addWidget(self.bookmark_empty)
        self.bookmark_list=QListWidget();self.bookmark_list.setIconSize(QSize(144,81));self.bookmark_list.setMaximumHeight(260);bookmarks.addWidget(self.bookmark_list)
        outer.addLayout(bookmarks)
        self.bookmark_list.itemDoubleClicked.connect(lambda row:window.play_file(row.data(Qt.ItemDataRole.UserRole)));self.refresh_bookmarks()
        sources = DetailSection('资料来源')
        cover_choice = ActionButton('选择海报/缩略图', 'grid', self.choose_artwork)
        cover_choice.setProperty('detailSectionAction', True)
        sources.header.addWidget(cover_choice)
        for source in w['sources']:
            score = f"{source['rating']:.1f}" if source['rating'] is not None else '未知'
            if source['plugin'] == 'local-nfo':
                sources.body.addWidget(label(f'本地 NFO · 来源评分 {score}', 'detailSecondaryText'))
                continue
            title = f"{source['site']} · {source['source_id']} · 来源评分 {score}"
            control = ActionButton(title + '  ↗', 'library', lambda checked=False, url=source['url']: self.open_source(url))
            control.setProperty('detailSourceLink', True)
            control.setToolTip(f"默认使用无痕 / 隐私窗口\n{source['url']}\n元数据更新：{source['updated']}\n站点收录：{source['site_added'] or '未知'}")
            sources.body.addWidget(control, alignment=Qt.AlignmentFlag.AlignLeft)
        if w['discovered']:
            sources.body.addWidget(label('首次发现：' + w['discovered'], 'detailSecondaryText'))
        if not sources.body.count():
            sources.body.addWidget(label('暂无资料来源', 'detailSecondaryText'))
        outer.addWidget(sources)
        from .artwork import still_paths
        gallery = DetailSection('剧照')
        self.gallery_heading = gallery.heading
        self.still_gallery = StillGallery()
        self.still_gallery.setViewMode(QListWidget.ViewMode.IconMode)
        self.still_gallery.setFlow(QListWidget.Flow.LeftToRight)
        self.still_gallery.setWrapping(False)
        still_width=self.library.setting('thumbnail_width',280)+8
        still_height=round(still_width*9/16)
        self.still_gallery.setIconSize(QSize(still_width,still_height))
        self.still_gallery.setGridSize(QSize(still_width+theme_tokens.SPACE_32,still_height+theme_tokens.SPACE_24))
        self.still_gallery.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.still_gallery.setFixedHeight(still_height+theme_tokens.SPACE_32)
        self.still_gallery.setMouseTracking(True)
        self.still_gallery.setFrameShape(QFrame.Shape.NoFrame)
        self.still_gallery.setItemDelegate(StillPreviewDelegate(self.still_gallery))
        self.still_gallery.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.still_gallery.horizontalScrollBar().valueChanged.connect(self.render_artwork)
        gallery.body.addWidget(self.still_gallery)
        self.still_gallery.itemClicked.connect(self.show_still)
        self.still_gallery.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.still_gallery.customContextMenuRequested.connect(self.still_artwork_menu)
        self.gallery_empty = QWidget()
        empty_row = QHBoxLayout(self.gallery_empty)
        empty_row.setContentsMargins(0, 0, 0, 0)
        empty_row.setSpacing(theme_tokens.SPACE_12)
        symbol = label('')
        symbol.setPixmap(icon('image', theme_tokens.TEXT_TERTIARY).pixmap(theme_tokens.SPACE_32, theme_tokens.SPACE_32))
        empty_row.addWidget(symbol)
        empty_text = QVBoxLayout()
        empty_text.setSpacing(theme_tokens.SPACE_12)
        empty_text.addWidget(label('暂无剧照','detailEmptyTitle'))
        empty_text.addWidget(label('可从来源加载详情，或导入本地 NFO / extrafanart', 'detailSecondaryText'))
        empty_row.addLayout(empty_text, 1)
        self.refresh_stills = button('刷新剧照', lambda:window.refresh_source_details(self.work_id))
        empty_row.addWidget(self.refresh_stills)
        gallery.body.addWidget(self.gallery_empty)
        self.gallery_status=label('','subtitle')
        self.gallery_status.setWordWrap(True)
        gallery.body.addWidget(self.gallery_status)
        self.set_gallery_status('')
        self.set_stills(still_paths(w))
        outer.addWidget(gallery)
        resources = DetailSection('下载资源')
        self.resources_heading = resources.heading
        from .downloads import download_folder
        film_download=w['kind'] in {'movie','series','vr'}
        self.download_directory_label = QLineEdit(str(download_folder(self.library,self.work_id)) if film_download else '')
        self.download_directory_label.setObjectName('detailDownloadPath')
        self.download_directory_label.setReadOnly(True)
        self.download_directory_label.setFixedHeight(theme_tokens.CONTROL_HEIGHT)
        path_row = QHBoxLayout()
        path_row.setSpacing(theme_tokens.SPACE_12)
        path_label = label('保存位置','detailSecondaryText')
        path_label.setBuddy(self.download_directory_label)
        path_row.addWidget(path_label)
        path_row.addWidget(self.download_directory_label, 1)
        path_row.addWidget(ActionButton('复制', 'copy', self.copy_download_folder).icon_only('复制下载路径'))
        path_row.addWidget(ActionButton('打开所在文件夹', 'folder', self.open_download_folder).icon_only())
        resources.body.addLayout(path_row)
        download_options=ActionButton('下载选项','more');download_menu=QMenu(download_options)
        download_menu.addAction('更改本片下载目录…',self.choose_download_folder)
        download_menu.addAction('恢复分类默认目录',self.reset_download_folder)
        download_menu.addSeparator();download_menu.addAction('检查下载文件并入库',self.import_downloads)
        download_options.setMenu(download_menu)
        download_options.setProperty('detailSectionAction', True)
        resources.header.addWidget(download_options)
        self.resource_buttons=[]
        for entry in w['metadata'].get('download_url',[]):
            method=entry.get('method',w['metadata'].get('download_method'))
            text=entry.get('description') or ('磁力下载' if method=='magnet' else '直接下载')
            control=button(('磁力 · ' if method=='magnet' else '直链 · ')+text,
                           lambda checked=False,entry=entry:self.start_download(entry))
            control.setObjectName('resourceAction');control.setIcon(icon('folder'));self.resource_buttons.append(control)
            resources.body.addWidget(control, alignment=Qt.AlignmentFlag.AlignLeft)
        if not self.resource_buttons and film_download:
            resources.body.addWidget(label('来源尚未提供下载资源','subtitle'))
        self.refresh_resources=button('刷新剧照与下载资源',lambda:window.refresh_source_details(self.work_id))
        self.refresh_resources.setIcon(icon('refresh'))
        resources.body.addWidget(self.refresh_resources, alignment=Qt.AlignmentFlag.AlignRight)
        resources.setVisible(film_download)
        self.refresh_resources.setVisible(film_download)
        self.resources_heading.setVisible(film_download)
        outer.addWidget(resources)
        if not self.work['files'] and not self.is_fans:
            outer.addWidget(label('此影片尚未入库。查看剧照和下载资源无需先导入视频。','insetHint'))
        for shortcut in ('Alt+Left', 'Esc'):
            QShortcut(QKeySequence(shortcut), self, activated=self.accept)
        from .images import image_cache
        image_cache().changed.connect(self.render_artwork)
        if self.is_series:
            self.files.currentItemChanged.connect(self.select_episode)
        for text in self.findChildren(QLabel):
            if text is not self.poster:
                text.setTextInteractionFlags(text.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse |
                                             Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.render_artwork()

    def add_video_file_list(self, outer):
        w, work_id, window = self.work, self.work_id, self.window
        video_section = QVBoxLayout()
        video_section.setSpacing(theme_tokens.SPACE_12)
        if self.is_series:
            from .episode_list import EpisodeFileList
            self.files = EpisodeFileList(self)
        else:
            self.files = VideoFileList()
        self.video_file_sizes = dict(self.library.db.execute(
            'SELECT c.file_id,c.size FROM import_cache c JOIN files f ON f.id=c.file_id WHERE f.work_id=?', (work_id,)))
        for f in w['files']:
            item = QListWidgetItem()
            self.update_video_file_item(item, f)
            self.files.addItem(item)
        self.files.playRequested.connect(lambda item: window.play_file(item.data(Qt.ItemDataRole.UserRole)))
        self.files_heading=label('视频文件 / 季与集', 'detailSectionTitle')
        self.files_heading.setToolTip('双击文件或按 Enter 播放')
        video_header = QHBoxLayout()
        video_header.setSpacing(theme_tokens.SPACE_12)
        video_header.addWidget(self.files_heading)
        video_section.addLayout(video_header)
        if w['kind'] in {'movie','vr'}:
            from .movie_parts import summaries
            for number,summary in enumerate(summaries(w,self.video_file_sizes),1):
                video_section.addWidget(label(f'分片组 {number}  ·  {summary}','subtitle'))
        if self.is_series:
            self.season_filter = QComboBox()
            self.season_filter.setAccessibleName('选择季度')
            self.season_filter.addItem('全部季', None)
            for season in sorted({f['season'] for f in w['files'] if f['season'] is not None}):
                self.season_filter.addItem('特别篇' if season == 0 else f'第 {season} 季', season)
            self.season_filter.currentIndexChanged.connect(lambda: self.files.set_season(self.season_filter.currentData()))
            video_header.addWidget(self.season_filter)
            video_header.addStretch()
            self.files.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            self.files.set_season(None)
            self.episode_manage = QPushButton('管理')
            self.episode_manage.setAccessibleName('剧集文件管理')
            manage = QMenu(self.episode_manage)
            self.remove_episodes_action = manage.addAction('移除选中集…', lambda: self.remove_selected_episodes(False))
            self.remove_season_action = manage.addAction('移除整季…', lambda: self.remove_selected_episodes(True))
            manage.addSeparator()
            manage.addAction('删除选中集的本地视频…', lambda: self.delete_selected_episode_files(False))
            manage.addAction('删除整季的本地视频…', lambda: self.delete_selected_episode_files(True))
            self.episode_manage.setMenu(manage)
            video_header.addWidget(self.episode_manage)
            self.season_filter.setVisible(bool(w['files']))
            self.episode_manage.setVisible(bool(w['files']))
        else:
            video_header.addStretch()
            if self.files.count():
                self.files.setCurrentRow(0)
            self.files.setFixedHeight(min(3, max(1, len(w['files']))) * theme_tokens.FILE_ROW_HEIGHT)
        video_section.addWidget(self.files)
        self.episode_overview=label('', 'secondaryText')
        self.episode_overview.setWordWrap(True)
        video_section.addWidget(self.episode_overview)
        outer.addLayout(video_section)
        self.files.setVisible(bool(w['files']))
        self.files_heading.setVisible(bool(w['files']))
        self.episode_overview.hide()
        self.files.itemClicked.connect(self.select_episode)
        self.files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.episode_menu)
        self.files.moreRequested.connect(self.episode_menu)

    def update_video_file_item(self, item, file):
        title = file.get('title') or Path(file['path']).name
        if self.is_series:
            season, episode = file['season'], file['episode']
            number = f'S{season:02} E{episode:02}' if season is not None and episode is not None else '待补充季集'
            title = f'{number}  ·  {title}'
        if file.get('part_number'):title=f"第 {file['part_number']} 段  ·  "+title
        duration, position = file['duration'], file['position']
        facts = [f'{duration / 60:.1f} 分钟' if duration > 0 else '时长待补充']
        size = self.video_file_sizes.get(file['id'])
        size_label = ''
        if size:
            size_label = f'{size / 2**30:.1f} GiB' if size >= 2**30 else f'{size / 2**20:.1f} MiB'
            facts.append(size_label)
        if position and duration:
            facts.append(f'已看 {position / 60:.1f} / {duration / 60:.1f} 分钟')
        progress = min(1, position / duration) if duration > 0 else None
        if file['completed']:
            facts.append('已看完')
            progress = 1
        metadata = ' · '.join(facts)
        item.setText(f'{title} · {metadata}')
        item.setToolTip(file['path'])
        item.setData(Qt.ItemDataRole.UserRole, file)
        item.setData(Qt.ItemDataRole.UserRole + 1, (title, metadata, progress))
        if self.is_series:
            from .episode_list import FILE_SIZE_ROLE
            item.setData(FILE_SIZE_ROLE, size_label)

    def episode_state(self):
        role = Qt.ItemDataRole.UserRole
        current = self.files.currentItem()
        return (self.season_filter.currentData(), current.data(role)['id'] if current else None,
                {item.data(role)['id'] for item in self.files.selectedItems() if not item.isHidden()})

    def restore_episode_state(self, state):
        season, current_id, selected_ids = state
        self.season_filter.setCurrentIndex(max(0, self.season_filter.findData(season)))
        role = Qt.ItemDataRole.UserRole
        visible = {item.data(role)['id']: item for item in self.files.visible_episodes}
        if current := visible.get(current_id):
            self.files.setCurrentItem(current)
            self.select_episode(current)
        if selected_ids & visible.keys():
            self.files.clearSelection()
            for file_id in selected_ids & visible.keys():
                visible[file_id].setSelected(True)

    def scoped_work(self):
        return self.library.work(self.work_id,self.media_library_id) if self.media_library_id is not None else self.library.work(self.work_id)

    def refresh_bookmarks(self):
        entries=self.library.db.execute('SELECT b.* FROM bookmarks b JOIN files f ON f.id=b.file_id WHERE f.work_id=? ORDER BY b.file_id,b.position LIMIT 300',(self.work_id,)).fetchall()
        self.bookmark_list.clear();files_by_id={file['id']:file for file in self.work['files']}
        for entry in entries:
            file=files_by_id.get(entry['file_id'])
            if not file:continue
            row=QListWidgetItem(f"{Path(file['path']).name} · {int(entry['position'])//60:02}:{int(entry['position'])%60:02} · {entry['title']}\n{entry['note']}")
            row.setData(Qt.ItemDataRole.UserRole,{**file,'position':entry['position'],'completed':0})
            if entry['image']:row.setIcon(QIcon(entry['image']))
            self.bookmark_list.addItem(row)
        self.bookmark_list.setFixedHeight(min(260,max(110,len(entries)*104+8)))
        self.bookmark_heading.setVisible(bool(self.work['files']));self.bookmark_list.setVisible(bool(entries));self.bookmark_empty.setVisible(bool(self.work['files']) and not entries)

    def add_bookmark(self):
        file = self.selected_video_file()
        if file:
            self.window.player.add_bookmark(file=file,parent=self)

    def selected_video_file(self):
        if self.is_fans:
            return self.files.selected_file()
        item = self.files.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else next(iter(self.work['files']), None)

    def render_artwork(self):
        from .images import image_cache
        cache=image_cache()
        ratio = self.poster.devicePixelRatioF() if self.is_fans else 1
        avatar_size = self.poster.size() * ratio
        image = cache.request(self.poster_path, avatar_size if self.is_fans else QSize(420, 630))
        poster_key = (image.cacheKey(), self.poster.size(), ratio)
        if (self.is_fans or not image.isNull()) and getattr(self, '_poster_key', None) != poster_key:
            if self.is_fans:
                cover = avatar_pixmap(image, avatar_size, ratio, self.poster.font(), self.work['title'].strip()[:1].upper())
            else:
                cover = image.scaled(self.poster.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.poster.setPixmap(cover)
            self._poster_key = poster_key
        backdrop = cache.request(self.backdrop_path, QSize(420, 630))
        if self.backdrop.cacheKey() != backdrop.cacheKey():
            self.backdrop = backdrop
            self.update(QRect(0, 0, self.width(), self.hero.geometry().bottom() + 1))
        visible=self.still_gallery.viewport().rect();near=visible.adjusted(-visible.width(),0,visible.width(),0)
        for index in range(self.still_gallery.count()):
            item=self.still_gallery.item(index)
            if not self.still_gallery.visualItemRect(item).intersects(near):
                if not item.icon().isNull():item.setIcon(QIcon());item.setData(Qt.ItemDataRole.UserRole+2,None)
                continue
            image=cache.request(item.data(Qt.ItemDataRole.UserRole),self.still_gallery.iconSize()*self.devicePixelRatioF())
            if not image.isNull() and item.data(Qt.ItemDataRole.UserRole+2)!=image.cacheKey():
                item.setIcon(QIcon(image));item.setData(Qt.ItemDataRole.UserRole+2,image.cacheKey())

    def open_source(self, url):
        from .private_browser import open_private
        try:
            open_private(url)
        except (ValueError, RuntimeError) as error:
            QMessageBox.information(self, '无痕浏览', str(error))

    def fullscreen_stills(self,item):
        if item is None:return
        from .catalog_ui import StillViewer
        viewer=StillViewer([self.still_gallery.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.still_gallery.count())],self.still_gallery.row(item),self)
        viewer.exec();viewer.deleteLater()

    def view_cover(self):
        if not self.poster_path:
            self.window.status.setText('此影片暂无封面，可从 NFO 补充或通过插件刮削。');return
        from .catalog_ui import StillViewer
        from .artwork_ui import artwork_paths
        paths=list(dict.fromkeys([self.poster_path,*artwork_paths(self.library,self.work)]))
        viewer=StillViewer(paths,parent=self,title='封面')
        viewer.exec();viewer.deleteLater()

    def step_cover(self,delta):
        from .artwork_ui import artwork_paths
        paths=artwork_paths(self.library,self.work)
        if not paths:return
        index=paths.index(self.poster_path) if self.poster_path in paths else 0
        self.poster_path=paths[(index+delta)%len(paths)];self.render_artwork()

    def still_artwork_menu(self,position):
        item=self.still_gallery.itemAt(position)
        if item is None:return
        menu=QMenu(self)
        menu.addAction('设为海报 / 缩略图…',lambda:self.choose_artwork(item.data(Qt.ItemDataRole.UserRole)))
        menu.exec(self.still_gallery.viewport().mapToGlobal(position))

    def choose_artwork(self,path=None):
        from .artwork_ui import ArtworkDialog,save_artwork
        dialog=ArtworkDialog(self.window,self.scoped_work(),path if isinstance(path,str) else self.poster_path)
        if dialog.exec():
            work_id=self.work_id;window=self.window
            source,role,anchor=dialog.sources.currentData(),dialog.role.currentData(),dialog.anchor.currentData()
            def saved(_):
                window.reload_details(work_id)
            window.run_job('保存海报 / 缩略图',lambda lib,progress:save_artwork(lib,work_id,source,role,anchor),saved,resource="interactive")
        dialog.deleteLater()

    def reset_artwork(self):
        self.library.set_setting(f'artwork_{self.work_id}',{})
        self.window.refresh();self.window.reload_details(self.work_id)

    def scrape_actor_photo(self):
        names=[actor['name'] for actor in self.work['metadata'].get('actors',[]) if actor.get('name')]
        name=''
        if len(names)==1:name=names[0]
        elif names:
            name,ok=QInputDialog.getItem(self,'演员头像','选择演员',names,0,False)
            if not ok:return
        from .actor_ui import show_actor_scraper
        show_actor_scraper(self.window,name)

    def merge_fans_folders(self):
        from .fans_ui import merge_author_folders
        merge_author_folders(self)

    def set_stills(self, paths, prefix='剧照'):
        self.still_gallery.clear()
        for path in dict.fromkeys(paths):
            item=QListWidgetItem(f'{prefix} {self.still_gallery.count()+1}')
            item.setData(Qt.ItemDataRole.UserRole,path)
            item.setToolTip(item.text() + ' · 点击查看大图')
            self.still_gallery.addItem(item)
        visible=bool(self.still_gallery.count())
        self.still_gallery.setVisible(visible)
        self.gallery_empty.setVisible(not visible)
        if visible:self.render_artwork()

    def set_gallery_status(self, message):
        self.gallery_status.setText(message)
        self.gallery_status.setVisible(bool(message))

    def select_episode(self, item, _previous=None):
        from .artwork import still_paths
        file = item.data(Qt.ItemDataRole.UserRole) if item is not None else {}
        self.episode_overview.setText(file.get('overview',''))
        self.episode_overview.setVisible(bool(self.episode_overview.text()))
        self.set_stills(file.get('stills') or still_paths(self.work),'单集剧照' if file.get('stills') else '剧照')
        self.set_gallery_status('')

    def show_still(self, item):
        self.fullscreen_stills(item)

    def choose_download_folder(self):
        from .dialogs import existing_directory
        from .downloads import download_folder,set_download_folder
        path=existing_directory(self,'选择此作品的下载目录',str(download_folder(self.library,self.work_id)))
        if path:
            directory=set_download_folder(self.library,self.work_id,path)
            self.download_directory_label.setText(directory)

    def reset_download_folder(self):
        from .downloads import set_download_folder
        self.download_directory_label.setText(set_download_folder(self.library,self.work_id,''))

    def copy_download_folder(self):
        QApplication.clipboard().setText(self.download_directory_label.text())
        self.window.status.setText('已复制下载路径')

    def open_download_folder(self):
        directory = Path(self.download_directory_label.text())
        if not directory.is_dir():
            self.window.status.setText('下载目录尚未创建或不可访问')
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
            self.window.status.setText('无法打开下载目录')

    def download_selection(self, *, external=False):
        from .downloads import download_choices, download_target, external_download_target
        work = self.library.work(self.work_id)
        if external and self.library.setting('external-download-target:' + str(self.work_id)):
            return external_download_target(self.library, self.work_id)
        if self.window.section != 'discover':
            return download_target(self.library, self.work_id, media_library_id=self.media_library_id)
        choices = download_choices(self.library, work)
        labels = [choice['label'] for choice in choices]
        default = next(index for index, choice in enumerate(choices) if choice['kind'] == work['kind'])
        selected, accepted = QInputDialog.getItem(self, '选择入库分类', '下载文件将加入', labels, default, False)
        if not accepted:
            return None
        choice = choices[labels.index(selected)]
        return download_target(self.library, self.work_id, kind=choice['kind'], media_library_id=choice['media_library_id'])

    def import_downloads(self):
        if self.window.section == 'discover' and self.library.setting('external-download-target:' + str(self.work_id)):
            self.window.discovery_downloads.check_external(self.work_id)
            return
        from .downloads import import_download_folder
        work_id=self.work_id
        try:target=self.download_selection(external=True)
        except ValueError as error:
            QMessageBox.warning(self,'无法选择下载目录',str(error));return
        if target is None:return
        def complete(result):
            self.window.reload_details(work_id)
            self.window.status.setText(f"下载入库：新增 {result['imported']} · 已入库 {result['duplicates']} · 待检查 {len(result['errors'])}")
            if result['errors']:
                QMessageBox.information(self.window,'部分下载尚未入库','请确认外部下载器已完成下载后重试。\n'+'\n'.join(item['path']+'：'+item['reason'] for item in result['errors'][:5]))
        self.window.run_job('检查下载文件并入库',lambda lib,p:import_download_folder(lib,work_id,p,p.cancelled,**target),complete)

    def start_download(self, entry):
        if self.window.section == 'discover':
            self.window.discovery_downloads.start(self.work_id, selected_entry=entry)
            return
        from .downloads import download_to_library,launch_magnet
        work=self.window.library.work(self.work_id)
        try:index=work['metadata'].get('download_url',[]).index(entry)
        except ValueError:
            QMessageBox.information(self,'资源已变化','请刷新详情后重试。');return
        method=entry.get('method',work['metadata'].get('download_method'))
        work_id=self.work_id
        try:target=self.download_selection()
        except ValueError as error:
            QMessageBox.warning(self,'无法选择下载目录',str(error));return
        if target is None:return
        if method=='magnet':
            def launched(result):
                message='已交给 '+result['client']+'，保存位置：'+result['directory']
                if not result['directory_sent']:
                    QApplication.clipboard().setText(result['directory'])
                    message+='\n'+result['message']+' 已复制目录路径。'
                message+='\n外部下载完成后，点击“检查下载文件并入库”。'
                if self.window.detail_page is not None and self.window.detail_page.work_id==work_id:
                    self.window.detail_page.set_gallery_status(message)
                self.window.status.setText('磁力下载任务已交给外部工具')
            self.window.run_job('启动磁力下载器',lambda lib,p:launch_magnet(lib,work_id,index,expected_url=entry['url'],**target),launched,resource='download')
        else:
            def complete(result):
                self.window.reload_details(work_id)
                self.window.status.setText('下载完成并已关联影视资料：'+result['path'])
            self.window.run_job('直接下载并入库',lambda lib,p:download_to_library(lib,work_id,index,p,p.cancelled,expected_url=entry['url'],**target),complete,resource='download')

    def accept(self):
        if self.window.detail_page is self:
            self.window.back_details()
        else:
            self.close()

    def resizeEvent(self,event):
        if self.is_fans:
            super().resizeEvent(event)
            return
        available=self.width()-theme_tokens.SPACE_24 * 2
        stacked=available<(736 if self.is_series else 610)
        self.header_layout.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        limit = min(150, self.poster_width_limit) if stacked else self.poster_width_limit
        width=min(limit,max(120,round(available*.26)),
                  self.library.setting('poster_width',theme_tokens.POSTER_WIDTH)+theme_tokens.SPACE_16)
        if self.poster.width()!=width:
            self.poster.setFixedSize(width,round(width*1.5))
            if self.is_series and hasattr(self, 'still_gallery'):
                self.render_artwork()
        super().resizeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme_tokens.BASE))
        if not self.backdrop.isNull():
            size = QSize(self.width(), max(1, min(self.height(), self.hero.geometry().bottom() + 1)))
            text_left = self.hero_text.mapTo(self, QPoint()).x()
            key = (self.backdrop.cacheKey(), size.width(), size.height(), text_left)
            if getattr(self, '_backdrop_key', None) != key:
                self._backdrop_image = detail_backdrop(self.backdrop, size, text_left)
                self._backdrop_key = key
            painter.drawPixmap(0, 0, self._backdrop_image)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.BackButton:
            self.accept()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def choose_rating(self):
        menu=QMenu(self.rating_action)
        for value in range(10,0,-1):
            action=menu.addAction(f"{'★' if self.work['rating']==value else '☆'}  {value} 分")
            action.triggered.connect(lambda checked=False,value=value:self.personal(rating=value))
        menu.addSeparator();menu.addAction('清除评分',lambda:self.personal(rating=None))
        menu.exec(self.rating_action.mapToGlobal(QPoint(0,self.rating_action.height())))

    def sync_personal(self):
        self.work=self.scoped_work()
        if self.is_fans:
            self.files.refresh_progress(self.work)
        elif self.is_series:
            self.sync_play_action()
            role = Qt.ItemDataRole.UserRole
            files = {file['id']: file for file in self.work['files']}
            for row in range(self.files.count()):
                item = self.files.item(row)
                previous = item.data(role)
                if (file := files.get(previous['id'])) and file != previous:
                    self.update_video_file_item(item, file)
        self.favorite_action.setChecked(bool(self.work['favorite']));self.favorite_action.setText('已收藏' if self.work['favorite'] else '收藏')
        self.watchlist_action.setChecked(bool(self.work['watchlist']));self.watchlist_action.setText('已想看' if self.work['watchlist'] else '想看')
        self.sync_rating_action()
        self.dislike_action.setChecked(bool(self.work['disliked']))

    def sync_play_action(self):
        files = self.work['files']
        text = '继续播放' if any(file['position'] for file in files) else '播放'
        if files:
            from math import ceil
            from .continuation import resume_target
            resume = resume_target(self.library, self.work)
            if resume['duration'] > resume['position'] > 0:
                text = f"继续播放 · 剩余 {ceil((resume['duration'] - resume['position']) / 60)} 分钟"
        self.play_action.setEnabled(bool(files))
        self.play_action.setText(text)

    def sync_rating_action(self):
        score = self.work['rating']
        rated = score is not None
        control = self.rating_action
        control.setText(f'{score} 分' if rated else '评分')
        control.setIcon(icon('star', theme_tokens.ACCENT_TEXT if rated else theme_tokens.TEXT_SECONDARY, rated))
        if control.property('rated') != rated:
            control.setProperty('rated', rated)
            control.style().unpolish(control)
            control.style().polish(control)

    def personal(self, **fields):
        try:self.library.update_personal(self.work_id,**fields)
        except Exception as error:
            self.favorite_action.setChecked(bool(self.work['favorite']));self.watchlist_action.setChecked(bool(self.work['watchlist']))
            QMessageBox.warning(self,'未保存',str(error));return
        self.sync_personal()
        self.window.refresh()
        self.window.status.setText('已保存 · '+('已收藏' if fields.get('favorite') else '已取消收藏' if 'favorite' in fields else '个人偏好已更新'))

    def edit(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('编辑元数据 · 勾选字段在刷新时保留')
        dialog.resize(650, 720)
        layout = QVBoxLayout(dialog)
        from .metadata_ui import MetadataList
        from .metadata_edit import snapshot
        original=snapshot(self.library,self.work_id)
        title = QLineEdit(self.work['title'])
        layout.addWidget(label('影片名称'))
        layout.addWidget(title)
        initial_release = release_label(self.work)
        release = QLineEdit(initial_release)
        release.setObjectName('mediaReleaseDate')
        release.setAccessibleName('上映 / 首播日期')
        release.setPlaceholderText('YYYY-MM-DD 或 YYYY')
        layout.addWidget(label('上映 / 首播日期'))
        layout.addWidget(release)
        overview = QPlainTextEdit(self.work['metadata'].get('overview', ''))
        overview.setMaximumHeight(120)
        layout.addWidget(label('简介'));layout.addWidget(overview)
        from PySide6.QtWidgets import QTabWidget
        lists=QTabWidget();layout.addWidget(lists)
        tags=MetadataList('tags',original.get('tags',[]));lists.addTab(tags,'标签')
        actors=MetadataList('actors',original.get('actors',[]));lists.addTab(actors,'演员')
        row = QHBoxLayout()
        locks = {}
        original_locks = set(self.work['locked'])
        date_fields = {'year', 'released'}
        for field, caption in [('title', '名称'), ('released', '日期'), ('tags', '标签'),
                               ('overview', '简介'), ('actors', '演员'), ('poster', '海报')]:
            check = QCheckBox(caption)
            check.setChecked(bool(original_locks & date_fields) if field == 'released' else field in original_locks)
            row.addWidget(check)
            locks[field] = check
        layout.addWidget(label('锁定字段'))
        layout.addLayout(row)
        def save():
            try:
                from .metadata_edit import normalize
                people=normalize('actors',actors.values)
                tag_values=normalize('tags',tags.values)
                for field,value in [('tags',tag_values),('actors',people)]:
                    if value!=original.get(field,[]):locks[field].setChecked(True)
                if not title.text().strip():
                    raise ValueError('名称不能为空')
                changes = {'title': title.text().strip(), 'tags': tag_values,
                           'overview': overview.toPlainText(), 'actors': people}
                date_changed = release.text().strip() != initial_release
                if date_changed:
                    changes.update(release_fields(release.text()))
                selected_locks = original_locks.difference(locks, date_fields)
                selected_locks.update(field for field, checkbox in locks.items() if field != 'released' and checkbox.isChecked())
                if locks['released'].isChecked():
                    prior_date_locks = original_locks & date_fields
                    selected_locks.update(date_fields if date_changed or not prior_date_locks else prior_date_locks)
                self.library.edit_metadata(self.work_id, changes, sorted(selected_locks))
                dialog.accept()
                self.accept()
                self.window.refresh()
            except Exception as exc:
                QMessageBox.warning(dialog, '资料未保存', str(exc))
        layout.addWidget(button('保存资料', save, True))
        dialog.exec()

    def merge_duplicate(self):
        from .merge_ui import merge_catalog_work
        return merge_catalog_work(self)

    def scrape(self, retry=None, preferred_source=None):
        from . import bangumi, tmdb
        known = {source['plugin'] for source in self.work['sources']}
        available = [p for p in Plugins(self.library).installed() if p['config'].get('enabled')
                     and (p['id'] in known or self.work['kind'] in p.get('media_kinds', ['movie','series','vr']))
                     and ('search' in p['capabilities'] or 'detail' in p['capabilities'])]
        setup_tmdb = self.work['kind'] in {'movie', 'series'} and not any(p['id'] == tmdb.ID for p in available)
        setup_bangumi = self.work['kind'] == 'series' and not any(p['id'] == bangumi.ID for p in available)
        if not available and not setup_tmdb:
            QMessageBox.information(self, '刮削插件', '请先在设置 → 按需刮削引擎中安装并启用 Javinizer-Go，或启用支持搜索的站点插件。')
            return
        default = next((index for index, provider in enumerate(available) if self.work['kind'] in {'movie','vr'} and provider['id']=='javinizer-go'), 0)
        from .media_libraries import get,work_libraries
        rule_scope=self.media_library_id
        if rule_scope is None:
            owners=work_libraries(self.library,self.work_id)
            if len(owners)==1:rule_scope=owners[0]
        if rule_scope not in (None, BUILTIN_SCOPE):
            preferred=get(self.library,rule_scope)['config']['plugin']
            default=next((i for i,p in enumerate(available) if p['id']==preferred),default)
        if retry is not None:
            previous=retry['payload']
            plugin=next((item for item in available if item['id']==previous.get('plugin')),None)
            if plugin is None:
                QMessageBox.information(self,'刮削来源','请先启用此任务的刮削来源，再从任务中心重试。')
                return
            self.scrape_query(plugin,previous.get('query') or self.work['title'],previous.get('media_library_id'),
                              retry['id'] if retry['kind']=='match' else None)
            return
        names = [p['name'] for p in available]
        setup_label = '配置内置 TMDB…'
        bangumi_setup_label = '配置 Bangumi…'
        if setup_tmdb:
            names.append(setup_label)
        if setup_bangumi:
            names.append(bangumi_setup_label)
        if preferred_source:
            default=next((i for i,p in enumerate(available) if p['id']==preferred_source),default)
        name, ok = QInputDialog.getItem(self, '刮削来源', '选择刮削来源', names, default, False)
        if not ok:
            return
        if setup_tmdb and name == setup_label:
            self.window.settings(tmdb.ID)
            return
        if setup_bangumi and name == bangumi_setup_label:
            self.window.settings(bangumi.ID)
            return
        plugin = next(p for p in available if p['name'] == name)
        if preferred_source is not None:
            self.library.set_setting('discovery_enrich:'+self.work['kind'],plugin['id'])
        initial = self.work['title']
        if plugin.get('engine') == 'javinizer-go':
            from .javinizer import work_query
            initial = work_query(self.work)
        elif plugin['id'] in {tmdb.ID, bangumi.ID}:
            from .ingestion import title_for_search
            initial = title_for_search(self.work)
        self.scrape_query(plugin,initial,rule_scope)

    def scrape_query(self,plugin,initial,rule_scope,task_id=None):
        from . import bangumi, tmdb
        from uuid import uuid4
        text, ok = QInputDialog.getText(self, '匹配影片', plugin.get('input_hint', '输入关键词或完整详情页 URL'), text=initial)
        if not ok or not text.strip():
            return
        text = text.strip()
        operation = 'detail' if text.startswith(('https://', 'http://')) else 'search'
        if operation not in plugin['capabilities']:
            QMessageBox.information(self, '刮削来源', '此插件不支持关键词搜索，请输入完整详情页 URL。' if operation == 'search' else '此插件不支持详情链接，请输入关键词搜索。')
            return
        task_id=task_id or uuid4().hex
        payload={'manual':True,'work_id':self.work_id,'title':self.work['title'],'plugin':plugin['id'],
                 'query':text,'media_library_id':rule_scope}
        def record(lib,status,error=None):
            lib.task(task_id,'match',status,payload,error=error)

        def save_match(lib,progress,selected_operation,candidate,**options):
            from .matching import apply_match
            try:
                result=apply_match(lib,plugin,selected_operation,candidate,payload['work_id'],
                                   cancelled=progress.cancelled,interactive=True,media_library_id=rule_scope,**options)
            except Exception as error:
                record(lib,'cancelled' if isinstance(error,ImportCancelled) else 'failed',str(error))
                raise
            if not (isinstance(result,dict) and (result.get('conflict') or result.get('type_conflict'))):
                record(lib,'done')
            return result

        def complete(result):
            if self.window.detail_page is not self:
                return
            results=result['results']
            if not results:
                QMessageBox.information(self.window, '待处理', result['message']+'\n可在任务中心修改关键词或粘贴条目链接后重试。')
                return
            from .matching import CandidatePicker
            picker = CandidatePicker(self.library.directory, plugin['id'], results, self.window, allow_force=True)
            accepted = picker.exec()
            candidate = picker.selection()
            force = picker.force_overwrite()
            picker.deleteLater()
            if accepted and candidate is not None:
                work_id = self.work_id
                def saved(result):
                    if self.window.detail_page is not self:return
                    if isinstance(result,dict) and result.get('type_conflict'):
                        candidate = result['candidate']
                        local = KINDS[result['type_conflict']]
                        remote = KINDS[candidate['kind']]
                        message = f'来源将「{display_title(candidate)}」标为{remote}，当前作品属于{local}。保留本地分类并更新资料？'
                        if QMessageBox.question(self, '确认候选分类', message,
                                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                            return
                        self.window.run_job('按本地分类更新资料',
                            lambda lib,p:save_match(lib,p,'detail',candidate,force=force,snapshot=result['snapshot'],confirmed_kind=True),saved,resource='network')
                        return
                    if isinstance(result,dict) and result.get('conflict'):
                        from .matching import MatchConflictDialog
                        conflict=result['conflict'];dialog=MatchConflictDialog(conflict,self.window)
                        accepted=dialog.exec();choice=dialog.choice;dialog.deleteLater()
                        if not accepted:return
                        if choice=='view':
                            self.window.open_global_details(conflict['related'][0]['id'],fetch=False);return
                        if choice=='merge':
                            from .merge_ui import preview_and_merge
                            preview_and_merge(self,[work['id'] for work in conflict['related']]);return
                        self.window.run_job('按选择更新刮削资料',
                            lambda lib,progress:save_match(lib,progress,'detail',result['candidate'],force=force,resolution=choice,snapshot=result['snapshot']),saved,resource='network')
                        return
                    self.window.reload_details(work_id)
                    if isinstance(result,dict) and result.get('errors'):
                        QMessageBox.information(self.window,'部分图片未完成','影片资料已更新；以下图片可在资料修复中重试：\n'+'\n'.join(result['errors']))
                self.window.run_job('保存刮削资料与图片',
                    lambda lib,progress:save_match(lib,progress,operation,candidate,force=force),
                    saved,resource="network")
        parameters = {'url': text} if operation == 'detail' else {'query': text}
        if plugin['id'] == tmdb.ID:
            parameters['kind'] = self.work['kind']
        def search(lib,progress):
            record(lib,'running')
            try:
                if rule_scope is not None:lib.work(payload['work_id'],rule_scope)
                results=Plugins(lib).run(plugin['id'],operation,cancelled=progress.cancelled,progress=progress,
                                         match_task_id=task_id,refresh=True,**parameters)
            except Exception as error:
                record(lib,'cancelled' if isinstance(error,ImportCancelled) else 'failed',str(error))
                raise
            message='所选来源未返回匹配结果。' if not results else None
            record(lib,'pending',message)
            return {'results':results,'message':message}
        search.dedupe=('scrape',payload['work_id'],plugin['id'],operation,text,rule_scope)
        self.window.run_job('搜索刮削来源',search,complete,resource='network')


    def organize(self):
        from .organize_ui import show_organizer
        return show_organizer(self)

    def refresh_files(self):
        origin=self.work_id
        scope=self.media_library_id
        def scan(lib, progress):
            return lib.refresh_work(origin, progress, progress.cancelled, media_library_id=scope)
        def ready(result):
            if not isinstance(result, dict) or result.get('cancelled'):return
            if self.window.detail_page is not None and self.window.detail_page.work_id==origin:self.window.reload_details(origin)
            missing=result.get('missing',[]);renamed=result.get('renamed',[]);imported=result.get('imported',0)
            warnings=result.get('errors',[])
            summary=f"新增 {imported} 个 · 恢复重命名 {len(renamed)} 个 · 缺失 {len(missing)} 个"
            if warnings:summary+=f" · 警告 {len(warnings)}"
            dialog=QMessageBox(self.window);dialog.setWindowTitle('扫描文件变化')
            if missing:
                dialog.setText(summary+'。是否移除缺失文件的媒体库记录？磁盘上其他文件不受影响。')
                dialog.setDetailedText('\n'.join(missing))
                dialog.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
                dialog.button(QMessageBox.StandardButton.Ok).setText('移除缺失记录')
                dialog.button(QMessageBox.StandardButton.Cancel).setText('保留')
                if dialog.exec()==QMessageBox.StandardButton.Ok:
                    def apply(lib, progress):
                        work=lib.work(origin,scope);wanted=set(missing)
                        return lib.remove_local_records(origin,[f['id'] for f in work['files'] if f['path'] in wanted])
                    def removed(result):
                        if result.get('removed_work'):self.window.back_details();self.window.refresh()
                        elif self.window.detail_page is not None and self.window.detail_page.work_id==origin:self.window.reload_details(origin)
                        self.window.status.setText(f"已移除 {result['removed']} 条缺失记录，文件保留在磁盘")
                    self.window.run_job('移除缺失记录',apply,removed)
            else:
                dialog.setText(summary);dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
                dialog.exec()
            dialog.deleteLater()
        scan.dedupe=('refresh',self.work_id,self.window.media_library_id)
        self.window.run_job('扫描本地文件变化',scan,ready)

    def episode_menu(self, position):
        item=self.files.itemAt(position)
        if not item:return
        menu = self.file_menu(item.data(Qt.ItemDataRole.UserRole))
        menu.exec(self.files.viewport().mapToGlobal(position))
        menu.deleteLater()

    def file_menu(self, file):
        menu=QMenu(self)
        menu.addAction(icon('play'), '播放', lambda: self.window.play_file(file))
        menu.addAction('在新窗口播放',lambda:self.window.play_file_in_window(file))
        menu.addAction(icon('check'), '标为已看', lambda: self.set_watched('completed', file))
        menu.addAction('重置进度', lambda: self.set_watched('unwatched', file))
        menu.addSeparator()
        menu.addAction('打开所在文件夹',lambda:self.window.reveal_file_path(file['path']))
        menu.addAction('复制路径', lambda: QApplication.clipboard().setText(file['path']))
        menu.addSeparator()
        menu.addAction('移除此视频的媒体库记录（保留文件）' if self.is_fans else '移除此集的媒体库记录（保留文件）',
                       lambda:self.remove_episode_records([file['id']]))
        if file.get('season') is not None:
            season=file['season']
            menu.addAction(f'移除第 {season} 季的全部记录（保留文件）' if season else '移除特别篇的全部记录（保留文件）',
                           lambda:self.remove_episode_records([f['id'] for f in self.work['files'] if f['season']==season]))
        return menu

    def set_watched(self, state, file=None):
        if state == 'unwatched':
            target = Path(file['path']).name if file else self.work['title']
            answer = QMessageBox.question(self, '重置播放进度', f'要重置「{target}」的播放进度吗？',
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                          QMessageBox.StandardButton.Cancel)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.library.set_watched(self.work_id, state, file['id'] if file else None,
                                 media_library_id=self.media_library_id)
        self.window.reload_details(self.work_id)
        self.window.refresh()

    def selected_episode_ids(self,whole_season=False):
        selected=[item.data(Qt.ItemDataRole.UserRole) for item in self.files.selectedItems() if not item.isHidden()]
        if whole_season:
            season=self.season_filter.currentData()
            if season is None and selected:season=selected[0].get('season')
            if season is None:
                QMessageBox.information(self.window,'选择季','请先选择一个季，或选择带有季号的视频。');return
            selected=[file for file in self.work['files'] if file.get('season')==season]
        if not selected:
            QMessageBox.information(self.window,'选择集','请先选中要移除的集，可使用 Ctrl / Shift 多选。');return
        return [file['id'] for file in selected]

    def remove_selected_episodes(self,whole_season=False):
        ids=self.selected_episode_ids(whole_season)
        if ids:self.remove_episode_records(ids)

    def delete_selected_episode_files(self,whole_season=False):
        ids=self.selected_episode_ids(whole_season)
        if ids:self.window.delete_work_files(self.work_id,ids)

    def remove_episode_records(self, file_ids):
        file_ids=[file['id'] for file in self.work['files'] if file['id'] in set(file_ids)]
        if not file_ids:return
        count=len(file_ids)
        names='\n'.join(Path(file['path']).name for file in self.work['files'] if file['id'] in file_ids)
        record_type = '视频记录' if self.is_fans else '季集记录'
        title = '移除' + record_type
        unit = '个视频' if self.is_fans else '集'
        prompt=QMessageBox(self.window);prompt.setWindowTitle(title)
        prompt.setText(f'将从媒体库移除 {count} {unit}，观看进度与书签一并清除；视频文件保留在磁盘，下次扫描可能重新入库。')
        prompt.setDetailedText(names);prompt.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel)
        prompt.button(QMessageBox.StandardButton.Yes).setText('仅移除记录');prompt.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if prompt.exec()!=QMessageBox.StandardButton.Yes:return
        origin=self.work_id
        def apply(lib, progress):
            return lib.remove_local_records(origin,file_ids)
        def done(result):
            if result.get('removed_work'):self.window.back_details();self.window.refresh()
            elif self.window.detail_page is not None and self.window.detail_page.work_id==origin:self.window.reload_details(origin)
            self.window.status.setText(f"已移除 {result['removed']} 条{record_type}，文件保留在磁盘")
        self.window.run_job(title,apply,done)

    def recapture(self):
        f = self.selected_video_file()
        if not f:
            return
        second, ok = QInputDialog.getDouble(self, '选择封面画面', '截取时间（秒）', min(f['duration'] * .15, 300), 0, max(0, f['duration'] - .1), 1)
        if ok:
            def generate(lib, progress):
                target = lib.directory / 'cache' / (f['digest'] + '.jpg')
                thumbnail(f['path'], target, f['duration'], second)
                with lib.db:
                    lib.db.execute('UPDATE works SET thumbnail=? WHERE id=?', (str(target), self.work_id))
                    selected=lib.setting(f'artwork_{self.work_id}',{})
                    selected['thumbnail']=str(target)
                    lib.db.execute('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)',
                                   (f'artwork_{self.work_id}',json.dumps(selected,ensure_ascii=False)))
                return str(target)
            from .images import image_cache
            self.window.run_job('重新截取封面',generate,image_cache().invalidate_path,resource='interactive')
            self.accept()


class MainWindow(QMainWindow):
    shutdownFinished=Signal()
    # Production browsing always runs on a worker. GUI regression fixtures may
    # opt into deterministic small-catalog rendering without changing workers.
    synchronous_small_catalog = False
    def __init__(self, directory=None, desktop_client=None):
        super().__init__()
        self.desktop_client=desktop_client
        self.deleting_files=frozenset()
        self.library = Library(directory,timeout=.15)
        from .task_journal import TaskJournal,TaskBudget
        self.task_journal=TaskJournal(self.library.directory)
        self.task_budget=desktop_client.task_budget if desktop_client is not None else TaskBudget(self.library.setting('background_concurrency',1))
        self.lan_server = desktop_client.lan_server if desktop_client is not None else None
        self.setWindowTitle('Lumen · 私人光影库')
        self.resize(1400, 900)
        self.setMinimumSize(1024, 640)
        self.setStyleSheet(STYLE)
        self.setAcceptDrops(True)
        self._auxiliary_jobs=set()
        self.jobs = []
        self.job_queue=[];self.jobs_paused=bool(self.task_budget.paused) if desktop_client is not None else False;self._job_resources={};self._job_functions={}
        self._closing = False
        self._browse_job=None;self._browse_pending=None;self._browse_epoch=0
        self._append_job = None
        self.section, self.subtab = 'home', 0
        self.filters = {}
        self.media_library_id=None
        self.current_items = []
        self.display_count = 0
        self.random_active = False
        self.navigation_history=[];self._restore_browse_state=None
        self.window_pages = QStackedWidget()
        self.setCentralWidget(self.window_pages)
        self.root = QWidget()
        self.root.setObjectName('root')
        self.window_pages.addWidget(self.root)
        self.player = Player(self.library, self.window_pages, embedded=True)
        self.playback_windows=set()
        self.window_pages.addWidget(self.player)
        self.player.opening.connect(self.show_playback_page)
        self.player.closed.connect(self.restore_library_page)
        self.player.queueNext.connect(lambda: self.step_playback(1))
        self.player.queuePrevious.connect(lambda: self.step_playback(-1))
        self.player.refreshed.connect(self.playback_refreshed)
        self.player.bookmarksChanged.connect(lambda:self.detail_page.refresh_bookmarks() if self.detail_page else None)
        from .remote import DesktopRemote
        self.remote=DesktopRemote(self)
        root = QVBoxLayout(self.root)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName('header')
        header.setFixedHeight(theme_tokens.HEADER_HEIGHT)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(theme_tokens.HEADER_LEFT_INSET, 0, theme_tokens.SPACE_24, 0)
        header_layout.setSpacing(theme_tokens.SPACE_12)
        self.drawer = Sidebar()
        menu_button = ActionButton('展开或折叠侧栏', 'menu', self.toggle_sidebar).icon_only()
        menu_button.setObjectName('sidebarToggle')
        brand_row = QHBoxLayout()
        brand_row.setSpacing(theme_tokens.NAV_TEXT_START - theme_tokens.HEADER_LEFT_INSET - theme_tokens.CONTROL_HEIGHT)
        brand_row.addWidget(menu_button)
        brand_row.addWidget(label('Lumen', 'brand'))
        header_layout.addLayout(brand_row)
        self.navigation_back=ActionButton('返回上一页','back',self.back_navigation).icon_only()
        self.navigation_back.hide();header_layout.addWidget(self.navigation_back)
        header_layout.addStretch()
        self.header_search = HeaderSearch(self.search_all)
        self.search = self.header_search.field
        self.search_shortcut = QShortcut(QKeySequence('Ctrl+K'), self.root, activated=self.header_search.focus_search)
        header_layout.addWidget(self.header_search, 2)
        for title,caption,symbol,callback in [('电脑播放队列','队列','playlist',self.show_queue),('任务中心','任务','tasks',self.show_tasks)]:
            control=ActionButton(title,symbol,callback);control.setText(caption);control.setToolTip(title);header_layout.addWidget(control)
        header_layout.addWidget(ActionButton('设置','settings',self.settings).icon_only())
        root.addWidget(header)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)
        self.nav_buttons = self.drawer.buttons
        nav_item = self.drawer.add_entry
        nav_item('home','首页','home',lambda:self.navigate('home'))
        self.drawer.add_group('媒体库')
        kind_icons = dict(movie='movie', series='series', vr='vr', fans='fans', other='video')
        for key, title in KINDS.items():
            nav_item(key,title,kind_icons[key],lambda checked=False,key=key:self.navigate(key))
        self.drawer.add_drop_section()
        nav_item('actors','女演员','people',self.open_actresses)
        nav_item('discover','影片发现','compass',lambda:self.navigate('discover'))
        self.drawer.add_group('我的')
        nav_item('favorites','收藏','heart',self.open_favorites)
        nav_item('watchlist','想看','bookmark',self.open_watchlist)
        nav_item('lists','智能片单','playlist',self.load_list)
        nav_item('stats','历史与统计','stats',lambda:self.navigate('stats'))
        self.drawer.navigation.addStretch()
        self.drawer.add_group('管理')
        nav_item('libraryManager','媒体库管理','library',lambda:self.media_management('libraries'),selectable=False)
        nav_item('mediaManager','媒体管理','folder',self.media_management,selectable=False)
        nav_item('taskManager','任务中心','tasks',self.show_tasks,selectable=False)
        body.addWidget(self.drawer)
        self.pages = QStackedWidget()
        self.browse_page = QWidget()
        self.browse_page.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.pages.addWidget(self.browse_page)
        self.detail_page = None
        self.details_scroll = None
        body.addWidget(self.pages, 1)
        main = QVBoxLayout(self.browse_page)
        self.browse_layout = main
        main.setContentsMargins(theme_tokens.SPACE_24, theme_tokens.SPACE_16,
                               theme_tokens.SPACE_24, theme_tokens.SPACE_12)
        main.setSpacing(10)
        tools_row = QHBoxLayout()
        self.browse_tools = tools_row
        self.import_control = ActionButton('添加媒体','plus',self.import_dialog)
        self.filter_control = ActionButton('筛选','filter',self.filter_dialog)
        self.heading = ElidedLabel();self.heading.setObjectName('heading');self.heading.setFixedHeight(44)
        tools_row.addWidget(self.heading,1)
        self.media_library_selector=QComboBox();self.media_library_selector.setObjectName('mediaLibrarySelector');self.media_library_selector.setMaximumWidth(260);self.media_library_selector.setAccessibleName('选择媒体库')
        self.refresh_media_libraries();self.media_library_selector.currentIndexChanged.connect(lambda:self.select_media_library())
        tools_row.addWidget(self.media_library_selector)
        tools_row.addStretch()
        tools_row.addWidget(self.filter_control)
        tools_row.addWidget(ActionButton('媒体目录','folder',self.library_tools))
        tools_row.addWidget(self.import_control)
        main.addLayout(tools_row)
        self.subtitle = label('', 'subtitle')
        main.addWidget(self.subtitle)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.currentChanged.connect(self.tab_changed)
        main.addWidget(self.tabs)
        self.filter_chips=QWidget();self.filter_flow=FlowLayout(self.filter_chips);main.addWidget(self.filter_chips)
        from .home import HomePage
        self.home_page = HomePage(self)
        self.home_page.hide()
        self.toolbar = CatalogToolbar()
        self.view_mode = ViewMode(self.library.setting('view_mode', 'poster'))
        self.view_mode.currentIndexChanged.connect(self.change_view_mode)
        self.toolbar.addWidget(self.view_mode)
        self.catalog_sort=QComboBox()
        self.catalog_sort.setAccessibleName('排序字段')
        for text,key in [('入库时间','added'),('名称','title'),('上映 / 首播日期','year'),('个人评分','rating'),('时长','duration')]:self.catalog_sort.addItem(text,key)
        self.catalog_sort.setCurrentIndex(max(0,self.catalog_sort.findData(self.library.setting('catalog_sort','added'))))
        self.catalog_sort.currentIndexChanged.connect(self.change_catalog_sort);self.toolbar.addWidget(self.catalog_sort)
        self.catalog_direction=QPushButton()
        self.catalog_direction.clicked.connect(self.flip_catalog_sort);self.toolbar.addWidget(self.catalog_direction)
        self.catalog_size = QSlider(Qt.Orientation.Horizontal)
        self.catalog_size.setAccessibleName('卡片显示大小')
        self.catalog_size.setFixedSize(theme_tokens.CATALOG_SIZE_WIDTH, theme_tokens.CONTROL_HEIGHT)
        self.catalog_size.setTracking(False)
        self.catalog_size.valueChanged.connect(self.change_catalog_size)
        self.catalog_size_control = QWidget()
        size_row = QHBoxLayout(self.catalog_size_control)
        size_row.setContentsMargins(0, 0, 0, 0)
        size_row.setSpacing(theme_tokens.SPACE_8)
        size_row.addWidget(label('大小', 'subtitle'))
        size_row.addWidget(self.catalog_size)
        self.toolbar.addWidget(self.catalog_size_control)
        self.catalog_filter = ActionButton('筛选', 'filter', self.filter_dialog)
        self.toolbar.add_action(self.catalog_filter)
        self.batch_select=QPushButton('多选');self.batch_select.setCheckable(True);self.batch_select.toggled.connect(self.select_catalog_mode);self.toolbar.add_action(self.batch_select)
        self.shuffle_action = ActionButton('随机播放', 'shuffle', self.shuffle)
        self.ordered_action = ActionButton('顺序播放', 'play', lambda: self.shuffle(ordered=True))
        self.toolbar.add_action(self.ordered_action)
        self.toolbar.add_action(self.shuffle_action)
        self.discover_refresh = ActionButton('刷新新片', 'refresh', self.discover)
        self.toolbar.add_action(self.discover_refresh)
        self.list_more = ActionButton('更多', 'more')
        self.list_menu = QMenu(self.list_more)
        self.list_more.setMenu(self.list_menu)
        self.organize_actresses = self.list_menu.addAction('整理文件 · 女演员 / 番号…', self.organize_by_actress)
        self.mobile_video_action = self.list_menu.addAction('8K 转手机 4K 副本…', self.mobile_video_dialog)
        self.list_menu.addAction('打开智能片单…', self.load_list)
        self.list_menu.addAction('保存当前筛选为片单…', self.save_list)
        self.list_menu.addSeparator()
        self.artwork_size_action = self.list_menu.addAction('全局显示大小…', self.choose_artwork_sizes)
        from .catalog_ui import batch_menu,relocate
        self.batch_action=button('批量操作',lambda:batch_menu(self))
        self.relocate_action=self.list_menu.addAction('修复当前分类路径…',lambda:relocate(self))
        self.actor_min = QComboBox()
        for n in [0,1,3,5,10]:
            self.actor_min.addItem(f'至少 {n} 部已评分', n)
        self.actor_min.currentIndexChanged.connect(self.refresh)
        self.toolbar.addWidget(self.actor_min)
        self.actor_sort = QComboBox()
        for text, key in [('个人均分', 'average'),('影片数量','count'),('已评分数量','rated'),('姓名','name')]:
            self.actor_sort.addItem(text, key)
        self.actor_sort.currentIndexChanged.connect(self.refresh)
        self.toolbar.addWidget(self.actor_sort)
        self.actor_photo_action=button('刮削演员头像…',self.scrape_actor_photo)
        self.toolbar.addWidget(self.actor_photo_action)
        self.actor_batch_action=button('批量获取头像…',self.batch_actor_photos)
        self.toolbar.addWidget(self.actor_batch_action)
        self.toolbar.add_action(self.list_more)
        self.source_filter = QComboBox()
        self.category_filter = QComboBox()
        self.category_filter.addItem('全部分类', '')
        from .discovery_ui import DiscoveryPanel
        self.discovery_panel=DiscoveryPanel(self)
        main.addWidget(self.discovery_panel)
        main.addLayout(self.toolbar)
        self.batch_bar=QWidget();batch_layout=FlowLayout(self.batch_bar,spacing=theme_tokens.SPACE_8)
        self.batch_count=label('已选 0 部','selectionCount');batch_layout.addWidget(self.batch_count);batch_layout.addWidget(self.batch_action)
        self.batch_export=button('导出选中影片 NFO…',self.export_selected_nfo);batch_layout.addWidget(self.batch_export)
        batch_layout.addWidget(button('退出多选',lambda:self.batch_select.setChecked(False)))
        self.batch_bar.hide();main.addWidget(self.batch_bar)
        main.addWidget(self.home_page, 1)
        from .other_videos_ui import OtherVideosPage
        self.other_videos = OtherVideosPage(self)
        self.other_videos.hide()
        main.addWidget(self.other_videos, 1)
        self.splitter = QSplitter()
        from .discovery_download_ui import DiscoveryDownloads
        self.discovery_downloads = DiscoveryDownloads(self)
        self.cards = CatalogPosters(self.play_work)
        self.cards.batchRequested.connect(lambda: self.batch_select.setChecked(True) if self.batch_select.isVisible() else None)
        self.cards.downloadRequested.connect(self.discovery_downloads.start)
        self.cards.favoriteRequested.connect(self.toggle_favorite)
        self.cards.actorPortraitDropped.connect(self.replace_actor_portrait)
        self.cards.watchlistRequested.connect(lambda work_id:self.toggle_card_personal(work_id,'watchlist'))
        self.cards.setObjectName('posters')
        self.cards.setViewMode(QListWidget.ViewMode.IconMode)
        self.cards.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.cards.setMovement(QListWidget.Movement.Static)
        self.cards.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.cards.setMouseTracking(True)
        self.cards.setUniformItemSizes(True)
        self.cards.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.cards.setItemDelegate(PosterDelegate(self.cards))
        self.cards.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.cards.itemClicked.connect(self.open_item)
        self.cards.itemSelectionChanged.connect(self.update_batch_actions)
        self.cards.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.cards.customContextMenuRequested.connect(self.card_menu)
        self.cards.verticalScrollBar().valueChanged.connect(self.load_more)
        from .discovery_images import DiscoveryImages
        self.discovery_images=DiscoveryImages(self)
        self.splitter.addWidget(self.cards)
        from .discovery_widgets import DiscoveryPreview
        self.discovery_preview=DiscoveryPreview(self)
        self.splitter.addWidget(self.discovery_preview)
        self.discovery_preview.hide()
        main.addWidget(self.splitter, 1)
        self.stats_scroll = QScrollArea()
        self.stats_scroll.setWidgetResizable(True)
        self.stats_widget = QWidget()
        self.stats_layout = QVBoxLayout(self.stats_widget)
        self.stats_layout.setContentsMargins(theme_tokens.SPACE_8, theme_tokens.SPACE_12, theme_tokens.SPACE_8, theme_tokens.SPACE_24)
        self.stats_layout.setSpacing(theme_tokens.SPACE_12)
        self.stats_scroll.setWidget(self.stats_widget)
        main.addWidget(self.stats_scroll, 1)
        self.catalog_state = CatalogState()
        self.catalog_state.hide()
        main.addWidget(self.catalog_state, 1)
        self.status_row = QHBoxLayout()
        self.status_row.setContentsMargins(self.drawer.width() + theme_tokens.SPACE_24,
                                           0, theme_tokens.SPACE_24, 0)
        self.status_row.setSpacing(theme_tokens.SPACE_12)
        self.task_summary = label('就绪', 'subtitle')
        self.status_row.addWidget(self.task_summary)
        self.job_area = QWidget()
        self.job_area.hide()
        job_row = QHBoxLayout(self.job_area)
        job_row.setContentsMargins(0, 0, 0, 0)
        job_row.setSpacing(theme_tokens.SPACE_8)
        self.job_progress = QProgressBar()
        self.job_progress.setObjectName('statusProgress')
        self.job_progress.setFixedSize(theme_tokens.TASK_PROGRESS_WIDTH, theme_tokens.SPACE_4)
        self.job_progress.setTextVisible(False)
        self.job_progress.setAccessibleName('后台任务进度')
        job_row.addWidget(self.job_progress, 0, Qt.AlignmentFlag.AlignVCenter)
        self.cancel_job = button('停止处理队列', self.stop_jobs)
        self.cancel_job.setObjectName('statusStop')
        self.cancel_job.setFixedHeight(theme_tokens.SPACE_24)
        job_row.addWidget(self.cancel_job)
        self.status_row.addWidget(self.job_area)
        self.status = ElidedLabel()
        self.status.setObjectName('subtitle')
        self.status_row.addWidget(self.status, 1)
        root.addLayout(self.status_row)
        QShortcut(QKeySequence('Ctrl+,'), self.root, activated=self.settings)
        QShortcut(QKeySequence('F5'), self.root, activated=self.refresh)
        QShortcut(QKeySequence('Esc'), self.browse_page, activated=lambda: self.batch_select.setChecked(False))
        self.navigate('home')
        self.browse_page.setFocus(Qt.FocusReason.OtherFocusReason)
        config = self.library.setting('lan', {})
        if desktop_client is None and config.get('enabled'):
            try:
                self.apply_lan(True, config.get('port',8097))
            except Exception as exc:
                self.status.setText('局域网服务未启动：' + str(exc))
        self.scheduler = QTimer(self)
        self.scheduler.setInterval(60_000)
        self.scheduler.timeout.connect(self.schedule_discovery)
        self.scheduler.start()
        self.media_scheduler = QTimer(self)
        self.media_scheduler.setInterval(1500)
        self.media_scheduler.timeout.connect(self.schedule_media)
        self.media_scheduler.start()
        QTimer.singleShot(4000, self.schedule_discovery)
        set_tool_directory(self.library.setting('ffmpeg_directory',''))
        self._fftools_prompted=False
        QTimer.singleShot(2500,self.check_fftools)
        self.inspect_scheduler=QTimer(self)
        self.inspect_scheduler.setInterval(30*60_000)
        self.inspect_scheduler.timeout.connect(self.schedule_inspect)
        self.inspect_scheduler.start()
        QTimer.singleShot(600_000,self.schedule_inspect)
        self.resource_scheduler=QTimer(self);self.resource_scheduler.setInterval(500);self.resource_scheduler.timeout.connect(self.sync_playback_budget);self.resource_scheduler.start()
        self.watch_scheduler=QTimer(self);self.watch_scheduler.setInterval(10000);self.watch_scheduler.timeout.connect(self.schedule_watched);self.watch_scheduler.start()
        if desktop_client is None:
            with self.library.db:
                self.library.db.execute("UPDATE tasks SET status='cancelled',error='应用重启，未完成任务可重试' WHERE kind IN ('background','download','download-library','match') AND status IN ('running','paused','queued','importing')")

    def refresh_media_libraries(self):
        from .media_libraries import list_libraries
        selected=self.media_library_id;combo=self.media_library_selector
        combo.blockSignals(True);combo.clear();combo.addItem('全部媒体库',None)
        combo.addItem('自带媒体库', BUILTIN_SCOPE)
        items = list_libraries(self.library)
        self.drawer.set_drop_libraries(items)
        for item in items:combo.addItem(item['name']+' · '+str(item['count'])+' 部',item['id'])
        index=combo.findData(selected);combo.setCurrentIndex(max(0,index));combo.blockSignals(False)
        if index<0:self.media_library_id=None

    def select_media_library(self):
        identifier=self.media_library_selector.currentData()
        if identifier is None:self.navigate('home')
        elif identifier == BUILTIN_SCOPE:self.navigate(self.section if self.section in KINDS else 'movie')
        else:self.open_media_library(identifier)

    def open_media_library(self,identifier):
        from .media_libraries import get
        item=get(self.library,identifier);self.navigate(item['kind'])
        self.media_library_id=identifier;self.heading.setText(item['name'])
        self.media_library_selector.blockSignals(True);self.media_library_selector.setCurrentIndex(self.media_library_selector.findData(identifier));self.media_library_selector.blockSignals(False);self.refresh()

    def media_management(self,section=None):
        from .media_management_ui import show_media_management
        return show_media_management(self,section if isinstance(section,str) else None)

    def library_tools(self):
        from .media_libraries import list_libraries
        return self.media_management('libraries' if list_libraries(self.library) else 'directories')

    def numbered_sources(self):
        from .numbered_sources_ui import show_numbered_providers
        return show_numbered_providers(self)

    def metadata_health(self):
        from .metadata_health_ui import show_metadata_health
        return show_metadata_health(self)

    def duplicate_versions(self):
        from .versions_ui import show_duplicates
        return show_duplicates(self)

    def compare_versions(self,work_ids):
        from .versions_ui import show_versions
        return show_versions(self,work_ids)

    def export_nfo(self,work_ids=None):
        from .nfo_export_ui import export_dialog
        if not isinstance(work_ids,list):
            if self.detail_page is not None:
                QMessageBox.information(self,'导出范围','请在影片详情的“资料与图片”中导出当前影片，或返回列表选择影片。');return
            selected=[item.data(Qt.ItemDataRole.UserRole) for item in self.cards.selectedItems()]
            records=selected if self.batch_select.isChecked() and selected else self.current_items
            work_ids=[item['id'] for item in records if item.get('kind') in {'movie','series','vr'}]
        if not work_ids:
            QMessageBox.information(self,'导出资料','请先进入影片列表或选择需要导出的影片。');return
        return export_dialog(self,work_ids)

    def playback_refreshed(self):
        self.refresh()
        if self.detail_page:self.detail_page.sync_personal();self.detail_page.refresh_bookmarks()

    def schedule_watched(self):
        if self.jobs or self.job_queue or self.jobs_paused or self._closing or self.task_budget.playback:return
        if not any(row.get('enabled', True) for row in self.library.setting('watched_folders', [])) and not self.library.db.execute("SELECT 1 FROM tasks WHERE kind='ingest' AND status IN ('queued','running','retry') LIMIT 1").fetchone():return
        from .media_tools import watch_folders
        def ingest(lib, progress):
            from .ingestion import process_pending
            watched = watch_folders(lib, progress, cancelled=progress.cancelled)
            watched['automation'] = process_pending(lib, progress, progress.cancelled)
            return watched
        self.run_job('目录监控与自动入库', ingest, quiet=True, background=True)

    def pause_jobs(self,paused):
        self.jobs_paused=paused
        self.task_budget.set_paused(paused)
        if self.lan_server:self.lan_server.downloads.pause(paused)
        for job in self.jobs:
            if job.resource == 'interactive':continue
            job.paused.set() if paused else job.paused.clear()
            identifier=getattr(job,'task_identifier',None)
            row=self.library.db.execute('SELECT payload FROM tasks WHERE id=?',(identifier,)).fetchone() if identifier else None
            if row:
                state = 'paused' if paused else 'queued' if job.waiting_for_slot else 'running'
                self.task_journal.record(identifier,'background',state,json.loads(row['payload']))
        if not paused:self.start_queued_jobs()
        self.update_job_status()

    def sync_playback_budget(self):
        if self._closing:return
        playing=any(player.is_open() and player.file is not None and player.media.playbackState()==QMediaPlayer.PlaybackState.PlayingState
                    for player in self.playback_players())
        if self.lan_server:
            now=self.lan_server.clock()
            playing=playing or any(state.get('playing') and now-state['time']<5 for state in tuple(self.lan_server.sessions.values()))
        # A long encode must not occupy the only available slot ahead of a manual job.
        foreground = any(not automatic and lane != 'interactive'
                         for lane, automatic in self._job_resources.values())
        for job in self.jobs:
            if getattr(job.function,'dedupe',None)=='mobile-4k':
                if foreground:job.yield_to_user.set()
                else:job.yield_to_user.clear()
        changed=self.task_budget.playback!=bool(playing)
        self.task_budget.set_playback(playing)
        if changed or self.job_queue:self.start_queued_jobs()
        self.update_job_status()

    def update_job_status(self):
        if hasattr(self, 'discovery_downloads'):
            self.discovery_downloads.update_status()
        active = [job for job in self.jobs
                  if not job.waiting_for_slot and not job.paused.is_set() and not (job.background and self.task_budget.playback)]
        count = 0 if self.jobs_paused else self.task_budget.active
        count += sum(job.resource == 'interactive' for job in active)
        pending = len(self.jobs) + len(self.job_queue)
        if count:
            summary = f'{count} 个任务进行中'
            measures = [job.ui_progress for job in active if job.ui_progress is not None]
            if len(measures) == count:
                progress = round(sum(measures) / count * 100)
                self.job_progress.setRange(0, 100)
                self.job_progress.setValue(progress)
                self.job_progress.setToolTip(f'{summary} · {progress}%')
            else:
                self.job_progress.setRange(0, 0)
                self.job_progress.setToolTip(summary)
        elif pending:
            summary = f'{pending} 个任务' + ('已暂停' if self.jobs_paused else '等待中')
        else:
            summary = '就绪'
        if self.task_summary.text() != summary:
            self.task_summary.setText(summary)
        self.job_progress.setVisible(bool(count))
        self.cancel_job.setVisible(bool(pending))
        self.job_area.setVisible(bool(count or pending))

    def job_capacity_used(self):
        return sum(not job.parked and job.resource != 'interactive' and not (getattr(job,'background',False) and self.task_budget.playback) for job in self.jobs)

    def lane_available(self, resource):
        # Do not fill GUI slots with workers blocked on the same disk/CPU lane.
        # The shared budget remains authoritative across processes.
        if resource is None:
            return True
        used = sum(job.resource == resource for job in self.jobs
                   if not job.parked and not (job.background and self.task_budget.playback))
        from .task_journal import lane_limit
        return used < lane_limit(resource)

    def can_start_job(self, resource, background):
        if resource == 'interactive':
            return self.lane_available(resource)
        return (not self.jobs_paused and not (background and self.task_budget.playback)
                and self.job_capacity_used() < self.task_budget.limit and self.lane_available(resource))

    def start_queued_jobs(self):
        if self._closing:return
        def priority(queued):
            lane,automatic=self._job_resources.get(queued[3],('disk',False))
            return 0 if lane=='interactive' else 3 if automatic else 1 if queued[0]=='删除本地文件' else 2
        self.job_queue.sort(key=priority)
        while self.job_queue:
            for index, queued in enumerate(self.job_queue):
                resource, background = self._job_resources.get(queued[3], ('disk', False))
                if self.can_start_job(resource, background):
                    break
            else:
                return
            title,function,callback,identifier,quiet=self.job_queue.pop(index)
            self.run_job(title,function,callback,_identifier=identifier,quiet=quiet,resource=resource,background=background)

    def schedule_media(self):
        if self.jobs or self.job_queue or self.jobs_paused or self._closing or self.task_budget.playback:
            return
        pending = self.library.db.execute('SELECT COUNT(*) FROM import_cache WHERE pending IN (1,2)').fetchone()[0]
        if pending:
            self.run_job(f'后台补充媒体信息 · 剩余 {pending} 个', lambda lib, progress: lib.enrich_pending(progress, cancelled=progress.cancelled), self.media_enrich_done, resource='cpu', background=True)

    def media_enrich_done(self, result):
        if isinstance(result, dict) and result.get('needs_ffmpeg'):
            self.status.setText('缺少 FFmpeg 组件：读取时长与缩略图已暂停；可在设置中配置目录或联网下载')
            self.schedule_fftools(force=True)

    def schedule_inspect(self):
        """One rotating batch per opportunity, at most every two hours; always yields to real work."""
        if self._closing or self.jobs or self.job_queue or self.jobs_paused:
            return
        state = self.library.setting('inspection', {})
        if state.get('last') and time.time() - state['last'] < 2 * 3600:
            return
        def run(lib, progress):
            return lib.inspect_batch(progress=progress, cancelled=progress.cancelled)
        def done(result):
            if not isinstance(result, dict) or result.get('cancelled'):return
            if result.get('missing') or result.get('imported') or result.get('renamed') or result.get('errors'):
                self.status.setText(f"媒体库巡检：缺失 {result['missing']} · 恢复重命名 {result['renamed']} · "
                                    f"新增 {result['imported']} · 失败 {result['errors']}；缺失详情见任务页")
        self.run_job('媒体库巡检（分批后台）', run, done, quiet=True, _identifier=INSPECT_JOB, background=True)

    def check_fftools(self):
        if self._closing or self._fftools_prompted or os.environ.get('LUMEN_SMOKE'):
            return
        from . import fftools
        if not fftools.needed():
            return
        self._fftools_prompted=True
        missing='、'.join(fftools.missing_tools())
        dialog=QDialog(self);dialog.setWindowTitle('FFmpeg 组件')
        layout=QVBoxLayout(dialog)
        message=label(f'未检测到 {missing}。读取时长和生成缩略图需要它们，视频播放不受影响。\n可以使用本机已有的 FFmpeg（选择其所在目录），或联网自动下载一次（约 110MB）。')
        message.setWordWrap(True);layout.addWidget(message)
        row=QHBoxLayout()
        row.addWidget(button('配置已有 FFmpeg 目录…',lambda:self.configure_fftools(dialog)))
        row.addWidget(button('联网自动下载',lambda:self.start_fftools_download(dialog)))
        row.addStretch();row.addWidget(button('暂不',dialog.accept))
        layout.addLayout(row)
        dialog.exec();dialog.deleteLater()

    def configure_fftools(self, parent=None):
        from .dialogs import existing_directory
        from . import fftools
        directory=existing_directory(self,'选择包含 ffmpeg.exe 和 ffprobe.exe 的目录')
        if not directory:
            return
        folder=Path(directory)
        missing=[name+'.exe' for name in fftools.TOOLS if not (folder/name).is_file()]
        if missing:
            QMessageBox.warning(self,'FFmpeg 目录','所选目录缺少：'+', '.join(missing));return
        self.library.set_setting('ffmpeg_directory',str(folder))
        set_tool_directory(str(folder))
        self.status.setText('FFmpeg 组件已就绪：'+str(folder))
        if parent is not None:parent.accept()

    def start_fftools_download(self, parent=None):
        if parent is not None:parent.accept()
        self.schedule_fftools(force=True)

    def schedule_fftools(self, force=False):
        if self._closing or self.jobs_paused:
            return
        from . import fftools
        if not fftools.needed():
            return
        busy=any(getattr(job,'task_identifier',None)==FFTOOLS_JOB for job in self.jobs) or any(queued[3]==FFTOOLS_JOB for queued in self.job_queue)
        if busy:
            return
        if (self.jobs or self.job_queue) and not force:
            QTimer.singleShot(60000,self.schedule_fftools)
            return
        def fetch(lib, progress):
            try:
                return fftools.ensure(progress, progress.cancelled, lib.setting('proxy') or None)
            except ImportCancelled:
                raise
            except Exception as error:
                return {'failed':str(error)}
        def done(result):
            if isinstance(result,dict) and result.get('failed'):
                self.status.setText('FFmpeg 组件未能下载：'+result['failed']+'；可在设置中配置本机 FFmpeg 目录')
            elif isinstance(result,dict) and result.get('ffmpeg'):
                self.status.setText('FFmpeg 组件已就绪：'+result['ffmpeg'])
        self.run_job('下载 FFmpeg 组件（仅一次）',fetch,done,_identifier=FFTOOLS_JOB,resource='download')

    def open_favorites(self):
        self.navigate('home');self.tabs.setCurrentIndex(2);self.filters={'favorite':True};self.heading.setText('收藏');self.refresh();self.set_nav_selection('favorites')

    def open_watchlist(self):
        self.navigate('home');self.tabs.setCurrentIndex(3);self.heading.setText('想看');self.set_nav_selection('watchlist')

    def open_actresses(self):
        self.navigate('movie');self.tabs.setCurrentIndex(1);self.heading.setText('女演员');self.set_nav_selection('actors')

    def toggle_sidebar(self):
        self.drawer.toggle()
        self.status_row.setContentsMargins(self.drawer.width()+theme_tokens.SPACE_24,0,theme_tokens.SPACE_24,0)

    def open_home_shelf(self, title, index=2, kind=None):
        self._remember_navigation()
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(index)
        self.tabs.blockSignals(False)
        self.subtab = index
        self.filters = {'kinds': [kind]} if kind else {}
        self.search.clear()
        if index == 2:
            self.filters.update(sort='added', descending=True)
        self.heading.setText(title)
        self.refresh()

    def set_nav_selection(self,key):
        for name,control in self.nav_buttons.items():control.setChecked(name==key)

    def navigate(self, section, preserve_history=False):
        self._close_details()
        if not preserve_history:self.navigation_history.clear();self._restore_browse_state=None
        self.navigation_back.setVisible(bool(self.navigation_history))
        if self.batch_select.isChecked():self.batch_select.setChecked(False)
        self.discovery_preview.hide()
        self.section, self.subtab = section, 0
        self.other_videos.reset()
        self.media_library_id = BUILTIN_SCOPE if section in KINDS else None
        self.media_library_selector.blockSignals(True)
        self.media_library_selector.setCurrentIndex(self.media_library_selector.findData(self.media_library_id))
        self.media_library_selector.blockSignals(False)
        self.filters = {}
        self.search.clear()
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        titles = {'home':['媒体总览','继续观看','最近入库','想看'], 'movie':['影片海报墙','女演员墙'], 'series':['剧集海报墙'],
                  'recommend':['为我推荐'], 'vr':['VR影片海报墙'], 'fans':['作者文件夹'], 'other':['混合浏览','全部视频'], 'discover':['全部发现','网站最新收录','想看清单','新发布','高分','为我推荐'], 'stats':['数据概览','日趋势','周趋势','月趋势','年度报告','影片偏好','评分分布','观看历史']}
        for text in titles[section]:
            self.tabs.addTab(text)
        self.tabs.blockSignals(False)
        self.heading.setText({'home':'首页','recommend':'为我推荐','movie':'电影','series':'电视剧','vr':'VR电影','fans':'Fans','other':'其他视频','discover':'影片发现','stats':'观影统计'}[section])
        self.set_nav_selection('home' if section=='recommend' else section)
        if section == 'discover':
            self.discovery_panel.reload_sources()
            self.discovery_panel.reset_view()
        else:
            self.discovery_panel.feeds.invalidate()
            self.discovery_panel.token+=1
        self.discovery_panel.setVisible(section=='discover')
        self.refresh()

    def tab_changed(self, index):
        self.subtab = max(index, 0)
        if self.section == 'other':
            self.other_videos.reset()
        if self.section=='discover':
            self.discovery_preview.hide()
            self.discovery_panel.feeds.invalidate()
            if self.discovery_panel.online_results():
                self.filters.pop('ids',None)
                self.discovery_panel.reset_view()
                self.search.clear()
            self.discovery_panel.token+=1
        if self.section=='discover' and index in (1,3,4):
            self.discovery_panel.sort.blockSignals(True);self.discovery_panel.sort.setCurrentIndex(self.discovery_panel.sort.findData({1:'site_added',3:'year',4:'community_rating'}[index]));self.discovery_panel.sort.blockSignals(False)
            self.discovery_panel.descending=True;self.discovery_panel.update_direction()
            self.discovery_panel.change_sort(refresh=False)
        self.refresh()

    def effective_filters(self):
        filters = dict(self.filters)
        if self.media_library_id is not None:filters['media_library_id']=self.media_library_id
        if self.section=='discover':
            filters.setdefault('sort',self.discovery_panel.sort.currentData())
            filters.setdefault('descending',self.discovery_panel.descending)
        else:
            filters.setdefault('sort',self.library.setting('catalog_sort','added'))
            filters.setdefault('descending',self.library.setting('catalog_descending',True))
        if self.section in KINDS:
            filters.setdefault('kinds', [self.section])
        if self.section == 'home' and self.subtab == 3:
            filters['watchlist'] = True
        if self.section == 'home' and self.subtab == 1:
            filters['continue'] = True
        if self.section == 'movie' and self.subtab == 1:
            filters['female_cast'] = True
        if self.search.text().strip() and not (self.section=='discover' and self.discovery_panel.online_results()):
            filters['query'] = self.search.text().strip()
        return filters

    def change_catalog_sort(self):
        self.library.set_setting('catalog_sort',self.catalog_sort.currentData());self.filters.pop('sort',None);self.refresh()

    def flip_catalog_sort(self):
        value=not self.effective_filters().get('descending',True);self.library.set_setting('catalog_descending',value)
        self.filters.pop('descending',None);self.refresh()

    def sync_catalog_sort(self):
        effective=self.effective_filters()
        self.catalog_sort.blockSignals(True)
        self.catalog_sort.setCurrentIndex(max(0,self.catalog_sort.findData(effective.get('sort','added'))))
        self.catalog_sort.blockSignals(False)
        descending = effective.get('descending', True)
        self.catalog_direction.setText('降序' if descending else '升序')
        self.catalog_direction.setIcon(icon('arrow-down' if descending else 'arrow-up', theme_tokens.ACCENT_TEXT))
        key, minimum, maximum, default = self.catalog_size_setting()
        blocked = self.catalog_size.blockSignals(True)
        self.catalog_size.setRange(minimum, maximum)
        self.catalog_size.setValue(self.library.setting(key, default))
        self.catalog_size.blockSignals(blocked)
        self.catalog_size.setToolTip(f'卡片显示大小 · {self.catalog_size.value()} px')

    def catalog_size_setting(self):
        if self.view_mode.currentData() == 'thumbnail':
            return 'thumbnail_width', 200, 480, theme_tokens.THUMBNAIL_WIDTH
        return 'poster_width', 120, 300, theme_tokens.POSTER_WIDTH

    def change_catalog_size(self, width):
        key, _, _, _ = self.catalog_size_setting()
        self.library.set_setting(key, width)
        self.refresh()

    def select_catalog_mode(self,enabled):
        self.cards.setProperty('batchMode',enabled)
        self.cards.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if enabled else QAbstractItemView.SelectionMode.SingleSelection)
        self.cards.clearSelection();self.update_batch_actions()

    def update_batch_actions(self):
        active=self.batch_select.isChecked() and self.batch_select.isVisible()
        count=len(self.cards.selectedItems());self.batch_bar.setVisible(active)
        self.batch_count.setText(f'已选 {count} 部');self.batch_action.setEnabled(count>0);self.batch_export.setEnabled(count>0)

    def export_selected_nfo(self):
        ids=[item.data(Qt.ItemDataRole.UserRole)['id'] for item in self.cards.selectedItems() if item.data(Qt.ItemDataRole.UserRole).get('kind') in {'movie','series','vr'}]
        if ids:self.export_nfo(ids)

    def change_view_mode(self):
        self.library.set_setting('view_mode', self.view_mode.currentData())
        if self.view_mode.currentData() == 'thumbnail':
            for file in self.library.db.execute('SELECT f.id,f.digest FROM files f JOIN import_cache c ON c.file_id=f.id WHERE c.pending=0').fetchall():
                if not (self.library.directory / 'cache' / (file['digest'] + '.jpg')).exists():
                    with self.library.db:
                        self.library.db.execute('UPDATE import_cache SET pending=2 WHERE file_id=?',(file['id'],))
        self.refresh()

    def choose_artwork_sizes(self):
        dialog=QDialog(self);dialog.setWindowTitle('显示大小 · 全局');layout=QFormLayout(dialog)
        poster=QSpinBox();poster.setRange(120,300);poster.setSuffix(' px');poster.setValue(self.library.setting('poster_width',190))
        thumb=QSpinBox();thumb.setRange(200,480);thumb.setSuffix(' px');thumb.setValue(self.library.setting('thumbnail_width',280))
        layout.addRow('海报卡片宽度（2:3）',poster);layout.addRow('缩略图卡片宽度（16:9）',thumb)
        advice = label('设置卡片的基准宽度。列表会按窗口宽度重新分列，详情封面也会适应可用空间。', 'secondaryText')
        advice.setWordWrap(True)
        layout.addRow(advice)
        reset=button('恢复默认大小',lambda:(poster.setValue(190),thumb.setValue(280)));layout.addRow(reset)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('保存')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addRow(buttons)
        if dialog.exec():
            self.library.set_setting('poster_width',poster.value());self.library.set_setting('thumbnail_width',thumb.value())
            self.refresh();self.cards.doItemsLayout()
            if self.detail_page:self.reload_details(self.detail_page.work_id)
        dialog.deleteLater()

    def card_data(self, data, landscape=False, *, cover_paths=None):
        record = {key:data[key] for key in ('id','kind','title','name','year','thumbnail','photo_cache','average','count','rated','favorite','watchlist','rating','_subtitle','_resume','reasons') if key in data}
        record['_release_label'] = release_label(data)
        if 'work_ids' in data:record['work_ids']=[]
        record['files']=[{key:file[key] for key in ('id','work_id','path','digest','duration','position','completed','season','episode') if key in file} for file in data.get('files',[])]
        record['sources']=[{'rating':source.get('rating')} for source in data.get('sources',[])]
        record['_landscape'] = bool(data.get('kind')) and (landscape or self.view_mode.currentData() == 'thumbnail')
        record['_card_width']=self.library.setting('thumbnail_width' if record['_landscape'] else 'poster_width',280 if record['_landscape'] else 190)
        if data.get('kind'):
            from .artwork import card_cover_path
            orientation = record['_landscape']
            cover = (card_cover_path(self.library, data, orientation) if cover_paths is None
                     else cover_paths.get((data['id'], orientation)))
            record['_cover'] = cover
            if not orientation and data['kind'] in {'movie', 'vr'}:
                record['thumbnail'] = cover
        return record

    def refresh(self, *_, _data=None):
        if self._closing:return
        self.render_filter_chips()
        request={'section':self.section,'tab':self.subtab,'filters':self.effective_filters(),
                 'actor_min':self.actor_min.currentData(),'actor_sort':self.actor_sort.currentData(),
                 'year':getattr(self,'report_year',__import__('datetime').datetime.now().year)}
        if self.section=='discover':
            request.update(self.discovery_panel.request_fields())
            request['hide_owned']=self.discovery_panel.hide_owned.isChecked()
            request['feed_order']=bool(self.discovery_panel.feeds.state and 'sort' not in self.filters)
        if self.section=='other':
            request.update(other_folder=self.other_videos.folder_id, other_limit=self.other_videos.limit,
                           other_order=self.other_videos.sort_order())
        if _data is None:
            self._browse_epoch+=1
            self.discovery_images.refresh_visible()
            if self._restore_browse_state is not None and self._restore_browse_state.get('_epoch')!=self._browse_epoch:self._restore_browse_state=None
            if (not self.synchronous_small_catalog or self.jobs or
                self.library.db.execute('SELECT COUNT(*) FROM works').fetchone()[0]>=250 or
                self.library.db.execute('SELECT COUNT(*) FROM files').fetchone()[0]>=1000):
                if self._append_job is not None:
                    self._append_job.requestInterruption()
                restore = self._restore_browse_state or {}
                destination = (self.section, self.subtab, self.media_library_id)
                same_page = destination == getattr(self, '_catalog_destination', None)
                request['card_limit'] = max(60, self.display_count if same_page else 0, restore.get('display_count', 0))
                request['landscape'] = self.view_mode.currentData() == 'thumbnail'
                if self._browse_job is not None:
                    self._browse_job.requestInterruption()
                self._browse_pending=(self._browse_epoch,request)
                self.shuffle_action.setEnabled(False)
                self.ordered_action.setEnabled(False)
                self.subtitle.setText('正在后台读取媒体库…')
                if (self.is_catalog_page() or self.section=='other') and destination != getattr(self, '_catalog_destination', None):
                    self.splitter.hide()
                    self.home_page.hide()
                    self.other_videos.hide()
                    self.stats_scroll.hide()
                    self.subtitle.show()
                    self.catalog_state.loading(self.catalog_size_setting()[3], self.view_mode.currentData() == 'thumbnail')
                if not self.jobs:self.status.setText('正在后台读取媒体库，页面仍可操作…')
                self._start_browse_read()
                return
            self._browse_pending=None
            from .browse import load_view
            _data=load_view(self.library,request)
        updates=self.browse_page.updatesEnabled()
        self.cards.setEnabled(True);self.home_page.setEnabled(True)
        if updates:self.browse_page.setUpdatesEnabled(False)
        try:self.render_browse_data(_data)
        finally:
            if updates:self.browse_page.setUpdatesEnabled(True)
        state=self._restore_browse_state
        if state is not None:
            self._restore_browse_state=None
            epoch=self._browse_epoch
            QTimer.singleShot(0,lambda:self.cards.verticalScrollBar().setValue(state['scroll']) if not self._closing and epoch==self._browse_epoch else None)
            QTimer.singleShot(0,lambda:self.home_page.verticalScrollBar().setValue(state['home_scroll']) if not self._closing and epoch==self._browse_epoch else None)

    def is_catalog_page(self):
        return self.section not in {'stats', 'other'} and (self.section, self.subtab) != ('home', 0)

    def render_browse_data(self,_data):
        self.sync_catalog_sort()
        actresses = self.section == 'movie' and self.subtab == 1
        home=self.section=='home' and self.subtab==0
        other=self.section=='other'
        other_all=other and self.subtab==1
        discover = self.section == 'discover'
        catalog = self.is_catalog_page()
        edge = theme_tokens.SPACE_24
        self.browse_layout.setContentsMargins(edge, theme_tokens.SPACE_16,
                                              0 if home else edge, theme_tokens.SPACE_12)
        self.browse_tools.setContentsMargins(0, 0, edge + theme_tokens.HOME_SCROLLBAR_WIDTH if home else 0, 0)
        self.filter_control.setVisible(home or other)
        self.catalog_filter.setVisible(catalog)
        self.shuffle_action.setVisible(other_all or catalog and not actresses and not discover)
        self.ordered_action.setVisible(other or catalog and not actresses and not discover)
        self.view_mode.setVisible(catalog and not actresses)
        self.catalog_size_control.setVisible(catalog and not actresses)
        self.artwork_size_action.setVisible(not actresses and not other)
        self.mobile_video_action.setVisible(self.section in KINDS and not actresses)
        self.organize_actresses.setVisible(self.section in {'movie','vr'} and not actresses)
        self.list_more.setVisible(other_all or catalog and not actresses)
        self.discover_refresh.setVisible(discover)
        self.tabs.setVisible(self.section!='home' and self.tabs.count()>1)
        for control in (self.catalog_sort, self.catalog_direction):
            control.setVisible(catalog and not actresses and not discover and self.section != 'recommend')
        self.batch_select.setVisible(catalog and not actresses and not discover)
        self.update_batch_actions()
        self.relocate_action.setVisible(self.section in KINDS)
        self.actor_min.setVisible(actresses)
        self.actor_sort.setVisible(actresses)
        self.actor_photo_action.setVisible(actresses)
        self.actor_batch_action.setVisible(actresses)
        self.cards.setProperty('actorPortraitDrop',actresses)
        self.cards.setAcceptDrops(True);self.cards.viewport().setAcceptDrops(True)
        self.source_filter.setVisible(discover)
        self.category_filter.setVisible(discover)
        self.discovery_panel.setVisible(discover)
        self.stats_scroll.setVisible(self.section == 'stats')
        self.home_page.setVisible(home)
        self.other_videos.setVisible(other)
        self.subtitle.setVisible(not home)
        self.catalog_state.hide()
        if not catalog:
            self._catalog_destination = None
        if home:
            self.splitter.hide()
            self.home_page.refresh(_data['home'], _data['recommendations'], _data.get('media_libraries'),
                                   _data.get('home_artwork'))
            self.current_items = _data['recommendations']
            return
        if self.section == 'stats':
            self.splitter.hide()
            self.render_stats(_data['stats'],_data.get('report'),_data.get('history'))
            return
        self._catalog_destination = (self.section, self.subtab, self.media_library_id)
        if other:
            self.splitter.hide()
            page = _data['other_videos']
            self.other_videos.render(page)
            self.current_items = []
            self.shuffle_action.setEnabled(other_all and bool(page['total']))
            self.ordered_action.setEnabled(any(page.get('play_order', [])))
            if page['mode'] == 'mixed' and page['folder_count']:
                count = f"{page['folder_count']} 个文件夹"
                if page['video_count']:
                    count += f" · {page['video_count']} 个视频"
            else:
                count = f"{page['total']} 个视频"
            self.subtitle.setText(count)
            self.subtitle.setToolTip('')
            return
        if actresses:
            items = _data['items']
            for a in items:
                average = f"{a['average']:.1f} 分" if a['average'] is not None else '暂无个人评分'
                a['_subtitle'] = f"{average} · {a['count']} 部 / 已评分 {a['rated']}"
        elif self.section == 'home' and self.subtab == 0:
            items = self.library.recommendations()
        elif self.section == 'discover':
            items = _data['items']
            self.discovery_panel.set_facets(_data.get('facets',{}))
            if getattr(self.discovery_preview,'identifier',None) not in {w['id'] for w in items}:
                self.discovery_preview.hide()
            for w in items:
                source=next(iter(w['sources']),{})
                date=source.get('site_added') or w['discovered'] or ''
                if self.subtab==3:date=w['metadata'].get('released') or w.get('year') or ''
                subtitle=['已入库' if w['files'] else '未入库']
                if w.get('watchlist'):subtitle.append('想看')
                if self.subtab==5 and w.get('reasons'):subtitle.append(w['reasons'][0])
                elif date:subtitle.append(str(date)[:10])
                w['_subtitle']=' · '.join(subtitle)
        else:
            items = _data['items']
            if self.section == 'home' and self.subtab == 1:
                items = [w for w in items if w.get('_resume')]
            elif self.section == 'home' and self.subtab == 3:
                items = [w for w in items if w['watchlist']]
        view_key=json.dumps([self.section,self.subtab,self.effective_filters(),self.discovery_panel.request_fields() if self.section=='discover' else {},self.actor_min.currentData(),self.actor_sort.currentData(),self.view_mode.currentData()],sort_keys=True,ensure_ascii=False)
        preserve=view_key==getattr(self,'_rendered_view_key',None);self._rendered_view_key=view_key
        self.current_items = items
        self.shuffle_action.setEnabled(any(item.get('id') is not None and item.get('files') for item in items))
        self.ordered_action.setEnabled(any(item.get('id') is not None and item.get('files') for item in items))
        restore_count = (self._restore_browse_state or {}).get('display_count', 0)
        count = min(len(items), max(60, restore_count, self.display_count if preserve else 0))
        update_poster_items(self.cards, self.catalog_cards(items[:count], _data.get('cover_paths')), preserve)
        self.display_count=self.cards.count()
        self.subtitle.setText(f"{len(items)} {'位女演员' if actresses else '部作品'}")
        self.subtitle.setToolTip('拖入图片到演员卡片可替换头像 · 未评分不计入均分' if actresses else '')
        self.splitter.setVisible(bool(items))
        if not items:
            self.show_catalog_empty()
        self.discovery_images.refresh_visible()

    def show_catalog_empty(self):
        filters = self.effective_filters()
        title = self.heading.text()
        if title == '收藏':
            filters.pop('favorite', None)
        elif title == '想看':
            filters.pop('watchlist', None)
        if 'kinds' not in self.filters:
            filters.pop('kinds', None)
        discover_filtered = self.section == 'discover' and (
            self.discovery_panel.online_results() or any(self.discovery_panel.request_fields().values()))
        if self.section=='discover' and self.discovery_panel.hide_owned.isChecked() and self.subtab!=5:
            self.catalog_state.present('search','当前条件下没有未入库影片','可以显示已入库影片，或调整筛选条件。',
                                       '显示已入库',lambda:self.discovery_panel.hide_owned.setChecked(False))
        elif (self.section=='discover' and self.discovery_panel.feeds.spec and not self.discovery_panel.online_results()
              and not filter_tokens(filters) and self.subtab==0):
            self.catalog_state.present('compass','此来源暂无缓存','选择在线分类，直接浏览站点栏目。',
                                       '浏览栏目',lambda:self.discovery_panel.feeds.load(1))
        elif filter_tokens(filters) or discover_filtered:
            self.catalog_state.present('search', '没有符合条件的作品', '清空筛选后可以重新浏览。',
                                       '清空筛选', self.clear_empty_catalog_filters)
        elif self.section=='discover' and self.subtab==5:
            self.catalog_state.present('compass','暂无未入库推荐','先浏览站点栏目，收藏或标记感兴趣的影片。')
        elif self.section == 'discover':
            self.catalog_state.present('compass', '还没有发现的影片', '配置站点来源后，可以搜索或刷新新片。',
                                       '安装 / 更新站点来源…', self.discovery_panel.setup_source)
        elif title in {'收藏', '想看', '继续观看', '女演员'}:
            self.catalog_state.present('library', f'{title}暂无内容', '')
        else:
            self.catalog_state.present('folder', '这里还没有内容', '拖入视频或文件夹，或点击添加媒体。',
                                       '添加媒体', self.import_dialog)

    def clear_empty_catalog_filters(self):
        if self.section == 'discover':
            self.discovery_panel.clear()
            return
        self.filters = {'favorite': True} if self.heading.text() == '收藏' else {}
        self.search.clear()
        self.refresh()

    def _start_browse_read(self):
        if self._browse_job is not None or self._browse_pending is None or self._closing:return
        from .browse import BrowseRead
        epoch,request=self._browse_pending;self._browse_pending=None
        job=BrowseRead(self.library.directory,request,self);self._browse_job=job
        outcome={}
        job.done.connect(lambda data:outcome.update(data=data))
        job.failed.connect(lambda error:outcome.update(error=error))
        def complete():
            self._browse_job=None;job.deleteLater()
            if self._closing:
                if not self.jobs:QTimer.singleShot(0,self.close)
                return
            if epoch==self._browse_epoch:
                if 'data' in outcome:
                    self.refresh(_data=outcome['data'])
                    if self.status.text().startswith('正在后台读取媒体库'):self.status.setText('')
                else:
                    self.status.setText('读取媒体库失败：'+outcome.get('error','未知错误'))
                    self.cards.setEnabled(True);self.home_page.setEnabled(True)
                    if (self.is_catalog_page() or self.section=='other') and not self.splitter.isVisibleTo(self.browse_page):
                        self.subtitle.setText('读取媒体库失败')
                        self.catalog_state.present('refresh', '读取媒体库失败', outcome.get('error', '未知错误'),
                                                   '重试', self.refresh)
            self._start_browse_read()
        job.finished.connect(complete);job.start()

    def catalog_cards(self, works, cover_paths=None):
        records = [self.card_data(work, cover_paths=cover_paths) for work in works]
        if self.section == 'discover':
            self.discovery_downloads.label_cards(records)
        return records

    def append_cards(self):
        works = self.current_items[self.display_count:self.display_count + 60]
        if not works or self._append_job is not None:
            return
        if self.synchronous_small_catalog:
            self._append_card_rows(works, None)
            return
        from .background import run_background
        from .browse import catalog_covers
        directory = self.library.directory
        snapshot = self.current_items
        landscape = self.view_mode.currentData() == 'thumbnail'
        epoch = self._browse_epoch
        def read(job):
            lib = Library(directory, initialize=False)
            try:
                return catalog_covers(lib, works, landscape, job.isInterruptionRequested)
            finally:
                lib.close()
        def display(covers):
            if not self._closing and epoch == self._browse_epoch and snapshot is self.current_items:
                self._append_card_rows(works, covers)
        def finished():
            self._append_job = None
        self._append_job = run_background(self, read, display, self.status.setText)
        self._append_job.finished.connect(finished)

    def _append_card_rows(self, works, covers):
        for data, record in zip(works, self.catalog_cards(works, covers)):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, record)
            item.setToolTip(display_title(data) + '\n' + '\n'.join(data.get('reasons', [])))
            self.cards.addItem(item)
        self.display_count = self.cards.count()
        self.discovery_images.refresh_visible()

    def load_more(self, value):
        if value >= self.cards.verticalScrollBar().maximum() - 200 and self.display_count < len(self.current_items):
            self.append_cards()
        self.discovery_images.refresh_visible()

    def open_item(self, item):
        if self.cards.property('batchMode'):return
        data = item.data(Qt.ItemDataRole.UserRole)
        if 'work_ids' in data:
            self.search_metadata('actor', data['name'])
        elif self.section=='discover':
            self.discovery_preview.display(data['id'])
        else:
            self.open_details(data['id'])

    def open_details(self, work_id, fetch=True, remember=True):
        self.discovery_preview.hide()
        if remember and (self.detail_page is None or self.detail_page.work_id!=work_id):self._remember_navigation()
        previous = self.detail_page
        fans_state = previous.files.state() if previous and previous.is_fans and previous.work_id == work_id else None
        episode_state = (previous.episode_state() if previous and previous.is_series and previous.work_id == work_id
                         and previous.media_library_id == self.media_library_id else None)
        self._close_details()
        self.detail_page = Details(self, work_id)
        self.details_scroll = QScrollArea()
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setWidget(self.detail_page)
        self.pages.addWidget(self.details_scroll)
        self.pages.setCurrentWidget(self.details_scroll)
        if self.detail_page.is_fans:
            if fans_state is not None:
                self.detail_page.files.restore(fans_state)
            self.detail_page.files.attach_scroll(self.details_scroll)
        elif self.detail_page.is_series:
            if episode_state is not None:
                self.detail_page.restore_episode_state(episode_state)
            self.detail_page.files.attach_scroll(self.details_scroll)
        self.navigation_back.show()
        self.load_detail_backdrop()
        if fetch:
            QTimer.singleShot(0,lambda:self.refresh_source_details(work_id,automatic=True))

    def load_detail_backdrop(self):
        from .artwork import poster_path
        from .background import run_background

        page = self.detail_page
        if page is None or self._closing or getattr(self, '_detail_backdrop_job', None) is not None:
            return
        work = page.work
        if page.is_fans:
            return
        if not (page.poster_path or work['metadata'].get('poster') or work['metadata'].get('poster_cache')):
            return
        directory = self.library.directory

        def resolve(job):
            library = Library(directory, initialize=False)
            try:
                return poster_path(library, work, probe=False, cache_only=False)
            finally:
                library.close()

        def display(path):
            self._detail_backdrop_job = None
            if self._closing:
                return
            if self.detail_page is page:
                page.backdrop_path = path
                page.render_artwork()
            else:
                self.load_detail_backdrop()

        self._detail_backdrop_job = run_background(self, resolve, display, lambda error: display(None))

    def reload_details(self, work_id):
        if self.detail_page is not None and self.detail_page.work_id == work_id:
            position = self.details_scroll.verticalScrollBar().value()
            self.open_details(work_id, fetch=False, remember=False)
            QTimer.singleShot(0, lambda: self.details_scroll.verticalScrollBar().setValue(position)
                              if self.detail_page is not None and self.detail_page.work_id == work_id else None)

    def open_global_details(self, work_id, fetch=True):
        if self.media_library_id is not None:
            self._remember_navigation()
            self.navigate('home', preserve_history=True)
            self.open_details(work_id, fetch=fetch, remember=False)
        else:
            self.open_details(work_id, fetch=fetch)

    def refresh_source_details(self, work_id, automatic=False):
        if self._closing or self.detail_page is None or self.detail_page.work_id!=work_id:
            return
        from .artwork import detail_sources
        sources=detail_sources(self.library,work_id)
        if not sources:
            if not automatic:self.detail_page.set_gallery_status('没有可用的详情插件。请安装并启用此影片来源对应、支持 detail 的插件。')
            return
        stamp=self.library.setting('detail_refresh:'+str(work_id),0)
        if automatic and time.time()-stamp<3600:
            return
        if any(job.isRunning() for job in self.jobs):
            if not automatic:self.detail_page.set_gallery_status('当前后台任务尚未结束，请稍后刷新。')
            return
        self.detail_page.set_gallery_status('正在加载来源详情、剧照与下载资源…')
        self.library.set_setting('detail_refresh:'+str(work_id),time.time())
        def fetch(library,progress):
            from .artwork import refresh_details
            return refresh_details(library,work_id,progress)
        def complete(result):
            if self.detail_page is not None and self.detail_page.work_id==work_id:
                position=self.details_scroll.verticalScrollBar().value()
                self.open_details(work_id,fetch=False,remember=False)
                self.details_scroll.verticalScrollBar().setValue(position)
                if result.get('errors'):self.detail_page.set_gallery_status('部分来源未能更新：'+'；'.join(result['errors']))
        self.run_job('加载剧照与下载资源',fetch,complete,resource='network')

    def _close_details(self):
        if self.details_scroll is not None:
            self.pages.setCurrentWidget(self.browse_page)
            self.pages.removeWidget(self.details_scroll)
            self.details_scroll.deleteLater()
            self.details_scroll = None
            self.detail_page = None

    def _remember_navigation(self):
        self.navigation_history.append({'media_library_id':self.media_library_id,'section':self.section,'subtab':self.subtab,'filters':json.loads(json.dumps(self.filters)),
            'search':self.search.text(),'heading':self.heading.text(),'display_count':self.display_count,
            'nav':next((name for name,control in self.nav_buttons.items() if control.isChecked()),self.section),
            'scroll':self.cards.verticalScrollBar().value(),'home_scroll':self.home_page.verticalScrollBar().value(),
            'detail':self.detail_page.work_id if self.detail_page is not None else None,
            'detail_scroll':self.details_scroll.verticalScrollBar().value() if self.details_scroll is not None else 0,
            'source':self.source_filter.currentData(),'category':self.category_filter.currentData(),
            'discovery':self.discovery_panel.snapshot(),
            'actor_min':self.actor_min.currentIndex(),'actor_sort':self.actor_sort.currentIndex()})
        # Keep data-only history bounded; no hidden pages or image widgets remain alive.
        del self.navigation_history[:-30]
        self.navigation_back.show()

    def back_navigation(self):
        if not self.navigation_history:
            self._close_details();self.navigation_back.hide();return
        state=self.navigation_history.pop()
        # A normal detail -> list return keeps the actual poster widgets and selection.
        same=(self.media_library_id==state.get('media_library_id') and self.section==state['section'] and self.subtab==state['subtab'] and self.filters==state['filters'] and self.search.text()==state['search'])
        if self.section=='discover':same=same and self.discovery_panel.snapshot()==state.get('discovery') and self.source_filter.currentData()==state['source'] and self.category_filter.currentData()==state['category']
        self._close_details()
        if not same:
            self.navigate(state['section'],preserve_history=True)
            self.tabs.blockSignals(True);self.tabs.setCurrentIndex(state['subtab']);self.tabs.blockSignals(False)
            self.subtab=state['subtab'];self.filters=state['filters'];self.search.setText(state['search'])
            self.media_library_id=state.get('media_library_id');self.refresh_media_libraries()
            for control,key in [(self.source_filter,'source'),(self.category_filter,'category')]:
                control.blockSignals(True);control.setCurrentIndex(max(0,control.findData(state[key])));control.blockSignals(False)
            for control,key in [(self.actor_min,'actor_min'),(self.actor_sort,'actor_sort')]:
                control.blockSignals(True);control.setCurrentIndex(state[key]);control.blockSignals(False)
            if state['section']=='discover':self.discovery_panel.restore(state.get('discovery',{}))
            state['_epoch']=self._browse_epoch+1;self._restore_browse_state=state;self.refresh()
        self.heading.setText(state['heading']);self.set_nav_selection(state.get('nav',state['section']))
        if state['detail'] is not None:
            self.open_details(state['detail'],fetch=False,remember=False)
            scroll=self.details_scroll
            QTimer.singleShot(0,lambda:scroll.verticalScrollBar().setValue(state['detail_scroll']) if self.details_scroll is scroll else None)
        self.navigation_back.setVisible(bool(self.navigation_history))

    def back_details(self):
        if self.detail_page is not None:self.back_navigation()

    def search_metadata(self, field, value):
        discovered=self.section=='discover';scope=self.media_library_id
        self._remember_navigation()
        self.navigate('discover' if discovered else 'home',preserve_history=True)
        self.tabs.setCurrentIndex(1 if discovered else 2)
        if not discovered:self.media_library_id=scope;self.refresh_media_libraries()
        if discovered:
            self.source_filter.blockSignals(True);self.source_filter.setCurrentIndex(0);self.source_filter.blockSignals(False)
            self.discovery_panel.configure_feed()
            self.discovery_panel.update_capabilities()
            self.category_filter.blockSignals(True);self.category_filter.setCurrentIndex(0);self.category_filter.blockSignals(False)
        self.filters = {field: [value] if field == 'tags_all' else value}
        self.heading.setText(('标签：' if field == 'tags_all' else '演员：') + value)
        self.refresh()

    def reveal_file_path(self,path):
        from .file_location import reveal_video
        try:return reveal_video(path)
        except (OSError,ValueError) as error:QMessageBox.warning(self,'定位视频文件',str(error))

    def reveal_work_file(self,work_id):
        files=self.library.work(work_id,self.media_library_id).get('files',[])
        if not files:
            QMessageBox.information(self,'定位视频文件','此影片还没有本地视频文件。');return
        index=0
        if len(files)>1:
            labels=[str(file['path']) for file in files]
            selected,accepted=QInputDialog.getItem(self,'定位视频文件','选择要在文件管理器中显示的视频',labels,0,False)
            if not accepted:return
            index=labels.index(selected)
        return self.reveal_file_path(files[index]['path'])

    def card_menu(self, position, cards=None):
        source=cards if cards is not None else self.cards
        item = source.itemAt(position)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        if 'work_ids' in data:
            from .actor_ui import show_actor_scraper
            menu.addAction('刮削演员头像…',lambda:show_actor_scraper(self,data['name']))
            actor=next((actor for actor in self.current_items if actor.get('name')==data['name']),{})
            credits=[str(actor[key]) for key in ('photo_attribution','photo_license','photo_page','photo_source_url') if actor.get(key)]
            if credits:menu.addAction('头像来源 / 许可…',lambda:QMessageBox.information(self,'头像来源 / 许可','\n'.join(dict.fromkeys(credits))))
        if data.get('_download'):
            menu.addAction(data['_download'], lambda: self.discovery_downloads.start(data['id']))
            menu.addAction('选择下载资源与媒体库…', lambda: self.discovery_downloads.start(data['id'], choose=True))
        menu.addAction('查看详情', lambda: self.open_item(item))
        if data.get('kind') and data['kind']!='fans':menu.addAction('从本地 NFO 补充图片…',lambda:self.import_nfo_artwork(data['id']))
        if data.get('kind'):
            menu.addAction('取消收藏' if data.get('favorite') else '收藏', lambda: self.toggle_favorite(data['id']))
            menu.addAction('移出想看' if data.get('watchlist') else '加入想看',
                           lambda: self.toggle_card_personal(data['id'], 'watchlist'))
        if data.get('files'):
            menu.addAction('播放 / 继续观看', lambda: self.play_work(data['id']))
            menu.addAction('在新窗口播放',lambda:self.play_work_in_window(data['id']))
            menu.addAction('在系统文件夹中显示…',lambda:self.reveal_work_file(data['id']))
        if data.get('kind') in {'movie', 'vr'}:
            target = 'movie' if data['kind'] == 'vr' else 'vr'
            menu.addAction('移至' + KINDS[target], lambda: self.change_movie_kind(data['id'], target))
        if data.get('kind'):
            menu.addAction('标记已看',lambda:self.catalog_watch(data['id'],'completed'))
            menu.addAction('标记未看 / 重置进度',lambda:self.catalog_watch(data['id'],'unwatched'))
            menu.addAction('从头播放',lambda:self.catalog_restart(data['id']))
            menu.addAction('加入电脑播放队列',lambda:self.library.edit_queue([*self.library.setting('queue',{'ids':[]})['ids'],data['id']]))
            menu.addAction('仅移出媒体库…',lambda:self.remove_catalog_work(data['id']))
            if data.get('files'):menu.addAction('删除本地文件…',lambda:self.delete_work_files(data['id']))
        menu.exec(source.mapToGlobal(position))

    def scrape_actor_photo(self):
        item=self.cards.currentItem();record=item.data(Qt.ItemDataRole.UserRole) if item else {}
        from .actor_ui import show_actor_scraper
        show_actor_scraper(self,record.get('name',''))

    def batch_actor_photos(self):
        from .actor_batch_ui import show_actor_batch
        return show_actor_batch(self)

    def replace_actor_portrait(self,record,path):
        actor=next((dict(item) for item in self.current_items if item.get('name')==record.get('name')
                    and item.get('id')==record.get('id') and 'work_ids' in item),None)
        if actor is None:
            self.status.setText('演员列表已变化，请刷新后重新拖入图片');return
        from .actor_portrait import replace_local_portrait
        def saved(result):
            self.status.setText(f"已替换 {result['name']} 的头像 · 同步 {result['updated']} 部作品")
            if self.detail_page:self.reload_details(self.detail_page.work_id)
        self.run_job('替换演员头像',lambda library,progress:replace_local_portrait(library,actor,path,cancelled=progress.cancelled),saved,resource="interactive")

    def catalog_watch(self,work_id,state,file_id=None):
        self.library.set_watched(work_id,state,file_id,media_library_id=self.media_library_id);self.refresh()

    def catalog_restart(self,work_id):
        file=self.library.resume_file(work_id,media_library_id=self.media_library_id);self.library.set_watched(work_id,'reset',file['id'],media_library_id=self.media_library_id);file['position']=0;self.play_file(file)

    def remove_catalog_work(self,work_id):
        if self.media_library_id == BUILTIN_SCOPE:
            try:
                files = self.library.work(work_id, BUILTIN_SCOPE)['files']
                if QMessageBox.question(self, '仅从自带媒体库移出', '移除自带媒体库的视频及其观看记录？原始文件与自定义库的视频记录会保留。') != QMessageBox.StandardButton.Yes:
                    return
                current_ids = {file['id'] for file in self.library.work(work_id, BUILTIN_SCOPE)['files']}
                ids = [file['id'] for file in files if file['id'] in current_ids]
                self.close_playback(lambda file:file['id'] in ids)
                if len(ids) == len(self.library.work(work_id)['files']):
                    self.library.remove_catalog(work_id)
                else:
                    self.library.remove_local_records(work_id, ids)
            except ValueError as error:
                QMessageBox.warning(self, '未移除', str(error));return
            self.back_details();self.refresh();return
        elif self.media_library_id is not None:
            if QMessageBox.question(self,'仅从当前媒体库移出','仅移除当前库的归属，保留文件、评分、收藏与观看记录；之后手动重新扫描可能再次加入。')!=QMessageBox.StandardButton.Yes:return
            from .media_libraries import detach_work
            try:detach_work(self.library,self.media_library_id,work_id)
            except ValueError as error:QMessageBox.warning(self,'未移除',str(error));return
            self.back_details();self.refresh();return
        if QMessageBox.question(self,'仅移出媒体库','移除该条目及其观看记录、书签？原始视频和 NFO 文件保留；再次扫描可能重新入库。')!=QMessageBox.StandardButton.Yes:return
        self.close_playback(lambda file:file['work_id']==work_id)
        try:self.library.remove_catalog(work_id)
        except Exception as error:QMessageBox.warning(self,'未移除',str(error));return
        self.back_details();self.refresh()

    def delete_work_files(self, work_id, file_ids=None):
        from .files import plan_delete
        try:
            if self.media_library_id is not None:
                available={file['id'] for file in self.library.work(work_id,self.media_library_id)['files']}
                if file_ids is not None and (not file_ids or not set(file_ids)<=available):raise ValueError('所选视频不属于当前媒体库，请重新选择')
                file_ids=sorted(available) if file_ids is None else file_ids
            plan = plan_delete(self.library, work_id,file_ids=file_ids)
        except Exception as error:
            QMessageBox.warning(self, '无法删除', str(error)); return
        size = f"（共 {plan['bytes'] / 1073741824:.2f} GB）" if plan['known_size'] else ''
        dialog = QMessageBox(self)
        dialog.setWindowTitle('删除本地文件')
        scope='并把该条目移出媒体库' if file_ids is None else '并移除所选视频的记录，其他视频保留'
        dialog.setText(f"将永久删除 {len(plan['paths'])} 个视频及同名字幕 / NFO / 图片{size}，{scope}。\n将自动停止所选视频在本机和局域网的播放。此操作不经过回收站，无法恢复。")
        dialog.setDetailedText('\n'.join(plan['paths']))
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        dialog.button(QMessageBox.StandardButton.Ok).setText('永久删除')
        dialog.button(QMessageBox.StandardButton.Cancel).setText('取消')
        if dialog.exec() != QMessageBox.StandardButton.Ok:return
        from .files import execute_delete

        def delete(lib, progress):
            # Run only once the disk worker is admitted. A queued operation can
            # have been cancelled, or the user may have started another episode.
            from .core import check_cancelled
            check_cancelled(progress.cancelled)
            if plan_delete(lib,work_id,file_ids)['files'] != plan['files']:
                raise ValueError('视频选择或路径已变更，请重新确认删除')
            selected=frozenset(plan['files'])
            released=threading.Event()
            errors=[]
            def release_players():
                try:
                    if self.deleting_files is not selected:return
                    for player in self.playback_players():
                        if not player.file or player.file['id'] not in selected:continue
                        qt_backend=not player.mpv_backend
                        player.close()
                        # Qt's stop() alone can keep the source handle open.
                        if qt_backend:player.media.setSource(QUrl())
                except Exception as exc:
                    errors.append(exc)
                finally:
                    released.set()

            self.deleting_files=selected
            server=None
            try:
                if QThread.currentThread()==self.thread():
                    release_players()
                else:
                    QTimer.singleShot(0,self,release_players)
                if not released.wait(5):raise ValueError('播放器没有响应，未删除文件')
                if errors:raise errors[0]
                check_cancelled(progress.cancelled)
                server=self.lan_server
                if server is not None:server.prepare_delete(selected,True)
                return execute_delete(lib,work_id,progress,progress.cancelled,file_ids=file_ids,
                                      confirmed_files=plan['files'])
            finally:
                self.deleting_files=frozenset()
                if server is not None:
                    try:server.prepare_delete(selected,False)
                    except Exception:
                        import logging
                        logging.exception('未能恢复串流，临时限制将自动过期')

        def done(result):
            self.status.setText(f"已删除 {result['deleted']} 个文件并移出媒体库")
            if file_ids is None or result.get('removed_work'):self.back_details()
            elif self.detail_page is not None and self.detail_page.work_id==work_id:self.reload_details(work_id)
            self.refresh()
        self.run_job('删除本地文件', delete, done)

    def change_movie_kind(self, work_id, kind):
        try:
            self.library.set_movie_kind(work_id, kind)
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, '分类未更改', str(exc))

    def toggle_favorite(self,work_id):
        self.toggle_card_personal(work_id,'favorite')

    def toggle_card_personal(self,work_id,field):
        work=self.library.work(work_id);value=not bool(work[field])
        try:self.library.update_personal(work_id,**{field:value})
        except Exception as error:QMessageBox.warning(self,'未保存',str(error));return
        for record in self.current_items:
            if record.get('id')==work_id and record.get('kind'):record[field]=int(value)
        remove=(field=='favorite' and self.effective_filters().get('favorite') or field=='watchlist' and self.effective_filters().get('watchlist')) and not value
        for cards in self.findChildren(PosterList):
            for index in range(cards.count()-1,-1,-1):
                item=cards.item(index);record=item.data(Qt.ItemDataRole.UserRole) or {}
                if record.get('id')!=work_id or not record.get('kind'):continue
                if remove and cards is self.cards:cards.takeItem(index);self.display_count-=1
                else:record[field]=int(value);item.setData(Qt.ItemDataRole.UserRole,record)
        if remove:
            self.current_items=[item for item in self.current_items if item.get('id')!=work_id]
            self.subtitle.setText(f'{len(self.current_items)} 部作品')
            if not self.current_items:
                self.splitter.hide()
                self.show_catalog_empty()
        name='收藏' if field=='favorite' else '想看'
        self.status.setText(('已加入' if value else '已移出')+name+' · '+work['title'])

    def search_all(self):
        query = self.search.text()
        if self.section=='discover':
            self.discovery_panel.name.setText(query);self.discovery_panel.apply_local();return
        if self.section=='stats':self.navigate('home');self.tabs.setCurrentIndex(2)
        elif self.section=='home' and self.subtab==0:self.tabs.setCurrentIndex(2)
        self._close_details()
        self.search.setText(query)
        self.refresh()

    def render_filter_chips(self):
        filters=self.effective_filters()
        if 'kinds' not in self.filters:filters.pop('kinds',None)
        tokens=filter_tokens(filters)
        signature=json.dumps([tokens,self.section=='stats'],ensure_ascii=False,sort_keys=True)
        if signature==getattr(self,'_filter_chip_signature',None):return
        self._filter_chip_signature=signature;clear(self.filter_flow)
        for key,value,text in tokens:self.filter_flow.addWidget(chip(text,lambda checked=False,key=key,value=value:self.remove_filter(key,value),True))
        if tokens:self.filter_flow.addWidget(ActionButton('清空筛选','close',self.clear_filters))
        self.filter_chips.setVisible(bool(tokens) and self.section!='stats')
        for control in (self.filter_control, self.catalog_filter):
            control.setText('筛选'+(f' · {len(tokens)}' if tokens else ''))
            control.setIcon(icon('filter', theme_tokens.ACCENT_TEXT if tokens else theme_tokens.TEXT_PRIMARY))

    def remove_filter(self,key,value=None):
        if key=='years':self.filters.pop('year_min',None);self.filters.pop('year_max',None)
        elif key.startswith('tags_'):
            self.filters[key]=[tag for tag in self.filters.get(key,[]) if tag!=value]
            if not self.filters[key]:self.filters.pop(key,None)
        else:
            self.filters.pop(key,None)
            if key=='query':
                self.search.clear()
                if self.section=='discover':self.discovery_panel.name.clear()
            if key=='watchlist' and self.section=='home' and self.subtab==3:self.tabs.setCurrentIndex(2)
        if self.section=='home' and self.subtab==2:self.heading.setText('媒体库')
        self.refresh()

    def clear_filters(self):
        if self.section=='discover':self.discovery_panel.clear();return
        self.filters={};self.search.clear()
        if self.section=='home' and self.subtab in {1,3}:self.tabs.setCurrentIndex(2)
        self.refresh()

    def filter_dialog(self):
        existing=getattr(self,'_filter_dialog',None)
        if existing is not None:existing.raise_();existing.activateWindow();return
        from .background import run_background
        continuing_scope=self.section=='home' and self.subtab==1
        scope = self.media_library_id
        kinds = self.effective_filters().get('kinds') if scope is not None else None
        dialog=FilterDialog(self.effective_filters(),self);self._filter_dialog=dialog
        dialog.facet_status.setText('正在读取下拉选项，可直接输入条件…');dialog.facet_status.show()
        local=self.section!='discover';alive=[True]
        def read(job):
            library=Library(self.library.directory,initialize=False)
            try:return library.filter_options(kinds, local=local, media_library_id=scope)
            finally:library.close()
        def loaded(options):
            if alive[0] and not self._closing:dialog.set_options(options)
        def failed(error):
            if alive[0] and not self._closing:dialog.facet_status.setText('下拉选项读取失败，可手动输入：'+error)
        def finished(result):
            alive[0]=False
            # A completed facet worker has already scheduled its QObject for
            # deletion; only cancel workers still owned by the job registry.
            if job in self._auxiliary_jobs:job.requestInterruption()
            self._filter_dialog=None
            if result==QDialog.DialogCode.Accepted and not self._closing:
                filters=dialog.filters()
                if continuing_scope:
                    self.navigate('home');self.subtab=1;self.tabs.setCurrentIndex(1);self.heading.setText('继续观看')
                elif (self.section not in {'discover','recommend'} and
                      not (self.section=='other' and filters.get('kinds') == ['other'])):
                    self.navigate('home');self.subtab=2;self.tabs.setCurrentIndex(2);self.heading.setText('媒体库')
                self.media_library_id = scope
                self.refresh_media_libraries()
                self.filters=filters;self.search.setText(filters.get('query',''))
                if self.section=='discover':self.discovery_panel.sync_advanced_filters()
                self.refresh()
            dialog.deleteLater()
        job=run_background(self,read,loaded,failed);dialog.finished.connect(finished);dialog.open()

    def save_list(self):
        name, ok = QInputDialog.getText(self, '保存智能片单', '片单名称')
        if ok and name.strip():
            with self.library.db:
                self.library.db.execute('INSERT OR REPLACE INTO lists VALUES (?,?)', (name.strip(), json.dumps(self.effective_filters(), ensure_ascii=False)))
            self.status.setText('智能片单已保存')

    def load_list(self):
        dialog=QDialog(self);dialog.setWindowTitle('智能片单');dialog.resize(560,420)
        layout=QVBoxLayout(dialog)
        layout.setContentsMargins(theme_tokens.SPACE_24, theme_tokens.SPACE_24, theme_tokens.SPACE_24, theme_tokens.SPACE_24)
        layout.setSpacing(theme_tokens.SPACE_12)
        layout.addWidget(label('智能片单', 'panelTitle'))
        note=label('片单保存筛选条件，媒体库更新后会自动显示符合条件的影片。','secondaryText');note.setWordWrap(True);layout.addWidget(note)
        choices=QListWidget();choices.setObjectName('smartListChoices');layout.addWidget(choices,1)
        state=label('', 'subtitle');state.setWordWrap(True);layout.addWidget(state)
        row=CatalogToolbar();layout.addLayout(row)
        save=ActionButton('保存当前列表为片单…','plus');row.addWidget(save)
        remove=ActionButton('删除选中片单','close');row.addWidget(remove)
        opening=QPushButton('打开选中片单');opening.setObjectName('openSmartList');row.add_action(opening)
        row.add_action(ActionButton('关闭','close',dialog.reject))
        save.setEnabled(self.detail_page is None and self.section not in {'stats'} and not (self.section=='movie' and self.subtab==1))
        if not save.isEnabled():save.setToolTip('请先返回影片列表并设置筛选条件。')
        def reload():
            choices.clear()
            for name,filters in self.library.db.execute('SELECT name,filters FROM lists ORDER BY name COLLATE NOCASE'):
                item=QListWidgetItem(name);item.setData(Qt.ItemDataRole.UserRole,filters);choices.addItem(item)
            if choices.count():choices.setCurrentRow(0)
            state.setText('选择片单打开；删除片单不会删除影片。' if choices.count() else '尚无片单。可返回影片列表设置筛选，再保存为片单。')
            opening.setEnabled(bool(choices.count()));remove.setEnabled(bool(choices.count()))
        def open_selected():
            item=choices.currentItem()
            if not item:return
            name=item.text();filters=json.loads(item.data(Qt.ItemDataRole.UserRole));dialog.accept()
            self.navigate('home');self.tabs.setCurrentIndex(2);self.filters=filters;self.search.setText(filters.get('query',''))
            self.media_library_id = filters.get('media_library_id')
            self.refresh_media_libraries()
            self.heading.setText('片单 · '+name);self.set_nav_selection('lists');self.refresh()
        def save_current():self.save_list();reload()
        def delete_selected():
            item=choices.currentItem()
            if item and QMessageBox.question(dialog,'删除智能片单','仅删除片单“'+item.text()+'”，影片及观看记录保留。是否继续？')==QMessageBox.StandardButton.Yes:
                with self.library.db:self.library.db.execute('DELETE FROM lists WHERE name=?',(item.text(),))
                reload()
        opening.clicked.connect(open_selected);choices.itemDoubleClicked.connect(lambda _:open_selected())
        save.clicked.connect(save_current);remove.clicked.connect(delete_selected)
        reload();dialog.exec();dialog.deleteLater()

    def import_nfo_artwork(self, work_id=None):
        from .dialogs import existing_directory
        dialog=QDialog(self);dialog.setWindowTitle('从资源目录的 NFO 补充图片');dialog.resize(650,260)
        form=QFormLayout(dialog)
        current=self.library.work(work_id) if work_id else None
        initial=str(Path(current['files'][0]['path']).parent) if current and current['files'] else self.library.setting('artwork_folder','')
        path=QLineEdit(initial)
        browse=button('选择目录…',lambda:path.setText(existing_directory(dialog,'选择包含 NFO 和图片的资源目录',path.text()) or path.text()))
        row=QHBoxLayout();row.addWidget(path,1);row.addWidget(browse);form.addRow('资源目录',row)
        mode=QComboBox();mode.addItem('仅补充缺失：保留已有图片与锁定字段','missing');mode.addItem('强制覆盖：用 NFO 图片替换已有图片（包括图片锁定）','overwrite');form.addRow('更新方式',mode)
        message=label('更新海报、缩略图、背景图及剧照。只调整缓存图片关联；不改影片资料、评分、收藏或播放进度。原始文件保留。')
        message.setWordWrap(True);form.addRow(message)
        form.addRow(label('范围：'+current['title'] if current else '范围：所选目录下所有已入库作品'))
        controls=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);form.addRow(controls)
        controls.accepted.connect(dialog.accept);controls.rejected.connect(dialog.reject)
        if not dialog.exec():return
        directory=path.text().strip();selected=mode.currentData()
        if not Path(directory).is_dir():QMessageBox.information(self,'资源目录','请选择有效的资源目录。');return
        self.library.set_setting('artwork_folder',directory)
        def update(library,progress):
            from .local_artwork import refresh_local_artwork
            return refresh_local_artwork(library,directory,selected,work_id,progress,progress.cancelled)
        def complete(result):
            if work_id and self.detail_page is not None and self.detail_page.work_id==work_id:self.open_details(work_id,fetch=False)
            self.status.setText(f"本地图片更新：{result['works']} 部 · 海报 {result['poster']} · 缩略图 {result['thumbnail']} · 剧照 {result['stills']} · 跳过 {result['skipped']} · 警告 {len(result['warnings'])}")
            if result['warnings']:
                report=QMessageBox(self);report.setWindowTitle('部分图片未载入');report.setText('已完成其他图片更新，以下图片未能载入。')
                report.setDetailedText('\n'.join(item['path']+'：'+item['reason'] for item in result['warnings']));report.exec()
        self.run_job('本地 NFO 图片补充',update,complete)

    def import_dialog(self):
        self.import_path()

    def import_path(self, path=None, pending=None):
        if self._closing:return
        from .import_ui import ImportDialog
        dialog=getattr(self,'import_form',None)
        if dialog is None:dialog=self.import_form=ImportDialog(self)
        if dialog.isVisible() and path:
            dialog.add_folders([str(path),*map(str,pending or [])]);path=None
        elif not dialog.isVisible():dialog.pending=list(pending or [])
        dialog.refresh_scrapers()
        if path:dialog.path.setText(str(path))
        # A minimized or buried dialog makes drops look dead; restore and force it forward.
        already=dialog.isVisible()
        if dialog.isMinimized():dialog.showNormal()
        if not already:
            dialog.kind.setCurrentIndex(max(0,dialog.kind.findData(self.section if self.section in KINDS else 'movie')))
            dialog.sync_kind()
            dialog.show()
        if dialog.browser is not None and dialog.browser.isVisible():dialog.browser.raise_();dialog.browser.activateWindow();return
        dialog.raise_();dialog.activateWindow();dialog.setFocus()
        if already:self.status.setText('导入窗口已打开，请在其中确认设置')

    def start_import(self,path,kind,plugin=None,destination=None,batch=None):
        origin=(self.section,self.subtab)
        def complete(result):
            self.status.setText(f"导入 {result['imported']} · NFO 更新 {result.get('nfo_updated',0)} · 重复 {result['duplicates']} · 失败 {len(result['errors'])} · 警告 {len(result['warnings'])}")
            if self.detail_page is None and (self.section,self.subtab)==origin and self.section!=kind:self.navigate(kind)
            if kind in {'movie','series','vr'}:
                self.auto_scrape_import(path, kind, plugin, destination, work_ids=result.get('work_ids',[]))
        def import_media(lib,p):
            return lib.import_folder(path,kind,p,fast=True,cancelled=p.cancelled,include_work_ids=True)
        import_media.dedupe=('import',kind,os.path.normcase(os.path.abspath(path)),plugin,destination)
        self.run_job('快速导入 · 时长与缺失图片稍后补充',import_media,complete)
        for folder in (batch or []):
            self.start_import(folder, kind, plugin, destination)

    def auto_scrape_import(self, path, kind, plugin_id=None, destination=None, work_ids=None):
        if kind not in {'movie','series','vr'}:return
        config = self.library.setting('partition:' + kind, {})
        # None falls back to the saved partition rule; '' explicitly disables it.
        plugin_id = config.get('plugin') if plugin_id is None else plugin_id
        destination = config.get('destination','') if destination is None else destination
        if not plugin_id and not destination:
            self.status.setText(self.status.text()+' · 未启用导入后刮削，请在添加媒体中选择来源或配置分类默认来源')
            return
        def scrape(lib, progress):
            from .ingestion import enqueue, process_pending
            works = lib.query({'kinds': [kind], **({'ids':work_ids} if work_ids is not None else {'folder':str(Path(path).resolve())})})
            for work in works:
                enqueue(lib, work, plugin_id, destination,force=True)
            return process_pending(lib, progress, getattr(progress, 'cancelled', None), limit=max(1,len(works)),work_ids=[work['id'] for work in works])
        self.run_job('自动识别、补图与整理', scrape)

    def dragEnterEvent(self, event):
        # Delayed shell rendering and slow paths make toLocalFile()+is_dir()
        # unreliable (and IO-churning) while hovering; validate on drop instead.
        if accept_path_drop(event):
            self.drawer.dragging_media(True)

    def dragMoveEvent(self, event):
        self.handle_media_drag(event, self)

    def handle_media_drag(self, event, receiver):
        if not accept_path_drop(event):
            return
        from .drop_ui import drop_context
        preferred = drop_context(self, receiver.mapTo(self, event.position().toPoint()))
        self.drawer.highlight_drop(preferred)
        named = self.drawer.library_drops.get(preferred)
        caption = named.text() if named is not None else KINDS.get(preferred)
        hint = f'松开以导入到“{caption}”' if caption else '松开后选择导入位置'
        if not hasattr(self, '_drop_hint'):
            self._status_before_drop = self.status.text()
        self._drop_hint = hint
        self.status.setText(hint)

    def clear_drop_hint(self):
        self.drawer.dragging_media(False)
        if hasattr(self, '_drop_hint'):
            if self.status.text() == self._drop_hint:
                self.status.setText(self._status_before_drop)
            del self._drop_hint

    def dragLeaveEvent(self, event):
        self.clear_drop_hint()
        super().dragLeaveEvent(event)

    def import_hint(self, text):
        QMessageBox.information(self, '导入', text)

    def dropEvent(self, event):
        self.handle_media_drop(event, self)

    def handle_media_drop(self, event, receiver, *, manual=False):
        from .drop_ui import collect_paths, drop_context
        position = receiver.mapTo(self, event.position().toPoint())
        preferred = None if manual else drop_context(self, position)
        self.clear_drop_hint()
        if not accept_path_drop(event):
            return
        paths = collect_paths(event)
        if not paths:
            event.ignore()
            self.import_hint('拖入的内容里没有识别到文件夹或支持的视频文件。')
            return
        if manual:
            self.import_form.inspect_drop(paths)
            return
        self.confirm_media_drop(paths, preferred)

    def confirm_media_drop(self, paths, preferred):
        from .drop_ui import DropImportDialog
        dialog = getattr(self, 'drop_form', None)
        if dialog is None:
            dialog = self.drop_form = DropImportDialog(self)
            dialog.finished.connect(lambda _: setattr(self, 'drop_form', None))
        dialog.add_paths(paths, preferred)
        dialog.showNormal()
        dialog.raise_()
        dialog.activateWindow()

    def stop_jobs(self):
        if self.lan_server:self.lan_server.downloads.cancel_all()
        for job in self.jobs:
            job.requestInterruption()
        self.cancel_job.setEnabled(False)
        self.status.setText('正在安全停止任务…')
        for title,function,callback,identifier,quiet in self.job_queue:
            self.task_journal.record(identifier,'background','cancelled',{'title':title,'resource':self._job_resources.get(identifier,('disk',False))[0]},error='队列已停止')
            self._job_resources.pop(identifier,None)
        self.job_queue.clear()
        self.update_job_status()

    def run_job(self, title, function, callback=None, _identifier=None, quiet=False, resource='disk', background=False):
        if self._closing:
            return
        key=getattr(function,'dedupe',None)
        if key is not None:
            pending=[j.function for j in self.jobs]+[q[1] for q in self.job_queue]
            if any(getattr(fn,'dedupe',None)==key for fn in pending):
                self.status.setText('相同任务正在处理 · '+title)
                return
        identifier=_identifier or uuid.uuid4().hex
        self._job_resources[identifier]=(resource,background)
        self._job_functions[identifier]=(title,function,callback,quiet)
        if len(self._job_functions)>32:self._job_functions.pop(next(iter(self._job_functions)))
        if not self.can_start_job(resource, background):
            interactive = resource == 'interactive'
            if sum((self._job_resources[q[3]][0]=='interactive') == interactive for q in self.job_queue)>=100:
                self._job_resources.pop(identifier,None);self._job_functions.pop(identifier,None)
                self.status.setText('后台队列已满，请等待部分任务完成');return
            self.job_queue.append((title,function,callback,identifier,quiet))
            if not quiet:self.task_journal.record(identifier,'background','queued',{'title':title,'resource':resource})
            self.status.setText(f'已排队：{title} · 等待 {len(self.job_queue)} 项')
            self.update_job_status()
            return
        if not quiet:
            self.task_journal.record(identifier,'background','queued',{'title':title,'resource':resource,'progress':{'stage':'等待后台处理名额'}})
        if not quiet:self.status.setText(title + '…')
        self.cancel_job.setEnabled(True)
        job = Job(self.library.directory, function, self)
        job.task_identifier=identifier
        def admitted():
            if job in self.jobs and not quiet:
                self.task_journal.record(identifier,'background','paused' if job.paused.is_set() else 'running',
                                         {'title':title,'resource':resource,'progress':{'stage':'开始处理'}})
            self.update_job_status()
        job.admitted.connect(admitted)
        job.budget=None if resource=='interactive' else self.task_budget
        job.resource=resource;job.background=background
        self.jobs.append(job)
        self.update_job_status()
        last_refresh = [time.monotonic()]
        started=time.monotonic();last_saved=[0];last_counter=[started,0]
        def show_progress(done, total, message):
            if job not in self.jobs:return
            job.ui_progress = max(0, min(1, done / total)) if total > 0 else None
            self.update_job_status()
            self.status.setText(title + ' · ' + message)
            if not quiet and time.monotonic()-last_saved[0]>=1:
                current=time.monotonic();elapsed=max(.001,current-last_counter[0]);speed=max(0,done-last_counter[1])/elapsed;last_counter[:]=[current,done]
                self.task_journal.record(identifier,'background','paused' if job.paused.is_set() else 'running',
                                  {'title':title,'resource':resource,'progress':{'completed':done,'total':total,'stage':message,'units_per_second':round(speed,2),'unit':'bytes' if '下载' in title and '检查' not in title and total>1048576 else 'items'}})
                last_saved[0]=time.monotonic()
            if (title.startswith('快速导入') and self.detail_page is None and self._browse_job is None
                    and time.monotonic() - last_refresh[0] > 2):
                self.refresh()
                last_refresh[0] = time.monotonic()
        job.progress.connect(show_progress)
        # Deliver completion after the thread exits, allowing dependent jobs to start.
        outcome = {}
        job.done.connect(lambda value: outcome.update(value=value))
        job.failed.connect(lambda error: outcome.update(error=error))
        def finished():
            self.jobs.remove(job)
            self._job_resources.pop(identifier,None)
            # Hand off to the next queued worker before updating the status.
            job.deleteLater()
            if self._closing:
                if not self.jobs and self._browse_job is None:
                    QTimer.singleShot(0, self.close)
                return
            if not quiet:
                cancelled=isinstance(outcome.get('value'),dict) and outcome['value'].get('cancelled')
                self.task_journal.record(identifier,'background','failed' if 'error' in outcome else 'cancelled' if cancelled else 'done',{'title':title,'resource':resource},outcome.get('value') if isinstance(outcome.get('value'),dict) else {},outcome.get('error'))
            self.start_queued_jobs()
            self.update_job_status()
            from .images import image_cache
            if title not in {'保存海报 / 缩略图','保存当前帧','重新截取封面'}:
                image_cache().invalidate()
            if not quiet or outcome.get('value',{}).get('imported') or outcome.get('value',{}).get('updated'):self.refresh()
            if title=='书签截图' and self.detail_page:self.detail_page.refresh_bookmarks()
            if 'error' in outcome:
                self.status.setText(title + '失败：' + outcome['error'])
                QMessageBox.warning(self, title, outcome['error'])
            elif isinstance(outcome.get('value'), dict) and outcome['value'].get('cancelled'):
                self.status.setText('任务已停止，已完成内容保留')
            else:
                self._job_functions.pop(identifier,None)
                if not quiet or outcome.get('value',{}).get('imported') or outcome.get('value',{}).get('updated'):self.status.setText(title + '完成')
                elif outcome.get('value',{}).get('offline'):self.status.setText('监控目录离线，已保留原有媒体资料')
                if callback:
                    callback(outcome.get('value'))
        job.finished.connect(finished)
        job.start()

    def show_playback_page(self):
        if self.window_pages.currentWidget() is self.player:
            return
        self.window_pages.setCurrentWidget(self.player)
        if self.isHidden() or self.isMinimized():
            self._tray_requested = False
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
            self.show()
            self.raise_()
            self.activateWindow()

    def restore_library_page(self):
        if self.window_pages.currentWidget() is self.player:
            self.window_pages.setCurrentWidget(self.root)

    def step_playback(self, direction):
        if self.random_active:
            self.queue_play(direction)
        elif self.player.file:
            if self.section == 'other':
                self.other_videos.step_playback(self.player.file['id'], direction)
                return
            items = [w for w in self.current_items if w.get('files')]
            index = next((i for i, w in enumerate(items) if w['id'] == self.player.file['work_id']), -1)
            if index >= 0 and 0 <= index + direction < len(items):
                self.play_work(items[index + direction]['id'])

    def play_work(self, work_id, random=False):
        try:
            self.random_active = random
            scope=self.library.setting('queue',{}).get('filters',{}).get('media_library_id') if random else self.media_library_id
            self.player.open_file(self.library.resume_file(work_id,media_library_id=scope))
        except Exception as exc:
            QMessageBox.warning(self, '无法播放', str(exc))

    def play_file(self, file):
        self.random_active = False
        self.player.open_file(file)

    def playback_players(self):
        return (self.player,*self.playback_windows)

    def close_playback(self, matches=None):
        for player in self.playback_players():
            if matches is None or player.file and matches(player.file):player.close()

    def play_work_in_window(self,work_id):
        try:file=self.library.resume_file(work_id,media_library_id=self.media_library_id)
        except Exception as error:QMessageBox.warning(self,'无法播放',str(error));return
        return self.play_file_in_window(file)

    def play_file_in_window(self,file):
        if self._closing:return
        scope=self.media_library_id
        work_order=[item['id'] for item in self.current_items if item.get('files')]
        player=Player(self.library,self,playback_journal=self.player.playback_journal)
        player.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.playback_windows.add(player)

        def step(direction):
            work_id=player.file['work_id'] if player.file else None
            if work_id not in work_order:return
            index=work_order.index(work_id)+direction
            if 0<=index<len(work_order):
                try:player.open_file(self.library.resume_file(work_order[index],media_library_id=scope))
                except Exception as error:QMessageBox.warning(player,'无法播放',str(error))

        def closed():
            self.playback_windows.discard(player)
            player.shutdown_mpv()

        player.closed.connect(closed)
        player.refreshed.connect(self.playback_refreshed)
        player.bookmarksChanged.connect(lambda:self.detail_page.refresh_bookmarks() if self.detail_page else None)
        player.queueNext.connect(lambda:step(1))
        player.queuePrevious.connect(lambda:step(-1))
        try:player.open_file(file)
        except Exception as error:
            player.close();QMessageBox.warning(self,'无法播放',str(error));return
        return player

    def play_other_video(self, work_id, file_id, *, new_window=False):
        try:
            work = self.library.work(work_id, self.media_library_id)
            file = next((file for file in work['files'] if file['id'] == file_id), None)
            if not file:
                raise ValueError('该视频已移除或不在当前媒体库')
            if new_window:self.play_file_in_window(file)
            else:self.play_file(file)
        except Exception as error:
            QMessageBox.warning(self, '无法播放', str(error))

    def mobile_video_settings(self, settings):
        from .transcode_policy import ENCODERS, SPEEDS
        dialog = QDialog(self)
        dialog.setWindowTitle('手机 4K · 转码设置')
        form = QFormLayout(dialog)
        encoder, speed = QComboBox(), QComboBox()
        for field, widget, items in [('encoder', encoder, ENCODERS), ('speed', speed, SPEEDS)]:
            for key, label in items.items():
                widget.addItem(label, key)
            widget.setCurrentIndex(widget.findData(settings[field]))
        form.addRow('编码器', encoder)
        form.addRow('速度', speed)
        form.addRow(QLabel('低占用限制为实时速度。快速模式最多用 8 个 CPU 编码线程。'))
        fullscreen = QCheckBox('Windows 检测到全屏游戏或演示时暂停')
        fullscreen.setChecked(settings['fullscreen'])
        form.addRow(fullscreen)
        games = QLineEdit(settings['games'])
        games.setPlaceholderText('例如 game.exe, other.exe')
        form.addRow('额外游戏进程', games)
        form.addRow(QLabel('窗口化游戏可填写进程名，用逗号分隔。进程运行期间始终暂停。\n退出约 10 秒后继续。已分段的视频续用原编码器和速度。'))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            settings.update(encoder=encoder.currentData(), speed=speed.currentData(),
                            fullscreen=fullscreen.isChecked(), games=games.text().strip())
            self.library.set_setting('mobile_4k_settings', settings.copy())

    def mobile_video_dialog(self):
        from .mobile_video import batch, STORE
        from .transcode_policy import DEFAULTS, ENCODERS, SPEEDS, GameMonitor
        settings = {**DEFAULTS, **self.library.setting('mobile_4k_settings', {})}
        from .dialogs import existing_directory
        if self._browse_job is not None or self._browse_pending is not None:
            self.status.setText('请等待列表加载完成')
            return
        records = self.current_items
        if any(getattr(job.function,'dedupe',None)=='mobile-4k' for job in self.jobs) or any(
                getattr(q[1],'dedupe',None)=='mobile-4k' for q in self.job_queue):
            self.status.setText('已有 4K 转码队列，请在任务中心暂停或继续')
            return
        if self.batch_select.isChecked():
            records = [item.data(Qt.ItemDataRole.UserRole) for item in self.cards.selectedItems()]
        ids = list(dict.fromkeys(f['id'] for work in records for f in work.get('files', [])))
        previous = self.library.setting('mobile_4k_queue', [])
        box = QMessageBox(self)
        box.setWindowTitle('8K 转手机 4K 副本')
        box.setText(f'检查{"选中影片" if self.batch_select.isChecked() else "当前列表"}的 {len(ids)} 个视频，自动跳过非 8K 和已完成的视频。')
        previous_dir = self.library.setting('mobile_4k_directory',str(self.library.directory))
        directory = previous_dir
        info = (
            '保留原片，手机优先播放 H.264 最高 3840×2160、30 帧副本，保留首条音轨，不嵌入字幕。\n'
            '低优先级逐个处理，播放时让行。任务中心可暂停或停止，重启后可继续上次队列。\n'
            '合并时需额外预留一份副本空间。保存到\n')
        start = box.addButton('开始或续转', QMessageBox.ButtonRole.AcceptRole)
        start.setEnabled(bool(ids))
        resume = box.addButton(f'继续上次队列（{len(previous)}）', QMessageBox.ButtonRole.ActionRole)
        resume.setEnabled(bool(previous))
        configure = box.addButton('转码设置…', QMessageBox.ButtonRole.ActionRole)
        choose = box.addButton('选择磁盘目录…', QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        while True:
            policy = '全屏暂停' if settings['fullscreen'] else '全屏不暂停'
            box.setInformativeText(f"{ENCODERS[settings['encoder']]} · {SPEEDS[settings['speed']]} · {policy}\n"
                                   + info + str(Path(directory)/STORE))
            box.exec()
            if box.clickedButton() == configure:
                self.mobile_video_settings(settings)
                continue
            if box.clickedButton() != choose:
                break
            directory = existing_directory(self,'选择 4K 副本保存位置',directory) or directory
        if box.clickedButton() == resume:
            ids = previous
            directory = previous_dir
        elif box.clickedButton() != start:
            return
        if not ids:
            return
        self.library.set_setting('mobile_4k_directory',directory)
        self.library.set_setting('mobile_4k_queue', ids)
        def convert(lib, progress):
            return batch(lib, ids, progress, directory, settings)
        convert.game_monitor = GameMonitor(settings)
        convert.dedupe = 'mobile-4k'
        def done(result):
            self.status.setText(f"手机 4K · 新增 {result['created']} · 已有 {result['existing']} · 跳过 {result['skipped']} · 失败 {len(result['errors'])}（详情见任务中心）")
        self.run_job('8K 转手机 4K 副本', convert, done, resource='cpu', background=True)

    def organize_by_actress(self):
        from .organize_ui import show_collection_organizer
        if self._browse_job is not None or self._browse_pending is not None:
            self.status.setText('正在读取当前列表，请稍后整理。')
            return
        ids = [item['id'] for item in self.current_items if item.get('id') and item.get('files')]
        if not ids:
            self.status.setText('当前列表没有可整理的本地影片。')
            return
        show_collection_organizer(self, self.section, ids, self.media_library_id)

    def shuffle(self, filters=None, *, ordered=False):
        if not isinstance(filters, dict):
            if self._browse_job is not None or self._browse_pending is not None:
                self.status.setText('正在读取当前列表，完成后可播放。');return
            filters = self.effective_filters()
            # current_items contains the complete query result, beyond the first
            # rendered page, and includes recommendation / next-episode scope.
            if self.section=='other':
                groups=(self.other_videos.snapshot or {}).get('play_order', [])
                filters['ids']=list(dict.fromkeys(work_id for group in groups for work_id, _ in group))
                filters.pop('query', None)  # File-level search has already selected the eligible works.
            else:
                filters['ids']=[item['id'] for item in self.current_items if item.get('id') is not None and item.get('files')]
            filters.pop('continue',None)  # The rendered resume set includes unstarted next episodes.
        queue = self.library.ordered_queue(filters) if ordered else self.library.shuffle(filters)
        if queue['ids']:
            self.play_work(queue['ids'][0], random=True)
            self.status.setText(f"按当前顺序播放 {len(queue['ids'])} 部作品" if ordered else f"已对全部 {len(queue['ids'])} 部作品洗牌，本轮不重复")
        else:
            QMessageBox.information(self, '播放队列', '当前范围没有本地视频。')

    def queue_play(self, delta):
        work_id = self.library.queue_step(delta)
        if work_id:
            self.play_work(work_id, random=True)
        else:
            self.random_active = False
            self.player.finish()
            self.status.setText('本轮播放队列已结束。')

    def show_queue(self):
        from .catalog_ui import queue_editor
        queue_editor(self)

    def discover(self):
        plugins = [p for p in Plugins(self.library).installed() if p['config'].get('enabled') and 'discover' in p['capabilities']]
        if not plugins:
            QMessageBox.information(self, '影片发现', '请先安装并启用支持 discover 的插件。')
            return
        selected = self.source_filter.currentData() if self.section == 'discover' else ''
        if selected and not any(x['id']==selected for x in plugins):
            self.discovery_panel.show_notice('所选来源不提供列表刷新，请使用搜索站点或切换来源。')
            return
        self.run_job('刷新影片发现', lambda lib, p: self.refresh_plugins(lib, [x['id'] for x in plugins if not selected or x['id'] == selected]),resource='network')

    @staticmethod
    def refresh_plugins(library, ids):
        errors = []
        for plugin_id in ids:
            try:
                Plugins(library).refresh(plugin_id,discovery_only=True)
            except ImportCancelled:raise
            except Exception as exc:
                errors.append(f'{plugin_id}: {exc}')
        if errors:
            raise RuntimeError('\n'.join(errors))

    def schedule_discovery(self):
        if self._closing or self.job_queue or self.jobs_paused:
            return
        if any(j.isRunning() for j in self.jobs):
            return
        due = [p['id'] for p in Plugins(self.library).installed() if p['config'].get('enabled') and 'discover' in p['capabilities'] and p['config'].get('auto_refresh', False)
               and time.time() - max(p['config'].get('last_refresh', 0), p['config'].get('last_attempt', 0)) > max(1, p['config'].get('interval_hours', 24)) * 3600]
        if due:
            self.run_job('定期发现新片', lambda lib, p: self.refresh_plugins(lib, due), resource='network', background=True)

    def show_tasks(self):
        if getattr(self,'tasks_dialog',None) is not None:
            self.tasks_dialog.show();self.tasks_dialog.raise_();return
        from .background import run_background
        from . import tasks
        from .management_widgets import EmptyPanel, ManagementDialog, ManagementTable, STATUS_COLOR, Switch, action, text_label
        dialog = ManagementDialog(self, '任务中心')
        self.tasks_dialog=dialog
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.destroyed.connect(lambda:setattr(self,'tasks_dialog',None) if self.tasks_dialog is dialog else None)
        dialog.finished.connect(lambda _code:setattr(self,'tasks_dialog',None) if self.tasks_dialog is dialog else None)
        dialog.resize(950, 650)
        layout = dialog.content
        log_row=QHBoxLayout();log_path=ElidedLabel('日志目录：'+str(self.library.directory))
        log_path.setObjectName('managementHint')
        log_path.setToolTip(str(self.library.directory));log_row.addWidget(log_path,1)
        log_row.addWidget(ActionButton('复制日志路径','copy',lambda:QApplication.clipboard().setText(str(self.library.directory))).icon_only('复制日志路径'))
        log_row.addWidget(ActionButton('打开日志目录','folder',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.library.directory)))).icon_only('打开日志目录'))
        layout.addLayout(log_row)
        category=QComboBox()
        category.setObjectName('taskCategory')
        category.addItem('全部类别','')
        for key,label_text in tasks.CATEGORIES.items():category.addItem(label_text,key)
        category.setFixedHeight(theme_tokens.CONTROL_HEIGHT)
        task_scope=QComboBox();task_scope.setObjectName('taskScope')
        for title,key in [('全部任务','all'),('进行中 / 已暂停','active'),('待确认 / 等待重试','pending'),('失败 / 部分完成','failed'),('已完成 / 已停止','history')]:task_scope.addItem(title,key)
        task_scope.setFixedHeight(theme_tokens.CONTROL_HEIGHT)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(theme_tokens.SPACE_8)
        layout.addLayout(toolbar)
        table = ManagementTable(['类型','状态','更新时间','详情 / 失败原因'])
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column,width in enumerate((180,100,180)):table.setColumnWidth(column,width)
        table.horizontalHeader().setStretchLastSection(True)
        table_stack = QStackedWidget()
        task_empty = EmptyPanel('tasks', '正在后台读取任务…', '导入、扫描和资料更新的进度会显示在这里。')
        task_message = task_empty.title
        table_stack.addWidget(task_empty)
        table_stack.addWidget(table)
        layout.addWidget(table_stack, 1)
        rows=[];page=[0]
        page_status=text_label('第 1 页','managementMuted')
        loading=[False];closed=[False]
        dialog.finished.connect(lambda _code:closed.__setitem__(0,True))
        def reload():
            if loading[0] or closed[0] or self._closing:return
            loading[0]=True
            def ready(records):
                loading[0]=False
                if not closed[0]:apply_records(records)
            def failed(error):
                loading[0]=False
                if not closed[0]:
                    message = '任务暂未读出，稍后将自动重试。'
                    table.setToolTip(message + '\n' + error)
                    if not rows:
                        task_message.setText(message)
            offset=page[0]*100;only_pending=task_scope.currentData()
            group=category.currentData()
            def loaded(records):
                if (offset,only_pending,group)!=(page[0]*100,task_scope.currentData(),category.currentData()):
                    loading[0]=False
                    if not closed[0]:reload()
                    return
                ready(records)
            run_background(self,lambda job:tasks.snapshot(self.library.directory,offset,only_pending,group),loaded,failed)
        def apply_records(records):
            if page[0]>0 and not records:page[0]-=1;reload();return
            previous_page.setEnabled(page[0]>0);next_page.setEnabled(len(records)==100);page_status.setText(f'第 {page[0]+1} 页')
            selected=rows[table.currentRow()]['id'] if 0<=table.currentRow()<len(rows) else None
            bar=table.verticalScrollBar();position=bar.value();table.setUpdatesEnabled(False)
            rows[:]=records
            task_message.setText('暂无任务' if task_scope.currentData() == 'all' else '没有符合条件的任务')
            table_stack.setCurrentWidget(table if rows else task_empty)
            table.setRowCount(len(rows))
            for index,task in enumerate(rows):
                payload=json.loads(task['payload']);progress=payload.get('progress',{})
                if not progress and 'bytes' in payload:progress={'completed':payload['bytes'],'total':payload.get('total',0),'stage':payload.get('message','下载'),'path':payload.get('target',payload.get('path','')),'unit':'bytes','units_per_second':payload.get('bytes_per_second',0)}
                quantity=(f"{progress.get('completed',0)/1048576:.1f} / {progress.get('total',0)/1048576:.1f} MiB" if progress.get('unit')=='bytes' else f"{progress.get('completed',0)} / {progress.get('total',0)}")
                result = task['result']
                if isinstance(result, str) and result.startswith('{'):
                    try:
                        decoded = json.loads(result)
                        result = decoded.get('message') or (result if decoded else '')
                    except (ValueError, AttributeError):
                        pass
                detail = task['error'] or (' · '.join(str(value) for value in
                    (quantity, progress.get('stage'), progress.get('path')) if value) if progress else result) or '—'
                if progress and 'completed' not in progress and not task['error']:
                    detail=progress.get('stage') or detail
                if progress.get('units_per_second') is not None:detail+=(f" · {progress['units_per_second']/1048576:.2f} MiB/s" if progress.get('unit')=='bytes' else f" · {progress['units_per_second']} 项/秒")
                state=task['status']
                if task['kind']=='ingest' and state=='running' and not progress and not task['error']:
                    detail={'identify':'正在识别和刮削','organize':'正在检查整理路径或移动文件'}.get(payload.get('stage'),'正在处理入库')
                if task['kind']=='background' and state in {'queued','running','paused'}:
                    live=next((j for j in self.jobs if j.task_identifier==task['id']),None)
                    if live and live.isInterruptionRequested():
                        state='停止中'
                    elif self.jobs_paused and payload.get('resource')!='interactive':
                        state='paused'
                    elif live and live.individual_pause.is_set():
                        state,detail='paused','已让出名额' if live.parked else '正在等待安全暂停点'
                    elif live and live.yield_to_user.is_set():
                        state,detail='paused','等待手动任务完成后继续'
                    elif live and live.game_monitor and live.game_monitor.active:
                        state,detail='paused','游戏或全屏演示期间暂停，结束后自动继续'
                    elif live and live.waiting_for_slot:
                        state,detail='queued','等待后台处理名额'
                    elif live and live.background and self.task_budget.playback:
                        state,detail='paused','播放期间让出后台名额'
                    elif live and time.monotonic()-live.heartbeat>120:
                        state='长时间无响应'
                        detail=f'{int(time.monotonic()-live.heartbeat)} 秒未到达检查点 · {detail}'
                    elif not live and task['id'] in self._job_resources:
                        lane,automatic=self._job_resources[task['id']]
                        if automatic and self.task_budget.playback:
                            detail='等待播放结束'
                        elif not self.lane_available(lane):
                            detail='等待'+{'disk':'磁盘','cpu':'计算','network':'网络','download':'下载','interactive':'上一项页面'}.get(lane,'后台')+'任务完成'
                        else:
                            detail='等待后台处理名额'
                if self.lan_server and self.lan_server.downloads.paused.is_set() and task['kind']=='download-library' and state in {'running','queued','importing'}:state='paused'
                states={'pending':'待确认','retry':'等待自动重试','queued':'排队中','running':'进行中','paused':'已暂停','importing':'入库中','failed':'失败','partial':'部分完成','done':'成功','cancelled':'已停止','external':'外部工具处理'}
                kinds={'ingest':'自动入库','import':'导入','media':'补充媒体','scrape':'刮削','download':'HTTP 下载','download-library':'下载并入库','match':'匹配确认','move':'文件整理','background':'后台处理'}
                timestamp = task['updated'][:19].replace('T', ' ')
                state_label=states.get(state,state)
                if task['kind']=='download-library':
                    if state=='running' and payload.get('stage')=='transfer':state_label='下载中'
                    if state=='importing' and payload.get('path'):state_label='已下载 · 入库中'
                    if state=='partial' and payload.get('path'):state_label='已下载 · 待入库'
                for column,text in enumerate([payload.get('title',kinds.get(task['kind'],task['kind'])),state_label,timestamp,detail]):
                    text=str(text).replace('\n',' ')[:2000]
                    item=table.item(index,column)
                    if item is None:item=QTableWidgetItem();table.setItem(index,column,item)
                    if item.text()!=text:item.setText(text);item.setToolTip(text)
                    if column == 1:
                        color = {
                            'failed': theme_tokens.DANGER, 'partial': theme_tokens.DANGER,
                            'done': theme_tokens.SUCCESS, 'running': theme_tokens.ACCENT_TEXT,
                            'importing': theme_tokens.ACCENT_TEXT, 'paused': theme_tokens.WARNING,
                        }.get(state, theme_tokens.TEXT_SECONDARY)
                        item.setData(STATUS_COLOR, color)
                if task['id']==selected:table.selectRow(index)
            bar.setValue(position);table.setUpdatesEnabled(True)
        category.currentIndexChanged.connect(lambda _: (page.__setitem__(0,0),reload()))
        task_scope.currentIndexChanged.connect(lambda _: (page.__setitem__(0,0),reload()))
        def turn_page(direction):
            if loading[0]:return
            page[0]=max(0,page[0]+direction);table.clearSelection();table.setCurrentCell(-1,-1);reload()
        previous_page=ActionButton('上一页','chevron-left',lambda:turn_page(-1)).icon_only()
        next_page=ActionButton('下一页','chevron-right',lambda:turn_page(1)).icon_only()
        previous_page.setEnabled(False);next_page.setEnabled(False)
        def pause_one():
            index=table.currentRow()
            if not 0<=index<len(rows):return
            row=rows[index]
            identifier=json.loads(row['payload']).get('parent_task_id',row['id'])
            job=next((j for j in self.jobs if j.task_identifier==identifier),None)
            if not job or not job.budget or job.waiting_for_slot:
                QMessageBox.information(dialog,'暂停任务','请选择正在运行的后台任务。')
                return
            if job.individual_pause.is_set():job.individual_pause.clear()
            else:job.individual_pause.set()
            reload()
        dialog.footer.addWidget(action('暂停 / 继续选中任务',pause_one))
        dialog.footer.addWidget(text_label('每页 100 条任务','managementMuted'))
        dialog.footer.addStretch()
        dialog.footer.addWidget(previous_page)
        dialog.footer.addWidget(page_status)
        dialog.footer.addWidget(next_page)
        paused=Switch('暂停后台队列');paused.setChecked(self.jobs_paused);paused.toggled.connect(self.pause_jobs)
        paused.setToolTip('在安全点暂停处理，播放与浏览继续')
        def cancel_selected():
            index=table.currentRow()
            if not 0<=index<len(rows):return
            identifier=json.loads(rows[index]['payload']).get('parent_task_id',rows[index]['id'])
            for job in self.jobs:
                if job.task_identifier==identifier:
                    job.requestInterruption()
                    reload()
                    return
            for queued in list(self.job_queue):
                if queued[3]==identifier:
                    self.job_queue.remove(queued)
                    lane,_=self._job_resources.pop(identifier,('disk',False))
                    self.task_journal.record(identifier,'background','cancelled',{'title':queued[0],'resource':lane})
                    self.start_queued_jobs()
                    self.update_job_status()
                    reload()
                    return
            if self.lan_server and self.lan_server.downloads.cancel(identifier):
                reload()
                return
            page_status.setText('未找到可停止的本地任务，请查看详情')
        stop_action = ActionButton('停止选中','close',cancel_selected)
        def inspect_task():
            from .dialogs import save_file_name
            index=table.currentRow()
            if not 0<=index<len(rows):return
            identifier=rows[index]['id']
            detail=ManagementDialog(dialog, '任务详情');detail.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose);detail.resize(850,600)
            text=QPlainTextEdit('正在后台读取任务详情…');text.setReadOnly(True);text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap);detail.content.addWidget(text)
            alive=[True];detail.finished.connect(lambda _code:alive.__setitem__(0,False))
            def ready(data):
                if alive[0]:text.setPlainText(('记录较大，此处显示预览；可导出完整 JSON。\n\n' if data['truncated'] else '')+data['text'])
            run_background(self,lambda job:tasks.record(self.library.directory,identifier,preview=True),ready,lambda error:text.setPlainText(error) if alive[0] else None)
            def export():
                destination=save_file_name(detail,'导出完整任务记录',identifier+'.json','JSON (*.json)')
                if destination:run_background(self,lambda job:tasks.export(self.library.directory,identifier,destination,job.isInterruptionRequested),lambda path:text.appendPlainText('\n已导出：'+path) if alive[0] else None)
            if rows[index]['kind']=='move' and rows[index]['status']=='done' and not identifier.startswith('undo-'):
                def undo():
                    from .files import undo_move
                    if QMessageBox.question(detail,'撤销文件整理','将本次移动的视频及同名附件还原到原位置，共享图片副本保留。遇到冲突或文件变化将停止。')!=QMessageBox.StandardButton.Yes:return
                    detail.accept()
                    self.run_job('撤销文件整理',lambda lib,p:undo_move(lib,identifier,p.cancelled,p))
                detail.footer.addWidget(action('撤销本次整理',undo))
            detail.footer.addWidget(action('关闭',detail.accept))
            detail.footer.addStretch()
            detail.footer.addWidget(action('导出完整 JSON',export,primary=True))
            detail.show()
        inspect_action = ActionButton('查看详情','tasks',inspect_task)
        def retry():
            index=table.currentRow()
            if not 0<=index<len(rows):return
            identifier=rows[index]['id']
            def read(job):
                task=tasks.record(self.library.directory,identifier,retry=True)
                data=task['payload']
                if task['kind']=='download':
                    related=data.get('download_library_task') or data.get('parent_task_id')
                else:
                    related=data.get('match_task_id')
                if related:
                    try:parent=tasks.record(self.library.directory,related,retry=True)
                    except ValueError:return task
                    if parent['kind'] in {'download-library','match'}:return parent
                return task
            run_background(self,read,lambda task:retry_task(task) if not closed[0] else None)
        def retry_task(task):
            payload=task['payload']
            if task['status'] in {'running','queued','paused'}:return
            if task['kind']=='background' and task['id'] in self._job_functions:
                from .drop_ui import DropBatch
                title,function,callback,quiet=self._job_functions[task['id']]
                dialog.accept()
                if isinstance(function, DropBatch):
                    function.review(self)
                else:
                    self.run_job(title,function,callback,quiet=quiet,resource=payload.get('resource','disk'),background=getattr(function,'dedupe',None)=='mobile-4k')
            elif task['kind'] == 'move':
                if task['status']=='done':
                    inspect_task()
                    return
                dialog.accept()
                self.run_job('恢复文件整理', lambda lib, p: execute_move(lib, task_id=task['id'],cancelled=p.cancelled))
            elif task['kind'] == 'import':
                dialog.accept()
                candidates=task.get('candidates') or payload.get('candidates') or None
                self.run_job('重试导入失败项' if candidates else '继续导入', lambda lib, p: lib.import_folder(payload['root'], payload['kind'], p, fast=payload.get('fast',True), cancelled=p.cancelled,candidates=candidates,media_library_id=payload.get('media_library_id')))
            elif task['kind']=='download':
                from .downloads import download_direct
                dialog.accept();self.run_job('重试直接下载',lambda lib,p:download_direct(lib,payload['plugin'],payload['url'],payload['target'],p,p.cancelled,task_id=task['id']),resource='download')
            elif task['kind']=='download-library' and (type(payload.get('index')) is int or payload.get('action')=='import'):
                from .downloads import retry_library_download
                dialog.accept();self.run_job('重试下载入库',lambda lib,p:retry_library_download(lib,task['id'],payload,p,p.cancelled),resource='download')
            elif task['kind'] == 'media':
                dialog.accept()
                with self.library.db:
                    self.library.db.execute('UPDATE import_cache SET pending=1 WHERE file_id=?',(payload['file_id'],))
                self.schedule_media()
            elif task['kind'] == 'ingest':
                dialog.accept()
                if task['status'] == 'pending' and payload.get('candidates'):
                    from .matching import CandidatePicker, apply_match
                    plugin=next((item for item in Plugins(self.library).installed() if item['id']==payload['plugin']),None)
                    if not plugin or not plugin['config'].get('enabled'):
                        QMessageBox.information(self,'刮削来源','请先启用此任务的影片刮削插件。');return
                    picker=CandidatePicker(self.library.directory,plugin['id'],payload['candidates'],self)
                    picker.setWindowTitle('确认匹配 · '+payload.get('title',''))
                    accepted=picker.exec();candidate=picker.selection();picker.deleteLater()
                    if accepted and candidate is not None:
                        self.run_job('确认资料并继续自动入库',lambda lib,p:apply_match(lib,plugin,'search',candidate,payload['work_id'],
                            cancelled=p.cancelled,media_library_id=payload.get('media_library_id')))
                elif task['status'] == 'pending' and payload.get('stage') == 'identify':
                    self.open_global_details(payload['work_id'],fetch=False)
                    if payload.get('plugin'):self.detail_page.scrape(task)
                else:
                    payload.update(attempts=0, next_attempt=0)
                    self.library.task(task['id'], 'ingest', 'queued', payload)
                    self.schedule_watched()
            elif task['kind'] == 'match':
                dialog.accept()
                try:self.library.work(payload['work_id'])
                except ValueError as error:
                    QMessageBox.information(self,'重试刮削',str(error));return
                self.open_global_details(payload['work_id'],fetch=False)
                if payload.get('plugin'):self.detail_page.scrape(task)
            elif task['kind'] == 'scrape':
                QMessageBox.information(dialog, '重试刮削', '请在影片详情中重新刮削，或在发现页刷新；搜索结果仍需确认匹配。')
        retry_action = action('恢复 / 重试', retry, primary=True)
        toolbar.addWidget(stop_action)
        toolbar.addWidget(inspect_action)
        toolbar.addWidget(category)
        toolbar.addWidget(task_scope)
        toolbar.addStretch()
        toolbar.addWidget(text_label('暂停后台队列','settingName'))
        toolbar.addWidget(paused)
        toolbar.addSpacing(theme_tokens.SPACE_8)
        toolbar.addWidget(retry_action)
        def update_actions(*_):
            selected = any(index.isValid() for index in table.selectionModel().selectedRows())
            for control in (stop_action, inspect_action, retry_action):
                control.setEnabled(selected)
        table.itemSelectionChanged.connect(update_actions)
        update_actions()
        reload()
        timer=QTimer(dialog);timer.setInterval(1000);timer.timeout.connect(reload);timer.start()
        task_scope.setFocus()
        dialog.show()

    def render_stats(self,stats=None,report=None,history=None):
        clear(self.stats_layout)
        if stats is None:stats=self.library.stats()
        self.subtitle.setText('真实播放会话 · 严格超过 600 秒计一次有效播放 · 暂停和跳转不累计')
        if self.subtab == 0:
            grid = QGridLayout()
            grid.setSpacing(theme_tokens.SPACE_12)
            for i, (title, value) in enumerate([('实际观看时长',f"{stats['seconds']/3600:.1f} 小时"),('有效播放',str(stats['valid'])),('播放会话',str(stats['sessions'])),('看过的电影',str(stats['movies'])),('看过的电视剧',str(stats['series']))]):
                panel = QFrame()
                panel.setObjectName('statPanel')
                column = QVBoxLayout(panel)
                column.setContentsMargins(theme_tokens.SPACE_16, theme_tokens.SPACE_12, theme_tokens.SPACE_16, theme_tokens.SPACE_12)
                column.setSpacing(theme_tokens.SPACE_4)
                column.addWidget(label(title, 'subtitle'))
                column.addWidget(label(value, 'metric'))
                grid.addWidget(panel, i//3, i%3)
            for column in range(3):
                grid.setColumnStretch(column, 1)
            self.stats_layout.addLayout(grid)
            self.bar_section('重复观看最多', stats['repeat'])
            self.bar_section('最常观看演员', stats['actors'], True)
            self.bar_section('最常观看导演', stats['directors'], True)
        elif self.subtab in {1,2,3}:
            key = {1:'days',2:'weeks',3:'months'}[self.subtab]
            self.bar_section(self.tabs.tabText(self.subtab), stats[key], True, chronological=True)
        elif self.subtab == 4:
            from datetime import datetime
            year_box = QComboBox()
            years = sorted(set(stats['years']) | {str(datetime.now().year)}, reverse=True)
            year_box.addItems(years)
            selected = str(getattr(self, 'report_year', datetime.now().year))
            year_box.setCurrentText(selected if selected in years else years[0])
            def change_year(value):
                self.report_year = int(value)
                self.refresh()
            year_box.currentTextChanged.connect(change_year)
            self.stats_layout.addWidget(year_box)
            report = report or self.library.annual_report(int(year_box.currentText()))
            self.stats_layout.addWidget(label(f"{report['year']} 年 · {report['seconds']/3600:.1f} 小时 · {report['valid']} 次有效播放 · {report['distinct']} 部不同作品", 'heading'))
            self.stats_layout.addWidget(label(f"电影 {report['movies']} 部 / 电视剧 {report['series']} 部 / 播放会话 {report['sessions']} 次", 'subtitle'))
            self.bar_section('年度观看最多', report['titles'], True)
            self.bar_section('年度标签偏好', report['tags'], True)
        elif self.subtab == 5:
            self.bar_section('媒体类型', {KINDS[k]:v for k,v in stats['types'].items()}, True)
            self.bar_section('标签偏好', stats['tags'], True)
        elif self.subtab == 6:
            self.bar_section('个人评分分布 · 未评分不计入', {str(i):stats['ratings'].get(str(i),0) for i in range(1,11)}, chronological=True)
        elif self.subtab == 7:
            for row in (history if history is not None else self.library.db.execute('SELECT s.started,s.watched,w.title FROM sessions s JOIN files f ON s.file_id=f.id JOIN works w ON w.id=f.work_id ORDER BY s.started DESC LIMIT 200')):
                self.stats_layout.addWidget(label(f"{row['started'][:19]}  ·  {row['title']}  ·  实际 {row['watched']/60:.1f} 分钟"))
        self.stats_layout.addStretch()

    def bar_section(self, title, values, hours=False, chronological=False):
        self.stats_layout.addWidget(label(title, 'sectionTitle'))
        items = sorted(values.items(), key=lambda pair: pair[0])[-30:] if chronological else sorted(values.items(), key=lambda pair:-pair[1])[:12]
        maximum = max(values.values(), default=1) or 1
        if not items:
            self.stats_layout.addWidget(label('还没有观看记录。播放你的第一部影片后，这里会呈现真实数据。', 'subtitle'))
        for key, value in items:
            row = QHBoxLayout()
            text = label(str(key))
            text.setMinimumWidth(140)
            row.addWidget(text)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(round(value / maximum * 1000))
            bar.setTextVisible(False)
            row.addWidget(bar, 1)
            row.addWidget(label(f'{value/3600:.2f} 小时' if hours else str(value)))
            self.stats_layout.addLayout(row)

    def apply_lan(self, enabled, port):
        if self.desktop_client is not None:
            self.lan_server=self.desktop_client.apply_lan(enabled,port)
            return
        from .server import LanServer
        previous = self.lan_server
        if previous:
            previous.stop()
        self.lan_server = None
        try:
            if enabled:
                server = LanServer(self.library.directory,port=port,remote=self.remote,budget=self.task_budget)
                server.start()
                server.downloads.pause(self.jobs_paused)
                self.lan_server = server
            self.library.set_setting('lan', {'enabled':enabled,'port':port})
        except Exception:
            if previous:
                previous.start()
                self.lan_server = previous
            raise

    def updater(self):
        if not hasattr(self,'desktop_updates'):
            from .updates_ui import DesktopUpdates
            self.desktop_updates=DesktopUpdates(self)
        return self.desktop_updates

    def check_updates(self):
        self.updater().show();self.desktop_updates.check()

    def settings(self, section=None):
        from .settings import Settings
        Settings(self, section).exec()
        if self._closing:return
        if self.section=='discover':self.discovery_panel.reload_sources()
        self.refresh()
        if self.detail_page is not None:self.reload_details(self.detail_page.work_id)

    def closeEvent(self, event):
        if getattr(self,'_shutdown_complete',False):event.accept();return
        client=self.desktop_client
        if client is not None and not client.exit_requested and not getattr(self,'_update_pending',False) and not self._closing:
            if client.gui_active(self):
                self._tray_requested=True
                if self.isFullScreen():
                    self.player.toggle_fullscreen()
                self.hide()
                event.ignore()
                return
        first_close=not self._closing
        self._closing = True
        if first_close:self.close_playback()
        self.task_budget.set_playback(False)
        if self.desktop_client is None:self.task_budget.set_paused(False)
        self.discovery_images.stop()
        if getattr(self,'import_form',None):self.import_form.reject()
        if getattr(self,'drop_form',None):self.drop_form.reject()
        self.resource_scheduler.stop();self.watch_scheduler.stop();self.remote.timer.stop();self.remote.clear()
        for title,function,callback,identifier,quiet in self.job_queue:
            if not quiet:self.task_journal.record(identifier,'background','cancelled',{'title':title,'resource':self._job_resources.get(identifier,('disk',False))[0]},error='应用关闭，未执行队列任务')
        self.job_queue.clear()
        if self.jobs or self._browse_job is not None or self._auxiliary_jobs or not self.discovery_images.idle:
            for worker in self._auxiliary_jobs:worker.requestInterruption()
            self._closing = True
            self._browse_pending=None
            if self._browse_job is not None:self._browse_job.requestInterruption()
            self.scheduler.stop()
            self.media_scheduler.stop()
            self.status.setText('正在停止任务并保存已完成记录…')
            for job in self.jobs:
                job.paused.clear();job.requestInterruption()
            self.hide()
            event.ignore()
            QTimer.singleShot(100,self.close)
            return
        self.player.close()
        if not self.player.playback_journal.stop():
            self.status.setText('正在后台保存最后的播放记录…')
            event.ignore()
            QTimer.singleShot(100,self.close)
            return
        if self.player.playback_journal.unsaved_error:
            if getattr(self,'_journal_save_prompt_active',False):event.ignore();return
            self._journal_save_prompt_active=True
            prompt=QMessageBox(QMessageBox.Icon.Warning,'播放记录尚未保存',self.player.playback_journal.unsaved_error,parent=self)
            retry=prompt.addButton('重试保存',QMessageBox.ButtonRole.AcceptRole)
            cancel=prompt.addButton('取消退出',QMessageBox.ButtonRole.RejectRole)
            discard=prompt.addButton('仍然退出',QMessageBox.ButtonRole.DestructiveRole)
            prompt.setDefaultButton(cancel)
            prompt.setInformativeText('仍然退出可能丢失最近未保存的观看进度；不会改动视频文件。')
            try:prompt.exec()
            finally:self._journal_save_prompt_active=False
            if prompt.clickedButton() is not discard:
                keep_open=prompt.clickedButton() is not retry
                self.player.playback_journal.retry(keep_open=keep_open)
                event.ignore()
                if keep_open:
                    self._closing=False
                    if getattr(self,'_update_pending',False) and hasattr(self,'desktop_updates'):
                        self.desktop_updates.abort_installation('已取消退出，已下载的安装包可手动重试。')
                    self.showNormal()
                    self.discovery_images.resume()
                    for timer in (self.scheduler,self.media_scheduler,self.watch_scheduler,self.resource_scheduler,self.remote.timer):timer.start()
                    self.status.setText('已取消退出，播放记录将在后台重试保存')
                else:QTimer.singleShot(100,self.close)
                return
        self.scheduler.stop()
        self.media_scheduler.stop()
        if self.desktop_client is None and self.lan_server:
            self.lan_server.stop()
        self.task_journal.stop()
        self.library.close()
        self._shutdown_complete=True
        event.accept()
        self.shutdownFinished.emit()
        if getattr(self,'_update_pending',False):QApplication.instance().quit()
