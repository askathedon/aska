"""Wo Intro und Abspann einer Folge liegen, aus freien Datenbanken im Netz.

TVmaze und AniList ordnen den Serientitel zu, TheIntroDB, IntroDB und AniSkip kennen die Zeiten. Gesendet werden nur Titel, Staffel
und Folge. Weiß keine etwas oder ist das in den Einstellungen aus, gilt weiter, was Aska selbst gelernt hat."""
import base64
import json
import re
import time
import urllib.parse

import xbmc
import xbmcvfs

from . import loader, seasons, store
from . import titles as T

AGAIN = 3 * 86400    # unbekannt: so lange nicht noch einmal fragen
KEEP = 400           # so viele Folgen merkt sich Aska
SHORT, LONG = 5, 180           # Sekunden, alles andere ist kein Intro
CREDITS = 10, 240              # Beginn des Abspanns vor dem Ende
PREVIEW = 35                   # was nach dem Abspann noch kommt, ist so kurz nur die Vorschau
_EXTRA = re.compile(r'\b(specials?|filme?|movies?|ova|oad|extras?|bonus)\b', re.I)
_ANILIST = ('query($s:String){Page(perPage:10){media(search:$s,type:ANIME){idMal format episodes seasonYear synonyms title{romaji english} '
            'relations{edges{relationType node{idMal format episodes}}}}}}')


def on():
    return store.read('marks_on', {}).get('on', True)


def _get(url, body=None):
    """Mit Kodis eigenen Mitteln: Die bringen auf jedem Gerät die nötigen Zertifikate mit. -> Antwort oder None"""
    if body:
        data = base64.b64encode(json.dumps(body).encode()).decode()
        url += '|Content-Type=application%2Fjson&Accept=application%2Fjson&postdata=' + urllib.parse.quote(data, safe='')
    handle = xbmcvfs.File(url)
    try:
        return json.loads(bytes(handle.readBytes(2000000)).decode('utf-8', 'replace') or 'null')
    except ValueError:
        return None
    finally:
        handle.close()


# Titel zuordnen -------------------------------------------------------------------------
def show(rows, title, year, anime):
    """Die passende Serie aus der Suche von TVmaze. -> {imdb, runtime}"""
    rows = [r['show'] for r in rows or [] if (r['show'].get('externals') or {}).get('imdb') and (not anime or r['show'].get('type') == 'Animation')]
    if not rows:
        return {}
    exact = [r for r in rows if T.norm(r['name']) == T.norm(title)]
    near = [r for r in exact or rows if year and abs(int((r.get('premiered') or '0')[:4]) - year) <= 1]
    # Heißt keine genau so, zählt nur ein einziger Treffer: Dann kennt TVmaze den deutschen Titel
    found = near or exact or (rows if len(rows) == 1 else [])
    return {'imdb': found[0]['externals']['imdb'], 'runtime': found[0].get('averageRuntime') or 0} if found else {}


def anime(rows, title):
    """Die passenden Staffeln aus der Suche von AniList: [Nummer, Zahl der Folgen], am Stück."""
    want, best = T.norm(title), []
    for row in rows or []:
        if row.get('format') not in ('TV', 'ONA') or not row.get('idMal'):
            continue
        names = [T.norm(n) for n in [row['title'].get('romaji'), row['title'].get('english')] + (row.get('synonyms') or []) if n]
        rank = 0 if want in names else 1 if len(want) > 5 and any(n.startswith(want) for n in names) else 9
        if rank < 9:
            best.append((rank, row.get('seasonYear') or 9999, row['idMal'], row.get('episodes') or 0))
    best = [b for b in best if b[0] == min(best)[0]]
    return [min(best)[2], min(best)[3]] if best else []


def _ids(entry):
    known = store.read('shows', {}).get(entry['key'])
    if known and (known.get('imdb') or known.get('mal') or time.time() - known['at'] < AGAIN):
        return known
    is_anime, title = T.area_of(entry['key']) == 'anime_series', entry['title']
    found = _get('https://api.tvmaze.com/search/shows?q=' + urllib.parse.quote(title))
    if found is None:   # kein Netz: später noch einmal
        return {}
    row = dict(show(found, title, entry.get('year') or 0, is_anime), at=time.time())
    if is_anime:
        reply = _get('https://graphql.anilist.co', {'query': _ANILIST, 'variables': {'s': title}}) or {}
        row['mal'] = anime((((reply.get('data') or {}).get('Page')) or {}).get('media'), title)
    store.write('shows', dict(store.read('shows', {}), **{entry['key']: row}))
    return row


# Zeiten ---------------------------------------------------------------------------------
def _span(start, end):
    return [round(start, 1), round(end, 1) if end else None]


def from_tidb(reply):
    out = {}
    for name, ours in (('intro', 'intro'), ('credits', 'end')):
        rows = [r for r in (reply or {}).get(name) or [] if r.get('end_ms') or ours == 'end']
        if rows:
            out[ours] = _span((rows[0].get('start_ms') or 0) / 1000, (rows[0].get('end_ms') or 0) / 1000)
    return out


def from_introdb(reply):
    out = {}
    for name, ours in (('intro', 'intro'), ('outro', 'end')):
        row = (reply or {}).get(name)
        if row and row.get('start_sec') is not None:
            out[ours] = _span(row['start_sec'], row.get('end_sec'))
    return out


def from_aniskip(reply):
    out = {}
    for row in (reply or {}).get('results') or []:
        ours = {'op': 'intro', 'ed': 'end'}.get(row.get('skipType'))
        if ours and row.get('episodeLength'):
            out[ours] = _span(row['interval']['startTime'], row['interval']['endTime']) + [round(row['episodeLength'], 1)]
    return out


def _ask(entry, season, number):
    ids, replies = _ids(entry), []
    if ids.get('mal') and season == 1 and (not ids['mal'][1] or number <= ids['mal'][1]):
        replies.append(from_aniskip(_get('https://api.aniskip.com/v2/skip-times/%d/%d?types[]=op&types[]=ed&episodeLength=0' % (ids['mal'][0], number))))
    if ids.get('imdb'):
        where = 'imdb_id=%s&season=%d&episode=%d' % (ids['imdb'], season, number)
        replies.append(from_tidb(_get('https://api.theintrodb.org/v2/media?' + where)))
        replies.append(from_introdb(_get('https://api.introdb.app/segments?' + where)))
    if not ids:
        return None
    out = {'runtime': ids.get('runtime', 0), 'at': time.time()}
    for name in ('intro', 'end'):   # alle Antworten behalten: Welche passt, zeigt sich erst mit der Länge des Videos
        found = [r[name] for r in replies if name in r]
        if found:
            out[name] = found
    return out


def find(entry, part):
    """Fragt nach oder nimmt, was schon bekannt ist. Dauert einen Moment, also nie im Player selbst aufrufen. -> {intro, end, runtime}"""
    if not on() or not entry or not part or _EXTRA.search(part.get('tab') or ''):
        return {}
    season, number = seasons._number(part.get('season', 0), part.get('tab') or '') or 1, part.get('number') or 0
    name, known = '%s|%d|%d' % (entry['key'], season, number), store.read('marks', {})
    if name in known and (len(known[name]) > 2 or time.time() - known[name]['at'] < AGAIN):
        return known[name]
    row = _ask(entry, season, number)
    if row is None:
        return {}
    known = dict(store.read('marks', {}), **{name: row})
    for old in sorted(known, key=lambda n: known[n]['at'])[:-KEEP]:
        del known[old]
    store.write('marks', known)
    loader.log('Staffel %d, Folge %d: Intro %s, Abspann %s' % (season, number, row.get('intro'), row.get('end')), xbmc.LOGINFO)
    return row


def _here(span, duration):
    """Die Zeiten für dieses Video. None, wenn sie zu einer anderen Fassung gehören"""
    if len(span) < 3:   # wie lang das Video dort war, ist nicht bekannt
        return span
    ratio = duration / span[2]
    if .954 < ratio < .964 or 1.037 < ratio < 1.048:   # 24 und 25 Bilder je Sekunde: alles läuft gleichmäßig schneller
        return [s and s * ratio for s in span[:2]]
    return span[:2] if abs(duration - span[2]) <= 90 else None


def fit(row, duration):
    """-> (Intro von, bis) oder None, Sekunden Abspann vor dem Ende oder 0"""
    usual, intro, rest = row.get('runtime', 0) * 60, None, 0
    for span in filter(None, (_here(s, duration) for s in row.get('intro') or [])):
        if not intro and span[1] and SHORT <= span[1] - span[0] <= LONG and span[1] < duration * .7:
            intro = tuple(span)
    # Die nächste Folge startet von selbst, da muss alles passen: die Länge und dass nach dem Abspann höchstens eine Vorschau kommt
    for span in filter(None, (_here(s, duration) for s in row.get('end') or [])):
        left = duration - span[0]
        if not rest and CREDITS[0] <= left <= min(CREDITS[1], duration / 4) and (not span[1] or -10 <= duration - span[1] <= PREVIEW):
            rest = round(left, 1)
    if usual and not .6 < duration / usual < 1.5:
        rest = 0
    return intro, rest
