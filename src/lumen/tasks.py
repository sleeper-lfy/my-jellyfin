"""Bounded task summaries; full reports never enter the table or GUI JSON parser."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from .core import check_cancelled


@contextmanager
def database(directory):
    connection=sqlite3.connect(Path(directory)/'library.sqlite',timeout=.3)
    connection.row_factory=sqlite3.Row
    try:
        connection.execute('PRAGMA query_only=ON')
        yield connection
    finally:connection.close()


CATEGORIES = {'interactive':'页面操作', 'disk':'扫描与整理', 'network':'网络与刮削',
              'cpu':'媒体处理', 'download':'下载', 'other':'其他'}


def snapshot(directory,offset=0,pending_only=False,category=''):
    # Filter before pagination: a failed task must remain discoverable even when
    # more than one page of newer successful tasks exists.
    scopes={
        'all':(),
        'active':('queued','running','importing','paused'),
        'pending':('pending','retry'),
        'failed':('failed','partial'),
        'history':('done','cancelled','external'),
    }
    conditions=[];parameters=[]
    if isinstance(pending_only,str):
        if pending_only not in scopes:raise ValueError('未知任务筛选范围')
        states=scopes[pending_only]
        if states:
            conditions.append('status IN ('+','.join('?' for _ in states)+')');parameters.extend(states)
    elif pending_only:
        conditions.append("kind='ingest' AND status IN ('pending','retry')")
    if category:
        if category not in CATEGORIES:raise ValueError('未知任务类别')
        conditions.append("""CASE
            WHEN kind IN ('download','download-library') THEN 'download'
            WHEN kind IN ('ingest','move','import') THEN 'disk'
            WHEN kind IN ('scrape','match') THEN 'network'
            WHEN kind='media' THEN 'cpu'
            WHEN kind='background' AND json_valid(payload)
                THEN coalesce(json_extract(payload,'$.resource'),'other')
            ELSE 'other' END = ?""")
        parameters.append(category)
    where=' WHERE '+' AND '.join(conditions) if conditions else ''
    parameters.append(max(0,int(offset)))
    with database(directory) as db:
        rows=db.execute('''SELECT id,kind,status,updated,substr(error,1,2000) AS error,
             CASE WHEN length(payload)<=32768 THEN payload ELSE '{}' END AS payload,
             substr(result,1,240) AS result,length(payload)+length(result) AS report_size
             FROM tasks'''+where+' ORDER BY updated DESC,id DESC LIMIT 100 OFFSET ?',parameters).fetchall()
    output=[]
    for row in rows:
        item=dict(row)
        if item['kind']=='move' and item['payload'].lstrip().startswith('['):
            item['payload']='{}'
        try:
            result=json.loads(item['result'])
            if isinstance(result,dict) and 'imported' in result:
                item['result']=f"导入 {result['imported']} · 重复 {result.get('duplicates',0)} · 失败 {len(result.get('errors',[]))} · 警告 {len(result.get('warnings',[]))}"
        except (ValueError,TypeError):item['result']='结果已保存，可查看详情或导出完整记录'
        output.append(item)
    return output


def record(directory,identifier,preview=False,retry=False):
    with database(directory) as db:
        if preview:
            row=db.execute('''SELECT id,kind,status,updated,substr(error,1,4000) AS error,
                substr(payload,1,65536) AS payload,substr(result,1,131072) AS result,
                length(payload) AS payload_size,length(result) AS result_size FROM tasks WHERE id=?''',(identifier,)).fetchone()
        else:row=db.execute('SELECT * FROM tasks WHERE id=?',(identifier,)).fetchone()
    if not row:raise ValueError('任务已不存在')
    result=dict(row)
    if preview:
        truncated=result.pop('payload_size')>65536
        truncated=(result.pop('result_size')>131072) or truncated
        for field in ('payload','result'):
            try:result[field]=json.loads(result[field])
            except (ValueError,TypeError):pass
        text=json.dumps(result,ensure_ascii=False,indent=2)
        return {'text':text[:220000],'truncated':truncated or len(text)>220000}
    if retry:
        result['payload']=json.loads(result['payload'])
        if result['kind']=='move' and isinstance(result['payload'],list):
            result['payload']={'pairs':result['payload']}
        result['candidates']=[error['path'] for error in json.loads(result['result']).get('errors',[]) if error.get('path')] if result['kind']=='import' else None
        result.pop('result',None)
    return result


def export(directory,identifier,destination,cancelled=None):
    destination=Path(destination);temporary=destination.with_name(destination.name+'.part')
    try:
        with database(directory) as db,temporary.open('w',encoding='utf-8') as output:
            db.execute('BEGIN')
            row=db.execute('SELECT id,kind,status,updated,error,length(payload),length(result) FROM tasks WHERE id=?',(identifier,)).fetchone()
            if not row:raise ValueError('任务已不存在')
            output.write(json.dumps({key:row[key] for key in ('id','kind','status','updated','error')},ensure_ascii=False)[:-1])
            for field,length in (('payload',row[5]),('result',row[6])):
                output.write(',"'+field+'":')
                for offset in range(1,length+1,65536):
                    check_cancelled(cancelled)
                    output.write(db.execute(f'SELECT substr({field},?,65536) FROM tasks WHERE id=?',(offset,identifier)).fetchone()[0])
            output.write('}')
        temporary.replace(destination)
    finally:temporary.unlink(missing_ok=True)
    return str(destination)
