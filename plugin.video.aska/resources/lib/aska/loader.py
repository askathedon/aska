"""Liest Ordner anderer Add-ons über die JSON-RPC-Schnittstelle von Kodi."""
import collections
import heapq
import json
import time

import xbmc
import xbmcgui

from . import lists, store
from . import titles as T

HOME = 10000
MAX_PAGES = 30      # Seiten je Liste
MAX_FOLDERS = 200   # Grenzen je Quelle, damit das Einlesen irgendwann endet und der Fernseher flüssig bleibt
MAX_SECONDS = 420
MAX_TITLES = 2000
SHOW_EVERY = 15     # so oft erscheinen beim ersten Einlesen Zwischenstände
FIELDS = ['title', 'year', 'plot', 'genre', 'rating', 'mpaa', 'runtime', 'art', 'thumbnail', 'fanart',
          'cast', 'season', 'episode', 'showtitle', 'streamdetails', 'premiered']


def log(text, level=xbmc.LOGINFO):
    xbmc.log('[Aska] %s' % text, level)


def rpc(method, **params):
    raw = xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}))
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if 'error' in data:
        log('%s: %s' % (method, data['error']), xbmc.LOGWARNING)
        return None
    return data.get('result')


def home():
    return xbmcgui.Window(HOME)


AREAS3 = ('movies', 'series', 'anime')
VALUES = (['alive', 'ready', 'section', 'sources', 'titles', 'rev', 'hist', 'anime', 'going', 'suggest', 'checked', 'step', 'error',
           'loading', 'progress', 'beat', 'busy', 'play', 'now.title', 'now.sub', 'now.next'] + ['genre.' + a for a in AREAS3] + ['going.' + a for a in AREAS3]
          + [kind + '.' + a for kind in ('count', 'top', 'genres') for a in T.AREAS])


_latest = {}


def snapshot():
    """Hält alle Merkwerte für den Skin fest, sofern sie gerade vollständig sind."""
    window = home()
    values = {name: window.getProperty('aska.' + name) for name in VALUES}
    if values['alive'] and values['ready'] and values['section']:
        _latest.clear()
        _latest.update(values)


def restore():
    """Manche Add-ons löschen alles auf der Startseite. Setzt dieselben Werte wieder ein, ohne dass die Reihen neu laden."""
    window = home()
    values = dict(_latest)
    if not values or window.getProperty('aska.alive') or window.getProperty('aska.ready'):
        return False
    for name, value in values.items():
        if value and not window.getProperty('aska.' + name):
            window.setProperty('aska.' + name, value)
    return True


def folder(path):
    """Einträge eines Ordners oder None, wenn das Add-on nicht antwortet."""
    snapshot()
    result = rpc('Files.GetDirectory', directory=path, media='video', properties=FIELDS)
    restore()
    return None if result is None else result.get('files') or []


def video_addons():
    result = rpc('Addons.GetAddons', type='xbmc.python.pluginsource', content='video', enabled=True,
                 properties=['name', 'thumbnail', 'summary']) or {}
    found = [a for a in result.get('addons', []) if a['addonid'] != store.ADDON_ID]
    return sorted(found, key=lambda a: T.clean(a['name']).lower())


def _art(item):
    art = {k: v for k, v in (item.get('art') or {}).items() if v}
    thumb = art.get('thumb') or item.get('thumbnail') or art.get('icon') or ''
    fanart = art.get('fanart') or item.get('fanart') or ''
    out = {'poster': art.get('poster') or art.get('tvshow.poster') or thumb,
           'landscape': art.get('landscape') or (fanart if art.get('poster') else '') or thumb or fanart,
           'fanart': fanart or art.get('landscape') or ''}
    # Kodis Standardsymbole (DefaultFolder.png …) sind kein Bild zum Titel
    return {k: v for k, v in out.items() if v and 'Default' not in v.rsplit('/', 1)[-1][:14]}


def _streams(item):
    details = item.get('streamdetails') or {}
    quality = ''
    video = (details.get('video') or [{}])[0]
    width = video.get('width') or 0
    if width:
        quality = '4K' if width > 2600 else 'Full HD' if width > 1300 else 'HD' if width > 900 else 'SD'
    names = {'ger': 'Deutsch', 'deu': 'Deutsch', 'de': 'Deutsch', 'eng': 'Englisch', 'en': 'Englisch',
             'jpn': 'Japanisch', 'ja': 'Japanisch'}
    langs = [names.get(a.get('language', ''), '') for a in details.get('audio') or []]
    return quality, ', '.join(dict.fromkeys(l for l in langs if l))


def to_row(item):
    label = item.get('title') or item.get('label') or ''
    title, year, quality = T.split_title(label)
    if not quality:
        quality = T.split_title(item.get('label') or '')[2]
    found, lang = _streams(item)
    year = item.get('year') or year or 0
    if year < 1880:  # Kodi meldet 1601, wenn kein Jahr bekannt ist
        year = 0
    return {'title': title, 'year': year, 'plot': T.clean(item.get('plot')),
            'genre': [g.strip() for text in item.get('genre') or item.get('tags') or [] for g in text.split('/') if g.strip()],
            'rating': round(item.get('rating') or 0, 1), 'mpaa': item.get('mpaa') or '',
            'runtime': item.get('runtime') or 0, 'art': _art(item),
            'cast': [c['name'] for c in (item.get('cast') or [])[:5] if c.get('name')],
            'path': item['file'], 'dir': item.get('filetype') == 'directory',
            'quality': found or quality, 'lang': lang}


def read_source(source, stop=lambda: False, show=lambda rows: None):
    """Alle Titel einer Quelle. Unterordner wie „Neu“, „Genre“ oder „Jahr“ werden geöffnet und zusammengefasst:
    zuerst Listen, dann Genres, dann der Rest. -> [(Bereich, Eintrag)] oder None ohne Antwort"""
    rows, visited, started, order = {}, set(), time.time(), 0
    shown = started
    label = T.clean(source.get('label', '')).split(': ')[-1]
    # (Rang, Reihenfolge, Pfad, Bereich, Art, Genre, Seite, Eintrag, der hierher führte, Ebene)
    queue = [(0, 0, source['path'], source['area'], T.index_kind(label), '', 1, None, 0)]

    def keep(item, area, genre):
        entry = rows.setdefault((area, item['file']), (area, dict(item, tags=[])))[1]
        if genre and genre not in entry['tags']:
            entry['tags'].append(genre)

    while queue and not stop():
        if len(visited) >= MAX_FOLDERS or len(rows) >= MAX_TITLES or time.time() - started > MAX_SECONDS:
            log('%s: %d Unterordner nicht mehr gelesen' % (source['name'], len(queue)))
            break
        rank, _, path, area, kind, genre, page, origin, level = heapq.heappop(queue)
        if path in visited:
            continue
        visited.add(path)
        items = folder(path)
        if time.time() - shown > SHOW_EVERY:
            show(list(rows.values()))
            shown = time.time()
        if items is None:
            if len(visited) == 1:
                return None
            continue
        if origin and page == 1 and T.is_show_content(items):
            keep(origin, area, '')
            continue
        folders, found = T.split_folder(items, kind)
        for item in found:
            keep(item, area, genre)
        following = next((i['file'] for i in items if i.get('filetype') == 'directory' and T.is_next(i.get('label'))
                          and T.clean(i.get('label'))), None)
        if following and page < MAX_PAGES:
            order += 1
            heapq.heappush(queue, (rank + (.5 if level else 0), order, following, area, kind, genre, page + 1, None, level))
        if level >= 3:
            continue
        for item in folders:
            order += 1
            name = T.clean(item.get('label', ''))
            sub = T.index_kind(name)
            # Der Ordner „Genre“ selbst ist schnell gelesen, erst seine Einträge kosten Zeit
            place = 2 if kind == 'genre' or sub == 'genre' else 3 if kind or sub else 1
            heapq.heappush(queue, (place, order, item['file'], area if kind else T.sub_area(area, name), sub,
                                   name if kind == 'genre' else genre, 1, item, level + 1))
    return list(rows.values())


def _split(rows):
    split, used = {}, collections.defaultdict(set)
    for area, item in rows:
        row = to_row(item)
        split.setdefault(T.area_for(area, item), []).append(row)
        for url in row['art'].values():
            used[url].add(T.norm(row['title']))
    # Dasselbe Bild bei vielen Titeln ist ein Platzhalter oder das Logo des Add-ons, kein Cover
    for part in split.values():
        for row in part:
            row['art'] = {k: v for k, v in row['art'].items() if len(used[v]) < 4}
    return split


def _show_partial(batches, source, rows):
    """Zwischenstand zeigen, aber nur, wenn dadurch deutlich mehr zu sehen ist als bisher."""
    home().setProperty('aska.progress', '%s: %d Titel' % (source['name'], len(rows)))
    changed = False
    for area, part in _split(rows).items():
        merged = T.merge(area, batches[area] + [(source, part)])
        if len(merged) > 1.5 * len(store.titles(area)):
            store.write('titles_' + area, merged)
            changed = True
    if changed:
        publish()


def refresh(stop=lambda: False):
    """Liest alle aktiven Quellen neu ein und schreibt je Bereich eine Titelliste. -> True, wenn alles gelesen ist"""
    window = home()
    window.setProperty('aska.loading', '1')
    sources = [dict(s) for s in store.sources()]
    batches = {area: [] for area in T.AREAS}
    counts = {}
    try:
        for source in sources:
            if stop():
                return False
            if not source.get('on', True):
                continue
            started = time.time()
            window.setProperty('aska.progress', source['name'])
            items = read_source(source, stop, lambda rows, s=source: _show_partial(batches, s, rows))
            if stop():
                return False
            log('%s / %s: %s Einträge in %.1f s' % (source['name'], source['label'],
                                                    'keine Antwort' if items is None else len(items),
                                                    time.time() - started))
            counts[source['id']] = -1 if items is None else len(items)
            if items is None:
                continue
            for area, rows in _split(items).items():
                batches[area].append((source, rows))
        failed = {s['area'] for s in sources if counts.get(s['id']) == -1}
        for area in T.AREAS:
            merged = T.merge(area, batches[area])
            if not merged and area in failed:
                continue  # alte Liste behalten, wenn das Add-on gerade nicht antwortet
            store.write('titles_' + area, merged)
        # Quellen können sich während des Lesens geändert haben: nur die Zähler nachtragen
        store.write('sources', [dict(s, count=counts.get(s['id'], s.get('count', 0))) for s in store.sources()])
        return True
    finally:
        window.clearProperty('aska.loading')
        window.clearProperty('aska.progress')
        publish()


def publish():
    """Teilt dem Skin mit, was sich geändert hat. Neue Werte in 'rev' laden die Reihen neu."""
    window = home()
    window.setProperty('aska.sources', str(len([s for s in store.sources() if s.get('on', True)])))
    window.setProperty('aska.rev', str(int(time.time() * 10)))
    # Danach richtet sich, welche Reihen der Skin zeigt
    found = {area: [gid for gid, _ in lists.genres(area)] for area in T.AREAS}
    for area in T.AREAS:
        window.setProperty('aska.count.' + area, str(len(store.titles(area))))
        window.setProperty('aska.top.' + area, '1' if lists.rated(area) else '0')
        window.setProperty('aska.genres.' + area, str(len(found[area])))
    for name in ('movies', 'series', 'anime'):
        if window.getProperty('aska.genre.' + name) not in sum((g for a, g in found.items() if a.startswith(name)), ['all']):
            window.setProperty('aska.genre.' + name, 'all')  # Genre gibt es nicht mehr
    window.setProperty('aska.suggest', '1' if lists.suggestions(limit=1) else '')
    window.setProperty('aska.titles', str(sum(len(store.titles(a)) for a in T.AREAS)))


def bump_history():
    """Verlauf hat sich geändert. 'going' sagt dem Skin, ob es eine Reihe „Weiterschauen“ gibt."""
    window = home()
    areas = {r['title']['area'].split('_')[0] for r in store.read('history', {}).values() if not r.get('done') and r.get('path')}
    window.setProperty('aska.going', '1' if areas else '')
    for name in ('movies', 'series', 'anime'):
        window.setProperty('aska.going.' + name, '1' if name in areas else '')
    window.setProperty('aska.suggest', '1' if lists.suggestions(limit=1) else '')
    window.setProperty('aska.hist', str(int(time.time() * 10)))


def request_refresh():
    rpc('JSONRPC.NotifyAll', sender=store.ADDON_ID, message='refresh', data={})
