"""Desktop home shelves and media shortcuts backed by the existing browse data."""
from math import ceil
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QInputDevice, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QListWidget, QMenu, QPushButton,
    QScrollArea, QSizePolicy, QStyle, QVBoxLayout, QWidget,
)

from .presentation import display_title
from . import design_tokens as tokens
from .artwork import file_thumbnail_path
from .components import ActionButton, icon
from .core import check_cancelled
from .images import image_cache
from .ui import PosterDelegate, PosterList, button, label, update_poster_items


MEDIA_CATEGORIES = (
    ('movie', '电影', 'movie'),
    ('series', '电视剧', 'series'),
    ('vr', 'VR电影', 'vr'),
    ('fans', 'Fans', 'fans'),
    ('other', '其他视频', 'video'),
)


def prepare_home_artwork(library, data, landscape, cancelled=None):
    """Resolve only the pictures that the next home snapshot will display."""
    from .artwork import card_cover_path
    works = data['home']
    libraries = data.get('media_libraries') or []
    covers = {}

    def cover_for(work, wide):
        key = (work['id'], wide)
        if key not in covers:
            check_cancelled(cancelled)
            covers[key] = card_cover_path(library, work, wide)
        return covers[key]

    if libraries:
        by_id = {work['id']: work for work in works}
        groups = [('library:' + str(entry['id']), [by_id[i] for i in entry['work_ids'] if i in by_id])
                  for entry in libraries]
    else:
        groups = [(kind, [work for work in works if work['kind'] == kind]) for kind, _, _ in MEDIA_CATEGORIES]
    tiles = {}
    for key, items in groups:
        cover = None
        for work in items[:24]:
            cover = cover_for(work, True) or work.get('thumbnail')
            if cover:
                break
        tiles[key] = (len(items), cover)

    recent = sorted(works, key=lambda work: (work.get('added') or '', -work['id']), reverse=True)
    continuing = sorted((work for work in works if work.get('_resume')),
                        key=lambda work: (work.get('_last_played', ''), work['id']), reverse=True)
    shelves = {'继续观看': continuing[:24], '最近入库': recent[:24]}
    for kind, title in [('movie', '最新电影'), ('series', '最新电视剧'), ('vr', '最新VR电影'), ('fans', '最新Fans作者')]:
        shelves[title] = [work for work in recent if work['kind'] == kind][:24]
    shelves['为你推荐'] = data['recommendations'][:24]

    resumes = {}
    for title, items in shelves.items():
        for work in items:
            if title != '继续观看':
                cover_for(work, landscape)
                continue
            check_cancelled(cancelled)
            resume = work['_resume']
            file = next((entry for entry in work['files'] if entry['id'] == resume['file_id']), None)
            thumbnail = None
            if file:
                try:
                    thumbnail = file_thumbnail_path(library, work, file)
                except (ValueError, OSError):
                    pass
            resumes[work['id']] = (str(thumbnail) if thumbnail else None,
                                   Path(file['path']).name if file else resume['name'])
    prepared = {'tiles': tiles, 'shelves': shelves, 'covers': covers, 'resumes': resumes}
    data['home_artwork'] = prepared
    return prepared


def paint_artwork(painter, bounds, path, scale, symbol, *, landscape_only=False, contain=False):
    shape = QPainterPath()
    shape.addRoundedRect(bounds, tokens.CARD_RADIUS, tokens.CARD_RADIUS)
    painter.save()
    painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
    target = bounds.size() * scale
    pixmap = image_cache().request(path, target)
    if not pixmap.isNull() and (not landscape_only or pixmap.width() >= pixmap.height()):
        aspect = Qt.AspectRatioMode.KeepAspectRatio if contain else Qt.AspectRatioMode.KeepAspectRatioByExpanding
        if contain:
            painter.fillRect(bounds, QColor(tokens.OVERLAY))
        image = pixmap.scaled(target, aspect, Qt.TransformationMode.SmoothTransformation)
        image.setDevicePixelRatio(scale)
        painter.drawPixmap(round(bounds.center().x() - (image.width() / scale - 1) / 2),
                           round(bounds.center().y() - (image.height() / scale - 1) / 2), image)
    else:
        gradient = QLinearGradient(bounds.topLeft(), bounds.bottomRight())
        gradient.setColorAt(0, QColor(tokens.ACCENT_SURFACE))
        gradient.setColorAt(1, QColor(tokens.ELEVATED))
        painter.fillRect(bounds, gradient)
        size = tokens.SPACE_32
        icon(symbol, tokens.TEXT_TERTIARY).paint(
            painter, QRect(bounds.center().x() - size // 2, bounds.center().y() - size // 2, size, size))
    painter.restore()
    return shape


class MediaTile(QPushButton):
    def __init__(self, title, symbol, action):
        super().__init__(title)
        self.subtitle = ''
        self.symbol = symbol
        self.cover_path = None
        image_cache().changed.connect(self.update)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(action)
        self.setAccessibleName(title)
        self.setToolTip(title)

    @staticmethod
    def artwork_height(width):
        return min(tokens.MEDIA_ARTWORK_MAX_HEIGHT, round((width - tokens.SPACE_16) * 9 / 16))

    def heightForWidth(self, width):
        return self.artwork_height(width) + tokens.HOME_CAPTION_HEIGHT + tokens.SPACE_16

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), tokens.CARD_RADIUS, tokens.CARD_RADIUS)
        surface = tokens.PRESSED if self.isDown() else tokens.ELEVATED if self.underMouse() else tokens.SURFACE
        painter.fillPath(path, QColor(surface))
        inset = tokens.SPACE_8
        width = self.width() - inset * 2
        artwork = QRect(inset, inset, width, self.artwork_height(self.width()))
        paint_artwork(painter, artwork, self.cover_path, self.devicePixelRatioF(), self.symbol, landscape_only=True)

        caption = QRect(tokens.SPACE_12, artwork.bottom() + tokens.SPACE_8,
                        self.width() - tokens.SPACE_12 * 2, tokens.BODY_LINE)
        font = QFont(self.font())
        font.setPixelSize(tokens.CARD_TITLE)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_PRIMARY))
        alignment = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter.drawText(caption, alignment,
                         painter.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, caption.width()))
        font.setPixelSize(tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_SECONDARY))
        caption.moveTop(caption.bottom() + 1)
        caption.setHeight(tokens.AUXILIARY_LINE)
        painter.drawText(caption, alignment, self.subtitle)
        if self.hasFocus() or self.underMouse():
            painter.setPen(QColor(tokens.ACCENT_TEXT if self.hasFocus() else tokens.BORDER))
            painter.drawPath(path)


class MediaShortcuts(QScrollArea):
    """Fit as many 200px columns as possible and distribute remaining width."""
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.row = QGridLayout(self.content)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(tokens.SPACE_8)
        self.row.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.tiles = []
        self._layout_width = None
        self.setWidget(self.content)

    def set_tiles(self, tiles):
        for tile in self.tiles:
            self.row.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
        self.tiles = list(tiles)
        self._layout_width = None
        self.reflow()

    def reflow(self):
        if not self.tiles:
            return
        available = max(1, self.viewport().width())
        if available == self._layout_width:
            return
        self._layout_width = available
        gap = tokens.SPACE_8
        columns = max(1, min(len(self.tiles), (available + gap) // (tokens.MIN_SHORTCUT_WIDTH + gap)))
        width, remainder = divmod(available - gap * (columns - 1), columns)
        height = self.tiles[0].heightForWidth(width + bool(remainder))
        while self.row.count():
            self.row.takeAt(0)
        for index, tile in enumerate(self.tiles):
            row, column = divmod(index, columns)
            tile.setFixedSize(width + (column < remainder), height)
            self.row.addWidget(tile, row, column)
            tile.show()
        rows = ceil(len(self.tiles) / columns)
        self.setFixedHeight(rows * height + (rows - 1) * gap)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()


class ShelfList(PosterList):
    caption_height = tokens.HOME_CAPTION_HEIGHT
    score_in_title = True

    def __init__(self, window, *, resume=False, recent=False):
        super().__init__(window.play_work)
        self.resume = resume
        self.frosted_favorite = recent
        self.compact_caption = recent
        self.score_in_title = not recent
        self._cell_width = 0
        self.setObjectName('homeShelf')
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(False)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setItemDelegate(ResumeDelegate(self) if resume else PosterDelegate(self))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda point: window.card_menu(point, self))
        self.favoriteRequested.connect(window.toggle_favorite)
        self.watchlistRequested.connect(lambda work_id: window.toggle_card_personal(work_id, 'watchlist'))
        self.itemClicked.connect(window.open_item)

    def cell_width(self, preferred):
        available = self.viewport().width()
        if available < tokens.SPACE_48:
            return preferred
        scale = max(1, min(tokens.HOME_SHELF_MAX_SCALE, available / tokens.HOME_SHELF_REFERENCE_WIDTH))
        extra = round(preferred * (scale - 1) / tokens.SPACE_8) * tokens.SPACE_8
        return min(available, preferred + extra)

    def fit_cards(self, *, resized=False):
        if not self.count():
            return
        width = self.sizeHintForColumn(0)
        previous_width, self._cell_width = self._cell_width, width
        if resized and width != previous_width:
            bar = self.horizontalScrollBar()
            position = bar.value()
            at_end = position > 0 and position == bar.maximum()
            self.doItemsLayout()
            if at_end:
                bar.setValue(bar.maximum())
            elif previous_width:
                bar.setValue(round(position * width / previous_width))
        self.setFixedHeight(self.sizeHintForRow(0))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.fit_cards(resized=True)

    def scroll_page(self, direction):
        bar = self.horizontalScrollBar()
        cell = max(1, self.sizeHintForColumn(0))
        step = max(cell, self.viewport().width() // cell * cell)
        bar.setValue(bar.value() + direction * step)

    def scroll_gaps(self):
        bar = self.horizontalScrollBar()
        # Each item includes an 8px trailing inset. It can sit beyond the viewport
        # while the last card and its caption are already fully visible.
        return bar.value() - bar.minimum(), max(0, bar.maximum() - bar.value() - tokens.SPACE_8)

    def wheelEvent(self, event):
        pixels = event.pixelDelta()
        delta = pixels if not pixels.isNull() else event.angleDelta()
        horizontal = delta.x() and abs(delta.x()) >= abs(delta.y())
        shifted = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        plain_wheel = (pixels.isNull() and event.phase() == Qt.ScrollPhase.NoScrollPhase
                       and event.device().type() != QInputDevice.DeviceType.TouchPad)
        if horizontal or shifted or plain_wheel:
            amount = delta.x() if horizontal else delta.y()
            offset = amount if not pixels.isNull() else round(amount * tokens.SPACE_48 / 120)
            bar = self.horizontalScrollBar()
            old = bar.value()
            left, right = self.scroll_gaps()
            if (offset > 0 and left) or (offset < 0 and right):
                bar.setValue(old - offset)
            if bar.value() != old or horizontal or shifted:
                event.accept()
                return
        # Touchpad vertical gestures and wheel events at either edge go to the home page.
        super().wheelEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        bounds = self.viewport().rect()
        painter = QPainter(self.viewport())
        painter.setClipRect(event.rect())
        opaque = QColor(tokens.BASE)
        transparent = QColor(opaque)
        transparent.setAlpha(0)
        for right, remaining in enumerate(self.scroll_gaps()):
            if remaining <= 0:
                continue
            width = min(tokens.SPACE_32, bounds.width() // 2)
            x = bounds.right() + 1 - width if right else bounds.left()
            gradient = QLinearGradient(x, 0, x + width, 0)
            gradient.setColorAt(0, transparent if right else opaque)
            gradient.setColorAt(1, opaque if right else transparent)
            painter.fillRect(QRect(x, bounds.top(), width, bounds.height()), gradient)

    def card_regions(self, rect):
        if self.compact_caption:
            rect = rect.translated(0, -tokens.SPACE_8)
        artwork, actions = super().card_regions(rect)
        return artwork, {} if self.resume else actions


class ResumeDelegate(PosterDelegate):
    def sizeHint(self, option, index):
        inset = tokens.SPACE_16
        width = self.parent().cell_width(tokens.RESUME_WIDTH + inset)
        return QSize(width, round((width - inset) * 9 / 16) + self.parent().caption_height + inset)

    def paint(self, painter, option, index):
        record = index.data(Qt.ItemDataRole.UserRole)
        artwork, _ = self.parent().card_regions(option.rect)
        if not record or artwork.isEmpty():
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = paint_artwork(painter, artwork, record['_cover'], self.parent().devicePixelRatioF(),
                              'play', contain=True)
        resume = record['_resume']
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        progress = self.parent().hover_progress(index)
        painter.save()
        painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        if progress:
            shade = QColor(tokens.OVERLAY)
            shade.setAlpha(round(tokens.POSTER_SCRIM_ALPHA * progress))
            painter.fillRect(artwork, shade)
        if resume['duration']:
            self.draw_progress(painter, option.font, artwork, resume)
        if hover:
            center = artwork.center()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.ACCENT))
            painter.drawEllipse(center, tokens.SPACE_24, tokens.SPACE_24)
            size = tokens.SPACE_24
            icon('play', tokens.ON_ACCENT, True).paint(
                painter, QRect(center.x() - size // 2, center.y() - size // 2, size, size))
        painter.restore()
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QColor(tokens.ACCENT_TEXT))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)

        caption = QRect(artwork.x(), artwork.bottom() + tokens.SPACE_8, artwork.width(), tokens.BODY_LINE)
        score = record['_source_rating']
        title_bounds = self.draw_score(painter, caption, score) if score is not None else caption
        font = QFont(option.font)
        font.setPixelSize(tokens.CARD_TITLE)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_PRIMARY))
        alignment = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter.drawText(title_bounds, alignment, painter.fontMetrics().elidedText(
            display_title(record), Qt.TextElideMode.ElideRight, title_bounds.width()))
        caption.moveTop(caption.bottom() + 1)
        caption.setHeight(tokens.AUXILIARY_LINE)
        font.setPixelSize(tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(tokens.TEXT_SECONDARY))
        painter.drawText(caption, alignment, record['_watched_text'])
        painter.restore()

    @staticmethod
    def draw_progress(painter, font, artwork, resume):
        track = QRect(artwork.left(), artwork.bottom() - tokens.SPACE_4 + 1, artwork.width(), tokens.SPACE_4)
        painter.fillRect(track, QColor(tokens.OVERLAY))
        track.setWidth(round(track.width() * min(1, resume['position'] / resume['duration'])))
        painter.fillRect(track, QColor(tokens.ACCENT))
        remaining = f"剩余 {ceil(resume['remaining'] / 60)} 分钟"
        font = QFont(font)
        font.setPixelSize(tokens.AUXILIARY)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(remaining) + tokens.SPACE_16
        badge = QRect(artwork.right() - width - tokens.SPACE_12, artwork.bottom() - (tokens.SPACE_24 + tokens.SPACE_12),
                      width, tokens.SPACE_24)
        background = QColor(tokens.OVERLAY)
        background.setAlpha(tokens.POSTER_BADGE_ALPHA)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(badge, tokens.SPACE_12, tokens.SPACE_12)
        painter.setPen(QColor(tokens.TEXT_PRIMARY))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, remaining)


class HomeSection(QWidget):
    def __init__(self, title, content, show_all=None):
        super().__init__()
        self.content = content
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_4)
        header = QHBoxLayout()
        header.addWidget(label(title, 'homeSectionTitle'), 1)
        self.more = QPushButton('查看全部')
        self.more.setObjectName('homeMore')
        self.more.setAccessibleName('查看全部 · ' + title)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        if show_all:
            self.more.clicked.connect(show_all)
        header.addWidget(self.more)
        if isinstance(content, ShelfList):
            self.previous = self.make_arrow('向左滚动 · ' + title, 'chevron-left', -1)
            self.next = self.make_arrow('向右滚动 · ' + title, 'chevron-right', 1)
            header.addWidget(self.previous)
            header.addWidget(self.next)
            bar = content.horizontalScrollBar()
            bar.rangeChanged.connect(self.update_arrows)
            bar.valueChanged.connect(self.update_arrows)
            self.update_arrows()
        layout.addLayout(header)
        layout.addWidget(content)

    def make_arrow(self, title, symbol, direction):
        arrow = ActionButton(title, symbol, lambda: self.content.scroll_page(direction)).icon_only()
        arrow.setObjectName('homeShelfArrow')
        arrow.setFixedSize(tokens.HOME_SHELF_ARROW_SIZE, tokens.HOME_SHELF_ARROW_SIZE)
        arrow.setIcon(icon(symbol, tokens.ACCENT, disabled_opacity=tokens.HOME_SHELF_DISABLED_OPACITY))
        return arrow

    def update_arrows(self, *_):
        left, right = self.content.scroll_gaps()
        self.previous.setEnabled(bool(left))
        self.next.setEnabled(bool(right))
        self.content.viewport().update()


class HomePage(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setObjectName('homePage')
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.verticalScrollBar().setFixedWidth(tokens.HOME_SCROLLBAR_WIDTH)
        body = QWidget()
        self.layout = QVBoxLayout(body)
        self.layout.setContentsMargins(0, tokens.SPACE_4, tokens.SPACE_24, tokens.SPACE_24)
        self.layout.setSpacing(tokens.SPACE_32)
        self.setWidget(body)
        self.rows = []
        self.sections = {}
        self.tiles = {}
        self.named_entries = {}

        self.add_shelf('继续观看', lambda: window.open_home_shelf('继续观看', index=1), resume=True)
        self.resume_empty = label('播放影片后，观看进度会显示在这里。', 'homeEmptyShelf')
        self.sections['继续观看'][0].layout().addWidget(self.resume_empty)
        self.add_shelf('最近入库', lambda: window.open_home_shelf('最近入库'), recent=True)
        self.shortcuts = MediaShortcuts()
        self.media_section = HomeSection('我的媒体', self.shortcuts)
        self.media_menu = QMenu(self.media_section.more)
        self.media_section.more.setMenu(self.media_menu)
        self.layout.addWidget(self.media_section)
        self.add_shelf('最新电影', lambda: window.open_home_shelf('最新电影', kind='movie'))
        self.add_shelf('最新电视剧', lambda: window.open_home_shelf('最新电视剧', kind='series'))
        self.add_shelf('最新VR电影', lambda: window.open_home_shelf('最新VR电影', kind='vr'))
        self.add_shelf('最新Fans作者', lambda: window.open_home_shelf('最新Fans作者', kind='fans'))
        self.add_shelf('为你推荐', lambda: window.navigate('recommend'))
        self.empty = QWidget()
        empty_layout = QHBoxLayout(self.empty)
        empty_layout.addWidget(label('开始建立你的媒体库', 'homeSectionTitle'), 1)
        empty_layout.addWidget(button('添加媒体文件夹', window.import_dialog, True))
        self.layout.addWidget(self.empty)
        self.layout.addStretch()

    def add_shelf(self, title, show_all, *, resume=False, recent=False):
        cards = ShelfList(self.window, resume=resume, recent=recent)
        section = HomeSection(title, cards, show_all)
        self.layout.addWidget(section)
        self.sections[title] = section, cards

    def set_library_tiles(self, entries):
        self.named_entries = {'library:' + str(entry['id']): entry for entry in entries}
        key = tuple((entry['id'], entry['name'], entry['kind']) for entry in entries)
        if getattr(self, '_library_key', None) == key:
            return
        self._library_key = key
        self.tiles = {}
        self.media_menu.clear()
        category_icons = {kind: symbol for kind, _, symbol in MEDIA_CATEGORIES}
        if entries:
            for entry in entries:
                identifier = entry['id']
                tile = MediaTile(entry['name'], category_icons[entry['kind']],
                                 lambda checked=False, identifier=identifier: self.window.open_media_library(identifier))
                tile.setObjectName('homeMediaLibrary:' + str(identifier))
                self.tiles['library:' + str(identifier)] = tile
                self.media_menu.addAction(entry['name'], tile.click)
        else:
            for kind, title, symbol in MEDIA_CATEGORIES:
                tile = MediaTile(title, symbol, lambda checked=False, kind=kind: self.window.navigate(kind))
                self.tiles[kind] = tile
                self.media_menu.addAction(title, tile.click)
        self.shortcuts.set_tiles(self.tiles.values())

    def resume_record(self, work, thumbnail, filename):
        resume = work['_resume']
        watched = f"已看 {resume['position'] / 60:.1f}"
        if resume['duration']:
            watched += f" / {resume['duration'] / 60:.1f}"
        return {
            'id': work['id'], 'title': display_title(work), 'kind': work['kind'], 'files': work['files'],
            '_cover': thumbnail, '_resume': resume,
            '_filename': filename,
            '_watched_text': watched + ' 分钟',
            '_source_rating': next((source['rating'] for source in work['sources'] if source.get('rating') is not None), None),
        }

    def refresh(self, works, recommendations, media_libraries=None, prepared=None):
        position = self.verticalScrollBar().value()
        self.set_library_tiles(media_libraries or [])
        if prepared is None:
            data = {'home': works, 'recommendations': recommendations, 'media_libraries': media_libraries}
            prepared = prepare_home_artwork(self.window.library, data,
                                            self.window.view_mode.currentData() == 'thumbnail')
        for key, tile in self.tiles.items():
            entry = self.named_entries.get(key)
            count, cover = prepared['tiles'][key]
            tile.subtitle = f'{count} 位作者' if (entry['kind'] if entry else key) == 'fans' else f'{count} 部作品'
            tile.setAccessibleDescription(tile.subtitle)
            tile.cover_path = cover
            tile.update()

        self.rows = []
        for title, items in prepared['shelves'].items():
            section, cards = self.sections[title]
            section.setVisible(bool(items) or cards.resume)
            cards.setVisible(bool(items))
            if cards.resume:
                records = [self.resume_record(work, *prepared['resumes'][work['id']]) for work in items]
                self.resume_empty.setVisible(not records)
            else:
                records = [self.window.card_data(work, cover_paths=prepared['covers']) for work in items]
                for record in records:
                    if record['_landscape']:
                        record['_card_width'] = tokens.HOME_THUMBNAIL_WIDTH
                    else:
                        record['_card_width'] = (tokens.RECENT_POSTER_WIDTH + tokens.SPACE_16
                                                 if cards.frosted_favorite else tokens.HOME_POSTER_WIDTH)
                    record.pop('rating', None)
                    if title != '为你推荐':
                        record.pop('_subtitle', None)
            update_poster_items(cards, records)
            if records:
                if cards.resume:
                    for index, record in enumerate(records):
                        next_episode = record['_resume']['label'].startswith('下一集 ')
                        cards.item(index).setToolTip(('下一集 · ' if next_episode else '') +
                                                     record['_filename'] + '\n' + record['_watched_text'])
                cards.fit_cards()
                self.rows.append(cards)
            section.update_arrows()
        self.empty.setVisible(not works)
        self.layout.activate()
        self.verticalScrollBar().setValue(position)
