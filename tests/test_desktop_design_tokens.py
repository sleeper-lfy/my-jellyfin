"""Exercise the shared Qt drawing and input contracts at the design-system boundary."""

import pytest
from PySide6.QtCore import QModelIndex, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from lumen import design_tokens as tokens
from lumen.catalog_widgets import detail_backdrop
from lumen.components import ActionButton, icon
from lumen.theme import STYLE
from lumen.ui import PosterDelegate, PosterList


def contrast(first, second):
    def luminance(hex_color):
        rgb = QColor(hex_color).getRgbF()[:3]
        linear = [channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
                  for channel in rgb]
        return sum(channel * factor for channel, factor in zip(linear, (.2126, .7152, .0722)))

    dark, light = sorted((luminance(first), luminance(second)))
    return (light + .05) / (dark + .05)


def test_readable_text_on_all_shared_surfaces_and_button_states():
    for surface in (tokens.BASE, tokens.SURFACE, tokens.ELEVATED, tokens.HOVER, tokens.PRESSED):
        for text in (tokens.TEXT_PRIMARY, tokens.TEXT_SECONDARY, tokens.TEXT_TERTIARY):
            assert contrast(text, surface) >= 4.5
    for surface in (tokens.ACCENT, tokens.ACCENT_HOVER, tokens.ACCENT_PRESSED):
        assert contrast(tokens.ON_ACCENT, surface) >= 4.5
    assert contrast(tokens.ACCENT_TEXT, tokens.ACCENT_SURFACE) >= 4.5


def test_detail_hero_text_remains_readable_on_a_white_poster(qapp):
    poster = QPixmap(200, 300)
    poster.fill(Qt.GlobalColor.white)
    artwork = detail_backdrop(poster, QSize(1024, 332), 224).toImage()
    for x in (224, 350, 720):
        for y in (0, 32, 90, 160, 230, 331):
            background = artwork.pixelColor(x, y)
            for text in (tokens.TEXT_PRIMARY, tokens.TEXT_SECONDARY, tokens.ACCENT_TEXT):
                assert contrast(text, background) >= 4.5


def test_action_variants_stay_compact_and_keyboard_reachable(qapp):
    panel = QWidget()
    panel.setStyleSheet(STYLE)
    layout = QVBoxLayout(panel)
    primary = QPushButton('继续播放')
    primary.setObjectName('primary')
    secondary = QPushButton('取消')
    ghost = ActionButton('筛选', 'filter')
    icon_only = ActionButton('设置', 'settings').icon_only()
    for button in (primary, secondary, ghost, icon_only):
        layout.addWidget(button)
    panel.show()
    qapp.processEvents()
    try:
        assert [button.height() for button in (primary, secondary, ghost, icon_only)] == [
            tokens.PRIMARY_HEIGHT, tokens.CONTROL_HEIGHT, tokens.CONTROL_HEIGHT, tokens.CONTROL_HEIGHT
        ]
        assert icon_only.width() == tokens.CONTROL_HEIGHT
        assert icon_only.accessibleName() == icon_only.toolTip() == '设置'
        primary.setFocus()
        QTest.keyClick(primary, Qt.Key.Key_Tab)
        assert secondary.hasFocus()
        ghost.setEnabled(False)
        QTest.keyClick(secondary, Qt.Key.Key_Tab)
        assert icon_only.hasFocus()
    finally:
        panel.close()


@pytest.mark.parametrize('scale', [1, 1.25, 1.5, 2])
def test_svg_is_rasterized_at_the_requested_device_size(qapp, scale):
    search = icon('search')
    size = QSize(tokens.ICON_SIZE, tokens.ICON_SIZE)
    normal = search.pixmap(size, scale, QIcon.Mode.Normal, QIcon.State.Off)
    disabled = search.pixmap(size, scale, QIcon.Mode.Disabled, QIcon.State.Off)
    assert normal.size() == disabled.size() == size * scale
    assert normal.devicePixelRatio() == disabled.devicePixelRatio() == scale
    assert normal.toImage() != disabled.toImage()
    assert normal.toImage().pixelColor(0, 0).alpha() == 0


def test_hover_eases_without_changing_card_rect_and_respects_reduced_motion(qapp, monkeypatch):
    view = PosterList(lambda _: None)
    view.setItemDelegate(PosterDelegate(view))
    view.resize(320, 440)
    item = QListWidgetItem()
    item.setData(Qt.ItemDataRole.UserRole, {'title': '海岸纪行', 'kind': 'movie'})
    view.addItem(item)
    view.show()
    qapp.processEvents()
    try:
        index = view.indexFromItem(item)
        initial = view.visualRect(index)
        monkeypatch.setattr('lumen.ui.motion_allowed', lambda: True)
        view._set_poster_hover(index)
        assert view.hover_progress(index) == 0
        view._hover_animation.setCurrentTime(tokens.MOTION_MS // 2)
        assert .5 < view.hover_progress(index) < 1
        assert view.visualRect(index) == initial
        monkeypatch.setattr('lumen.ui.motion_allowed', lambda: False)
        view._set_poster_hover(QModelIndex())
        assert view.hover_progress(index) == 0
        view._set_poster_hover(index)
        assert view.hover_progress(index) == 1
        assert view.visualRect(index) == initial
    finally:
        view.close()
