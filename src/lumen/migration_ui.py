import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QDialog,QHBoxLayout,QLabel,QListWidget,QListWidgetItem,
                               QMessageBox,QPushButton,QVBoxLayout)

from .dialogs import existing_directory, open_file_name, save_file_name
from .core import check_cancelled
from .migration_bundle import export_bundle, preview_bundle, restore_bundle


class MigrationDialog(QDialog):
    restoring=False

    def reject(self):
        if not self.restoring:super().reject()

    def closeEvent(self,event):
        if self.restoring:event.ignore()
        else:super().closeEvent(event)


def show_migration(settings):
    window=settings.window
    dialog=MigrationDialog(settings);dialog.setWindowTitle('媒体库迁移');dialog.resize(600,440)
    layout=QVBoxLayout(dialog)
    info=QLabel('将数据库、海报和缩略图打包。请另行复制原视频。恢复时可为离线目录选择新的位置。')
    info.setWordWrap(True);layout.addWidget(info)
    plugins=QCheckBox('包含脚本插件，恢复后审核并启用');layout.addWidget(plugins)
    credentials=QCheckBox('包含刮削令牌、代理与站点会话设置');layout.addWidget(credentials)
    status=QLabel('');status.setWordWrap(True);layout.addWidget(status)
    roots=QListWidget();layout.addWidget(roots,1)
    map_directory=QPushButton('为选中目录选择新位置…');layout.addWidget(map_directory)
    buttons=QHBoxLayout();layout.addLayout(buttons)
    export=QPushButton('创建迁移包…');browse=QPushButton('选择迁移包…');restore=QPushButton('恢复迁移包')
    for button in (export,browse,restore):buttons.addWidget(button)
    archive=None;relocations={}
    map_directory.setEnabled(False);restore.setEnabled(False)

    def create():
        path=save_file_name(dialog,'保存迁移包','lumen-migration.zip','Lumen 迁移包 (*.zip)')
        if not path:return
        include_plugins,keep_credentials=plugins.isChecked(),credentials.isChecked()
        status.setText('正在后台创建迁移包…')
        window.run_job('创建媒体库迁移包',lambda lib,p:export_bundle(lib,path,include_plugins=include_plugins,
                       keep_credentials=keep_credentials,progress=p),lambda saved:status.setText('迁移包已保存到 '+saved))

    def inspect():
        nonlocal archive
        path=open_file_name(dialog,'选择迁移包','','Lumen 迁移包 (*.zip)')
        if not path:return
        archive=None;relocations.clear();roots.clear();restore.setEnabled(False);map_directory.setEnabled(False)
        status.setText('正在检查迁移包和媒体路径…')

        def ready(report):
            nonlocal archive
            archive=path
            for original,count in sorted(report['missing'].items()):
                item=QListWidgetItem(f'{original} · {count} 个离线文件')
                item.setData(Qt.ItemDataRole.UserRole,original);roots.addItem(item)
            if roots.count():roots.setCurrentRow(0)
            map_directory.setEnabled(bool(roots.count()));restore.setEnabled(True)
            status.setText(f"包含 {report['assets']} 个图片或缓存文件、{report['plugins']} 个脚本插件。"
                           f"检测到 {roots.count()} 个目录存在离线文件。")

        window.run_job('预览媒体库迁移包',lambda lib,p:preview_bundle(path,p),ready)

    def relink():
        item=roots.currentItem()
        if item is None:return
        source=item.data(Qt.ItemDataRole.UserRole)
        new=existing_directory(dialog,'选择对应的新媒体目录')
        if new:
            relocations[source]=new
            item.setText(source+' → '+new)

    def apply():
        if archive is None:return
        if window.lan_server or window.jobs or window.job_queue or window.jobs_paused:
            QMessageBox.information(dialog,'暂不能恢复','请关闭局域网服务并等待其他后台任务完成，再恢复迁移包。')
            return
        remaining=roots.count()-len(relocations)
        message='将恢复迁移包中的资料、图片和观看记录，并先备份当前数据库。'
        if remaining:message+=f'还有 {remaining} 个目录未选择新位置，其中离线的文件会保留原路径。'
        if QMessageBox.question(dialog,'确认恢复',message)!=QMessageBox.StandardButton.Yes:return
        path=archive;mapping=dict(relocations);include_plugins=plugins.isChecked()
        window.close_playback()
        journal=window.player.playback_journal
        dialog.restoring=True
        dialog.setEnabled(False)
        status.setText('正在校验并恢复媒体库…')

        def ready(report):
            dialog.restoring=False
            dialog.setEnabled(True)
            if report.get('error'):
                status.setText('恢复未完成。'+report['error']);return
            window.random_active=False
            dialog.accept();settings.accept();window.navigate('home')
            message=f"恢复完成，已校验并重定位 {report['relocated']} 个媒体文件。"
            if report['plugin_conflicts']:message+='保留本机已有的同名插件。'
            QMessageBox.information(window,'媒体库迁移',message)

        def restore_job(lib,progress):
            try:
                deadline=time.monotonic()+5
                with journal.condition:
                    while journal.thread is not None or journal.pending:
                        check_cancelled(progress.cancelled)
                        if time.monotonic()>=deadline:raise ValueError('当前播放记录仍在保存，请保存后重新恢复。')
                        journal.condition.wait(.1)
                return restore_bundle(lib,path,relocations=mapping,include_plugins=include_plugins,progress=progress)
            except Exception as error:
                return {'error':str(error)}

        window.run_job('恢复媒体库迁移包',restore_job,ready)

    export.clicked.connect(create);browse.clicked.connect(inspect);map_directory.clicked.connect(relink);restore.clicked.connect(apply)
    dialog.exec()
