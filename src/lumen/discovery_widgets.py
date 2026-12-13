"""PC browsing controls and a lightweight, network-free details pane."""
from threading import Event
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QWidget,QScrollArea,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QComboBox,QLineEdit)
from .discovery_feed import browse_feed, feed_spec


class FeedBar(QWidget):
    finished = Signal(int)

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.window_ref = panel._window
        self.spec = {}
        self.state = None
        self.pending = None
        self.cancel = Event()
        row = QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        self.feed = QComboBox()
        self.category = QComboBox()
        for widget,title in [(self.feed,'站点栏目'),(self.category,'在线分类')]:
            widget.setAccessibleName(title)
            widget.setToolTip(title)
            widget.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(8)
        self.actor = QLineEdit()
        self.actor.setPlaceholderText('演员')
        self.start = QPushButton('浏览栏目')
        self.prev = QPushButton('上一页')
        self.next = QPushButton('下一页')
        self.page = QLabel()
        for control in (self.feed,self.category,self.actor,self.start,self.prev,self.page,self.next):
            row.addWidget(control)
        self.start.clicked.connect(lambda:self.load(1))
        self.actor.returnPressed.connect(lambda:self.load(1))
        self.prev.clicked.connect(lambda:self.load(self.state[1]-1))
        self.next.clicked.connect(lambda:self.load(self.state[1]+1))
        self.finished.connect(self.done)
        for signal in (self.feed.currentIndexChanged,self.category.currentIndexChanged,
                       self.actor.textChanged,panel.name.textChanged,panel.tag.editTextChanged):
            signal.connect(self.invalidate)
        self.hide()

    def invalidate(self):
        if self.pending is not None:
            self.cancel.set()
            self.panel.token += 1
        if self.state:
            self.state = None
            self.panel.update_mode()
        self.update_buttons()

    def configure(self, plugin):
        self.invalidate()
        self.spec = feed_spec(plugin) if plugin else {}
        self.feed.clear()
        self.category.clear()
        self.actor.clear()
        self.actor.setVisible('actor' in self.spec.get('filters',[]))
        for identifier,label in self.spec.get('feeds',{}).items():
            self.feed.addItem(label,identifier)
        for identifier,label in self.spec.get('categories',{}).items():
            self.category.addItem(label,identifier)
        self.category.setVisible(bool(self.category.count()))
        self.setVisible(bool(self.spec))

    def update_buttons(self):
        ready = self.pending is None
        self.start.setText('浏览栏目' if ready else '读取中…')
        self.start.setEnabled(ready)
        self.panel.explore.setEnabled(ready)
        self.page.setText(f'第 {self.state[1]} 页' if self.state else '')
        self.prev.setEnabled(bool(ready and self.state and self.state[1]>1))
        self.next.setEnabled(bool(ready and self.state and self.state[2]))

    def done(self, token):
        if token==self.pending:
            self.pending = None
            self.update_buttons()

    def load(self,page):
        if self.pending is not None:
            return
        panel,window = self.panel,self.window_ref
        params = dict(source=window.source_filter.currentData(),feed=self.feed.currentData(),
                      category=self.category.currentData() or '',query=panel.name.text().strip(),
                      tag=panel.tag.text().strip(),actor=self.actor.text().strip())
        for key,label in [('query','名称'),('tag','标签'),('actor','演员')]:
            if params[key] and key not in self.spec.get('filters',[]):
                panel.show_notice('当前栏目不支持'+label+'，请清空该条件')
                return
        panel.token += 1
        token = self.pending = panel.token
        cancel = self.cancel = Event()
        self.update_buttons()
        panel.show_notice('')
        def fetch(lib,progress):
            try:
                return browse_feed(lib,progress,page=page,abort=cancel.is_set,**params)
            finally:
                self.finished.emit(token)
        def show(result):
            if token!=panel.token or window.section!='discover' or window.detail_page:
                return
            if not result['ids'] and page>1 and self.state:
                self.state=(params,page-1,False)
                self.update_buttons()
                panel.show_notice('已到最后一页')
                return
            self.state=(params,page,result['more'])
            self.update_buttons()
            panel.mode='online'
            panel.applied_tag=''
            window.filters={'ids':result['ids']}
            window.tabs.blockSignals(True)
            window.tabs.setCurrentIndex(0)
            window.tabs.blockSignals(False)
            window.subtab=0
            window.search.setText(params['query'])
            panel.update_mode()
            errors=result['errors']
            panel.show_notice(f'跳过 {len(errors)} 条 · {errors[0]}' if errors else '')
            window.refresh()
            window.cards.verticalScrollBar().setValue(0)
        window.run_job('浏览影片栏目',fetch,show,resource='network')


class DiscoveryPreview(QScrollArea):
    def __init__(self,window):
        super().__init__()
        self.owner=window
        self.setWidgetResizable(True)
        self.setMinimumWidth(260)
        self.setMaximumWidth(440)
        self.hide()

    def display(self,identifier):
        from .artwork import poster_path
        self.identifier=identifier
        window=self.owner
        work=window.library.work(identifier)
        meta=work['metadata']
        container=QWidget()
        layout=QVBoxLayout(container)
        def text(value, title=False):
            label=QLabel(str(value))
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if title:
                font=label.font()
                font.setBold(True)
                font.setPointSize(14)
                label.setFont(font)
            layout.addWidget(label)
            return label
        def action(caption,callback,row=layout):
            button=QPushButton(caption)
            row.addWidget(button)
            button.clicked.connect(callback)
            return button
        action('收起预览 ×',self.hide)
        path=poster_path(window.library,work,probe=False) or work.get('thumbnail')
        if path:
            image=QPixmap(str(path))
            if not image.isNull():
                label=text('')
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setPixmap(image.scaled(210,245,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        text(work['title'],True)
        text(' · '.join(str(v) for v in [meta.get('released') or work.get('year'),
             '已入库' if work['files'] else '未入库', *[s['plugin'] for s in work['sources']]] if v))
        if work['files']:
            action('播放',lambda:window.play_work(identifier))
        row=QHBoxLayout()
        layout.addLayout(row)
        def toggle(field):
            window.toggle_card_personal(identifier,field)
            self.display(identifier)
        for field,on,off in [('favorite','已收藏','收藏'),('watchlist','已想看','想看')]:
            action(on if work[field] else off,lambda _,key=field:toggle(key),row)
        def details(enrich=False):
            self.hide()
            window.open_details(identifier,fetch=not enrich)
            if enrich:
                preferred=window.library.setting('discovery_enrich:'+work['kind'],'')
                window.detail_page.scrape(preferred_source=preferred)
        action('完整详情',lambda:details())
        action('选择来源补全资料…',lambda:details(True))
        from .components import FlowLayout
        for caption,field,values in [('演员','actor',[a['name'] for a in meta.get('actors',[])[:8]]),
                                     ('标签','tags_all',meta.get('tags',[])[:15])]:
            if values:
                text(caption)
                buttons=FlowLayout(spacing=5)
                layout.addLayout(buttons)
                for value in values:
                    button=action(value[:16],lambda _,f=field,v=value:window.search_metadata(f,v),buttons)
                    button.setToolTip('在已发现资料中筛选 '+value)
        if meta.get('overview'):
            text(str(meta['overview'])[:800])
        layout.addStretch()
        self.setWidget(container)
        self.show()
        window.splitter.setSizes([max(300,window.splitter.width()-330),330])
        self.verticalScrollBar().setValue(0)
