"""Qt stylesheet shared by desktop windows and dialogs."""

from pathlib import Path
from string import Template

from . import design_tokens as tokens

_chevron = (Path(__file__).parent / 'icons' / 'chevron-down.svg').as_posix()
_scroll_rgb = ', '.join(str(int(tokens.SCROLL_THUMB[index:index+2], 16)) for index in (1, 3, 5))
_home_scroll_thumb = f'rgba({_scroll_rgb}, {tokens.HOME_SCROLL_ALPHA})'
_arrow_rgb = ', '.join(str(int(tokens.ELEVATED[index:index+2], 16)) for index in (1, 3, 5))
_home_shelf_arrow = f'rgba({_arrow_rgb}, {tokens.HOME_SHELF_ARROW_ALPHA})'
_accent_rgb = ', '.join(str(int(tokens.ACCENT[index:index+2], 16)) for index in (1, 3, 5))
_detail_selected = f'rgba({_accent_rgb}, {tokens.DETAIL_SELECTED_ALPHA})'

STYLE = Template('''
* {
    font-family: "Segoe UI", "Noto Sans CJK SC", sans-serif;
    font-size: ${BODY}px; font-weight: $REGULAR;
}
QMainWindow, QDialog, QWidget#root { background: $BASE; color: $TEXT_PRIMARY; }
QWidget { color: $TEXT_PRIMARY; }
QFrame#header { background: $BASE; border-bottom: 1px solid $DIVIDER; }
QFrame#sidebar, QScrollArea#sidebar { background: $SURFACE; border-right: 1px solid $DIVIDER; }
QLabel#navGroup { color: $TEXT_TERTIARY; font-size: ${AUXILIARY}px; font-weight: $MEDIUM; }
QPushButton#sidebarEntry { border: 0; padding: 0; min-height: ${NAV_HEIGHT}px; max-height: ${NAV_HEIGHT}px; }
QLabel#brand {
    font-size: ${SECTION_TITLE}px; font-weight: $SEMIBOLD; padding: ${SPACE_4}px 0;
}
QLabel#heading { font-size: ${PAGE_TITLE}px; font-weight: $SEMIBOLD; }
QLabel#sectionTitle {
    font-size: ${SECTION_TITLE}px; font-weight: $SEMIBOLD; padding-top: ${SPACE_8}px;
}
QLabel#detailTitle { font-size: ${DETAIL_TITLE}px; font-weight: $SEMIBOLD; }
QLabel#detailSectionTitle { font-size: ${SECTION_TITLE}px; font-weight: $SEMIBOLD; }
QLabel#detailSecondaryText { color: $TEXT_SECONDARY; font-size: ${AUXILIARY}px; font-weight: $REGULAR; }
QLabel#detailEmptyTitle { color: $TEXT_PRIMARY; font-size: ${BODY}px; font-weight: $SEMIBOLD; }
QFrame#detailCard { background: $SURFACE; border-radius: ${CARD_RADIUS}px; }
QLineEdit#detailDownloadPath {
    color: $TEXT_SECONDARY; background: $BASE;
    font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans CJK SC", monospace;
    font-size: ${AUXILIARY}px;
}
QLabel#panelTitle { font-size: ${SECTION_TITLE}px; font-weight: $SEMIBOLD; }
QLabel#subtitle, QLabel#eyebrow { color: $TEXT_TERTIARY; font-size: ${AUXILIARY}px; }
QLabel#secondaryText { color: $TEXT_SECONDARY; }
QLabel#detailCover {
    background: $SURFACE; color: $ACCENT_TEXT; border: 1px solid $DIVIDER;
    border-radius: ${CARD_RADIUS}px; font-size: ${SPACE_48}px; font-weight: $MEDIUM;
}
QLabel#detailCover:focus { border-color: $ACCENT_TEXT; }
QLabel#insetHint {
    color: $TEXT_SECONDARY; background: $SURFACE; border-radius: ${CARD_RADIUS}px;
    padding: ${SPACE_16}px;
}
QLabel#selectionCount { color: $ACCENT_TEXT; font-weight: $MEDIUM; }
QLabel#filterLabel {
    color: $TEXT_SECONDARY; font-size: ${SUPPORTING}px; font-weight: $MEDIUM;
}
QLabel#metric { font-size: ${DETAIL_TITLE}px; font-weight: $SEMIBOLD; color: $ACCENT_TEXT; }
QLabel#sourceScore { color: $TEXT_SECONDARY; font-weight: $MEDIUM; }

QPushButton {
    background: $ELEVATED; color: $TEXT_PRIMARY; border: 1px solid $BORDER;
    border-radius: ${CONTROL_RADIUS}px; min-height: ${CONTROL_CONTENT_HEIGHT}px;
    padding: 0 ${SPACE_12}px; font-weight: $MEDIUM;
}
QPushButton:hover { background: $HOVER; border-color: $SCROLL_THUMB; }
QPushButton:pressed { background: $PRESSED; border-color: $SCROLL_THUMB; }
QPushButton:checked { background: $ACCENT_SURFACE; color: $ACCENT_TEXT; border-color: $ACCENT; }
QPushButton:checked:hover { background: $HOVER; }
QPushButton:checked:pressed { background: $PRESSED; }
QPushButton#quietAction, QPushButton[lumenAction="icon"] {
    background: transparent; border-color: transparent; padding: 0 ${SPACE_8}px;
}
QPushButton[lumenAction="icon"] { padding: 0; }
QPushButton#quietAction:hover, QPushButton[lumenAction="icon"]:hover { background: $HOVER; }
QPushButton#quietAction:pressed, QPushButton[lumenAction="icon"]:pressed { background: $PRESSED; }
QPushButton#quietAction:checked {
    background: $ACCENT_SURFACE; color: $ACCENT_TEXT;
}
QPushButton#quietAction:checked:hover { background: $HOVER; }
QPushButton#quietAction:checked:pressed { background: $PRESSED; }
QPushButton#primary {
    background: $ACCENT; border-color: $ACCENT; color: $ON_ACCENT;
    min-height: ${PRIMARY_CONTENT_HEIGHT}px;
}
QPushButton#primary:hover { background: $ACCENT_HOVER; border-color: $ACCENT_HOVER; }
QPushButton#primary:pressed { background: $ACCENT_PRESSED; border-color: $ACCENT_PRESSED; }
QPushButton#resourceAction {
    background: $SURFACE; text-align: left; padding: ${SPACE_8}px ${SPACE_16}px;
}
QPushButton#resourceAction:hover { background: $HOVER; }
QPushButton#resourceAction:pressed { background: $PRESSED; }
QPushButton#filterChip, QPushButton#metadataChip, QPushButton#scopeChip {
    border-radius: ${CHIP_RADIUS}px; font-size: ${AUXILIARY}px;
    color: $TEXT_SECONDARY;
}
QPushButton#filterChip, QPushButton#scopeChip:checked {
    background: $ACCENT_SURFACE; color: $ACCENT_TEXT; border-color: $BORDER;
}
QPushButton#filterChip:hover, QPushButton#scopeChip:checked:hover { border-color: $ACCENT; }
QPushButton#filterChip:pressed, QPushButton#scopeChip:checked:pressed { background: $PRESSED; }
QPushButton:focus, QPushButton#quietAction:focus,
QPushButton[lumenAction="icon"]:focus, QPushButton#filterChip:focus,
QPushButton#scopeChip:focus, QPushButton#metadataChip:focus, QPushButton#resourceAction:focus {
    border: 1px solid $ACCENT_TEXT;
}
QPushButton#primary:focus { border-color: $ON_ACCENT; }
QPushButton#openSmartList:enabled { background: $ACCENT_SURFACE; color: $ACCENT_TEXT; }
QPushButton#openSmartList:hover:enabled { background: $HOVER; }
QPushButton#openSmartList:pressed:enabled { background: $PRESSED; }
QPushButton#favoriteAction { background: transparent; border-color: $DIVIDER; }
QPushButton#favoriteAction:checked { color: $ACCENT_TEXT; }
QPushButton#favoriteAction:hover { background: $HOVER; }
QPushButton#favoriteAction:pressed { background: $PRESSED; }
QPushButton#favoriteAction:focus { border-color: $ACCENT_TEXT; }
QPushButton#detailSecondary, QPushButton#detailMore {
    background: transparent; border: 1px solid $BORDER;
}
QPushButton#detailSecondary { padding: 0 ${SPACE_12}px; color: $TEXT_SECONDARY; }
QPushButton#detailMore { padding: 0; }
QPushButton#detailSecondary:checked, QPushButton#detailSecondary[rated="true"] {
    color: $ACCENT_TEXT; background: $detail_selected;
}
QPushButton#detailSecondary:hover, QPushButton#detailMore:hover { background: $HOVER; }
QPushButton#detailSecondary:pressed, QPushButton#detailMore:pressed { background: $PRESSED; }
QPushButton#detailSecondary:focus, QPushButton#detailMore:focus { border-color: $ACCENT_TEXT; }
QPushButton#detailSecondary:checked:hover, QPushButton#detailSecondary[rated="true"]:hover {
    border-color: $ACCENT_TEXT; background: $detail_selected;
}
QPushButton[detailSectionAction="true"], QPushButton#quietAction[detailSectionAction="true"] {
    background: transparent; color: $TEXT_SECONDARY; border: 1px solid $BORDER; padding: 0 ${SPACE_8}px;
}
QPushButton[detailSectionAction="true"]:hover, QPushButton#quietAction[detailSectionAction="true"]:hover {
    background: $HOVER;
}
QPushButton[detailSectionAction="true"]:pressed, QPushButton#quietAction[detailSectionAction="true"]:pressed {
    background: $PRESSED;
}
QPushButton[detailSectionAction="true"]:focus, QPushButton#quietAction[detailSectionAction="true"]:focus {
    border-color: $ACCENT_TEXT;
}
QPushButton#quietAction[detailSourceLink="true"] { color: $TEXT_SECONDARY; font-size: ${AUXILIARY}px; }
QFrame#viewMode, QFrame#discoveryPanel, QFrame#statPanel {
    background: $SURFACE; border: 1px solid $DIVIDER; border-radius: ${CARD_RADIUS}px;
}
QPushButton#viewSegment {
    background: transparent; border: 1px solid transparent; border-radius: ${CONTROL_RADIUS}px;
    min-height: ${FIELD_CONTENT_HEIGHT}px; padding: 0 ${SPACE_8}px;
}
QPushButton#viewSegment:checked { background: $ACCENT_SURFACE; color: $ACCENT_TEXT; }
QPushButton#viewSegment:hover { background: $HOVER; }
QPushButton#viewSegment:pressed { background: $PRESSED; }
QPushButton#viewSegment:focus { border-color: $ACCENT_TEXT; }
QPushButton#discoveryLocalSearch { background: $ACCENT_SURFACE; color: $ACCENT_TEXT; border-color: $ACCENT_SURFACE; }
QPushButton#discoveryLocalSearch:hover { background: $HOVER; }
QPushButton#discoveryLocalSearch:pressed { background: $PRESSED; }
QPushButton#discoveryLocalSearch:focus { border-color: $ACCENT_TEXT; }
QToolButton#actorCredit {
    background: transparent; padding: ${SPACE_4}px;
    border: 1px solid transparent; border-radius: ${CARD_RADIUS}px;
}
QToolButton#actorCredit:hover { background: $HOVER; }
QToolButton#actorCredit:pressed { background: $PRESSED; }
QToolButton#actorCredit:focus { border-color: $ACCENT_TEXT; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#resourceAction:disabled,
QPushButton#filterChip:disabled, QPushButton#metadataChip:disabled, QPushButton#scopeChip:disabled,
QPushButton#stateAction:disabled, QPushButton#favoriteAction:disabled {
    background: $SURFACE; color: $TEXT_DISABLED; border-color: $DIVIDER;
}
QPushButton#quietAction:disabled, QPushButton[lumenAction="icon"]:disabled {
    color: $TEXT_DISABLED; background: transparent; border-color: transparent;
}
QPushButton#quietAction::menu-indicator, QPushButton[lumenAction="icon"]::menu-indicator {
    image: none; width: 0;
}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit {
    background: $SURFACE; color: $TEXT_PRIMARY; border: 1px solid $BORDER;
    border-radius: ${CONTROL_RADIUS}px; padding: ${SPACE_4}px ${SPACE_8}px;
    min-height: ${FIELD_CONTENT_HEIGHT}px;
    selection-background-color: $ACCENT_SURFACE; selection-color: $ACCENT_TEXT;
}
QLineEdit { placeholder-text-color: $TEXT_TERTIARY; }
QFrame#headerSearch { background: $SURFACE; border: 1px solid $DIVIDER; border-radius: ${CONTROL_RADIUS}px; }
QFrame#headerSearch:hover { border-color: $BORDER; }
QFrame#headerSearch[searchActive="true"] { border-color: $ACCENT_TEXT; }
QLineEdit#globalSearch { border: 0; padding: 0; background: transparent; }
QPushButton#searchIcon { border: 0; background: transparent; padding: 0; min-height: 0; }
QLabel#searchShortcut {
    color: $TEXT_SECONDARY; background: $ELEVATED; border-radius: ${SPACE_4}px;
    font-size: ${AUXILIARY}px; padding: 2px ${SPACE_4}px;
}
QLabel#homeSectionTitle { font-size: ${SECTION_TITLE}px; font-weight: $SEMIBOLD; }
QPushButton#homeMore {
    color: $ACCENT_TEXT; background: transparent; border-color: transparent;
    padding: 0 ${SPACE_8}px; font-size: ${SUPPORTING}px;
}
QPushButton#homeMore:hover { background: $HOVER; }
QPushButton#homeMore:pressed { background: $PRESSED; }
QPushButton#homeMore:focus { border-color: $ACCENT_TEXT; }
QPushButton#homeMore::menu-indicator { image: none; width: 0; }
QPushButton#homeShelfArrow, QPushButton#homeShelfArrow:disabled {
    min-height: 0; padding: 0; border: 1px solid transparent;
    border-radius: ${HOME_SHELF_ARROW_RADIUS}px; background: $home_shelf_arrow;
}
QPushButton#homeShelfArrow:hover:enabled { background: $HOVER; }
QPushButton#homeShelfArrow:pressed { background: $PRESSED; }
QPushButton#homeShelfArrow:focus { border-color: $ACCENT_TEXT; }
QLabel#homeEmptyShelf { color: $TEXT_SECONDARY; padding: ${SPACE_24}px; background: $SURFACE; border-radius: ${CARD_RADIUS}px; }
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover,
QTextEdit:hover, QPlainTextEdit:hover { border-color: $SCROLL_THUMB; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTextEdit:focus, QPlainTextEdit:focus { border-color: $ACCENT_TEXT; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled,
QTextEdit:disabled, QPlainTextEdit:disabled { color: $TEXT_DISABLED; border-color: $DIVIDER; }
QComboBox::drop-down { border: 0; width: ${SPACE_24}px; }
QComboBox::down-arrow { image: url("$chevron"); width: ${ICON_SIZE}px; height: ${ICON_SIZE}px; }
QComboBox QAbstractItemView, QAbstractItemView#filterSuggestions {
    background: $ELEVATED; border: 1px solid $BORDER; padding: ${SPACE_4}px;
    selection-background-color: $HOVER; selection-color: $TEXT_PRIMARY;
}
QAbstractItemView#filterSuggestions::item { padding: ${SPACE_4}px ${SPACE_8}px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
QListWidget, QTreeWidget, QTableWidget {
    background: transparent; alternate-background-color: $SURFACE; border: 0;
    border-radius: ${CARD_RADIUS}px;
}
QListWidget#posters { background: transparent; }
QListWidget#smartListChoices, QListWidget#managedMediaLibraries {
    background: $SURFACE; border: 1px solid $DIVIDER;
}
QListWidget::item { padding: ${SPACE_8}px; border-radius: ${CONTROL_RADIUS}px; }
QListWidget::item:selected, QTreeWidget::item:selected { background: $HOVER; }
QHeaderView::section { background: $SURFACE; color: $TEXT_SECONDARY; border: 0; padding: ${SPACE_8}px; }
QTabWidget::pane { border: 0; }
QTabBar::tab {
    background: transparent; color: $TEXT_SECONDARY;
    padding: ${SPACE_8}px ${SPACE_16}px; border-bottom: 2px solid transparent;
}
QTabBar::tab:hover { background: $HOVER; color: $TEXT_PRIMARY; }
QTabBar::tab:selected { color: $TEXT_PRIMARY; border-bottom-color: $ACCENT; }
QTabBar::tab:disabled { color: $TEXT_DISABLED; }
QProgressBar {
    background: $ELEVATED; border: 0; border-radius: ${SPACE_4}px;
    height: ${SPACE_8}px; text-align: center;
}
QProgressBar::chunk { background: $ACCENT; border-radius: ${SPACE_4}px; }
QProgressBar#statusProgress { min-height: 0; height: ${SPACE_4}px; border-radius: 2px; }
QProgressBar#statusProgress::chunk { border-radius: 2px; }
QPushButton#statusStop {
    color: $TEXT_TERTIARY; font-size: ${AUXILIARY}px; background: transparent;
    border-color: transparent; min-height: 0; padding: 0 ${SPACE_8}px;
}
QPushButton#statusStop:hover { background: $HOVER; }
QPushButton#statusStop:focus { border-color: $ACCENT_TEXT; }
QPushButton#statusStop:disabled { color: $TEXT_DISABLED; background: transparent; }
QSlider::groove:horizontal { height: ${SPACE_4}px; background: $BORDER; border-radius: 2px; }
QSlider::handle:horizontal {
    background: $TEXT_PRIMARY; width: ${ICON_SIZE}px; margin: -${SPACE_4}px 0;
    border-radius: ${CONTROL_RADIUS}px;
}
QSlider::handle:horizontal:focus { background: $ACCENT_TEXT; }
QSlider::handle:horizontal:disabled { background: $TEXT_DISABLED; }
QSlider::sub-page:horizontal { background: $ACCENT; }
QGroupBox {
    border: 1px solid $DIVIDER; border-radius: ${CARD_RADIUS}px;
    margin-top: ${SECTION_TITLE}px; padding-top: ${SPACE_16}px;
}
QGroupBox::title { subcontrol-origin: margin; left: ${SPACE_12}px; color: $TEXT_SECONDARY; }
QDialog#filterPanel { background: $SURFACE; border: 1px solid $BORDER; }
QFrame#filterFooter { border-top: 1px solid $DIVIDER; background: $SURFACE; }
QFrame#advancedFilters { background: $ELEVATED; border-radius: ${CARD_RADIUS}px; }
QFrame#personalBar { border-top: 1px solid $DIVIDER; }
QToolTip {
    background: $ELEVATED; color: $TEXT_PRIMARY; border: 1px solid $BORDER;
    border-radius: ${CONTROL_RADIUS}px; padding: ${SPACE_4}px ${SPACE_8}px;
}
QMenu {
    background: $ELEVATED; color: $TEXT_PRIMARY; border: 1px solid $BORDER;
    padding: ${SPACE_4}px; border-radius: ${CARD_RADIUS}px;
}
QMenu::item { padding: ${SPACE_8}px ${SPACE_24}px ${SPACE_8}px ${SPACE_12}px; }
QMenu::item:selected { background: $HOVER; }
QMenu::item:disabled { color: $TEXT_DISABLED; }
QMenu::separator {
    height: 1px; background: $DIVIDER; margin: ${SPACE_4}px ${SPACE_8}px;
}
QScrollBar:vertical { width: ${SPACE_8}px; background: transparent; }
QScrollBar:horizontal { height: ${SPACE_8}px; background: transparent; }
QScrollBar::handle {
    background: $SCROLL_THUMB; border-radius: ${SPACE_4}px;
}
QScrollBar::handle:vertical { min-height: ${SPACE_32}px; }
QScrollBar::handle:horizontal { min-width: ${SPACE_32}px; }
QScrollBar::handle:hover { background: $TEXT_DISABLED; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollArea#homePage QScrollBar::handle:vertical { background: $home_scroll_thumb; }
QScrollArea#homePage QScrollBar::handle:vertical:hover { background: $TEXT_DISABLED; }
''').substitute(vars(tokens), chevron=_chevron, home_scroll_thumb=_home_scroll_thumb,
                home_shelf_arrow=_home_shelf_arrow, detail_selected=_detail_selected)

STYLE += Template('''
QDialog#managementWindow { background: transparent; }
QFrame#managementDialog {
    background: $ELEVATED; border: 1px solid $BORDER; border-radius: ${DIALOG_RADIUS}px;
}
QFrame#managementTitlebar { border-bottom: 1px solid $DIVIDER; }
QFrame#managementFooter { border-top: 1px solid $DIVIDER; }
QLabel#managementTitle { font-size: ${DIALOG_TITLE}px; font-weight: $SEMIBOLD; }
QLabel#managementGroup { font-size: ${BODY}px; font-weight: $SEMIBOLD; }
QLabel#settingName { font-size: ${BODY}px; font-weight: $MEDIUM; }
QLabel#managementHint, QLabel#windowsStartupStatus, QLabel#windowsSilentStartupStatus,
QFrame#managementDialog QLabel#tmdbStatus, QFrame#managementDialog QLabel#javinizerStatus,
QFrame#managementDialog QLabel#updateChannel {
    font-size: ${AUXILIARY}px; font-weight: $REGULAR; color: $TEXT_SECONDARY;
}
QLabel#managementMuted { font-size: ${AUXILIARY}px; font-weight: $REGULAR; color: $TEXT_TERTIARY; }
QLabel#shortcutBadge {
    font-size: ${AUXILIARY}px; font-weight: $REGULAR; color: $TEXT_TERTIARY;
    border: 1px solid $BORDER; border-radius: ${SPACE_4}px; padding: 2px ${SPACE_8}px;
    background: $SURFACE;
}
QFrame#managementEmpty, QFrame#managementPanel, QFrame#settingsNavigation {
    background: $SURFACE; border: 1px solid $DIVIDER; border-radius: ${DIALOG_RADIUS}px;
}
QWidget#settingRow { background: $SURFACE; border-radius: ${CONTROL_RADIUS}px; }
QFrame#transferPanel {
    background: $SURFACE; border: 1px solid $DIVIDER; border-radius: ${DIALOG_RADIUS}px;
}
QLabel#transferIcon {
    background: $ACCENT_SURFACE; border-radius: ${CONTROL_RADIUS}px;
}
QLabel#transferTitle { font-size: ${SECTION_TITLE}px; font-weight: $SEMIBOLD; }
QLabel#transferError { color: $DANGER; font-size: ${SUPPORTING}px; }
QPlainTextEdit#transferPreview {
    background: $SURFACE; border: 1px solid transparent; padding: 0;
    color: $TEXT_SECONDARY; font-size: ${SUPPORTING}px;
}
QPlainTextEdit#transferPreview:focus { border-color: $ACCENT_TEXT; }
QRadioButton#transferChoice {
    min-height: ${CONTROL_CONTENT_HEIGHT}px; padding: 0 ${SPACE_12}px;
    background: $SURFACE; border: 1px solid $DIVIDER; border-radius: ${CONTROL_RADIUS}px;
}
QRadioButton#transferChoice:hover { background: $HOVER; }
QRadioButton#transferChoice:checked { background: $ACCENT_SURFACE; color: $ACCENT_TEXT; border-color: $ACCENT; }
QRadioButton#transferChoice:pressed { background: $PRESSED; }
QRadioButton#transferChoice:focus { border-color: $ACCENT_TEXT; }
QRadioButton#transferChoice:disabled { color: $TEXT_DISABLED; background: transparent; }
QPushButton#managementClose:hover { background: $HOVER; }
QPushButton#managementClose:pressed { background: $PRESSED; }
QPushButton#managementPrimary { background: $ACCENT; border-color: $ACCENT; color: $ON_ACCENT; }
QPushButton#managementPrimary:hover { background: $ACCENT_HOVER; border-color: $ACCENT_HOVER; }
QPushButton#managementPrimary:pressed { background: $ACCENT_PRESSED; border-color: $ACCENT_PRESSED; }
QPushButton#managementPrimary:focus { border-color: $ON_ACCENT; }
QPushButton#managementPrimary:disabled { background: $SURFACE; color: $TEXT_DISABLED; border-color: $DIVIDER; }
QPushButton#managementSecondary { background: $SURFACE; }
QPushButton#managementSecondary:hover { background: $HOVER; }
QPushButton#managementSecondary:pressed { background: $PRESSED; }
QPushButton#managementDanger { color: $DANGER; background: transparent; border-color: transparent; }
QPushButton#managementDanger:hover { background: $HOVER; }
QPushButton#managementDanger:pressed { background: $PRESSED; }
QPushButton#managementDanger:focus { border-color: $DANGER; }
QPushButton#settingsNavItem {
    text-align: left; padding: 0 ${SPACE_12}px; color: $TEXT_SECONDARY;
    background: transparent; border: 1px solid transparent; border-radius: ${CONTROL_RADIUS}px;
}
QPushButton#settingsNavItem:checked { color: $ACCENT_TEXT; background: $ACCENT_SURFACE; }
QPushButton#settingsNavItem:hover { background: $HOVER; }
QPushButton#settingsNavItem:pressed { background: $PRESSED; }
QPushButton#settingsNavItem:focus { border-color: $ACCENT_TEXT; }
QFrame#managementDialog QLineEdit, QFrame#managementDialog QComboBox,
QFrame#managementDialog QAbstractSpinBox {
    padding-top: 0; padding-bottom: 0; min-height: ${CONTROL_CONTENT_HEIGHT}px;
}
QFrame#managementDialog QComboBox > QLineEdit,
QFrame#managementDialog QAbstractSpinBox > QLineEdit { padding: 0; min-height: 0; border: 0; }
QFrame#managementDialog QCheckBox, QFrame#managementDialog QRadioButton { spacing: ${SPACE_8}px; }
QFrame#managementDialog QCheckBox::indicator,
QFrame#managementDialog QAbstractItemView::indicator,
QFrame#managementDialog QRadioButton::indicator {
    width: 14px; height: 14px; background: $SURFACE; border: 1px solid $SCROLL_THUMB;
    border-radius: ${SPACE_4}px;
}
QFrame#managementDialog QCheckBox::indicator:hover, QFrame#managementDialog QRadioButton::indicator:hover,
QFrame#managementDialog QAbstractItemView::indicator:hover { border-color: $ACCENT_TEXT; }
QFrame#managementDialog QCheckBox::indicator:checked, QFrame#managementDialog QAbstractItemView::indicator:checked {
    background: $ACCENT; border-color: $ACCENT; image: url("$check_mark");
}
QFrame#managementDialog QCheckBox::indicator:indeterminate, QFrame#managementDialog QAbstractItemView::indicator:indeterminate {
    background: $ACCENT; border-color: $ACCENT; image: url("$check_mixed");
}
QFrame#managementDialog QRadioButton::indicator { border-radius: ${SPACE_8}px; }
QFrame#managementDialog QRadioButton::indicator:checked {
    background: $ACCENT_SURFACE; border-color: $ACCENT; image: url("$radio_dot");
}
QFrame#managementDialog QCheckBox::indicator:disabled, QFrame#managementDialog QRadioButton::indicator:disabled,
QFrame#managementDialog QAbstractItemView::indicator:disabled { border-color: $DIVIDER; }
QFrame#managementDialog QAbstractSpinBox::up-button,
QFrame#managementDialog QAbstractSpinBox::down-button {
    width: ${SPACE_24}px; background: transparent; border: 0; subcontrol-origin: border;
}
QFrame#managementDialog QAbstractSpinBox::up-button:hover,
QFrame#managementDialog QAbstractSpinBox::down-button:hover { background: $HOVER; }
QFrame#managementDialog QAbstractSpinBox::up-arrow { image: url("$chevron_up"); width: 12px; height: 12px; }
QFrame#managementDialog QAbstractSpinBox::down-arrow { image: url("$chevron_down"); width: 12px; height: 12px; }
QTableWidget#managementTable {
    background: $SURFACE; alternate-background-color: $ELEVATED; border: 1px solid $DIVIDER;
    selection-background-color: $ACCENT_SURFACE; selection-color: $TEXT_PRIMARY;
}
QTableWidget#managementTable QHeaderView::section {
    color: $TEXT_SECONDARY; background: $BASE; font-size: ${AUXILIARY}px; font-weight: $MEDIUM;
    padding: ${SPACE_8}px ${SPACE_12}px;
}
QTableWidget#managementTable::item { padding-left: ${SPACE_8}px; }
QTableWidget#managementTable::item:selected { background: $ACCENT_SURFACE; }
QPlainTextEdit#mediaLibraryReport {
    background: transparent; border: 0; color: $TEXT_TERTIARY; padding: 0;
    font-size: ${AUXILIARY}px; font-weight: $REGULAR;
}
''').substitute(vars(tokens),
                check_mark=(Path(__file__).parent / 'icons' / 'checkbox-mark.svg').as_posix(),
                check_mixed=(Path(__file__).parent / 'icons' / 'checkbox-mixed.svg').as_posix(),
                radio_dot=(Path(__file__).parent / 'icons' / 'radio-dot.svg').as_posix(),
                chevron_up=(Path(__file__).parent / 'icons' / 'chevron-up.svg').as_posix(),
                chevron_down=_chevron)
