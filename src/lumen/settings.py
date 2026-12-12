import json
from pathlib import Path
import sqlite3
import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QVBoxLayout, QHBoxLayout, QFrame, QStackedWidget, QWidget, QLineEdit,
 QComboBox, QSpinBox, QListWidget, QMessageBox, QPlainTextEdit, QScrollArea)
from .core import tool
from . import design_tokens as tokens
from .components import ActionButton
from .management_widgets import ManagementDialog, EmptyPanel, SettingForm, Switch, action, compact_controls, setting_row, text_label
from .plugins import Plugins
from .tmdb import ID as TMDB_ID
from .bangumi import ID as BANGUMI_ID
from .ui import button, label, KINDS


class SettingsNavigation(QWidget):
    symbols = ('home', 'settings', 'refresh', 'grid', 'movie', 'video', 'library', 'search', 'folder', 'series')

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(tokens.SPACE_24)
        sidebar = QFrame()
        sidebar.setObjectName('settingsNavigation')
        sidebar.setFixedWidth(tokens.SETTINGS_NAV_WIDTH)
        self.items = QVBoxLayout(sidebar)
        self.items.setContentsMargins(tokens.SPACE_8, tokens.SPACE_8, tokens.SPACE_8, tokens.SPACE_8)
        self.items.setSpacing(tokens.SPACE_4)
        self.items.addStretch()
        row.addWidget(sidebar)
        self.group = QButtonGroup(self)
        self.group.idClicked.connect(self.setCurrentIndex)
        self.pages = QStackedWidget()
        self.actions = QStackedWidget()
        self.actions.setFixedHeight(tokens.CONTROL_HEIGHT)
        row.addWidget(self.pages, 1)

    def addTab(self, widget, title, primary=None):
        index = self.pages.count()
        control = ActionButton(title, self.symbols[index], checked=False)
        control.setObjectName('settingsNavItem')
        control.setFixedHeight(tokens.NAV_HEIGHT)
        self.group.addButton(control, index)
        self.items.insertWidget(index, control)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, tokens.SPACE_4, tokens.SPACE_12, tokens.SPACE_8)
        column.setSpacing(tokens.SPACE_16)
        column.addWidget(text_label(title, 'managementTitle'))
        if widget.layout():
            widget.layout().setContentsMargins(0, 0, 0, 0)
        compact_controls(widget)
        column.addWidget(widget)
        column.addStretch()
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        self.actions.addWidget(primary if primary is not None else QWidget())
        if index == 0:
            self.setCurrentIndex(0)
        return index

    def setCurrentIndex(self, index):
        self.group.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        self.actions.setCurrentIndex(index)
        control = self.actions.currentWidget()
        if control.objectName() == 'managementPrimary':
            control.ensurePolished()
            self.actions.setFixedWidth(control.sizeHint().width())
            self.actions.show()
        else:
            self.actions.hide()


class Settings(ManagementDialog):
    def __init__(self, window, section=None):
        super().__init__(window, '设置')
        self.window, self.library = window, window.library
        self.manager = Plugins(self.library)
        self.resize(1000, 660)
        self.navigation = tabs = SettingsNavigation()
        self.content.addWidget(tabs)
        from .startup_ui import StartupSettings
        self.startup_page=StartupSettings(window)
        tabs.addTab(self.startup_page,'启动与后台')
        general = QWidget()
        form = SettingForm(general)
        form.addRow(text_label('通用', 'managementGroup'))
        self.proxy = QLineEdit(self.library.setting('proxy', ''))
        self.proxy.setPlaceholderText('留空直连；http://127.0.0.1:7890 或 socks5://127.0.0.1:1080')
        form.add_setting('默认刮削代理', '留空直连。', self.proxy)
        form.add_setting('数据目录', '本机媒体库资料的保存位置。', text_label(str(self.library.directory)))
        form.addRow(button('显示大小 · 全局…',self.display_size))
        from . import fftools
        missing = fftools.missing_tools()
        self.ffmpeg_status = text_label(('未检测到：' + '、'.join(missing) + '；读取时长和缩略图需要它们') if missing else '已就绪 · ' + str(tool('ffmpeg')))
        form.addRow('FFmpeg 组件', self.ffmpeg_status)
        component_row = QHBoxLayout()
        component_row.setSpacing(tokens.SPACE_8)
        component_row.addWidget(button('配置已有 FFmpeg 目录…', self.configure_fftools))
        component_row.addWidget(button('联网自动下载', self.download_fftools))
        form.addRow('', component_row)
        parallel=QComboBox()
        parallel.setObjectName('backgroundConcurrency')
        for count in range(1,4):parallel.addItem(f'{count} 项',count)
        parallel.setCurrentIndex(parallel.findData(self.library.setting('background_concurrency',1)))
        def concurrency(index):
            value=parallel.itemData(index)
            self.library.set_setting('background_concurrency',value);window.task_budget.set_limit(value);window.start_queued_jobs()
        parallel.currentIndexChanged.connect(concurrency)
        form.add_setting('后台任务并发上限', '限制同时运行的后台处理数量。', parallel)
        engine = QComboBox()
        engine.setObjectName('scanEngine')
        engine.addItems(['内置扫描', 'Everything（ES）'])
        engine.setCurrentIndex(int(bool(self.library.setting('everything_es', ''))))
        def select_engine(index):
            from PySide6.QtWidgets import QFileDialog
            path = ''
            if index:
                path, _ = QFileDialog.getOpenFileName(self, '选择 Everything 命令行工具 es.exe',
                                                       self.library.setting('everything_es', ''), 'Everything CLI (es.exe)')
                if not path:
                    engine.setCurrentIndex(int(bool(self.library.setting('everything_es', ''))))
                    return
            self.library.set_setting('everything_es', path)
            engine.setToolTip(path)
        engine.setToolTip(self.library.setting('everything_es', ''))
        engine.activated.connect(select_engine)
        form.add_setting('目录扫描方式', 'Everything 需运行并索引媒体目录。选择官方 es.exe 后用于导入、刷新和监控。查询失败或无结果时自动使用内置扫描。', engine)
        form.addRow(button('打开媒体管理…',lambda:self.open_management('directories')))
        form.addRow(text_label('数据安全', 'managementGroup'))
        backup_row = QHBoxLayout()
        backup_row.setSpacing(tokens.SPACE_8)
        backup_row.addWidget(button('备份本地数据库…', self.backup))
        backup_row.addWidget(button('恢复数据库备份…', self.restore))
        backup_row.addWidget(button('媒体库迁移…', self.migration))
        from .support_bundle import show_export
        backup_row.addWidget(button('导出诊断包（先预览）…', lambda: show_export(window)))
        backup_row.addStretch()
        form.addRow(backup_row)
        note = text_label('备份包含资料、评分、队列和历史，不包含视频、图片缓存及插件。\n完整迁移请同时备份数据目录及原视频目录。恢复前自动保留当前数据库副本。')
        form.addRow(note)
        tabs.addTab(general, '通用 / 数据安全', action('保存默认代理', self.save_proxy, primary=True))
        tabs.addTab(window.updater().panel(self),'软件更新')
        plugins = QWidget()
        layout = QVBoxLayout(plugins)
        self.list = QListWidget()
        self.plugin_list_view = QStackedWidget()
        self.plugin_list_view.addWidget(EmptyPanel('grid', '尚未安装插件', '选择包含插件文件的目录开始安装。'))
        self.plugin_list_view.addWidget(self.list)
        self.plugin_list_view.setMinimumHeight(tokens.SPACE_48 * 3)
        layout.addWidget(self.plugin_list_view)
        self.list.currentRowChanged.connect(self.select_plugin)
        controls = QHBoxLayout()
        controls.addWidget(button('安装插件文件夹…', self.install))
        controls.addWidget(button('卸载选中插件', self.uninstall))
        def access_settings():
            index=self.list.currentRow()
            if index>=0:
                from .plugin_access_ui import show_plugin_access
                show_plugin_access(self.window,self.plugins[index]['id'],self)
        controls.addWidget(button('站点访问设置…',access_settings))
        layout.addLayout(controls)
        self.description = text_label('安装前请查看插件权限。脚本只处理网络响应，不具有文件操作接口。')
        self.plugin_config = QWidget()
        plugin_config_layout = QVBoxLayout(self.plugin_config)
        plugin_config_layout.setContentsMargins(0, 0, 0, 0)
        plugin_config_layout.addWidget(self.description)
        config = SettingForm()
        self.enabled = Switch('启用插件')
        self.base = QLineEdit()
        self.category = QLineEdit()
        self.category.setPlaceholderText('分类路径；多个分类可用逗号分隔')
        self.plugin_proxy = QLineEdit()
        self.plugin_proxy.setPlaceholderText('inherit 跟随默认；留空直连；也可单独填写代理地址')
        self.priority = QSpinBox()
        self.priority.setRange(0, 999)
        self.interval = QSpinBox()
        self.interval.setRange(1, 720)
        self.auto = Switch('定期发现新片')
        config.addRow(setting_row('启用插件', '启用后可在相应媒体库中选择此来源。', self.enabled))
        for title, widget in [('站点地址', self.base),('分类路径', self.category),('独立代理', self.plugin_proxy),('优先级（越小越优先）', self.priority),('间隔（小时）', self.interval)]:
            config.addRow(title, widget)
        config.addRow(setting_row('定期发现新片', '程序运行期间按上方间隔自动发现。', self.auto))
        plugin_config_layout.addLayout(config)
        layout.addWidget(self.plugin_config)
        self.save_plugin_action = action('保存插件配置', self.save_plugin, primary=True)
        tabs.addTab(plugins, '第三方插件', self.save_plugin_action)
        from .tmdb_ui import TmdbSettings
        tmdb = TmdbSettings(self.library, embedded=True)
        tmdb_tab = tabs.addTab(tmdb, '影视刮削', tmdb.save_action)
        if section == TMDB_ID:
            tabs.setCurrentIndex(tmdb_tab)
        from .bangumi_ui import BangumiSettings
        bangumi = BangumiSettings(self.library)
        bangumi_tab = tabs.addTab(bangumi, 'Bangumi', bangumi.save_action)
        if section == BANGUMI_ID:
            tabs.setCurrentIndex(bangumi_tab)
        media = QWidget();media_layout = QVBoxLayout(media)
        notice=text_label('媒体目录、分类默认来源、备用顺序、整理目标和命名模板统一在媒体管理中配置。目录详情会显示实际生效规则及继承关系。')
        notice.setWordWrap(True);media_layout.addWidget(notice)
        media_layout.addWidget(button('目录与自动入库…',lambda:self.open_management('directories')))
        media_layout.addWidget(button('分类默认规则与来源…',lambda:self.open_management('sources')))
        media_layout.addStretch();tabs.addTab(media,'媒体管理')
        from .javinizer_ui import JavinizerPanel
        engine = JavinizerPanel(window, self, changed=self.reload_engine_sources, embedded=True)
        tabs.addTab(engine, '按需刮削引擎', engine.save_action)
        downloads = QWidget()
        download_form = SettingForm(downloads)
        from .downloads import default_download_root
        download_config = self.library.setting('downloads', {})
        self.download_paths = {}
        for kind in ['movie','series','vr']:
            field = QLineEdit(str(default_download_root(self.library,kind)))
            row = QHBoxLayout();row.setSpacing(tokens.SPACE_8);row.addWidget(field)
            row.addWidget(button('浏览',lambda checked=False,field=field:self.choose_folder(field)))
            download_form.addRow(KINDS[kind]+'默认目录',row);self.download_paths[kind]=field
        self.magnet_client=QComboBox()
        for title,value in [('自动（优先 qBittorrent）','auto'),('qBittorrent（传入保存目录）','qbittorrent'),('系统关联下载器（目录需在下载器选择）','system'),('自定义支持目录参数的下载器','custom')]:self.magnet_client.addItem(title,value)
        self.magnet_client.setCurrentIndex(max(0,self.magnet_client.findData(download_config.get('magnet_client','auto'))))
        download_form.add_setting('磁力下载工具', '设置处理磁力链接的应用。', self.magnet_client)
        self.magnet_executable=QLineEdit(download_config.get('magnet_executable',''))
        self.magnet_executable.setPlaceholderText('留空自动寻找 qBittorrent；自定义工具须指定程序路径')
        executable_row=QHBoxLayout();executable_row.addWidget(self.magnet_executable)
        def choose_executable():
            from .dialogs import open_file_name
            path=open_file_name(self,'选择下载器程序',self.magnet_executable.text())
            if path:self.magnet_executable.setText(path)
        executable_row.addWidget(button('选择程序',choose_executable));download_form.addRow('下载器程序',executable_row)
        self.magnet_arguments=QLineEdit(json.dumps(download_config.get('magnet_arguments',['--save-path={directory}','{url}']),ensure_ascii=False))
        download_form.addRow('自定义参数（JSON 数组）',self.magnet_arguments)
        download_notice=text_label('每部作品保存到所属分类的默认目录下，可在详情中单独更改。HTTP 直链完成后自动入库并保留当前影视资料。\nqBittorrent 可接收保存目录；系统 magnet 通用协议无法保证迅雷等工具的保存位置，需在下载器内选择。外部下载完成后点击详情中的“检查下载文件并入库”。')
        download_notice.setWordWrap(True);download_form.addRow(download_notice)
        tabs.addTab(downloads, '下载', action('保存下载设置', self.save_downloads, primary=True))
        lan = QWidget()
        lan_form = SettingForm(lan)
        from .server import ensure_token,local_addresses
        configuration = self.library.setting('lan', {})
        self.lan_enabled = Switch('局域网服务')
        self.lan_enabled.setChecked(bool(window.lan_server))
        self.lan_port = QSpinBox()
        self.lan_port.setRange(1024,65535)
        self.lan_port.setValue(configuration.get('port',8097))
        self.lan_key = QLineEdit(ensure_token(self.library))
        self.lan_key.setReadOnly(True)
        self.lan_key.setEchoMode(QLineEdit.EchoMode.Password)
        lan_form.addRow(setting_row('局域网服务', '允许局域网 Android 客户端连接。', self.lan_enabled))
        remote=Switch('手机遥控');remote.setChecked(self.library.setting('remote_enabled',False))
        remote.toggled.connect(lambda enabled:self.library.set_setting('remote_enabled',enabled))
        lan_form.addRow(setting_row('手机遥控', '已连接的手机可选片、调节音量和切换音轨或字幕。', remote))
        power=Switch('远程关机');power.setChecked(self.library.setting('remote_shutdown_enabled',False));power.setEnabled(remote.isChecked())
        remote.toggled.connect(power.setEnabled);power.toggled.connect(lambda enabled:self.library.set_setting('remote_shutdown_enabled',enabled))
        lan_form.addRow(setting_row('远程关机', '允许手机请求电脑关机，15 秒内可取消。', power))
        lan_form.addRow('端口', self.lan_port)
        lan_form.addRow('访问密钥', self.lan_key)
        key_actions = QHBoxLayout()
        key_actions.setSpacing(tokens.SPACE_8)
        def copy_key():
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(self.lan_key.text())
        key_actions.addWidget(button('复制密钥', copy_key))
        key_actions.addWidget(button('显示 / 隐藏', lambda: self.lan_key.setEchoMode(QLineEdit.EchoMode.Normal if self.lan_key.echoMode()==QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password)))
        lan_form.addRow(key_actions)
        addresses = text_label('')
        addresses.setWordWrap(True)
        def refresh_addresses():
            addresses.setText('\n'.join('http://' + address + ':' + str(self.lan_port.value()) for address in local_addresses() if address != '127.0.0.1') or '请在 Windows 网络设置中查看电脑的局域网 IPv4 地址。')
        refresh_addresses()
        self.lan_port.valueChanged.connect(refresh_addresses)
        lan_form.addRow('电脑地址', addresses)
        explanation = text_label('手机与电脑连接同一局域网，在 Android 客户端发现或输入电脑地址，并填写访问密钥。\n自动发现需要允许专用网络的 UDP 8098，视频连接使用上方 TCP 端口。\n如 Windows 防火墙提示，请仅允许专用网络。Windows 关闭主窗口后服务继续在托盘运行，右键托盘选择“退出 Lumen”才停止；视频原格式直传，不进行转码。')
        explanation.setWordWrap(True)
        lan_form.addRow(explanation)
        def save_lan():
            try:
                window.apply_lan(self.lan_enabled.isChecked(),self.lan_port.value())
                QMessageBox.information(self,'局域网服务','已启动' if window.lan_server else '已停止')
            except Exception as exc:
                QMessageBox.warning(self,'无法启动局域网服务',str(exc))
        tabs.addTab(lan, '局域网 / Android', action('应用局域网设置', save_lan, primary=True))
        self.footer.addWidget(text_label('快捷键', 'managementMuted'))
        for key, description in (('Ctrl+K', '搜索'), ('Ctrl+,', '设置'), ('F5', '刷新'), ('Alt+←', '返回')):
            badge = text_label(key, 'shortcutBadge')
            badge.setWordWrap(False)
            badge.setToolTip(description)
            self.footer.addWidget(badge)
        self.footer.addStretch()
        self.footer.addWidget(action('关闭', self.accept))
        self.footer.addWidget(tabs.actions)
        self.reload()
        tabs.group.checkedButton().setFocus()

    def save_downloads(self):
        try:
            values={kind:field.text().strip() for kind,field in self.download_paths.items()}
            if any(not value or not Path(value).expanduser().is_absolute() for value in values.values()):raise ValueError('请选择完整的默认下载目录')
            arguments=json.loads(self.magnet_arguments.text())
            if not isinstance(arguments,list) or any(not isinstance(arg,str) for arg in arguments):raise ValueError('下载器参数须为 JSON 字符串数组')
            if self.magnet_client.currentData()=='custom' and not self.magnet_executable.text().strip():raise ValueError('请选择自定义下载器程序')
            if self.magnet_client.currentData()=='custom' and (not any('{url}' in arg for arg in arguments) or not any('{directory}' in arg for arg in arguments)):
                raise ValueError('自定义参数必须同时包含 {url} 和 {directory}')
            self.library.set_setting('downloads',{**values,'magnet_client':self.magnet_client.currentData(),
                'magnet_executable':self.magnet_executable.text().strip(),'magnet_arguments':arguments})
            QMessageBox.information(self,'下载设置','默认目录和下载器已保存。')
        except (ValueError,TypeError) as error:QMessageBox.warning(self,'未保存下载设置',str(error))

    def choose_folder(self, field):
        from .dialogs import existing_directory
        path = existing_directory(self, '选择目标目录')
        if path:
            field.setText(path)

    def save_proxy(self):
        self.library.set_setting('proxy', self.proxy.text().strip())
        QMessageBox.information(self, '已保存', '默认刮削代理已保存。')

    def configure_fftools(self):
        self.window.configure_fftools()
        from . import fftools
        missing = fftools.missing_tools()
        self.ffmpeg_status.setText(('未检测到：' + '、'.join(missing)) if missing else '已就绪 · ' + str(tool('ffmpeg')))

    def download_fftools(self):
        self.window.start_fftools_download()
        self.ffmpeg_status.setText('正在后台下载 FFmpeg 组件（约 110MB，仅一次）…')

    def reload(self):
        self.plugins = [p for p in self.manager.installed() if not p.get('engine') and p['id'] not in {TMDB_ID, BANGUMI_ID}]
        self.list.clear()
        for p in self.plugins:
            self.list.addItem(f"{'●' if p['config'].get('enabled') else '○'} {p['name']}  ·  {p['version']}")
        if self.plugins:
            self.list.setCurrentRow(0)
        self.plugin_list_view.setCurrentIndex(int(bool(self.plugins)))
        self.plugin_config.setVisible(bool(self.plugins))
        self.save_plugin_action.setEnabled(bool(self.plugins))

    def reload_engine_sources(self):
        for kind, (box, _destination) in getattr(self, 'partition_controls', {}).items():
            previous = box.currentData()
            box.clear()
            box.addItem('手动刮削（默认）', '')
            for plugin in self.manager.installed():
                if 'search' in plugin['capabilities'] and kind in plugin.get('media_kinds', ['movie', 'series', 'vr']):
                    box.addItem(plugin['name'], plugin['id'])
            box.setCurrentIndex(max(0, box.findData(previous)))

    def select_plugin(self, index):
        if index < 0 or index >= len(self.plugins):
            return
        p = self.plugins[index]
        c = p['config']
        self.description.setText(f"{p.get('description', '')}\n能力：{', '.join(p['capabilities'])}\n允许访问：{', '.join(p['domains'])}\n权限：网络只读 GET；无文件读写；脚本超时 8 秒。")
        self.enabled.setChecked(c.get('enabled', False))
        self.base.setText(c.get('base_url', ''))
        self.category.setText(c.get('category', ''))
        self.plugin_proxy.setText(c.get('proxy', 'inherit'))
        self.priority.setValue(c.get('priority', 100))
        self.interval.setValue(c.get('interval_hours', 24))
        self.auto.setChecked(c.get('auto_refresh', False))

    def save_plugin(self):
        index = self.list.currentRow()
        if index < 0:
            return
        p = self.plugins[index]
        self.manager.configure(p['id'], {'enabled':self.enabled.isChecked(), 'base_url':self.base.text().strip(),
          'category':self.category.text().strip(), 'proxy':self.plugin_proxy.text().strip(), 'priority':self.priority.value(),
          'interval_hours':self.interval.value(), 'auto_refresh':self.auto.isChecked()})
        self.reload()

    def install(self):
        from .dialogs import existing_directory
        folder = existing_directory(self, '选择包含 manifest.json 和 plugin.js 的文件夹')
        if not folder:
            return
        try:
            manifest = json.loads((Path(folder) / 'manifest.json').read_text(encoding='utf-8'))
            if QMessageBox.question(self, '插件网络权限', f"安装 {manifest['name']}？\n允许请求：{', '.join(manifest['domains'])}\n安装后默认禁用，可在配置页启用。") != QMessageBox.StandardButton.Yes:
                return
            self.manager.install(folder)
            self.reload()
        except Exception as exc:
            QMessageBox.warning(self, '安装失败', str(exc))

    def uninstall(self):
        index = self.list.currentRow()
        if index >= 0 and QMessageBox.question(self, '卸载插件', '删除此插件脚本及配置？已刮削的影片资料会保留。') == QMessageBox.StandardButton.Yes:
            self.manager.uninstall(self.plugins[index]['id'])
            self.reload()

    def display_size(self):
        self.accept();self.window.choose_artwork_sizes()

    def open_management(self,section):
        # Close this modal settings dialog before opening a modeless management page.
        self.accept()
        from .media_management_ui import show_media_management
        show_media_management(self.window,section)

    def migration(self):
        from .migration_ui import show_migration
        show_migration(self)

    def backup(self):
        from .dialogs import save_file_name
        path = save_file_name(self, '备份数据库', f'lumen-{int(time.time())}.sqlite', 'SQLite (*.sqlite)')
        if path:
            try:
                self.library.backup(path)
                QMessageBox.information(self, '备份完成', path)
            except Exception as exc:
                QMessageBox.warning(self, '备份失败', str(exc))

    def restore(self):
        if self.window.lan_server:
            QMessageBox.information(self, "局域网服务正在运行", "请先在局域网 / Android 设置中关闭服务，再恢复数据库，以免手机播放记录写入恢复中的数据库。")
            return
        if self.window.jobs or self.window.job_queue:
            QMessageBox.information(self, '任务进行中', '请等待后台任务结束后再恢复。')
            return
        from .dialogs import open_file_name
        path = open_file_name(self, '选择数据库备份', '', 'SQLite (*.sqlite)')
        if not path:
            return
        if QMessageBox.question(self, '恢复备份', '将恢复备份中的媒体资料、评分、历史和队列。当前数据库会先自动备份，视频文件不受影响。继续？') != QMessageBox.StandardButton.Yes:
            return
        try:
            from .backup import restore_database
            self.window.close_playback()
            restore_database(self.library, path)
            self.window.random_active = False
            self.accept()
            self.window.navigate('home')
        except Exception as exc:
            QMessageBox.warning(self, '恢复失败', str(exc))
