"""Reconcile a phone's saved position without overwriting newer activity."""
import json
import math
import re
import time


def revision(library, file_id):
    return max(library.setting('playback-position:'+str(file_id),0),library.setting('playback-state:'+str(file_id),0))


def write_position(library, file_id, position, completed):
    stamp=max(time.time_ns(),revision(library,file_id)+1)
    library.db.execute('UPDATE files SET position=?,completed=? WHERE id=?',
                       (0 if completed else position,int(completed),file_id))
    library.db.executemany('INSERT OR REPLACE INTO settings VALUES (?,?)',
        [(prefix+str(file_id),json.dumps(stamp)) for prefix in ('playback-position:','playback-state:')])
    return str(stamp)


def recover(library, body):
    file_id=body.get('file_id')
    position=body.get('position')
    completed=body.get('completed')
    expected=body.get('revision')
    identity=body.get('identity')
    if (type(file_id) is not int or not 0<file_id<2**63 or type(position) not in {int,float}
            or not 0<=position<1e9 or not math.isfinite(position) or type(completed) is not bool
            or not isinstance(expected,str) or not re.fullmatch(r'[0-9]{1,20}',expected)
            or not isinstance(identity,str) or len(identity)>128):
        raise ValueError('续播补传记录无效')
    with library.db:
        library.db.execute('BEGIN IMMEDIATE')
        file=library.db.execute('SELECT digest,duration FROM files WHERE id=?',(file_id,)).fetchone()
        if file is None or file['digest']!=identity or str(revision(library,file_id))!=expected:
            return {'ok':True,'applied':False}
        if position>file['duration']+10 or completed and (not file['duration'] or position<file['duration']-3):
            raise ValueError('续播补传位置无效')
        return {'ok':True,'applied':True,'revision':write_position(library,file_id,position,completed)}
