"""Portable database and artwork archives for moving a Lumen library."""
from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile

from .backup import restore_database
from .core import Library, check_cancelled


DATABASE='library.sqlite'
MANIFEST='manifest.json'
PLUGIN_FILE=re.compile(r'plugins/[a-z][a-z0-9-]{1,50}/(?:manifest\.json|plugin\.js)')
RESERVED_PLUGINS={'javsp-local','javinizer-go','tmdb','bangumi'}


def _cache_files(directory):
    cache=directory/'cache'
    if not cache.is_dir() or cache.is_symlink():return
    for root,dirs,files in os.walk(cache):
        dirs[:]=[name for name in dirs if not (Path(root)/name).is_symlink()]
        for name in files:
            path=Path(root)/name
            if path.is_file() and not path.is_symlink():yield path


def _plugin_files(directory):
    root=directory/'plugins'
    if not root.is_dir() or root.is_symlink():return
    for folder in root.iterdir():
        if folder.is_symlink() or folder.name in RESERVED_PLUGINS:continue
        pair=[folder/name for name in ('manifest.json','plugin.js')]
        if all(path.is_file() and not path.is_symlink() and PLUGIN_FILE.fullmatch(path.relative_to(directory).as_posix()) for path in pair):
            yield from pair


def _clean_settings(db, keep_credentials):
    # A different computer must explicitly enable its LAN server.
    db.execute("DELETE FROM settings WHERE key IN ('lan','lan_token','remote_enabled')")
    if keep_credentials:return
    db.execute("DELETE FROM settings WHERE key IN ('bangumi','tmdb','proxy') OR key LIKE 'plugin-access:%'")
    for key,value in db.execute("SELECT key,value FROM settings WHERE key LIKE 'plugin:%'").fetchall():
        config=json.loads(value)
        if isinstance(config,dict):
            config.pop('proxy',None)
            db.execute('UPDATE settings SET value=? WHERE key=?',(json.dumps(config,ensure_ascii=False),key))
    # Raw task URLs and reports can carry site-specific session information.
    db.execute('DELETE FROM tasks')


def _copy(source,destination,cancelled):
    while block:=source.read(1024*1024):
        check_cancelled(cancelled)
        destination.write(block)


def export_bundle(library, destination, *, include_plugins=False, keep_credentials=False, progress=None):
    destination=Path(destination).resolve()
    root=library.directory.resolve()
    if destination.exists():raise FileExistsError('迁移包已存在，请选择新名称')
    if destination.is_relative_to(root):raise ValueError('请将迁移包保存到 Lumen 数据目录之外')
    cancelled=getattr(progress,'cancelled',None)
    files=list(_cache_files(root))
    if include_plugins:files.extend(_plugin_files(root))
    with tempfile.TemporaryDirectory(prefix='lumen-migration-',dir=destination.parent) as temporary:
        staged=Path(temporary)
        library.backup(staged/DATABASE)
        db=sqlite3.connect(staged/DATABASE)
        try:
            with db:_clean_settings(db,keep_credentials)
        finally:db.close()
        package=staged/'bundle.zip'
        with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
            archive.writestr(MANIFEST,json.dumps({'format':1,'data_root':str(root)},ensure_ascii=False))
            for index,path in enumerate([staged/DATABASE,*files],1):
                check_cancelled(cancelled)
                name=DATABASE if path.parent==staged else path.relative_to(root).as_posix()
                with path.open('rb') as stream,archive.open(name,'w',force_zip64=True) as output:
                    _copy(stream,output,cancelled)
                if progress:progress(index,len(files)+1,'打包 '+name)
        check_cancelled(cancelled)
        if os.name=='nt':os.rename(package,destination)
        else:os.link(package,destination)
    return str(destination)


def _inspect(archive):
    names=set()
    for info in archive.infolist():
        name=info.filename
        parts=PurePosixPath(name).parts
        if (not parts or PurePosixPath(name).as_posix()!=name or any(part in {'..','/'} or part.endswith(('.', ' ')) for part in parts)
                or any(char in name for char in '\\:<>|?*"') or any(ord(char)<32 for char in name)
                or any(PureWindowsPath(part).is_reserved() for part in parts)
                or name.casefold() in names or info.is_dir() or stat.S_ISLNK(info.external_attr>>16)
                or not (name in {DATABASE,MANIFEST} or name.startswith('cache/') or PLUGIN_FILE.fullmatch(name))):
            raise ValueError('迁移包包含无效或重复的文件路径')
        names.add(name.casefold())
    if not {DATABASE,MANIFEST}<=names or archive.getinfo(MANIFEST).file_size>8192:
        raise ValueError('迁移包缺少有效清单或数据库')
    manifest=json.loads(archive.read(MANIFEST))
    origin=manifest.get('data_root') if isinstance(manifest,dict) and manifest.get('format')==1 else None
    if not isinstance(origin,str) or not (PurePosixPath(origin).is_absolute() or PureWindowsPath(origin).is_absolute()):
        raise ValueError('迁移包格式或原数据目录无效')
    return origin


def _extract(archive,name,root,cancelled):
    target=root/name
    target.parent.mkdir(parents=True,exist_ok=True)
    with archive.open(name) as stream,target.open('xb') as output:_copy(stream,output,cancelled)


def preview_bundle(path, progress=None):
    cancelled=getattr(progress,'cancelled',None)
    with zipfile.ZipFile(path) as archive,tempfile.TemporaryDirectory(prefix='lumen-preview-') as temporary:
        _inspect(archive)
        root=Path(temporary)
        _extract(archive,DATABASE,root,cancelled)
        db=sqlite3.connect((root/DATABASE).as_uri()+'?mode=ro',uri=True)
        try:
            missing=Counter()
            for path,source in db.execute('SELECT path,root FROM files'):
                check_cancelled(cancelled)
                if not Path(path).is_file():missing[source]+=1
        finally:db.close()
        return {'missing':dict(missing),'assets':sum(name.startswith('cache/') for name in archive.namelist()),
                'plugins':sum(bool(PLUGIN_FILE.fullmatch(name)) and name.endswith('/manifest.json') for name in archive.namelist())}


def _rewrite(value, replacements):
    if isinstance(value,dict):return {key:_rewrite(item,replacements) for key,item in value.items()}
    if isinstance(value,list):return [_rewrite(item,replacements) for item in value]
    if isinstance(value,str):
        for old,new in replacements:
            try:relative=type(old)(value).relative_to(old)
            except ValueError:continue
            if '..' not in relative.parts:return str(new.joinpath(*relative.parts))
    return value


def _relink_database(staged, cache_replacements, media_replacements):
    replacements=cache_replacements+media_replacements
    with staged.db:
        for table,column,key in [('works','metadata','id'),('settings','value','key'),('media_libraries','config','id')]:
            for row in staged.db.execute(f'SELECT {key},{column} FROM {table}').fetchall():
                value=json.loads(row[1]);updated=_rewrite(value,cache_replacements if table=='works' else replacements)
                if value!=updated:staged.db.execute(f'UPDATE {table} SET {column}=? WHERE {key}=?',(json.dumps(updated,ensure_ascii=False),row[0]))
        for table,column in [('works','thumbnail'),('bookmarks','image')]:
            for row in staged.db.execute(f'SELECT id,{column} FROM {table} WHERE {column} IS NOT NULL').fetchall():
                updated=_rewrite(row[1],cache_replacements if table=='works' else replacements)
                if row[1]!=updated:staged.db.execute(f'UPDATE {table} SET {column}=? WHERE id=?',(updated,row[0]))


def restore_bundle(library, path, *, relocations=None, include_plugins=False, progress=None):
    from .plugins import Plugins

    cancelled=getattr(progress,'cancelled',None)
    with zipfile.ZipFile(path) as archive,tempfile.TemporaryDirectory(prefix='.lumen-migration-',dir=library.directory) as temporary:
        origin=_inspect(archive)
        root=Path(temporary)
        database=root/'database'
        incoming=root/'assets'
        _extract(archive,DATABASE,database,cancelled)
        for name in archive.namelist():
            if name.startswith('cache/') or include_plugins and PLUGIN_FILE.fullmatch(name):_extract(archive,name,incoming,cancelled)
        staged=Library(database,initialize=False)
        promoted=[];conflicts=[];relocated=0
        try:
            media_replacements=[]
            original_roots={}
            for file in staged.db.execute('SELECT id,root FROM files'):
                original_roots.setdefault(file['root'],set()).add(file['id'])
            for old,new in (relocations or {}).items():
                report=staged.relocate_root(old,new,progress,file_ids=original_roots.get(old,set()))
                relocated+=report['relocated'];media_replacements.append((Path(old).resolve(),Path(new).resolve()))
            cache_replacements=[]
            destination=library.directory/'cache'/('migration-'+uuid.uuid4().hex)
            if (incoming/'cache').is_dir():
                style=PureWindowsPath if PureWindowsPath(origin).is_absolute() else PurePosixPath
                cache_replacements.append((style(origin)/'cache',destination.resolve()))
            media_replacements.sort(key=lambda replacement:len(replacement[0].parts),reverse=True)
            _relink_database(staged,cache_replacements,media_replacements)
            with staged.db:_clean_lan(staged.db,library)
            if include_plugins and (incoming/'plugins').is_dir():
                manager=Plugins(staged)
                library_plugins=Plugins(library).root
                for folder in (incoming/'plugins').iterdir():
                    check_cancelled(cancelled)
                    if folder.name in RESERVED_PLUGINS or (library_plugins/folder.name).exists():
                        conflicts.append(folder.name);continue
                    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
                    if manifest.get('id')!=folder.name:raise ValueError('迁移包中的插件目录与编号不一致')
                    config=staged.setting('plugin:'+folder.name,{})
                    manager.install(folder)
                    staged.set_setting('plugin:'+folder.name,{**config,'enabled':False})
            check_cancelled(cancelled)
            if (incoming/'cache').is_dir():
                (incoming/'cache').rename(destination);promoted.append(destination)
            if include_plugins and (database/'plugins').is_dir():
                for folder in (database/'plugins').iterdir():
                    target=library.directory/'plugins'/folder.name
                    if target.exists():raise FileExistsError('插件在恢复期间已安装，请重新预览')
                    folder.rename(target);promoted.append(target)
            staged.close();staged=None
            restore_database(library,database/DATABASE)
        except Exception:
            for folder in reversed(promoted):shutil.rmtree(folder)
            raise
        finally:
            if staged is not None:staged.close()
        return {'relocated':relocated,'plugin_conflicts':conflicts}


def _clean_lan(db, library):
    for key in ('lan','lan_token','remote_enabled'):
        db.execute('DELETE FROM settings WHERE key=?',(key,))
        existing=library.db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
        if existing:db.execute('INSERT INTO settings VALUES (?,?)',(key,existing[0]))
