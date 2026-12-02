"""Display and edit a release date without inventing a day for year-only records."""
from datetime import date
import re


def _year(text):
    if re.fullmatch(r'[0-9]{4}', text) and 1800 <= int(text) <= 2200:
        return int(text)
    return None


def _day(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value and 1800 <= parsed.year <= 2200 else None


def release_day(work):
    return _day(work.get('metadata', {}).get('released'))


def _recorded_year(work):
    value = work.get('metadata', {}).get('released')
    return work.get('year') or (_year(value.strip()) if isinstance(value, str) else None)


def release_label(work):
    return release_day(work) or str(_recorded_year(work) or '')


def release_order_key(work, descending):
    day = release_day(work)
    year = int(day[:4]) if day else _recorded_year(work)
    direction = -1 if descending else 1
    day_number = int(day.replace('-', '')) if day else 0
    return (year is None, (year or 0) * direction, day is None, day_number * direction, work['id'])


def release_fields(text):
    text = text.strip()
    day = _day(text)
    year = _year(day[:4] if day else text)
    if text and year is None:
        raise ValueError('请输入有效的上映 / 首播日期（YYYY-MM-DD）或年份（1800–2200），未知时可留空。')
    return {'year': year, 'released': day}
