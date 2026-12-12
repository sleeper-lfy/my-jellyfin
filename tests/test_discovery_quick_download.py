from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from lumen.discovery_download_ui import DownloadDialog, preference_key
from lumen.media_libraries import save
from lumen.ui import MainWindow
from test_download_library import discovery


def make_window(qapp, tmp_path):
    window = MainWindow(tmp_path / 'data')
    window.media_scheduler.stop()
    window.navigate('discover')
    return window


def test_remembered_destination_single_click_duplicate_and_keyboard_override(qapp, tmp_path, monkeypatch):
    window = make_window(qapp, tmp_path)
    try:
        library = window.library
        work = discovery(library, 'http://localhost')
        named = save(library, '纪录片', 'movie', {'roots':[{'path':str(tmp_path/'Docs')}]})
        library.set_setting(preference_key('movie'), named['id'])
        window.refresh()
        window.show()
        qapp.processEvents()
        item = next(window.cards.item(i) for i in range(window.cards.count())
                    if window.cards.item(i).data(Qt.ItemDataRole.UserRole)['id'] == work)
        window.cards.setCurrentItem(item)
        assert item.data(Qt.ItemDataRole.UserRole)['_download'] == '下载到 纪录片'
        jobs = []
        def queue(title, task, done, _identifier, *, resource):
            assert resource=="download"
            jobs.append((title, task, done))
            window._job_resources[_identifier] = ('disk', False)
        monkeypatch.setattr(window, 'run_job', queue)
        plans = []
        def cancel_dialog(dialog):
            plans.append((dialog.destination.currentData()['media_library_id'], dialog.directory.text()))
            return 0
        monkeypatch.setattr(DownloadDialog, 'exec', cancel_dialog)
        QTest.keyClick(window.cards, Qt.Key.Key_D, Qt.KeyboardModifier.AltModifier)
        assert plans[0][0] == named['id'] and Path(plans[0][1]).is_relative_to(tmp_path/'Docs')
        assert not jobs
        bar, _ = window.cards.download_regions(window.cards.visualItemRect(item))
        QTest.mouseClick(window.cards.viewport(), Qt.MouseButton.LeftButton, pos=bar.center())
        QTest.keyClick(window.cards, Qt.Key.Key_D)
        assert len(jobs) == len(plans) == 1
        assert window.detail_page is None
        assert window.discovery_downloads.busy_text(work) == '已排队'
        captured = {}
        def transfer(lib, work_id, index, progress, cancelled, **kwargs):
            captured.update(kwargs)
        class Progress:
            def cancelled(self):
                return False
        monkeypatch.setattr('lumen.discovery_download_ui.download_to_library', transfer)
        jobs[0][1](library, Progress())
        assert captured['media_library_id'] == named['id']
        assert Path(captured['directory']).is_relative_to(tmp_path/'Docs')
    finally:
        window.close()


def test_multiple_resources_share_one_dialog_and_remember_explicitly(qapp, tmp_path, monkeypatch):
    import json
    window = make_window(qapp, tmp_path)
    try:
        library = window.library
        work_id = discovery(library, 'http://localhost')
        work = library.work(work_id)
        metadata = work['metadata']
        second = dict(metadata['download_url'][0], url='http://localhost/other.mp4')
        metadata['download_url'].append(second)
        with library.db:
            library.db.execute('UPDATE works SET metadata=? WHERE id=?', (json.dumps(metadata), work_id))
        chosen = save(library, '家庭电影', 'movie', {'roots':[{'path':str(tmp_path/'films')}]})
        window.open_details(work_id, fetch=False)
        selections = []
        def choose(dialog):
            assert dialog.resource.count() == 2
            dialog.resource.setCurrentIndex(1)
            index = next(i for i in range(dialog.destination.count())
                         if dialog.destination.itemData(i)['media_library_id'] == chosen['id'])
            dialog.destination.setCurrentIndex(index)
            dialog.remember.setChecked(True)
            dialog.directory.setText(str(tmp_path/'films'/'other'))
            dialog.accept()
            return dialog.result()
        def queue(title, worker, done, _identifier, *, resource):
            assert resource=="download"
            class Progress:
                def cancelled(self):
                    return False
            worker(library, Progress())
        def transfer(lib, work_id, index, progress, cancelled, **target):
            selections.append((index,target))
        monkeypatch.setattr(DownloadDialog, 'exec', choose)
        monkeypatch.setattr('lumen.discovery_download_ui.download_to_library', transfer)
        monkeypatch.setattr(window, 'run_job', queue)
        window.detail_page.hero_download.main.click()
        assert selections == [(1,dict(kind='movie',media_library_id=chosen['id'],directory=str(tmp_path/'films'/'other'),expected_url=second['url']))]
        assert library.setting(preference_key('movie')) == chosen['id']
        assert library.setting(preference_key('series')) is None
    finally:
        window.close()


def test_external_launch_reuses_saved_target_and_missing_resources_load_on_click(qapp, tmp_path, monkeypatch):
    import json
    window = make_window(qapp, tmp_path)
    try:
        library = window.library
        work_id = discovery(library, 'http://localhost')
        library.set_setting(preference_key('movie'), 'builtin')
        library.set_setting('downloads', {'movie': str(tmp_path/'films')})
        work = library.work(work_id)
        metadata = work['metadata']
        metadata.pop('download_url')
        def save_metadata():
            with library.db:
                library.db.execute('UPDATE works SET metadata=? WHERE id=?', (json.dumps(metadata), work_id))
        save_metadata()
        jobs = []
        def run_job(title, worker, done, _identifier, *, resource):
            assert resource=="download"
            jobs.append(title)
            class Progress:
                def cancelled(self):
                    return False
            result = worker(library, Progress())
            done(result)
        monkeypatch.setattr(window, 'run_job', run_job)
        monkeypatch.setattr('lumen.discovery_download_ui.detail_sources', lambda *args: [1])
        magnet = 'magnet:?xt=urn:btih:'+'0'*40
        def refresh(lib, wid, progress):
            metadata['download_url'] = [{'url':magnet, 'method':'magnet'}]
            save_metadata()
            return {'sources':1,'errors':[]}
        monkeypatch.setattr('lumen.discovery_download_ui.refresh_details', refresh)
        launches = []
        def launch(lib, wid, index, expected_url, **target):
            launches.append((expected_url,target))
            lib.set_setting('external-download-target:' + str(wid), target)
            return {'client':'test','directory_sent':True, 'directory':target['directory']}
        monkeypatch.setattr('lumen.discovery_download_ui.launch_magnet', launch)
        window.refresh()
        assert not jobs
        window.discovery_downloads.start(work_id)
        assert jobs == ['获取下载资源', '启动磁力下载器'] and launches[0][0] == magnet
        window.refresh()
        item = window.cards.item(0)
        assert item.data(Qt.ItemDataRole.UserRole)['_download'] == '检查并入库'
        paths = []
        def inspect(lib, wid, progress, cancelled, **target):
            paths.append(target)
            return {'errors':[],'imported':0,'duplicates':0}
        monkeypatch.setattr('lumen.discovery_download_ui.import_download_folder', inspect)
        window.discovery_downloads.start(work_id)
        assert paths == [launches[0][1]]
        assert '尚未找到视频' in window.status.text()
    finally:
        window.close()
