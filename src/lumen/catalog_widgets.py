"""Presentation controls shared by the desktop catalog and detail pages."""
from html import escape

from PySide6.QtCore import QEvent, QModelIndex, QPersistentModelIndex, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGraphicsBlurEffect, QGraphicsScene,
    QHBoxLayout, QLabel, QListWidget, QPushButton, QSizePolicy,
    QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

from . import design_tokens as tokens
from .components import ActionButton, FlowLayout, icon


class CatalogToolbar(FlowLayout):
    def __init__(self):
        super().__init__(spacing=tokens.SPACE_8)
        self.trailing = []

    def add_action(self, widget):
        self.trailing.append(widget)
        self.addWidget(widget)

    def arrange(self, rect, test):
        height = super().arrange(rect, test)
        if not test:
            rows = {}
            for widget in self.trailing:
                if not widget.isHidden():
                    rows.setdefault(widget.y(), []).append(widget)
            for row in rows.values():
                offset = rect.right() - row[-1].geometry().right()
                for widget in row:
                    widget.move(widget.x() + offset, widget.y())
        return height


class ViewMode(QFrame):
    currentIndexChanged = Signal(int)
    modes = ('poster', 'thumbnail')

    def __init__(self, selected):
        super().__init__()
        self.setObjectName('viewMode')
        self.setAccessibleName('显示方式')
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.group = QButtonGroup(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(1, 1, 1, 1)
        row.setSpacing(0)
        for index, (text, symbol) in enumerate((('海报', 'grid'), ('缩略图', 'series'))):
            control = QPushButton(icon(symbol), text)
            control.setObjectName('viewSegment')
            control.setCheckable(True)
            self.group.addButton(control, index)
            row.addWidget(control)
        self.group.button(1 if selected == 'thumbnail' else 0).setChecked(True)
        self.group.idToggled.connect(self._selection_changed)

    def currentData(self):
        return self.modes[self.group.checkedId()]

    def setCurrentIndex(self, index):
        self.group.button(index).setChecked(True)

    def _selection_changed(self, index, checked):
        if checked:
            self.currentIndexChanged.emit(index)


class CatalogState(QWidget):
    def __init__(self):
        super().__init__()
        self.loading_width = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_24, tokens.SPACE_24, tokens.SPACE_24, tokens.SPACE_24)
        layout.setSpacing(tokens.SPACE_8)
        layout.addStretch()
        self.callback = None
        self.glyph = QLabel()
        self.title = QLabel()
        self.title.setObjectName('panelTitle')
        self.message = QLabel()
        self.message.setObjectName('secondaryText')
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setMaximumWidth(tokens.EMPTY_MESSAGE_WIDTH)
        self.action = QPushButton()
        self.action.setObjectName('primary')
        self.action.clicked.connect(self.run_action)
        for widget in (self.glyph, self.title, self.message, self.action):
            layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()

    def present(self, symbol, title, message, caption=None, callback=None):
        self.loading_width = 0
        self.setAccessibleName(title)
        self.glyph.setPixmap(icon(symbol, tokens.ACCENT_TEXT).pixmap(tokens.SPACE_32, tokens.SPACE_32))
        self.title.setText(title)
        self.message.setText(message)
        self.action.setText(caption or '')
        self.callback = callback
        self.glyph.show()
        self.title.show()
        self.message.setVisible(bool(message))
        self.action.setVisible(callback is not None)
        self.show()
        self.update()

    def run_action(self):
        if self.callback is not None:
            self.callback()

    def loading(self, width, landscape):
        self.loading_width = width
        self.loading_aspect = 9 / 16 if landscape else 3 / 2
        self.setAccessibleName('正在后台读取媒体库')
        for widget in (self.glyph, self.title, self.message, self.action):
            widget.hide()
        self.show()
        self.update()

    def paintEvent(self, event):
        if not self.loading_width:
            return super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        columns = max(1, self.width() // self.loading_width)
        cell = self.width() // columns
        width = max(1, cell - tokens.SPACE_16)
        height = round(width * self.loading_aspect)
        row_height = height + tokens.SPACE_48
        for y in range(tokens.SPACE_8, self.height(), row_height):
            for column in range(columns):
                x = column * cell + tokens.SPACE_8
                painter.setBrush(QColor(tokens.SURFACE))
                painter.drawRoundedRect(x, y, width, height, tokens.CARD_RADIUS, tokens.CARD_RADIUS)
                painter.setBrush(QColor(tokens.ELEVATED))
                painter.drawRoundedRect(x, y + height + tokens.SPACE_12, width // 2, tokens.SPACE_8,
                                        tokens.SPACE_4, tokens.SPACE_4)


def detail_backdrop(poster, size, text_left):
    radius = tokens.DETAIL_BACKDROP_BLUR
    padded = QPixmap(size + QSize(radius * 4, radius * 4))
    padded.fill(QColor(tokens.BASE))
    zoomed = poster.size().scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding) * tokens.DETAIL_BACKDROP_ZOOM
    destination = QRectF((padded.width() - zoomed.width()) / 2, (padded.height() - zoomed.height()) / 2,
                         zoomed.width(), zoomed.height())
    painter = QPainter(padded)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    # Clamp the outside edges before blurring so the backdrop keeps the poster hue.
    if destination.left() > 0:
        painter.drawPixmap(QRectF(0, destination.top(), destination.left(), destination.height()),
                           poster, QRectF(0, 0, 1, poster.height()))
        painter.drawPixmap(QRectF(destination.right(), destination.top(), padded.width() - destination.right(), destination.height()),
                           poster, QRectF(poster.width() - 1, 0, 1, poster.height()))
    if destination.top() > 0:
        painter.drawPixmap(QRectF(0, 0, padded.width(), destination.top()),
                           poster, QRectF(0, 0, poster.width(), 1))
        painter.drawPixmap(QRectF(0, destination.bottom(), padded.width(), padded.height() - destination.bottom()),
                           poster, QRectF(0, poster.height() - 1, poster.width(), 1))
    painter.drawPixmap(destination, poster, QRectF(poster.rect()))
    painter.end()

    # Render the padded image and crop the blur so the sampled edges stay opaque.
    scene = QGraphicsScene()
    artwork = scene.addPixmap(padded)
    blur = QGraphicsBlurEffect()
    blur.setBlurRadius(radius)
    blur.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    artwork.setGraphicsEffect(blur)
    background = QPixmap(size)
    background.fill(QColor(tokens.BASE))
    painter = QPainter(background)
    bounds = background.rect()
    scene.render(painter, QRectF(bounds), QRectF(bounds.translated(radius * 2, radius * 2)))
    shade = QColor(Qt.GlobalColor.black)
    shade.setAlphaF(1 - tokens.DETAIL_BACKDROP_BRIGHTNESS)
    painter.fillRect(bounds, shade)
    shade.setAlphaF(tokens.DETAIL_BACKDROP_TOP_SHADE)
    fade = QLinearGradient(0, 0, 0, max(1, size.height() - 1))
    fade.setColorAt(0, shade)
    # Keep the poster color through the image area, then blend below the content.
    fade.setColorAt(.56, shade)
    fade.setColorAt(1, QColor(tokens.BASE))
    dark = QColor(Qt.GlobalColor.black)
    dark.setAlphaF(tokens.DETAIL_BACKDROP_TEXT_SHADE)
    clear = QColor(dark)
    clear.setAlpha(0)
    if text_left <= tokens.SPACE_32:
        painter.fillRect(bounds, dark)
    else:
        contrast = QLinearGradient(text_left - tokens.SPACE_48, 0, text_left, 0)
        contrast.setColorAt(0, clear)
        contrast.setColorAt(1, dark)
        painter.fillRect(bounds, contrast)
    painter.fillRect(bounds, fade)
    painter.end()
    return background


def detail_text_lines(text, font, width, limit=None):
    layout = QTextLayout(text.replace('\n', '\u2028'), font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    encoded = text.encode('utf-16-le')
    lines = []
    while limit is None or len(lines) < limit:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        start = line.textStart() * 2
        end = start + line.textLength() * 2
        lines.append(encoded[start:end].decode('utf-16-le').rstrip())
    layout.endLayout()
    return lines


class DetailPreview(QLabel):
    """Line-limited plain text with the same wrapping used for measuring and display."""

    def __init__(self, text, lines, style):
        super().__init__(text)
        self.full_text = text
        self.lines = lines
        self.setObjectName(style)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.update_text()

    def update_text(self):
        width = max(1, self.contentsRect().width())
        lines = detail_text_lines(self.full_text, self.font(), width, self.lines + 1)
        preview = lines[:self.lines]
        if len(lines) > self.lines:
            preview[-1] = self.fontMetrics().elidedText(preview[-1] + '…', Qt.TextElideMode.ElideRight, width)
        text = '\n'.join(preview)
        if self.text() != text:
            self.setText(text)


class Synopsis(QLabel):
    def __init__(self, text):
        super().__init__()
        self.full_text = text
        self.expanded = False
        self.setObjectName('secondaryText')
        self.setAccessibleName('影片简介')
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction |
                                     Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.linkActivated.connect(self.toggle)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.update_preview()

    def toggle(self, link):
        if link == 'synopsis':
            self.expanded = not self.expanded
            self.update_preview()

    def update_preview(self):
        width = max(1, self.contentsRect().width() - 2)
        lines = detail_text_lines(self.full_text, self.font(), width, None if self.expanded else 4)
        show_link = self.expanded or len(lines) > 3
        caption = '收起' if self.expanded else '展开'
        link = ''
        if show_link:
            font = QFont(self.font())
            font.setPixelSize(tokens.AUXILIARY)
            link_width = QFontMetrics(font).horizontalAdvance(caption) + tokens.SPACE_8
            if not self.expanded:
                lines = lines[:3]
                lines[-1] = self.fontMetrics().elidedText(lines[-1] + '…', Qt.TextElideMode.ElideRight,
                                                         max(1, width - link_width))
            elif self.fontMetrics().horizontalAdvance(lines[-1]) + link_width > width:
                lines[-1], trailing = lines[-1][:-1], lines[-1][-1:]
                lines.append(trailing)
            link = f'&nbsp;<a href="synopsis" style="font-size:{tokens.AUXILIARY}px;color:{tokens.ACCENT_TEXT}">{caption}</a>'
        markup = '<br/>'.join(escape(line) for line in lines) + link
        if self.text() != markup:
            self.setText(markup)


class DetailSection(QWidget):
    def __init__(self, title):
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(tokens.SPACE_12)
        self.header = QHBoxLayout()
        self.heading = QLabel(title)
        self.heading.setObjectName('detailSectionTitle')
        self.header.addWidget(self.heading, 1)
        column.addLayout(self.header)
        card = QFrame()
        card.setObjectName('detailCard')
        self.body = QVBoxLayout(card)
        self.body.setContentsMargins(tokens.SPACE_16, tokens.SPACE_16, tokens.SPACE_16, tokens.SPACE_16)
        self.body.setSpacing(tokens.SPACE_12)
        column.addWidget(card)


def avatar_pixmap(photo, size, ratio, font, initial):
    avatar = QPixmap(size)
    avatar.fill(Qt.GlobalColor.transparent)
    painter = QPainter(avatar)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addEllipse(avatar.rect())
    painter.setClipPath(shape)
    painter.fillRect(avatar.rect(), QColor(tokens.ACCENT_SURFACE))
    if photo.isNull():
        font.setPixelSize(round(tokens.SECTION_TITLE * ratio))
        painter.setFont(font)
        painter.setPen(QColor(tokens.ACCENT_TEXT))
        painter.drawText(avatar.rect(), Qt.AlignmentFlag.AlignCenter, initial)
    else:
        photo = photo.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap((size.width() - photo.width()) // 2, (size.height() - photo.height()) // 2, photo)
    painter.end()
    avatar.setDevicePixelRatio(ratio)
    return avatar


class ActorTile(QToolButton):
    def __init__(self, name, portrait):
        super().__init__()
        from .images import image_cache
        self.name, self.portrait = name, portrait
        self.setObjectName('actorCredit')
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setFixedWidth(tokens.CATALOG_SIZE_WIDTH)
        self.setIconSize(QSize(tokens.DETAIL_AVATAR_SIZE, tokens.DETAIL_AVATAR_SIZE))
        self.setMinimumHeight(tokens.DETAIL_AVATAR_SIZE + tokens.BODY_LINE + tokens.SPACE_8 + 2)
        self.setText(self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight,
                                                   self.width() - tokens.SPACE_16))
        image_cache().changed.connect(self.update_portrait)
        self.update_portrait()

    def update_portrait(self):
        from .images import image_cache
        ratio = self.devicePixelRatioF()
        size = self.iconSize() * ratio
        photo = image_cache().request(self.portrait, size)
        key = (photo.cacheKey(), ratio)
        if key == getattr(self, '_avatar_key', None):
            return
        self._avatar_key = key
        avatar = avatar_pixmap(photo, size, ratio, QFont(self.font()), self.name.strip()[:1].upper())
        self.setIcon(QIcon(avatar))


class VideoFileList(QListWidget):
    playRequested = Signal(object)
    moreRequested = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self.setObjectName('videoFiles')
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(VideoFileDelegate(self))
        self.itemDoubleClicked.connect(lambda item: self.playRequested.emit(item))
        self.action_row = QPersistentModelIndex()
        self.more = ActionButton('更多', 'more', self.open_row_menu, parent=self.viewport()).icon_only('更多')
        self.more.setObjectName('detailMore')
        self.more.hide()
        self.entered.connect(self.show_row_actions)
        self.viewportEntered.connect(lambda: self.show_row_actions(QModelIndex()))
        self.selectionModel().currentChanged.connect(self.current_file_changed)
        self.verticalScrollBar().valueChanged.connect(self.position_row_actions)
        self.skip_play_release = False

    def viewportEvent(self, event):
        if event.type() in (QEvent.Type.Hide, QEvent.Type.Leave) and hasattr(self, 'more'):
            if not self.more.underMouse() and not self.more.hasFocus():
                self.show_row_actions(QModelIndex())
        return super().viewportEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'more'):
            self.position_row_actions()

    def current_file_changed(self, index, _previous):
        if self.hasFocus():
            self.show_row_actions(index)

    def show_row_actions(self, index):
        self.action_row = QPersistentModelIndex(index)
        self.position_row_actions()

    def position_row_actions(self):
        rect = self.visualRect(QModelIndex(self.action_row))
        visible = self.action_row.isValid() and self.viewport().rect().contains(rect)
        if visible:
            self.more.move(self.row_menu_rect(rect).topLeft())
            self.more.raise_()
        self.more.setVisible(visible)

    def row_menu_rect(self, rect):
        return QRect(rect.right() + 1 - tokens.SPACE_12 - self.more.width(),
                     rect.top() + (rect.height() - tokens.SPACE_4 - self.more.height()) // 2,
                     self.more.width(), self.more.height())

    def open_row_menu(self):
        if self.action_row.isValid():
            self.moreRequested.emit(self.more.geometry().center())

    def mouseDoubleClickEvent(self, event):
        if self.is_play_click(event):
            self.skip_play_release = True
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item is not None and self.is_play_click(event):
            if not self.skip_play_release:
                self.playRequested.emit(item)
            self.skip_play_release = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def is_play_click(self, event):
        return event.button() == Qt.MouseButton.LeftButton and event.position().x() < tokens.SPACE_48

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem():
            self.playRequested.emit(self.currentItem())
            event.accept()
            return
        super().keyPressEvent(event)


class VideoFileDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(0, tokens.FILE_ROW_HEIGHT)

    def paint(self, painter, option, index):
        name, facts, progress = index.data(Qt.ItemDataRole.UserRole + 1)
        bounds = option.rect.adjusted(0, 0, 0, -tokens.SPACE_4)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(tokens.HOVER if hover or selected else tokens.SURFACE))
        painter.setPen(QColor(tokens.ACCENT_TEXT) if focused else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(bounds.adjusted(0, 0, -1, -1), tokens.CONTROL_RADIUS, tokens.CONTROL_RADIUS)
        glyph = QRect(bounds.x() + tokens.SPACE_16, bounds.center().y() - tokens.ICON_SIZE // 2,
                      tokens.ICON_SIZE, tokens.ICON_SIZE)
        if hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.ACCENT_SURFACE))
            painter.drawRoundedRect(glyph.adjusted(-tokens.SPACE_8, -tokens.SPACE_8,
                                                    tokens.SPACE_8, tokens.SPACE_8),
                                    tokens.CONTROL_RADIUS, tokens.CONTROL_RADIUS)
        icon('play' if hover else 'video', tokens.ACCENT_TEXT if hover else tokens.TEXT_SECONDARY, hover).paint(painter, glyph)
        caption = bounds.adjusted(tokens.SPACE_48, tokens.SPACE_8, -tokens.SPACE_48, 0)
        caption.setHeight(tokens.BODY_LINE)
        font = QFont(option.font)
        font.setPixelSize(tokens.BODY)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_PRIMARY))
        alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(caption, alignment,
                         painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, caption.width()))
        caption.translate(0, tokens.BODY_LINE)
        caption.setHeight(tokens.AUXILIARY_LINE)
        font.setPixelSize(tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_SECONDARY))
        painter.drawText(caption, alignment,
                         painter.fontMetrics().elidedText(facts, Qt.TextElideMode.ElideRight, caption.width()))
        if progress is not None:
            track = QRect(caption.x(), caption.bottom() + tokens.SPACE_4, caption.width(), tokens.SPACE_4)
            unplayed = QColor(Qt.GlobalColor.white)
            unplayed.setAlpha(tokens.FILE_TRACK_ALPHA)
            painter.fillRect(track, unplayed)
            track.setWidth(round(track.width() * progress))
            painter.fillRect(track, QColor(tokens.ACCENT))
        painter.restore()


class StillPreviewDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        view = self.parent()
        bounds = view.iconSize()
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        size = bounds * tokens.DETAIL_STILL_HOVER_SCALE if hover else bounds
        area = QRect(QPoint(), size)
        area.moveCenter(option.rect.center())
        thumbnail = index.data(Qt.ItemDataRole.DecorationRole)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(option.rect)
        shape = QPainterPath()
        shape.addRoundedRect(area, tokens.CARD_RADIUS, tokens.CARD_RADIUS)
        painter.fillPath(shape, QColor(tokens.ELEVATED))
        if thumbnail is not None and not thumbnail.isNull():
            painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
            ratio = view.devicePixelRatioF()
            pixmap = thumbnail.pixmap(bounds * ratio).scaled(size * ratio, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                            Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(ratio)
            origin = QPoint(round(area.center().x() - (pixmap.width() / ratio - 1) / 2),
                            round(area.center().y() - (pixmap.height() / ratio - 1) / 2))
            painter.drawPixmap(origin, pixmap)
        else:
            empty = QRect(QPoint(), QSize(tokens.SPACE_24, tokens.SPACE_24))
            empty.moveCenter(area.center())
            icon('grid', tokens.TEXT_TERTIARY).paint(painter, empty)
        painter.restore()
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.save()
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.drawRoundedRect(area, tokens.CARD_RADIUS, tokens.CARD_RADIUS)
            painter.restore()
