from PySide6.QtGui import QColor, QImage

from lumen.fans import file_modified_day
from lumen.media_libraries import attach, save
from test_core import add_work
from test_server import lan


def test_fans_queries_and_authenticated_folder_merge_preserve_file_history(lan,library):
    client,_,_,_=lan
    first=add_work(library,'Creator one','fans',metadata={'creator':'Creator one','fans_roots':['/media/creator-one']})
    second=add_work(library,'Creator alternate folder','fans',metadata={'creator':'Creator alternate folder','fans_roots':['/media/creator-alternate']})
    source_file=library.work(second)['files'][0]['id']
    with library.db:
        library.db.execute('UPDATE files SET season=NULL,episode=NULL WHERE work_id IN (?,?)',(first,second))
        library.db.execute('UPDATE files SET position=42 WHERE id=?',(source_file,))
        library.db.execute("INSERT INTO sessions VALUES('fans-history',?,'now','now',11)",(source_file,))
        library.db.execute("INSERT INTO bookmarks VALUES('fans-mark',?,22,'point','','','now')",(source_file,))
    result=client.get('/api/works?kind=fans&sort=title&direction=asc').json()
    assert result['total']==2 and all(work['kind']=='fans' for work in result['items'])
    assert client.get(f'/api/works/{first}').json()['creator']=='Creator one'
    body={'ids':[first,second],'target_id':first,'creator':'One author'}
    assert client.post('/api/fans/merge',json=body,headers={'Authorization':''}).status_code==401
    response=client.post('/api/fans/merge',json=body)
    assert response.status_code==200,response.text
    assert response.json()['work']['kind']=='fans' and response.json()['work']['creator']=='One author'
    assert response.json()['work']['file_count']==2
    file=next(file for file in library.work(first)['files'] if file['id']==source_file)
    assert file['position']==42 and file['season'] is None and file['episode'] is None
    assert library.db.execute("SELECT file_id FROM bookmarks WHERE id='fans-mark'").fetchone()[0]==source_file
    assert library.db.execute("SELECT watched FROM sessions WHERE id='fans-history'").fetchone()[0]==11
    assert client.get('/api/works?kind=fans').json()['total']==1
    regular=library.query({'kinds':['movie']})[0]['id']
    assert client.post('/api/fans/merge',json={'ids':[first,regular],'target_id':first}).status_code==400
    assert len(library.work(first)['files'])==2


def test_fans_detail_lists_scoped_relative_folders_and_file_thumbnails(lan, library, tmp_path):
    client, _, _, _ = lan
    roots = [tmp_path / 'drive-a' / 'Creator', tmp_path / 'drive-b' / 'Creator']
    author = add_work(library, 'Creator', 'fans', metadata={'fans_roots': list(map(str, roots))}, local=False)
    records = []
    for index, root in enumerate(roots):
        path = root / '旅行' / '京都' / 'clip.mp4'
        path.parent.mkdir(parents=True)
        path.touch()
        digest = f'fans-portrait-{index}'
        frame = library.directory / 'cache' / (digest + '.jpg')
        image = QImage(180, 320, QImage.Format.Format_RGB32)
        image.fill(QColor('darkblue'))
        assert image.save(str(frame))
        with library.db:
            file_id = library.db.execute('INSERT INTO files(work_id,path,root,digest,duration) VALUES(?,?,?,?,?)',
                                         (author, str(path), str(root.parent), digest, 12)).lastrowid
        records.append((file_id, path, frame))

    response = client.get(f'/api/works/{author}')
    detail = response.json()
    assert str(tmp_path) not in response.text and 'drive-a' not in response.text and 'drive-b' not in response.text
    folders = {folder['id']: folder for folder in detail['fans_folders']}
    assert folders['']['count'] == 2
    assert len({record['folder_id'] for record in detail['files']}) == 2
    assert {entry['name'] for entry in folders.values() if entry['parent_id'] == ''} == {'Creator', 'Creator (2)'}
    for record in detail['files']:
        leaf = folders[record['folder_id']]
        assert leaf['name'] == '京都' and leaf['count'] == 1
        assert folders[leaf['parent_id']]['name'] == '旅行'
        file_id, path, frame = next(entry for entry in records if entry[0] == record['id'])
        assert record['filename'] == 'clip.mp4' and record['thumbnail'] == f'/api/files/{file_id}/thumbnail?frame=1'
        thumbnail = client.get(record['thumbnail'])
        assert thumbnail.status_code == 200 and thumbnail.content == frame.read_bytes()
        assert thumbnail.headers['X-Lumen-Video-Modified-Date'] == file_modified_day(path)

    named = save(library, '仅查看其中一个作者目录', 'fans', {'roots': [{'path': str(roots[0]), 'enabled': True}]})
    with library.db:
        attach(library, records[0][0], named['id'])
    scoped = client.get(f'/api/works/{author}?media_library_id={named["id"]}').json()
    assert [record['id'] for record in scoped['files']] == [records[0][0]]
    assert {record['name'] for record in scoped['fans_folders']} == {'全部视频', '旅行', '京都'}
