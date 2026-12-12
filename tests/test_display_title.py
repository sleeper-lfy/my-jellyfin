import pytest
from lumen.presentation import display_title
from lumen.server import public_work
from test_core import add_work
from test_server import lan


@pytest.mark.parametrize('kind',['movie','vr'])
@pytest.mark.parametrize('field',['product_code','catalog_number','jav'])
def test_scraped_title_is_presentational(library, kind, field):
    data={'external_ids':{field:'ABC-123'}}
    key=add_work(library,'测试影片',kind,metadata=data)
    work=library.work(key)
    expected='ABC-123 · 测试影片'
    assert display_title(work)==display_title(library.query()[0])==expected
    assert display_title(dict(data,kind=kind,title='测试影片'))==expected
    assert public_work(work)['title']==expected
    assert library.work(key)['title']=='测试影片'


def test_title_fallback_and_no_duplicates():
    item={'kind':'movie','title':'测试影片','sources':[{}],'files':[{'path':'/movies/ABC-123-CD1.mp4'}]}
    assert display_title(item)=='ABC-123 · 测试影片'
    item['files'].append({'path':'/movies/XYZ-456.mp4'})
    assert display_title(item)=='测试影片'
    item['external_ids']={'product_code':'ABC-123'}
    for title in ['[abc_123] 测试影片','ABC123 测试影片','测试影片 ABC-123']:
        assert display_title(dict(item,title=title))==title
    assert display_title(dict(item,kind='series'))=='测试影片'




def test_android_queue_and_library_share_numbered_title(lan, library):
    client, *_ = lan
    key = library.query()[0]['id']
    library.edit_metadata(key, {'title':'影片','external_ids':{'product_code':'ABC-123'}}, [])
    title = client.get(f'/api/queue-titles?ids={key}').json()['titles'][str(key)]
    assert title == client.get('/api/works').json()['items'][0]['title'] == 'ABC-123 · 影片'
