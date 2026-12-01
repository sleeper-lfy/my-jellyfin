"""Shared media-library controls: vector icons, stateful actions and wrapping chips."""
from functools import lru_cache
import sys
from PySide6.QtCore import Qt,QSize,QRect,QRectF,QPoint,QByteArray
from PySide6.QtGui import QIcon,QIconEngine,QPixmap,QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication,QPushButton,QLayout,QSizePolicy,QLabel,QStyle
from PySide6.QtGui import QPalette

from . import design_tokens as tokens


def motion_allowed():
    """Windows exposes the client-area animation preference separately from Qt."""
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes

        enabled = wintypes.BOOL()
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    app = QApplication.instance()
    return bool(app and app.isEffectEnabled(Qt.UIEffect.UI_General)
                and app.style().styleHint(QStyle.StyleHint.SH_Widget_Animate))


class ElidedLabel(QLabel):
    """Single-line status text never changes the surrounding layout."""
    def __init__(self,text='',parent=None):
        super().__init__(text,parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.setFixedHeight(tokens.CONTROL_HEIGHT - tokens.SPACE_4)
    def setText(self,text):
        super().setText(text);self.setToolTip(text)
    def paintEvent(self,event):
        painter=QPainter(self);painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        text=self.fontMetrics().elidedText(self.text().replace('\n',' '),Qt.TextElideMode.ElideMiddle,self.contentsRect().width())
        painter.drawText(self.contentsRect(),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,text)

PATHS={
    'heart':'M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z',
    'bookmark':'M6 3h12v18l-6-4-6 4V3Z',
    'star':'m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z',
    'filter':'M4 6h16M7 12h10M10 18h4',
    'close':'m6 6 12 12M6 18 18 6',
    'more':'M5 12h.01M12 12h.01M19 12h.01',
    'play':'m8 5 11 7-11 7V5Z',
    'check':'m5 12 4 4L19 6',
    'chevron':'m6 9 6 6 6-6',
    'chevron-left':'m15 5-7 7 7 7',
    'chevron-right':'m9 5 7 7-7 7',
    'back':'m14 5-7 7 7 7M7 12h14',
    'search':'M21 21 16 16M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
    'shuffle':'m16 3 4 4-4 4M4 17 14 7h6M4 7h3l10 10h3m-4-4 4 4-4 4',
    'settings':'M20.00 12.00L21.81 13.95L21.24 15.83L18.65 16.44L17.66 17.66L17.56 20.31L15.83 21.24L13.56 19.85L12.00 20.00L10.05 21.81L8.17 21.24L7.56 18.65L6.34 17.66L3.69 17.56L2.76 15.83L4.15 13.56L4.00 12.00L2.19 10.05L2.76 8.17L5.35 7.56L6.34 6.34L6.44 3.69L8.17 2.76L10.44 4.15L12.00 4.00L13.95 2.19L15.83 2.76L16.44 5.35L17.66 6.34L20.31 6.44L21.24 8.17L19.85 10.44Z M16 12a4 4 0 1 0-8 0 4 4 0 0 0 8 0',
    'folder':'M3 6h7l2 2h9v12H3V6Z',
    'plus':'M12 5v14M5 12h14',
    'ban':'M5 5l14 14M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
    'sparkle':'M12 3 14 10 21 12 14 14 12 21 10 14 3 12 10 10Z',
    'beauty':'M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18ZM9 10h.01M15 10h.01M9 15a4 4 0 0 0 6 0',
    'menu':'M4 6h16M4 12h16M4 18h16',
    'home':'m3 10 9-7 9 7v10h-6v-6H9v6H3z',
    'movie':'M3 9h18v11H3zM3 9l-1-5 18-2 1 5M7 4l3 4m4-5 3 4',
    'series':'M3 6h18v13H3zM8 3l4 3 4-3m-7 18h6',
    'vr':'M5 7h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-4l-3-3-3 3H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2zM8 11h.01M16 11h.01',
    'fans':'m12 3 3 5 6 1-4 4 1 6-6-3-6 3 1-6-4-4 6-1zm7 14 2 3M5 17l-2 3',
    'video':'M4 5h16v14H4zM10 9l5 3-5 3z',
    'people':'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 9v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2',
    'compass':'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm4 5-2 6-6 2 2-6z',
    'playlist':'M4 6h16M4 11h16M4 16h9m3-2 4 3-4 3z',
    'stats':'M4 4v16h16M8 16v-4m5 4V8m5 8V5',
    'library':'M4 4h4v16H4zM10 4h4v16h-4zm6 1 4-1 3 15-4 1z',
    'tasks':'M8 4H5v17h14V4h-3M9 3h6v4H9zm0 9 2 2 4-4m-6 7h6',
    'grid':'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    'arrow-down':'M12 4v16m-5-5 5 5 5-5',
    'arrow-up':'M12 20V4m-5 5 5-5 5 5',
    'refresh':'M20 7v5h-5M20 12a8 8 0 1 0-2 5',
    'copy':'M8 8h12v12H8zM16 4H4v12',
    'image':'M3 4h18v16H3zM3 17l5-5 4 4 3-3 6 6M15 8h.01',
}


class SvgIconEngine(QIconEngine):
    """Render the original SVG at Qt's requested size and device pixel ratio."""

    def __init__(self, name, color, filled, disabled_opacity):
        super().__init__()
        self.name, self.color, self.filled = name, color, filled
        self.disabled_opacity = disabled_opacity
        self.normal = self.renderer(color)
        self.disabled = self.renderer(tokens.TEXT_DISABLED) if disabled_opacity is None else self.normal

    def renderer(self, color):
        fill = color if self.filled else 'none'
        path = PATHS[self.name]
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path d="{path}" fill="{fill}" stroke="{color}" stroke-width="{tokens.ICON_STROKE}" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>'
        )
        return QSvgRenderer(QByteArray(svg.encode()))

    def clone(self):
        return SvgIconEngine(self.name, self.color, self.filled, self.disabled_opacity)

    def paint(self, painter, rect, mode, state):
        side = min(rect.width(), rect.height())
        square = QRectF(rect.x() + (rect.width() - side) / 2,
                        rect.y() + (rect.height() - side) / 2, side, side)
        renderer = self.disabled if mode == QIcon.Mode.Disabled else self.normal
        if mode == QIcon.Mode.Disabled and self.disabled_opacity is not None:
            painter.save()
            painter.setOpacity(painter.opacity() * self.disabled_opacity)
            renderer.render(painter, square)
            painter.restore()
        else:
            renderer.render(painter, square)

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1)

    def scaledPixmap(self, size, mode, state, scale):
        pixmap = QPixmap(size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        return pixmap


@lru_cache(maxsize=128)
def icon(name, color=tokens.TEXT_PRIMARY, filled=False, *, disabled_opacity=None):
    return QIcon(SvgIconEngine(name, color, filled, disabled_opacity))


class ActionButton(QPushButton):
    def __init__(self,text,name,callback=None,*,checked=None,accent=tokens.ACCENT_TEXT,inactive=tokens.TEXT_PRIMARY,parent=None):
        super().__init__(text,parent)
        self.symbol,self.accent=name,accent
        self.inactive = inactive
        self.setObjectName('stateAction' if checked is not None else 'quietAction')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(tokens.ICON_SIZE,tokens.ICON_SIZE));self.setAccessibleName(text)
        if checked is not None:
            self.setCheckable(True);self.setChecked(checked)
            self.toggled.connect(self.update_icon)
        self.update_icon()
        if callback:self.clicked.connect(callback)

    def update_icon(self,*_):
        active=self.isCheckable() and self.isChecked()
        self.setIcon(icon(self.symbol,self.accent if active else self.inactive,active and self.symbol in {'heart','bookmark','star'}))
        self.setAccessibleDescription('已选中' if active else '未选中' if self.isCheckable() else '')

    def icon_only(self,tip=None):
        self.setToolTip(tip or self.text());self.setText('')
        self.setProperty('lumenAction', 'icon')
        self.setFixedSize(tokens.CONTROL_HEIGHT, tokens.CONTROL_HEIGHT)
        return self


class FlowLayout(QLayout):
    def __init__(self,parent=None,spacing=tokens.SPACE_8):
        super().__init__(parent);self.items=[];self.setContentsMargins(0,0,0,0);self.setSpacing(spacing)
    def addItem(self,item):self.items.append(item)
    def count(self):return len(self.items)
    def itemAt(self,index):return self.items[index] if 0<=index<len(self.items) else None
    def takeAt(self,index):return self.items.pop(index) if 0<=index<len(self.items) else None
    def expandingDirections(self):return Qt.Orientation(0)
    def hasHeightForWidth(self):return True
    def heightForWidth(self,width):return self.arrange(QRect(0,0,width,0),True)
    def setGeometry(self,rect):super().setGeometry(rect);self.arrange(rect,False)
    def sizeHint(self):return self.minimumSize()
    def minimumSize(self):
        size=QSize()
        for item in self.items:
            if not item.isEmpty():size=size.expandedTo(item.minimumSize())
        return size
    def arrange(self,rect,test):
        x,y,height=rect.x(),rect.y(),0
        for item in self.items:
            if item.isEmpty():continue
            size=item.sizeHint();width=min(size.width(),max(0,rect.width()))
            if x>rect.x() and x+width>rect.right()+1:x=rect.x();y+=height+self.spacing();height=0
            if not test:item.setGeometry(QRect(QPoint(x,y),QSize(width,size.height())))
            x+=width+self.spacing();height=max(height,size.height())
        return y+height-rect.y()


def chip(text,callback=None,removable=False):
    control=QPushButton(text)
    control.setObjectName('filterChip' if removable else 'metadataChip')
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    control.setToolTip(text);control.setMaximumWidth(260)
    control.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed)
    if removable:
        control.setIcon(icon('close', tokens.TEXT_SECONDARY))
        control.setIconSize(QSize(tokens.AUXILIARY, tokens.AUXILIARY))
        control.setAccessibleName('移除筛选：'+text)
    if callback:control.clicked.connect(callback)
    return control
