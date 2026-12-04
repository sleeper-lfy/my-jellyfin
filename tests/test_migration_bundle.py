from pathlib import Path
import shutil
import zipfile

import pytest

from lumen.core import Library
from lumen.migration_bundle import export_bundle, preview_bundle, restore_bundle


def test_migration_relinks_artwork_and_verified_video(library,tmp_path,video_factory):
    old=video_factory('Archive.2021.mp4')
    library.import_folder(old.parent,'movie')
    work=library.query()[0]
    poster=library.directory/'cache'/'saved.png'
    poster.write_bytes(b'original artwork')
    with library.db:library.db.execute('UPDATE works SET thumbnail=? WHERE id=?',(str(poster),work['id']))
    library.update_personal(work['id'],rating=8)
    library.set_setting('bangumi',{'token':'synthetic-token','enabled':True})
    destination=tmp_path/'archive.zip'
    export_bundle(library,destination)
    moved=tmp_path/'new-media';moved.mkdir();shutil.move(old,moved/old.name)
    assert preview_bundle(destination)['missing']=={str(old.parent):1}
    target=Library(tmp_path/'new-library')
    try:
        assert restore_bundle(target,destination,relocations={str(old.parent):str(moved)})['relocated']==1
        recovered=target.work(work['id'])
        assert recovered['rating']==8 and Path(recovered['files'][0]['path'])==moved/old.name
        assert Path(recovered['thumbnail']).read_bytes()==b'original artwork'
        assert Path(recovered['thumbnail']).is_relative_to(target.directory/'cache')
        assert target.setting('bangumi',{})=={}
    finally:target.close()


def test_migration_rejects_paths_outside_archive_roots(library,tmp_path):
    path=tmp_path/'bad.zip'
    with zipfile.ZipFile(path,'w') as archive:archive.writestr('cache/../../outside','ignored')
    with pytest.raises(ValueError,match='路径'):preview_bundle(path)
