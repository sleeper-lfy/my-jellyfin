import json
from pathlib import Path
import pytest

from lumen import tasks
from lumen.files import plan_move,execute_move,undo_move
from lumen.remote_commands import validate_command
from lumen.media_tools import audit_library
from lumen.movie_parts import summaries
from test_core import add_work
from test_server import lan


def test_organizer_in_background_reversible(library,tmp_path):
    root=tmp_path/'incoming';root.mkdir()
    video=root/'XYZ-456.mp4';video.write_bytes(b'video')
    subtitle=video.with_suffix('.zh.srt');subtitle.write_text('captions')
    library.import_folder(root,'movie',fast=True)
    work=library.query()[0]
    plan=plan_move(library,work['id'],tmp_path/'target')
    library.parent_task_id='gui'
    task=execute_move(library,plan)
    data=tasks.record(library.directory,task,retry=True)['payload']
    assert data['parent_task_id']=='gui' and len(data['pairs'])==2
    video.write_bytes(b'unrelated')
    with pytest.raises(ValueError,match='已被占用'):undo_move(library,task)
    assert video.read_bytes()==b'unrelated' and not subtitle.exists()
    video.unlink()
    undo_move(library,task)
    assert video.read_bytes()==b'video' and subtitle.read_text()=='captions'
    assert library.work(work['id'])['files'][0]['root']==str(root)
    with pytest.raises(ValueError):undo_move(library,task)


def test_legacy_move_payload(library):
    library.task('old','move','done',[])
    assert json.loads(tasks.snapshot(library.directory)[0]['payload'])=={}
    assert tasks.record(library.directory,'old',retry=True)['payload']=={'pairs':[]}


def test_split_health(library,tmp_path):
    key=add_work(library,'ABC-423','vr',local=False)
    with library.db:
        for n in (1,3):
            path=tmp_path/f'ABC-423-CD{n}.mp4';path.touch()
            library.db.execute('INSERT INTO files(work_id,path,root,duration,digest,completed) VALUES(?,?,?,?,?,?)',
                               (key,str(path),str(tmp_path),60,str(n),int(n==1)))
    work=library.work(key)
    summary,=summaries(work,{f['id']:2**30 for f in work['files']})
    assert '50%' in summary and '2.00 GiB' in summary
    issues=audit_library(library)['issues']
    assert any(i['kind']=='missing_parts' and '2' in i['reason'] for i in issues)


def test_timeline_endpoint(lan,library):
    client,_,_,_=lan
    work=library.query()[0]
    file=client.get('/api/works/'+str(work['id'])).json()['files'][0]
    url=file['preview']+'?second=1'
    assert client.get(url,headers={'Authorization':''}).status_code==401
    result=client.get(url)
    assert result.status_code==200 and result.content.startswith(b'\xff\xd8')
    assert client.get(url).content==result.content
    assert client.get(file['preview']+'?second=-1').status_code==400


@pytest.mark.parametrize('value',[-1,True,float('nan'),float('inf'),'4'])
def test_remote_position_rejects_bad_input(value):
    with pytest.raises(ValueError):
        validate_command(dict(action='open',work_id=1,file_id=1,position=value))


def test_remote_handoff_and_stale_pause(qapp,tmp_path,video_factory):
    from lumen.ui import MainWindow
    from test_pc_stability import until
    window=MainWindow(tmp_path/'db')
    window.show()
    try:
        video=video_factory('Handoff.mp4','blue',12)
        window.library.import_folder(video,'movie')
        work=window.library.query()[0]
        file=work['files'][0]['id']
        window.library.set_setting('remote_enabled',True)
        window.remote.submit(dict(action='open',work_id=work['id'],file_id=file,position=4.5))
        window.remote.pump()
        until(qapp,lambda:window.player.media.position()>=4400)
        window.remote.submit(dict(action='pause',file_id=file+1))
        window.remote.pump()
        assert not window.remote.state()['last_command']['ok']
        window.remote.submit(dict(action='pause',file_id=file))
        window.remote.pump()
        state=window.remote.state()
        assert state['last_command']['ok'] and not state['playing'] and state['position']>=4.4
        preview=window.player.time_preview
        preview.x=10
        preview.wanted=(file,1)
        preview.load()
        until(qapp,lambda: not preview.popup.isHidden())
        assert not preview.popup.pixmap().isNull()
        preview.clear()
        assert preview.popup.isHidden()
    finally:window.close()
