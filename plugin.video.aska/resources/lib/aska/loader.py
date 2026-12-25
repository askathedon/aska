"""Liest Ordner anderer Add-ons über die JSON-RPC-Schnittstelle von Kodi."""
import json
import time

import xbmc
import xbmcgui

from . import lists, store
from . import titles as T

HOME = 10000
MAX_PAGES = 3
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


def folder(path):
    """Einträge eines Ordners oder None, wenn das Add-on nicht antwortet."""
    result = rpc('Files.GetDirectory', directory=path, media='video', properties=FIELDS)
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
            'genre': [g.strip() for text in item.get('genre') or [] for g in text.split('/') if g.strip()],
            'rating': round(item.get('rating') or 0, 1), 'mpaa': item.get('mpaa') or '',
            'runtime': item.get('runtime') or 0, 'art': _art(item),
            'cast': [c['name'] for c in (item.get('cast') or [])[:5] if c.get('name')],
            'path': item['file'], 'dir': item.get('filetype') == 'directory',
            'quality': found or quality, 'lang': lang}


def read_source(source, stop=lambda: False):
    """Alle Titel einer Quelle samt Folgeseiten."""
    path, items, visited = source['path'], [], set()
    for _ in range(MAX_PAGES):
        if not path or path in visited or stop():
            break
        visited.add(path)
        page = folder(path)
        if page is None:
            return None if not items else items
        path = next((i['file'] for i in page if i.get('filetype') == 'directory' and T.is_next(i.get('label'))
                     and T.clean(i.get('label'))), None)
        items += [i for i in page if not T.is_navigation(i.get('label', '')) and not T.is_menu_entry_strict(i)]
    return items


def refresh(stop=lambda: False):
    """Liest alle aktiven Quellen neu ein und schreibt je Bereich eine Titelliste."""
    window = home()
    window.setProperty('aska.loading', '1')
    sources = [dict(s) for s in store.sources()]
    batches = {area: [] for area in T.AREAS}
    counts = {}
    try:
        for source in sources:
            if stop():
                return
            if not source.get('on', True):
                continue
            started = time.time()
            items = read_source(source, stop)
            log('%s / %s: %s Einträge in %.1f s' % (source['name'], source['label'],
                                                    'keine Antwort' if items is None else len(items),
                                                    time.time() - started))
            counts[source['id']] = -1 if items is None else len(items)
            if items is None:
                continue
            split = {}
            for item in items:
                split.setdefault(T.area_for(source['area'], item), []).append(to_row(item))
            for area, rows in split.items():
                batches[area].append((source, rows))
        failed = {s['area'] for s in sources if counts.get(s['id']) == -1}
        for area in T.AREAS:
            merged = T.merge(area, batches[area])
            if not merged and area in failed:
                continue  # alte Liste behalten, wenn das Add-on gerade nicht antwortet
            store.write('titles_' + area, merged)
        # Quellen können sich während des Lesens geändert haben: nur die Zähler nachtragen
        store.write('sources', [dict(s, count=counts.get(s['id'], s.get('count', 0))) for s in store.sources()])
    finally:
        window.clearProperty('aska.loading')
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
