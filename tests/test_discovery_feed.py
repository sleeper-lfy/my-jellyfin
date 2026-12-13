import json
from urllib.parse import parse_qs,urlsplit

import pytest
from lumen.discovery_feed import browse_feed,feed_spec
from lumen.discovery_search import _merge_discovered
from lumen.javinizer import work_query
from lumen.plugins import Plugins
from lumen.ui import MainWindow
from test_core import add_work
from test_discovery_ui import settle


def enable(library):
    manager=Plugins(library)
    manager.update_builtin_search_plugin('internet-archive')
    manager.configure('internet-archive',{'enabled':True})
    return manager


def item(key):
    return dict(id=str(key),title='Film '+str(key),url='https://archive.org/details/'+str(key),kind='movie')


def test_real_feed_request_and_category(library,monkeypatch):
    enable(library)
    requests=[]
    def fetch(self,plugin,url):
        requests.append(parse_qs(urlsplit(url).query))
        return json.dumps({'response':{'docs':[dict(identifier='abc',title='Film',subject=['Sea'])]}}).encode(),'application/json'
    monkeypatch.setattr(Plugins,'fetch',fetch)
    opts=dict(source='internet-archive',feed='popular',category='silent_films',tag='Sea',query='A & B',page=2)
    result=browse_feed(library,None,**opts)
    assert not result['more'] and len(result['ids'])==1
    assert requests[0]['page']==['2'] and requests[0]['sort[]'][0]=='downloads desc'
    assert requests[0]['q']==['mediatype:movies AND collection:silent_films AND title:"A & B" AND subject:"Sea"']
    work=library.work(result['ids'][0])
    assert work['metadata']['discovery_categories']==['internet-archive:silent_films']
    assert not work['files']
    for change in [dict(page=0),dict(category='unknown'),dict(actor='actor'),dict(feed='fake')]:
        with pytest.raises(ValueError):
            browse_feed(library,None,**{**opts,**change})
    assert len(requests)==1


def test_manifest_limits():
    assert feed_spec({'capabilities':['discover']})=={}
    for spec in [{},dict(page_size=101,feeds={'a':'A'}),dict(page_size=1,feeds={'a':'A'},filters=['bad'])]:
        with pytest.raises(ValueError):
            feed_spec(dict(capabilities=['discover'],discovery=spec))


def test_numbered_cross_provider_and_protected_local(library):
    manager=enable(library)
    manager.update_builtin_search_plugin('tvmaze')
    first={**item(1),'external_ids':{'product_code':'abc-234'}}
    second={**item(2),'external_ids':{'jav':'ABC-234'}}
    ids=_merge_discovered(manager,'internet-archive',first)[0]
    assert _merge_discovered(manager,'tvmaze',second)[0]==ids
    assert len(library.work(ids[0])['sources'])==2
    assert work_query(dict(metadata=first,title='Film'))=='ABC-234'
    local=add_work(library,'Local')
    with library.db:
        library.db.execute("INSERT INTO external_ids VALUES ('movie','jav','XYZ-123',?)",(local,))
    before=library.work(local)
    result=_merge_discovered(manager,'tvmaze',{**item(3),'external_ids':{'product_code':'XYZ-123'}})
    assert result==([local],False,True)
    assert library.work(local)==before


def test_feed_navigation_and_preview(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'db')
    def run(self,plugin,operation,**kwargs):
        return [item(i) for i in range(50,0,-1)] if kwargs['page']==1 else [item(51)]
    monkeypatch.setattr(Plugins,'run',run)
    try:
        enable(window.library)
        window.show()
        window.navigate('discover')
        panel=window.discovery_panel
        window.source_filter.setCurrentIndex(window.source_filter.findData('internet-archive'))
        bar=panel.feeds
        assert not bar.isHidden()
        bar.start.click()
        settle(qapp,window)
        assert bar.next.isEnabled() and window.current_items[0]['title']=='Film 50'
        window.open_item(window.cards.item(0))
        assert not window.discovery_preview.isHidden() and window.detail_page is None
        bar.next.click()
        settle(qapp,window)
        assert window.discovery_preview.isHidden()
        assert [w['title'] for w in window.current_items]==['Film 51']
        assert bar.prev.isEnabled() and not bar.next.isEnabled()
        window.tabs.setCurrentIndex(5)
        settle(qapp,window)
        assert len(window.current_items)==51 and not panel.online_results()
        panel.hide_owned.click()
        assert window.library.setting('discovery_hide_owned')
    finally:
        window.close()


def test_aborted_page_never_fetches(library,monkeypatch):
    from lumen.core import ImportCancelled
    enable(library)
    monkeypatch.setattr(Plugins,'run',lambda *a,**kw: pytest.fail('stale request'))
    with pytest.raises(ImportCancelled):
        browse_feed(library,None,source='internet-archive',feed='latest',abort=lambda:True)


def test_feed_partial_conflict_and_hidden_owned(library,monkeypatch):
    from lumen.discovery_catalog import query_discovery
    from lumen.browse import load_view
    enable(library)
    local=add_work(library,'Film 3')
    original=library.work(local)
    records=[{**item(1),'external_ids':{'archive':'one'}},
             {**item(2),'title':'Film 1','external_ids':{'archive':'two'}},{**item(3),'year':2024}]
    monkeypatch.setattr(Plugins,'run',lambda *a,**kw:records)
    result=browse_feed(library,None,source='internet-archive',feed='latest')
    assert len(result['errors'])==1 and local in result['ids']
    assert library.work(local)==original
    assert len(query_discovery(library,{'ids':result['ids']}))==2
    request=dict(section='discover',tab=0,filters={'ids':result['ids']},hide_owned=True)
    assert [w['title'] for w in load_view(library,request)['items']]==['Film 1']


def test_direct_entry_and_back(qapp,tmp_path,monkeypatch):
    window=MainWindow(tmp_path/'direct')
    calls=[]
    def run(self,plugin,operation,**kwargs):
        calls.append((plugin,operation,kwargs['feed'],kwargs['category']))
        return [dict(item(8),tags=['sea'])]
    monkeypatch.setattr(Plugins,'run',run)
    try:
        enable(window.library)
        window.show()
        window.navigate('discover')
        panel=window.discovery_panel
        panel.explore.activated.emit(2)
        settle(qapp,window)
        assert calls==[('internet-archive','discover','popular','feature_films')]
        assert panel.feeds.state[1]==1
        window.open_item(window.cards.item(0))
        from PySide6.QtWidgets import QPushButton
        button=next(b for b in window.discovery_preview.findChildren(QPushButton) if b.text()=='sea')
        button.click()
        settle(qapp,window)
        assert window.filters['tags_all']==['sea']
        window.back_navigation()
        settle(qapp,window)
        assert panel.feeds.state[0]['feed']=='popular' and len(calls)==1
    finally:
        window.close()
