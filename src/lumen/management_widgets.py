"""Shared Qt controls for the desktop settings and management dialogs."""
from PySide6.QtCore import QEvent, QRect, QRectF, Qt, Slot
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QCheckBox, QComboBox, QDialog,
    QFormLayout, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate,
    QSizeGrip, QStackedWidget, QTableWidget, QVBoxLayout, QWidget,
)

from . import design_tokens as tokens
from .components import ActionButton, icon

STATUS_COLOR = Qt.ItemDataRole.UserRole + 3


def text_label(text, role='managementHint'):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName(role)
    label.setWordWrap(True)
    return label


def transfer_panel():
    panel = QFrame()
    panel.setObjectName('transferPanel')
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(*(tokens.SPACE_12,) * 4)
    layout.setSpacing(tokens.SPACE_8)
    return panel, layout


def action(text, callback, *, primary=False):
    control = QPushButton(text)
    control.setObjectName('managementPrimary' if primary else 'managementSecondary')
    control.setFixedHeight(tokens.CONTROL_HEIGHT)
    control.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    control.clicked.connect(callback)
    return control


class DialogTitle(QLabel):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)


class DialogResizeGrip(QSizeGrip):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(tokens.SCROLL_THUMB if self.underMouse() else tokens.BORDER))
        edge = self.width() - 2
        for span in (tokens.SPACE_4, tokens.SPACE_8):
            painter.drawLine(edge - span, edge, edge, edge - span)


class ManagementDialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(title)
        self.setObjectName('managementWindow')
        outer = QVBoxLayout(self)
        outer.setContentsMargins(tokens.SPACE_12, tokens.SPACE_12, tokens.SPACE_12, tokens.SPACE_16)
        self.surface = QFrame()
        self.surface.setObjectName('managementDialog')
        outer.addWidget(self.surface)
        shadow = QGraphicsDropShadowEffect(self.surface)
        shade = QColor(Qt.GlobalColor.black)
        shade.setAlpha(110)
        shadow.setColor(shade)
        shadow.setBlurRadius(tokens.SPACE_16)
        shadow.setOffset(0, tokens.SPACE_4)
        self.surface.setGraphicsEffect(shadow)

        shell = QVBoxLayout(self.surface)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        title_frame, title_row = self.bar('managementTitlebar')
        heading = DialogTitle(title)
        heading.setObjectName('managementTitle')
        title_row.addWidget(heading, 1)
        close = ActionButton('关闭窗口', 'close', self.close).icon_only('关闭窗口')
        close.setObjectName('managementClose')
        title_row.addWidget(close)
        shell.addWidget(title_frame)

        body = QWidget()
        self.content = QVBoxLayout(body)
        self.content.setContentsMargins(tokens.SPACE_24, tokens.SPACE_16, tokens.SPACE_24, tokens.SPACE_16)
        self.content.setSpacing(tokens.SPACE_12)
        shell.addWidget(body, 1)

        footer_frame, self.footer = self.bar('managementFooter')
        shell.addWidget(footer_frame)
        self.grip = DialogResizeGrip(self)
        self.grip.setFixedSize(tokens.SPACE_12, tokens.SPACE_12)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.grip.move(self.width() - tokens.SPACE_24, self.height() - tokens.SPACE_24)
        self.grip.raise_()

    @staticmethod
    def bar(name):
        frame = QFrame()
        frame.setObjectName(name)
        row = QHBoxLayout(frame)
        row.setContentsMargins(tokens.SPACE_24, tokens.SPACE_12, tokens.SPACE_24, tokens.SPACE_12)
        row.setSpacing(tokens.SPACE_8)
        return frame, row


class Switch(QCheckBox):
    """A keyboard-operable checkbox with a switch track and thumb."""

    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedSize(tokens.SWITCH_WIDTH, tokens.CONTROL_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1 if self.isEnabled() else .52)
        bounds = QRectF(2, (self.height() - tokens.SWITCH_TRACK_HEIGHT) / 2,
                        self.width() - 4, tokens.SWITCH_TRACK_HEIGHT)
        checked = self.isChecked()
        track = tokens.ACCENT if checked else tokens.HOVER if self.underMouse() else tokens.SURFACE
        painter.setBrush(QColor(track))
        painter.setPen(QColor(tokens.ACCENT_TEXT if self.hasFocus() else track if checked else tokens.SCROLL_THUMB))
        radius = bounds.height() / 2
        painter.drawRoundedRect(bounds, radius, radius)
        thumb = tokens.SPACE_12
        x = bounds.right() - thumb - tokens.SPACE_4 if checked else bounds.left() + tokens.SPACE_4
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.ON_ACCENT if checked else tokens.TEXT_SECONDARY))
        painter.drawEllipse(QRectF(x, bounds.center().y() - thumb / 2, thumb, thumb))


def setting_row(title, description, control):
    row = QWidget()
    row.setObjectName('settingRow')
    layout = QHBoxLayout(row)
    layout.setContentsMargins(tokens.SPACE_12, tokens.SPACE_8, tokens.SPACE_12, tokens.SPACE_8)
    layout.setSpacing(tokens.SPACE_16)
    labels = QVBoxLayout()
    labels.setSpacing(tokens.SPACE_4)
    name = text_label(title, 'settingName')
    name.setBuddy(control)
    labels.addWidget(name)
    hint = description if isinstance(description, QLabel) else text_label(description)
    hint.setObjectName(hint.objectName() or 'managementHint')
    if isinstance(description, QLabel) or description:
        labels.addWidget(hint)
    layout.addLayout(labels, 1)
    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


class SettingForm(QFormLayout):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVerticalSpacing(tokens.SPACE_12)
        self.setHorizontalSpacing(tokens.SPACE_16)
        self.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

    def addRow(self, *fields):
        if len(fields) == 2 and isinstance(fields[0], str) and fields[0]:
            title, field = fields
            caption = text_label(title, 'settingName')
            if isinstance(field, QWidget):
                caption.setBuddy(field)
            fields = (caption, field)
        super().addRow(*fields)

    def add_setting(self, title, description, field):
        captions = QWidget()
        column = QVBoxLayout(captions)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(tokens.SPACE_4)
        caption = text_label(title, 'settingName')
        if isinstance(field, QWidget):
            caption.setBuddy(field)
        column.addWidget(caption)
        column.addWidget(text_label(description))
        super().addRow(captions, field)


def compact_controls(widget):
    for field in widget.findChildren(QWidget):
        if isinstance(field, (QComboBox, QAbstractSpinBox, QLineEdit)):
            if not isinstance(field.parentWidget(), (QComboBox, QAbstractSpinBox)):
                field.setFixedHeight(tokens.CONTROL_HEIGHT)
        if isinstance(field, QPushButton):
            field.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class EmptyPanel(QFrame):
    def __init__(self, symbol, title, hint, control=None):
        super().__init__()
        self.setObjectName('managementEmpty')
        row = QVBoxLayout(self)
        row.setContentsMargins(tokens.SPACE_16, tokens.SPACE_24, tokens.SPACE_16, tokens.SPACE_24)
        row.setSpacing(tokens.SPACE_8)
        row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph = QLabel()
        glyph.setPixmap(icon(symbol, tokens.ACCENT_TEXT).pixmap(tokens.SPACE_32, tokens.SPACE_32))
        self.title = text_label(title, 'managementGroup')
        caption = text_label(hint)
        for child in (glyph, self.title, caption):
            child.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(child, alignment=Qt.AlignmentFlag.AlignHCenter)
        if control is not None:
            row.addWidget(control, alignment=Qt.AlignmentFlag.AlignHCenter)


class EmptyListStack(QStackedWidget):
    def __init__(self, view, symbol, title, hint):
        super().__init__()
        self.addWidget(view)
        self.addWidget(EmptyPanel(symbol, title, hint))
        self.list_model = view.model()
        self.list_model.rowsInserted.connect(self.show_content)
        self.list_model.rowsRemoved.connect(self.show_content)
        self.list_model.modelReset.connect(self.show_content)
        self.show_content()

    @Slot()
    def show_content(self):
        self.setCurrentIndex(0 if self.list_model.rowCount() else 1)


class ManagementTable(QTableWidget):
    def __init__(self, headers):
        super().__init__(0, len(headers))
        self.setObjectName('managementTable')
        self.setHorizontalHeaderLabels(headers)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setDefaultSectionSize(tokens.TABLE_ROW_HEIGHT)
        self.verticalHeader().hide()
        self.setWordWrap(False)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setMouseTracking(True)
        self.hovered_row = -1
        self.viewport().installEventFilter(self)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setItemDelegate(ManagementRow(self))

    def eventFilter(self, watched, event):
        if watched is self.viewport() and event.type() in (QEvent.Type.MouseMove, QEvent.Type.Leave):
            row = self.rowAt(event.position().toPoint().y()) if event.type() == QEvent.Type.MouseMove else -1
            if row != self.hovered_row:
                self.hovered_row = row
                self.viewport().update()
        return super().eventFilter(watched, event)


class ManagementRow(QStyledItemDelegate):
    def paint(self, painter, option, index):
        painter.save()
        painter.setClipRect(option.rect)
        if option.state & QStyle.StateFlag.State_Selected:
            background = tokens.ACCENT_SURFACE
        elif index.row() == self.parent().hovered_row:
            background = tokens.HOVER
        else:
            background = tokens.ELEVATED if index.row() % 2 else tokens.SURFACE
        painter.fillRect(option.rect, QColor(background))
        bounds = option.rect.adjusted(tokens.SPACE_12, 0, -tokens.SPACE_8, 0)
        color = index.data(STATUS_COLOR)
        font = QFont(option.font)
        font.setPixelSize(tokens.AUXILIARY if color else tokens.BODY)
        font.setWeight(QFont.Weight.Normal)
        if color:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            dot = QRectF(bounds.left(), bounds.center().y() - 3, 6, 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawEllipse(dot)
            bounds.setLeft(bounds.left() + tokens.SPACE_12)
        decoration = index.data(Qt.ItemDataRole.DecorationRole)
        if decoration is not None:
            glyph = QRect(bounds.left(), bounds.center().y() - tokens.ICON_SIZE // 2, tokens.ICON_SIZE, tokens.ICON_SIZE)
            decoration.paint(painter, glyph)
            bounds.setLeft(bounds.left() + tokens.ICON_SIZE + tokens.SPACE_8)
        painter.setPen(QColor(color or tokens.TEXT_PRIMARY))
        painter.setFont(font)
        text = painter.fontMetrics().elidedText(index.data() or '', Qt.TextElideMode.ElideRight, max(0, bounds.width()))
        painter.drawText(bounds, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
        painter.restore()
