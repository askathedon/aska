"""Staffeln und Folgen einer Serie lesen."""
import re

from . import loader
from . import titles as T


def tabs(path):
    rows = [r for r in loader.folder(path) or [] if not T.is_navigation(r.get('label', ''))]
    folders = [r for r in rows if r.get('filetype') == 'directory' and not r.get('episode', 0) > 0]
    files = [r for r in rows if r not in folders]
    found = [{'label': T.clean(r['label']), 'path': r['file'], 'season': max(0, r.get('season', 0))}
             for r in folders if not T.clean(r['label']).startswith('*')]
    if files:
        found.insert(0, {'label': 'Folgen', 'rows': to_episodes(files, 0, 'Folgen')})
    return found


def episodes(tab):
    """-> Folgen oder None, wenn das Add-on nicht antwortet"""
    if 'rows' not in tab:
        rows = loader.folder(tab['path'])
        if rows is None:
            return None
        rows = [r for r in rows if not T.is_navigation(r.get('label', ''))]
        tab['rows'] = to_episodes(rows, tab['season'], tab['label'])
    return tab['rows']


def to_episodes(rows, season, tab):
    out = []
    for pos, row in enumerate(rows):
        number = row.get('episode') or 0
        number = number if number > 0 else pos + 1
        season_no = row.get('season') or 0
        season_no = season_no if season_no > 0 else season
        data = loader.to_row(row)
        out.append({'id': '%s|%s' % (T.norm(tab), number), 'tab': tab, 'season': season_no, 'number': number,
                    'title': data['title'], 'path': data['path'], 'dir': data['dir'], 'plot': data['plot'],
                    'runtime': data['runtime'], 'thumb': data['art'].get('landscape', '')})
    return out


def _number(season, label):
    """Nummer der Staffel, notfalls aus „Staffel 2“ gelesen"""
    if season:
        return season
    found = re.search(r'(?:staffel|season|s)\s*0*(\d{1,2})\b|\b(\d{1,2})\.\s*staffel', label, re.I)
    return int(found.group(1) or found.group(2)) if found else 0


def starts_late(rows):
    """Beginnt der Ordner erst bei einer späteren Staffel?"""
    numbers = [_number(max(0, r.get('season') or 0), T.clean(r.get('label', ''))) for r in rows]
    return bool([n for n in numbers if n]) and min(n for n in numbers if n) > 1


def pick(found, season, episode, now=''):
    """Sucht „Staffel 2 Folge 3“. now: Staffel, bei der man gerade ist. -> (Nummer der Staffel, der Folge) in den Listen oder None"""
    tabs_ = [n for n, t in enumerate(found) if not season or _number(t['season'], t['label']) == season]
    if not tabs_ and season == 1 and len(found) == 1:
        tabs_ = [0]
    if not season:   # nur eine Folge genannt: erst in der Staffel suchen, bei der man ist
        tabs_.sort(key=lambda n: found[n]['label'] != now)
        tabs_ = tabs_[:1]
    for n in tabs_:
        rows = episodes(found[n]) or []
        at = next((i for i, e in enumerate(rows) if e['number'] == (episode or rows[0]['number'])), None)
        if at is not None:
            return n, at
    return None


def after(path, episode):
    """Was kommt nach dieser Folge? Erst der Rest der Staffel, dann die nächste Staffel. -> Folgen"""
    found = tabs(path)
    at = next((i for i, t in enumerate(found) if t['label'] == episode['tab']), None)
    if at is None:
        return []
    rows = episodes(found[at]) or []
    here = next((i for i, e in enumerate(rows) if e['id'] == episode['id']), None)
    if here is not None and rows[here + 1:]:
        return rows[here + 1:here + 31]
    now = _number(episode['season'], episode['tab'])
    for tab in found if now else []:
        if _number(tab['season'], tab['label']) == now + 1:
            return (episodes(tab) or [])[:31]
    return []


def same(path, episode):
    """Dieselbe Folge bei einem anderen Anbieter. -> (Folge, die danach) oder None"""
    found = tabs(path)
    want = _number(episode['season'], episode['tab'])
    for tab in found:
        if _number(tab['season'], tab['label']) == want and (want or len(found) == 1):
            rows = episodes(tab) or []
            at = next((i for i, e in enumerate(rows) if e['number'] == episode['number']), None)
            if at is not None:
                return rows[at], rows[at + 1:at + 31]
    return None
