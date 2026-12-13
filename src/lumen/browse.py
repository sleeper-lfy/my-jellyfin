"""Read-only browser snapshots; large catalog calculations run outside the GUI thread."""
from datetime import datetime
from PySide6.QtCore import QThread,Signal
from .core import Library


def load_view(library,request,cancelled=None):
    section,tab=request['section'],request['tab']
    scope = request['filters'].get('media_library_id')
    if section=='home' and tab==0:
        all_items=library.query({'local':False, 'media_library_id':scope})
        from .continuation import continue_works
        continuing={item['id']:item for item in continue_works(library, media_library_id=scope)}
        from .media_libraries import home_cards
        return {'media_libraries':home_cards(library),'home':[continuing.get(item['id'],item) for item in all_items if item['files']],
                'recommendations':library.recommendations(items=all_items)}
    if section=='home' and tab==1:
        from .continuation import continue_works
        allowed={item['id'] for item in library.query({key:value for key,value in request['filters'].items() if key!='continue'})}
        return {'items':[item for item in continue_works(library,100,scope) if item['id'] in allowed]}
    if section=='stats':
        return {'stats':library.stats(),'report':library.annual_report(request.get('year',datetime.now().year)) if tab==4 else None,
                'history':[dict(row) for row in library.db.execute('SELECT s.started,s.watched,w.title FROM sessions s JOIN files f ON s.file_id=f.id JOIN works w ON w.id=f.work_id ORDER BY s.started DESC LIMIT 200')] if tab==7 else []}
    if section=='movie' and tab==1:
        return {'items':library.actresses(request['actor_min'],request['actor_sort'],request['filters'].get('media_library_id'))}
    if section=='recommend':
        selected={item['id']:item for item in library.query(request['filters'])}
        return {'items':[{**selected[item['id']],'reasons':item.get('reasons',[])} for item in library.recommendations() if item['id'] in selected]}
    if section=='discover':
        from .discovery_catalog import query_discovery,discovery_facets
        filters={**request['filters'],**({'watchlist':True} if tab==2 else {})}
        items=query_discovery(library,filters,source=request.get('source',''),
                              category=request.get('category',''),tag_query=request.get('tag_query',''))
        if request.get('hide_owned'):
            items=[item for item in items if not item['files']]
        if tab==5:
            allowed={item['id'] for item in items}
            items=[w for w in library.recommendations(discovered=True) if w['id'] in allowed]
        elif request.get('feed_order'):
            order={identifier:i for i,identifier in enumerate(filters.get('ids',[]))}
            items.sort(key=lambda item:order.get(item['id'],len(order)))
        return {'items':items,'facets':discovery_facets(library)}
    if section=='other':
        from .other_videos import PAGE_SIZE, browse_other_videos
        return {'other_videos':browse_other_videos(
            library, request['filters'], mode='all' if tab else 'mixed',
            folder_id=request.get('other_folder','') if not tab else '',
            limit=request.get('other_limit',PAGE_SIZE), desktop=True,
            order=request.get('other_order', 'recent'), cancelled=cancelled)}
    return {'items':library.query(request['filters'])}


class BrowseRead(QThread):
    done=Signal(object)
    failed=Signal(str)
    def __init__(self,directory,request,parent=None):
        super().__init__(parent);self.directory=directory;self.request=request
    def run(self):
        library=None
        try:
            library=Library(self.directory,initialize=False)
            data = (load_view(library, self.request, self.isInterruptionRequested)
                    if self.request['section']=='other' else load_view(library, self.request))
            landscape = self.request.get('landscape', False)
            if 'home' in data:
                from .home import prepare_home_artwork
                prepare_home_artwork(library, data, landscape, self.isInterruptionRequested)
            elif 'items' in data:
                visible = data['items'][:self.request.get('card_limit', 60)]
                data['cover_paths'] = catalog_covers(library, visible, landscape, self.isInterruptionRequested)
            self.done.emit(data)
        except Exception as error:self.failed.emit(str(error))
        finally:
            if library:library.close()


def catalog_covers(library, items, landscape, cancelled):
    from .artwork import card_cover_path
    covers = {}
    for work in items:
        if cancelled():
            break
        if work.get('kind'):
            covers[work['id'], landscape] = card_cover_path(library, work, landscape)
    return covers
