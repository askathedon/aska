"""Liest Ordner anderer Add-ons über die JSON-RPC-Schnittstelle von Kodi."""
import json
import time

import xbmc
import xbmcgui

from . import library, lists, store
from . import titles as T

HOME = 10000
PART = 2500      # so viele Einträge eines Ordners auf einmal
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


touched = 0   # wann zuletzt ein Handy etwas ausgelöst hat


def idle():
    """So viele Sekunden hat niemand etwas gedrückt, weder auf der Fernbedienung noch auf dem Handy."""
    return min(xbmc.getGlobalIdleTime(), time.time() - touched)


def home():
    return xbmcgui.Window(HOME)


AREAS3 = ('movies', 'series', 'anime')
VALUES = (['alive', 'ready', 'section', 'sources', 'titles', 'rev', 'hist', 'anime', 'going', 'suggest', 'checked', 'step', 'error',
           'loading', 'progress', 'note', 'beat', 'busy', 'play', 'now.title', 'now.sub', 'now.next'] + ['genre.' + a for a in AREAS3] + ['going.' + a for a in AREAS3]
          + [kind + '.' + a for kind in ('count', 'top', 'genres') for a in T.AREAS])


# Diese Werte sind nie leer. Fehlt einer, hat ein Add-on gelöscht
FIXED = ['alive', 'ready', 'section', 'sources', 'titles', 'rev', 'hist', 'anime'] + [kind + '.' + a for kind in ('count', 'top', 'genres') for a in T.AREAS]
_latest = {}


def snapshot():
    """Hält alle Merkwerte für den Skin fest, sofern sie gerade vollständig sind."""
    window = home()
    values = {name: window.getProperty('aska.' + name) for name in VALUES}
    # Löscht ein Add-on genau jetzt alles, ist nur der Anfang da: so einen halben Stand nicht behalten
    if all(values[name] for name in FIXED) and window.getProperty('aska.alive'):
        _latest.clear()
        _latest.update(values)


def restore():
    """Manche Add-ons löschen alles auf der Startseite. Setzt dieselben Werte wieder ein, ohne dass die Reihen neu laden."""
    window = home()
    values = dict(_latest)
    if not values or all(window.getProperty('aska.' + name) for name in FIXED):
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


def parts(path):
    """Wie folder, aber in Häppchen: Manche Ordner zeigen zehntausende Titel auf einmal, das passt nicht in den Speicher."""
    start = 0
    while True:
        snapshot()
        result = rpc('Files.GetDirectory', directory=path, media='video', properties=FIELDS, limits={'start': start, 'end': start + PART})
        restore()
        if result is None:
            if not start:
                yield None
            return
        yield result.get('files') or []
        start += PART
        if start >= (result.get('limits') or {}).get('total', 0):
            return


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
            'genre': list(dict.fromkeys(T.genre_name(g.strip()) for text in item.get('genre') or [] for g in text.split('/') if g.strip())),
            'rating': round(item.get('rating') or 0, 1), 'mpaa': item.get('mpaa') or '',
            'runtime': item.get('runtime') or 0, 'art': _art(item),
            'cast': [c['name'] for c in (item.get('cast') or [])[:5] if c.get('name')],
            'path': item['file'], 'dir': item.get('filetype') == 'directory',
            'quality': found or quality, 'lang': lang}


def publish():
    """Teilt dem Skin mit, was sich geändert hat. Neue Werte in 'rev' laden die Reihen neu."""
    window = home()
    window.setProperty('aska.sources', str(len([s for s in store.sources() if s.get('on', True)])))
    window.setProperty('aska.rev', str(int(time.time() * 10)))
    # Danach richtet sich, welche Reihen der Skin zeigt
    known = library.info()
    found = {area: [gid for gid, _ in lists.genres(area)] for area in T.AREAS}
    for area in T.AREAS:
        window.setProperty('aska.count.' + area, str(known.get(area, {}).get('count', 0)))
        window.setProperty('aska.top.' + area, '1' if lists.rated(area) else '0')
        window.setProperty('aska.genres.' + area, str(len(found[area])))
    for name in ('movies', 'series', 'anime'):
        if window.getProperty('aska.genre.' + name) not in sum((g for a, g in found.items() if a.startswith(name)), ['all']):
            window.setProperty('aska.genre.' + name, 'all')  # Genre gibt es nicht mehr
    window.setProperty('aska.suggest', '1' if lists.suggestions(limit=1) else '')
    window.setProperty('aska.titles', str(sum(a['count'] for a in known.values())))


def bump_history():
    """Verlauf hat sich geändert. 'going' sagt dem Skin, ob es eine Reihe „Weiterschauen“ gibt."""
    window = home()
    areas = {r['title']['area'].split('_')[0] for r in lists.unfinished()}
    window.setProperty('aska.going', '1' if areas else '')
    for name in ('movies', 'series', 'anime'):
        window.setProperty('aska.going.' + name, '1' if name in areas else '')
    window.setProperty('aska.suggest', '1' if lists.suggestions(limit=1) else '')
    window.setProperty('aska.hist', str(int(time.time() * 10)))


def request_refresh(everything=False):
    """Quellen haben sich geändert. everything: außerdem alles neu lesen."""
    rpc('JSONRPC.NotifyAll', sender=store.ADDON_ID, message='reload' if everything else 'refresh', data={})
