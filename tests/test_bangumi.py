import json

import httpx
from httpx import AsyncClient
import pytest

from lumen import bangumi
from lumen.discovery_search import search_providers
from lumen.numbered_sources import resolve
from lumen.plugins import Plugins
from test_core import add_work


TOKEN = 'example-personal-token'
SUBJECT = {'id': 123, 'type': 2, 'name': 'テスト作品', 'name_cn': '测试动画',
           'nsfw': True, 'date': '2024-03-01', 'summary': '测试简介', 'total_episodes': 2,
           'images': {'large': 'https://lain.bgm.tv/pic/cover/l/example.jpg'},
           'tags': [{'name': 'OVA'}], 'rating': {'score': 8.2}}


def mock_api(monkeypatch, handle):
    monkeypatch.setattr('lumen.plugins.httpx.AsyncClient',
                        lambda **kwargs: AsyncClient(**kwargs, transport=httpx.MockTransport(handle)))


def test_bangumi_uses_title_matches_and_official_detail(library, monkeypatch):
    manager = Plugins(library)
    assert not any(plugin['id'] == bangumi.ID for plugin in manager.installed())
    bangumi.save_settings(library, TOKEN, True)
    assert bangumi.ID not in [item['id'] for item in search_providers(library)]
    plugin = next(item for item in manager.installed() if item['id'] == bangumi.ID)
    assert plugin['media_kinds'] == ['series'] and TOKEN not in repr(plugin)
    assert 'Authorization' not in manager._request_headers(plugin, SUBJECT['images']['large'])
    requests = []

    def handle(request):
        assert request.headers['Authorization'] == 'Bearer ' + TOKEN
        assert request.url.host == 'api.bgm.tv'
        requests.append(request.method)
        if request.method == 'POST':
            assert request.url.path == '/v0/search/subjects'
            assert json.loads(request.content) == {'keyword': 'テスト作品', 'sort': 'match',
                                                   'filter': {'type': [2]}}
            return httpx.Response(200, json={'data': [SUBJECT, {**SUBJECT, 'id': 234, 'type': 1, 'nsfw': False}]})
        assert request.url.path == '/v0/subjects/123'
        return httpx.Response(200, json=SUBJECT)

    mock_api(monkeypatch, handle)
    work = library.work(add_work(library, 'テスト作品 (2024)', kind='series'))
    result = resolve(library, work, bangumi.ID)
    candidate = result['candidate']
    assert requests == ['POST', 'GET']
    assert candidate['aliases'] == ['テスト作品'] and candidate['title'] == '测试动画'
    assert candidate['episode_count'] == 2 and candidate['rating'] == 8.2
    assert candidate['external_ids'] == {'bangumi': '123'}


def test_bangumi_finds_a_regular_anime_from_the_chinese_title(library, monkeypatch):
    title = '为美好的世界献上祝福'
    subject = {'id': 135275, 'type': 2, 'name': 'この素晴らしい世界に祝福を！',
               'name_cn': title + '！', 'nsfw': False, 'date': '2016-01-13', 'total_episodes': 10}
    bangumi.save_settings(library, TOKEN, True)

    def handle(request):
        if request.method == 'POST':
            assert request.url.path == '/v0/search/subjects'
            assert json.loads(request.content)['keyword'] == title
            return httpx.Response(200, json={'data': [subject]})
        assert request.url.path == '/v0/subjects/135275'
        return httpx.Response(200, json=subject)

    mock_api(monkeypatch, handle)
    manager = Plugins(library)
    candidate, = manager.run(bangumi.ID, 'search', query=title)
    assert candidate['external_ids'] == {'bangumi': '135275'} and candidate['episode_count'] == 10
    assert manager.run(bangumi.ID, 'detail', url=candidate['url']) == [candidate]


def test_bangumi_detail_validates_url_and_reports_token_permission(library, monkeypatch):
    bangumi.save_settings(library, TOKEN, True)
    manager = Plugins(library)
    mock_api(monkeypatch, lambda request: httpx.Response(403, json={'title': 'Forbidden'}))
    with pytest.raises(ValueError, match='条目访问权限'):
        manager.run(bangumi.ID, 'detail', url='https://bangumi.tv/subject/123?ref=test')
    with pytest.raises(ValueError, match='条目链接'):
        manager.run(bangumi.ID, 'detail', url='https://bgm.tv.evil.example/subject/123')
    mock_api(monkeypatch, lambda request: httpx.Response(302, headers={'Location': 'https://lain.bgm.tv/subject/123'}))
    with pytest.raises(ValueError, match='未预期的跳转'):
        manager.run(bangumi.ID, 'detail', url='https://bgm.tv/subject/123')
    assert all(TOKEN not in repr(tuple(row)) for row in library.db.execute('SELECT payload,error FROM tasks'))


def test_bangumi_settings_save_masks_token(qapp, library):
    from PySide6.QtWidgets import QLineEdit
    from lumen.bangumi_ui import BangumiSettings
    page = BangumiSettings(library)
    assert page.token.echoMode() == QLineEdit.EchoMode.Password
    page.enabled.setChecked(True)
    page.save_action.click()
    assert '请填写' in page.status.text()
    page.token.setText(TOKEN)
    page.save_action.click()
    assert bangumi.settings(library) == {'enabled': True, 'token': TOKEN}


@pytest.mark.parametrize('provider,status,text',[
    ('bangumi',401,'令牌无效'),('tmdb',403,'账号权限'),('bangumi',429,'请求过于频繁'),('tmdb',200,'连接成功'),
])
def test_provider_connection_probe_does_not_persist_or_follow_redirects(monkeypatch,provider,status,text):
    import httpx
    from lumen.provider_diagnostics import check_connection

    def respond(request):
        expected='/v0/me' if provider=='bangumi' else '/3/authentication'
        assert request.url.path==expected and request.headers['Authorization']=='Bearer sample.test.token'
        return httpx.Response(status,json={'success':True})
    client=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:client(transport=httpx.MockTransport(respond),**kw))
    if status==200:
        assert text in check_connection(provider,'sample.test.token','')
    else:
        with pytest.raises(ValueError,match=text):check_connection(provider,'sample.test.token','')


def test_manual_match_reuses_original_task_with_an_edited_subject_link(qapp,library,monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    from lumen import matching
    from lumen.ui import MainWindow

    bangumi.save_settings(library,TOKEN,True)
    identifier=add_work(library,'Synthetic anime','series',2020)
    window=MainWindow(library.directory)
    window.open_global_details(identifier,fetch=False)
    page=window.detail_page
    provider=bangumi.provider(library)
    answers=iter([('Synthetic anime',True),('https://bgm.tv/subject/123',True)])
    monkeypatch.setattr(QInputDialog,'getText',lambda *args,**kw:next(answers))
    monkeypatch.setattr(QMessageBox,'information',lambda *args,**kw:None)
    monkeypatch.setattr(window,'reload_details',lambda *_:None)
    def run_job(title,call,done,*,resource):
        assert resource=='network'
        done(call(library,SimpleNamespace(cancelled=lambda:False)))
    monkeypatch.setattr(window,'run_job',run_job)
    operations=[]
    def fetch(self,plugin,operation,**params):
        operations.append((operation,params.get('query') or params.get('url')))
        return [{'id':'123'}] if operation=='detail' else []
    monkeypatch.setattr(Plugins,'run',fetch)
    monkeypatch.setattr(matching,'CandidatePicker',lambda *args,**kwargs:SimpleNamespace(
        exec=lambda:True,selection=lambda:{'id':'123'},force_overwrite=lambda:False,deleteLater=lambda:None))
    applied=[]
    monkeypatch.setattr(matching,'apply_match',lambda lib,plugin,operation,candidate,work_id,**options:applied.append(work_id) or {})
    try:
        page.scrape_query(provider,'Synthetic anime',None)
        row=library.db.execute("SELECT id,kind,payload,status FROM tasks WHERE kind='match'").fetchone()
        task=dict(row);task['payload']=json.loads(task['payload'])
        assert task['status']=='pending' and task['payload']['title']=='Synthetic anime'
        page.scrape(task)
        assert operations==[('search','Synthetic anime'),('detail','https://bgm.tv/subject/123')]
        assert applied==[identifier]
        assert library.db.execute('SELECT status FROM tasks WHERE id=?',(task['id'],)).fetchone()[0]=='done'
    finally:window.close()
