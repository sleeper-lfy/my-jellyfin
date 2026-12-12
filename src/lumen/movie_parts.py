"""Explicit movie segments, distinct from alternative encodes."""
from pathlib import Path
import re

_MARK = re.compile(r'(?i)(?:^|[ ._-]+)(?:CD|DISC|DISK|PART|PT)[ ._-]*(\d{1,3})(?=$|[ ._-])')
_NUMBERED = re.compile(r'(?i)^((?:FC2[-_ ]*PPV[-_ ]*|[A-Z]{2,10}[-_ ]*)\d{2,9})[-_. ](\d{1,2})$')


def split_part(stem):
    match = _MARK.search(stem)
    if match and int(match[1]):
        return (stem[:match.start()] + stem[match.end():]).strip(' ._-'), int(match[1])
    numbered = _NUMBERED.fullmatch(stem)
    if numbered and int(numbered[2]):
        return numbered[1], int(numbered[2])
    return stem, None


def annotate(files, *, natural=False):
    groups = {}
    for file in files:
        path = Path(file['path'])
        base, number = split_part(path.stem)
        if number is not None:
            key = (path.parent, base.casefold())
            groups.setdefault(key, []).append((number, file))
    for members in groups.values():
        if len(members) < 2 or len({n for n, _ in members}) != len(members):
            continue
        members.sort(key=lambda pair: pair[0])
        group = members[0][1]['id']
        for number, file in members:
            file.update(part_number=number, part_group=group)
    if natural or groups:
        from .series import natural_key
        files.sort(key=lambda file: natural_key(file['path']))


def parts_for(work, current):
    if work['kind'] not in {'movie', 'vr'}:
        return []
    files = work['files']
    group = next((f.get('part_group') for f in files if f['id'] == current['id']), None)
    if group is None:
        return []
    return sorted((f for f in files if f.get('part_group') == group), key=lambda f: f['part_number'])


def summaries(work,sizes):
    """Calculate progress per cut, keeping unrelated versions separate."""
    groups={}
    for file in work['files']:
        if file.get('part_group') is not None:
            groups.setdefault(file['part_group'],[]).append(file)
    output=[]
    for files in groups.values():
        total=sum(f['duration'] or 0 for f in files)
        size=sum(sizes.get(f['id']) or 0 for f in files)
        played=sum(f['duration'] if f['completed'] else min(f['duration'],max(0,f['position'])) for f in files)
        facts=[f'{len(files)} 个分片']
        if total and all(f['duration']>0 for f in files):
            facts.extend([f'{total/60:.1f} 分钟',f'已看 {played/total:.0%}'])
        else:facts.append('时长待补充')
        if all(sizes.get(f['id']) for f in files):facts.append(f'{size/2**30:.2f} GiB')
        output.append(' · '.join(facts))
    return output


def missing_parts(files):
    groups={}
    for file in files:
        path=Path(file['path'])
        base,number=split_part(path.stem)
        if number is not None:
            key=(file['work_id'],path.parent,base.casefold())
            groups.setdefault(key,{})[number]=file
    for parts in groups.values():
        missing=sorted(set(range(1,max(parts)))-parts.keys())
        if missing:yield parts[min(parts)],missing
