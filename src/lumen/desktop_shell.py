"""Shared navigation and search controls for the desktop window."""
from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import design_tokens as tokens
from .components import icon


class NavigationButton(QPushButton):
    def __init__(self, caption, symbol, action, *, selectable=True):
        super().__init__(caption)
        self.symbol = symbol
        self.compact = False
        self.setObjectName('sidebarEntry')
        self.setFixedHeight(tokens.NAV_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(caption)
        self.setToolTip(caption)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setCheckable(selectable)
        self.clicked.connect(action)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        bounds = self.rect().adjusted(1, 1, -1, -1)
        active = self.isChecked()
        if active or self.isDown() or self.underMouse():
            if self.isDown():
                background = QColor(tokens.PRESSED)
            elif active:
                background = QColor(tokens.ACCENT)
                background.setAlpha(tokens.NAV_SELECTED_ALPHA)
            else:
                background = QColor(tokens.HOVER)
            painter.setBrush(background)
            painter.drawRoundedRect(bounds, tokens.CONTROL_RADIUS, tokens.CONTROL_RADIUS)
        if self.hasFocus():
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(bounds, tokens.CONTROL_RADIUS, tokens.CONTROL_RADIUS)
        foreground = tokens.ACCENT_TEXT if active else tokens.TEXT_PRIMARY
        if not self.isEnabled():
            foreground = tokens.TEXT_DISABLED
        size = tokens.ICON_SIZE
        left = (self.width() - size) // 2 if self.compact else tokens.SPACE_12
        icon(self.symbol, foreground).paint(painter, QRect(left, (self.height() - size) // 2, size, size))
        if not self.compact:
            left += size + tokens.NAV_ICON_GAP
            text_bounds = QRect(left, 0, self.width() - left - tokens.SPACE_12, self.height())
            font = QFont(self.font())
            font.setPixelSize(tokens.BODY)
            font.setWeight(QFont.Weight.Medium if active else QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(foreground))
            text = painter.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, text_bounds.width())
            painter.drawText(text_bounds, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class Sidebar(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setObjectName('sidebar')
        self.setWidgetResizable(True)
        self.setFixedWidth(tokens.SIDEBAR_WIDTH)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.expanded = True
        self.buttons = {}
        self.group_labels = []
        content = QWidget()
        self.navigation = QVBoxLayout(content)
        self.navigation.setContentsMargins(tokens.SPACE_8, tokens.SPACE_12, tokens.SPACE_8, tokens.SPACE_12)
        self.navigation.setSpacing(0)
        self.setWidget(content)

    def add_group(self, caption):
        group = QLabel(caption)
        group.setObjectName('navGroup')
        group.setContentsMargins(tokens.SPACE_12, tokens.NAV_GROUP_TOP_GAP, 0, tokens.SPACE_8)
        font = QFont(group.font())
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, tokens.NAV_GROUP_LETTER_SPACING)
        group.setFont(font)
        self.navigation.addWidget(group)
        self.group_labels.append(group)

    def add_entry(self, key, caption, symbol, action, *, selectable=True):
        button = NavigationButton(caption, symbol, action, selectable=selectable)
        self.buttons[key] = button
        self.navigation.addWidget(button)

    def toggle(self):
        self.expanded = not self.expanded
        self.setFixedWidth(tokens.SIDEBAR_WIDTH if self.expanded else tokens.SIDEBAR_COLLAPSED_WIDTH)
        for group in self.group_labels:
            group.setVisible(self.expanded)
        for button in self.buttons.values():
            button.compact = not self.expanded
            button.update()


class HeaderSearch(QFrame):
    def __init__(self, submit):
        super().__init__()
        self.setObjectName('headerSearch')
        self.setFixedHeight(tokens.NAV_HEIGHT)
        self.setMaximumWidth(400)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_8, 0, tokens.SPACE_8, 0)
        layout.setSpacing(tokens.SPACE_4)
        leading = QPushButton(icon('search', tokens.TEXT_SECONDARY), '')
        leading.setObjectName('searchIcon')
        leading.setAccessibleName('搜索媒体库')
        leading.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        leading.setFixedSize(tokens.SPACE_24, tokens.SPACE_24)
        leading.setIconSize(QSize(tokens.ICON_SIZE, tokens.ICON_SIZE))
        leading.clicked.connect(self.focus_search)
        layout.addWidget(leading)
        self.field = QLineEdit()
        self.field.setObjectName('globalSearch')
        self.field.setAccessibleName('搜索媒体库')
        self.field.setPlaceholderText('搜索媒体库')
        self.field.setClearButtonEnabled(True)
        self.field.returnPressed.connect(submit)
        self.field.installEventFilter(self)
        layout.addWidget(self.field, 1)
        shortcut = QLabel('Ctrl+K')
        shortcut.setObjectName('searchShortcut')
        layout.addWidget(shortcut, 0, Qt.AlignmentFlag.AlignVCenter)

    def focus_search(self):
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.field.selectAll()

    def eventFilter(self, target, event):
        if target is self.field and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.setProperty('searchActive', event.type() == QEvent.Type.FocusIn)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()
        return super().eventFilter(target, event)
