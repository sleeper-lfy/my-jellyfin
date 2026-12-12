"""Shared labels; community and personal ratings have different meanings."""
def rating_text(work):
    source = next((s for s in work.get('sources', []) if s.get('rating') is not None), None)
    community = f"★ {source['rating']:.1f}" if source else '暂无评分'
    personal = f"我的 {work['rating']}" if work.get('rating') is not None else '未评分'
    return community + ' · ' + personal


def display_title(record):
    """Prefix scraped film titles without changing matching, edits or identity."""
    import re
    from pathlib import Path
    title = record.get('title') or record.get('name', '')
    if record.get('kind') not in ('movie', 'vr', None):
        return title
    metadata = record.get('metadata') or record
    external = metadata.get('external_ids') or {}
    code = next((str(external[key]).strip() for key in ('product_code', 'catalog_number', 'jav')
                 if external.get(key) and str(external[key]).strip()), '')
    if not code and record.get('kind') in ('movie','vr') and record.get('sources'):
        # Older matches may have kept only the local filename. Never treat a
        # source's opaque record ID, a resolution or a release year as a code.
        from .ingestion import codes
        found = set()
        for file in record.get('files', []):
            path = Path(file.get('path', ''))
            for value in (path.stem, path.parent.name):
                for identifier in codes(value):
                    prefix, number = identifier.rsplit('-', 1)
                    if prefix not in {'SEASON','EPISODE','EP','MOVIE','VIDEO','AVC','UHD','VR','HD'} and number not in {'480','720','1080','2160','4320'} and not 1900 <= int(number) <= 2099:
                        found.add(identifier)
        if len(found) == 1:
            code = found.pop()
    if not code or len(code)>64 or not re.fullmatch(r'[A-Za-z0-9._ -]+',code):
        return title
    # Compare separator variants (ABC-123, abc_123, ABC123) as one identifier.
    tokens = re.findall(r'[A-Za-z]+|[0-9]+', code)
    if not tokens or not any(t.isdigit() for t in tokens):
        return title
    pattern = r'[\s._-]*'.join(tokens)
    if re.search(r'(?<![A-Za-z0-9])'+pattern+r'(?![A-Za-z0-9])', title, re.I):
        return title
    return f'{code.upper()} · {title}' if title else code.upper()
