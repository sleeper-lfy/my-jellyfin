from pathlib import Path

import pytest
from lumen.actress_organizer import plan_collection, execute_collection
from test_core import add_work


def add_video(lib, root, name, kind='movie', actress='小林'):
    path = root / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(name.encode())
    actors = [{'gender':'male','name':'男演员'}, {'gender':'female','name':actress},
              {'gender':'female','name':'第二位'}] if actress else []
    work_id = add_work(lib, name, kind, metadata={'actors':actors})
    with lib.db:
        lib.db.execute('UPDATE files SET path=?,root=?,position=8 WHERE work_id=?',
                       (str(path),str(root),work_id))
    return work_id, path


@pytest.mark.parametrize('kind',['movie','vr'])
def test_movie_collection(library, tmp_path, kind):
    root = tmp_path / kind
    identifier, path = add_video(library,root,'incoming/ABC-123.mp4',kind)
    subtitle = path.with_suffix('.zh.srt')
    subtitle.write_text('subtitle')
    preview = plan_collection(library,kind,[identifier])
    assert not preview['skipped'] and preview['count']==1
    target = root / '小林' / 'ABC-123' / path.name
    assert not target.exists() and path.exists()
    execute_collection(library,preview['plan'])
    assert target.read_bytes()==b'incoming/ABC-123.mp4'
    assert target.with_suffix('.zh.srt').read_text()=='subtitle'
    assert not path.exists() and not subtitle.exists()
    file = library.work(identifier)['files'][0]
    assert file['path']==str(target) and file['position']==8
    assert plan_collection(library,kind,[identifier])['unchanged']==1


def test_batch_skips_missing_ambiguous_and_conflicting(library,tmp_path):
    ids = [add_video(library,tmp_path,name,actress=actor)[0] for name,actor in [
        ('a/ABC-123.mp4','A'),('b/ABC-123.mp4','A'),('XYZ-456.mp4',''),
        ('ABC-333 XYZ-777.mp4','A'),('test.mp4','A'),('XYZ-002.mp4','A/B')]]
    result=plan_collection(library,'movie',ids)
    assert len(result['skipped'])==5 and result['count']==1
    assert Path(result['plan'][0]['target'])==tmp_path/'A_B/XYZ-002/XYZ-002.mp4'
    assert not (tmp_path/'A_B').exists()


def test_changed_destination_skips_only_conflicting_movie(library,tmp_path):
    first, source = add_video(library,tmp_path,'ABC-123.mp4')
    second, other = add_video(library,tmp_path,'XYZ-222.mp4')
    plan = plan_collection(library,'movie',[first,second])['plan']
    target = Path(plan[-1]['target'])
    target.parent.mkdir(parents=True)
    target.write_bytes(b'existing')
    result = execute_collection(library,plan)
    assert result['completed'] == 1 and result['skipped'][0]['work_id'] == second
    assert target.read_bytes()==b'existing' and not source.exists() and other.exists()
    assert Path(plan[0]['target']).is_file()


def test_catalog_menu_preview_and_cancel(qapp,tmp_path,monkeypatch):
    from lumen.ui import MainWindow
    from lumen.organize_ui import MovePreview
    from test_pc_stability import until
    window = MainWindow(tmp_path/'data')
    try:
        _, source = add_video(window.library,tmp_path/'movies','ABC-123.mp4')
        window.show()
        window.navigate('movie')
        until(qapp,lambda: bool(window.current_items) and window._browse_job is None)
        assert window.organize_actresses.isVisible()
        window.organize_actresses.trigger()
        dialog=window.findChild(MovePreview)
        until(qapp,lambda: dialog.table.rowCount()==1)
        assert dialog.table.item(0,1).text()==str(source.parent/'小林/ABC-123/ABC-123.mp4')
        from PySide6.QtWidgets import QPushButton
        manual = tmp_path / 'manual'
        monkeypatch.setattr('lumen.dialogs.existing_directory', lambda *args: str(manual))
        buttons = {b.text():b for b in dialog.findChildren(QPushButton)}
        buttons['指定根目录…'].click()
        until(qapp,lambda:dialog.table.rowCount()==1)
        assert dialog.table.item(0,1).text()==str(manual/'小林/ABC-123/ABC-123.mp4')
        buttons['恢复自动'].click()
        until(qapp,lambda:dialog.table.rowCount()==1)
        assert dialog.table.item(0,1).text()==str(source.parent/'小林/ABC-123/ABC-123.mp4')
        dialog.reject()
        assert source.exists() and not (source.parent/'小林').exists()
    finally:
        window.close()


@pytest.mark.parametrize('kind',['movie','vr'])
@pytest.mark.parametrize('marker',['CD','Part','Disk',''])
def test_split_movie_keeps_parts_subtitles_and_numeric_order(library,tmp_path,kind,marker):
    from lumen.movie_parts import parts_for
    root=tmp_path/'media'
    root.mkdir()
    names=[f'ABC-123-{marker}{number}' for number in (1,2,10)]
    for name in names:
        (root/(name+'.mp4')).write_bytes(name.encode())
        (root/(name+'.zh.srt')).write_text(name)
    library.import_folder(root,kind,fast=True)
    work,=library.query()
    library.edit_metadata(work['id'],{'actors':[{'name':'小林','gender':'female'}]},[])
    result=plan_collection(library,kind,[work['id']])
    assert not result['skipped']
    assert len(result['plan'])==6
    execute_collection(library,result['plan'])
    work=library.work(work['id'])
    assert [f['part_number'] for f in parts_for(work,work['files'][0])]==[1,2,10]
    for name in names:
        target=root/'小林'/'ABC-123'/name
        assert target.with_suffix('.mp4').read_bytes()==name.encode()
        assert target.with_suffix('.zh.srt').read_text()==name


def test_part_navigation_stays_in_same_edition(qapp,library,monkeypatch):
    from lumen.movie_parts import annotate
    from lumen.player import Player
    files=[{'id':i,'path':name} for i,name in enumerate([
        'A.1080p.CD1.mp4','A.4K.CD1.mp4','A.1080p.CD2.mp4','A.4K.CD2.mp4','A.mkv'])]
    annotate(files)
    player=Player(library)
    monkeypatch.setattr(player,'playback_work',lambda:{'kind':'movie','files':files})
    monkeypatch.setattr(player,'open_file',lambda f:setattr(player,'file',f))
    try:
        player.file=next(f for f in files if f['id']==0)
        assert player.next_episode() and player.file['id']==2
        assert not player.next_episode()
        assert player.previous_episode() and player.file['id']==0
        player.file=next(f for f in files if f['id']==4)
        assert not player.next_episode()
    finally:
        player.file=None
        player.close()


@pytest.mark.parametrize('kind',['movie','vr'])
@pytest.mark.parametrize('duplicate',[False,True])
def test_one_movie_folder_across_seasons(library,tmp_path,kind,duplicate):
    root=tmp_path/'media'
    name='01' if duplicate else 'EP-111'
    other='01' if duplicate else 'EP-222'
    identifier, first=add_video(library,root,f'Season 01/{name}.mp4',kind)
    library.edit_metadata(identifier,{'title':'ABC-123'},[])
    second=root/'Season 02'/f'{other}.mp4'
    second.parent.mkdir()
    second.write_bytes(b'second')
    for source in (first,second):
        source.with_suffix('.zh.srt').write_text(source.parent.name)
    with library.db:
        library.db.execute("INSERT INTO files(work_id,path,digest,root,duration,season,episode) VALUES (?,?,'second',?,1000,2,1)",
                           (identifier,str(second),str(root)))
    preview=plan_collection(library,kind,[identifier])
    assert not preview['skipped']
    assert len(preview['plan'])==4
    execute_collection(library,preview['plan'])
    folder=root/'小林'/'ABC-123'
    files=library.work(identifier)['files']
    assert len(files)==2
    for f in files:
        video=Path(f['path'])
        assert video.parent==folder and video.is_file()
        assert video.with_suffix('.zh.srt').read_text()==f"Season {f['season']:02}"
    assert plan_collection(library,kind,[identifier])['unchanged']==1


def test_preview_does_not_wait_for_disk_or_read_video(qapp,tmp_path,monkeypatch):
    from lumen.ui import MainWindow
    from lumen.organize_ui import show_collection_organizer
    from test_pc_stability import until
    from lumen import files
    window=MainWindow(tmp_path/'data')
    identifier,source=add_video(window.library,tmp_path/'media','ABC-123.mp4')
    stat=source.stat()
    with window.library.db:
        window.library.db.execute("INSERT INTO import_cache SELECT id,?,?, '',NULL,'',1 FROM files WHERE work_id=?",
                                  (stat.st_size,stat.st_mtime_ns,identifier))
    window.task_budget.acquire(resource='disk')
    try:
        def unexpected(*args,**kwargs):
            raise AssertionError('preview must not read the entire video')
        monkeypatch.setattr(files,'fingerprint',unexpected)
        dialog=show_collection_organizer(window,'movie',[identifier],None)
        assert show_collection_organizer(window,'movie',[identifier],None) is dialog
        until(qapp,lambda:dialog.table.rowCount()==1)
        assert not window.jobs and not window.job_queue
        source.write_bytes(b'changed since preview')
        result = execute_collection(window.library,dialog.plan)
        assert result['completed'] == 0 and '已改变' in result['skipped'][0]['reason']
        assert source.exists()
        dialog.reject()
        until(qapp,lambda:not window._auxiliary_jobs)
    finally:
        window.task_budget.release()
        window.close()


def test_preview_close_interrupts_reader(qapp,tmp_path,monkeypatch):
    import threading
    import time
    from lumen import actress_organizer
    from lumen.ui import MainWindow
    from lumen.organize_ui import show_collection_organizer
    from test_pc_stability import until
    window=MainWindow(tmp_path/'data')
    started=threading.Event()
    stopped=threading.Event()
    def slow(lib,kind,ids,scope,cancelled,progress,**kwargs):
        started.set()
        deadline=time.monotonic()+4
        while not cancelled() and time.monotonic()<deadline:
            time.sleep(.01)
        if cancelled():stopped.set()
    monkeypatch.setattr(actress_organizer,'plan_collection',slow)
    try:
        dialog=show_collection_organizer(window,'movie',[1],None)
        until(qapp,started.is_set)
        dialog.reject()
        until(qapp,lambda:stopped.is_set() and not window._auxiliary_jobs,seconds=2)
    finally:
        window.close()


def test_lightweight_preview_verifies_before_move(library,tmp_path):
    identifier,source=add_video(library,tmp_path,'XYZ-123.mp4')
    preview=plan_collection(library,'movie',[identifier],preview_only=True)
    pair,=preview['plan']
    assert 'snapshot' in pair and 'digest' not in pair
    progress=[]
    original=source.read_bytes()
    execute_collection(library,preview['plan'],progress=lambda *args:progress.append(args))
    assert progress and '校验' in progress[0][-1]
    assert Path(pair['target']).read_bytes()==original and not source.exists()


def test_database_preview_never_touches_media(library,tmp_path,monkeypatch):
    key,source=add_video(library,tmp_path,'ABC-321.mp4')
    source.with_suffix('.srt').write_text('subtitle')
    def forbidden(*args,**kwargs):raise AssertionError('media access during preview')
    with monkeypatch.context() as patch:
        for method in ('stat','resolve','iterdir','open'):patch.setattr(Path,method,forbidden)
        plan=plan_collection(library,'movie',[key],preview_only=True)['plan']
    assert len(plan)==1
    execute_collection(library,plan)
    assert Path(plan[0]['target']).with_suffix('.srt').read_text()=='subtitle'


def test_legacy_empty_list_in_place_of_mapping(library,tmp_path):
    import json
    identifier,_=add_video(library,tmp_path,'XYZ-123.mp4')
    metadata=library.work(identifier)['metadata']
    metadata.update(external_ids=[],episode_details=[],episode_stills=[],nfo_thumbnails=[])
    with library.db:
        library.db.execute('UPDATE works SET metadata=? WHERE id=?',(json.dumps(metadata),identifier))
    assert plan_collection(library,'movie',[identifier],preview_only=True)['count']==1


@pytest.mark.parametrize('kind,code', [('movie', 'ABP-159'), ('vr', 'sone-855')])
def test_imported_code_directory_is_not_a_library_root(library, tmp_path, kind, code):
    from lumen.files import undo_move
    root = tmp_path / 'AV'
    identifier, video = add_video(library, root / code, code + '.mp4', kind)
    subtitle = video.with_suffix('.zh.srt')
    subtitle.write_text('subtitle')
    preview = plan_collection(library, kind, [identifier], preview_only=True)
    target = root / '小林' / code.upper() / video.name
    assert preview['plan'][0]['target'] == str(target)
    task, = execute_collection(library, preview['plan'])['move_tasks']
    assert not video.parent.exists()
    assert target.with_suffix('.zh.srt').read_text() == 'subtitle'
    assert plan_collection(library, kind, [identifier], preview_only=True)['unchanged'] == 1
    undo_move(library, task)
    assert video.is_file() and subtitle.read_text() == 'subtitle'


def test_configured_scan_root_and_manual_destination(library, tmp_path):
    from lumen.media_libraries import save
    root = tmp_path / 'movies'
    save(library, '电影库', 'movie', {'roots':[{'path':str(root)}], 'watch':False})
    identifier, source = add_video(library, root / 'inbox' / 'ABC-123', 'ABC-123.mp4')
    keep = source.parent / 'notes.txt'
    keep.write_text('keep')
    automatic = plan_collection(library, 'movie', [identifier], preview_only=True)
    assert Path(automatic['plan'][0]['root']) == root
    destination = tmp_path / 'organized'
    manual = plan_collection(library, 'movie', [identifier], destination=destination, preview_only=True)
    execute_collection(library, manual['plan'])
    assert (destination / '小林/ABC-123/ABC-123.mp4').is_file()
    assert keep.read_text() == 'keep' and root.is_dir()


def test_already_organized_imported_from_leaf(library, tmp_path):
    identifier, _ = add_video(library, tmp_path / '小林' / 'ABC-123', 'ABC-123.mp4')
    result = plan_collection(library, 'movie', [identifier], preview_only=True)
    assert result['unchanged'] == 1 and not result['plan']


def test_split_movie_copies_common_metadata_once(library, tmp_path):
    folder = tmp_path / 'AV' / 'ABC-123'
    folder.mkdir(parents=True)
    for part in (1, 2):
        (folder / f'ABC-123-CD{part}.mp4').write_bytes(bytes([part]))
    library.import_folder(folder, 'movie', fast=True)
    work, = library.query()
    library.edit_metadata(work['id'], {'actors':[{'name':'小林','gender':'female'}]}, [])
    (folder / 'movie.nfo').write_text('<movie/>')
    (folder / 'poster.jpg').write_bytes(b'poster')
    preview = plan_collection(library, 'movie', [work['id']], preview_only=True)
    execute_collection(library, preview['plan'])
    target = folder.parent / '小林' / folder.name
    assert (target / 'movie.nfo').read_text() == '<movie/>'
    assert (target / 'poster.jpg').read_bytes() == b'poster'
    assert (folder / 'poster.jpg').exists()


def test_playing_movie_skips_all_parts_and_continues(library, tmp_path):
    root = tmp_path / 'AV'
    first, source = add_video(library, root, 'PFES-103-CD1.mp4')
    second = root / 'PFES-103-CD2.mp4'
    second.write_bytes(b'part2')
    subtitle = source.with_suffix('.srt')
    subtitle.write_text('captions')
    with library.db:
        part = library.db.execute(
            "INSERT INTO files(work_id,path,root,digest,duration) VALUES (?,?,?,'part2',60)",
            (first, str(second), str(root))).lastrowid
    other, video = add_video(library, root, 'ABC-123.mp4')
    plan = plan_collection(library, 'movie', [first, other], preview_only=True)['plan']
    with library.db:
        library.db.execute("INSERT INTO sessions VALUES('playing',?,'now',NULL,0)", (part,))
    result = execute_collection(library, plan)
    assert result['completed'] == 1 and len(result['skipped']) == 1
    assert str(second) in result['skipped'][0]['reason']
    assert source.exists() and second.exists() and subtitle.exists()
    assert not video.exists() and (root/'小林/ABC-123'/video.name).is_file()


def test_missing_video_does_not_stop_others_or_swallow_cancel(library,tmp_path):
    from lumen.core import ImportCancelled
    missing, source = add_video(library,tmp_path,'XYZ-222.mp4')
    valid, other = add_video(library,tmp_path,'ABC-123.mp4')
    plan = plan_collection(library,'movie',[missing,valid],preview_only=True)['plan']
    with pytest.raises(ImportCancelled):
        execute_collection(library,plan,cancelled=lambda:True)
    assert source.exists() and other.exists()
    source.unlink()
    result = execute_collection(library,plan)
    assert result['completed'] == 1 and result['skipped'][0]['work_id'] == missing
    assert not other.exists()


def test_same_volume_move_and_undo_do_not_read_video(library,tmp_path,monkeypatch):
    from lumen.files import undo_move
    work, source = add_video(library,tmp_path,'ABC-123.mp4')
    sub = source.with_suffix('.srt')
    sub.write_text('caption')
    identity = source.stat().st_ino
    def forbidden(*args,**kwargs):
        raise AssertionError('same-volume video should never be copied or hashed')
    with monkeypatch.context() as patch:
        patch.setattr('lumen.files.fingerprint',forbidden)
        patch.setattr(Path,'open',forbidden)
        plan = plan_collection(library,'movie',[work],preview_only=True)['plan']
        result = execute_collection(library,plan)
        assert result['completed'] == 1
        assert Path(plan[0]['target']).stat().st_ino == identity
        undo_move(library,result['move_tasks'][0])
    assert source.stat().st_ino == identity and sub.read_text() == 'caption'


def test_rename_resume_after_interruption(library,tmp_path,monkeypatch):
    from lumen.files import plan_move, execute_move
    from lumen import drop_moves
    work, source = add_video(library,tmp_path,'ABC-123.mp4')
    plan = plan_move(library,work,tmp_path/'out')
    rename = drop_moves._rename
    def interrupt(old,new):
        rename(old,new)
        raise RuntimeError('interrupted')
    with monkeypatch.context() as patch:
        patch.setattr(drop_moves,'_rename',interrupt)
        with pytest.raises(RuntimeError,match='interrupted'):
            execute_move(library,plan,task_id='rename-interrupt')
    assert not source.exists()
    execute_move(library,task_id='rename-interrupt')
    assert library.work(work)['files'][0]['path'] == plan[0]['target']
