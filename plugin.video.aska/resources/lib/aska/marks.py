"""Wo Intro und Abspann einer Folge liegen, aus freien Datenbanken im Netz.

TVmaze und AniList ordnen den Serientitel zu, TheIntroDB, IntroDB und AniSkip kennen die Zeiten. Gesendet werden nur Titel, Staffel
und Folge. Weiß keine etwas oder ist das in den Einstellungen aus, gilt weiter, was Aska selbst gelernt hat."""
import base64
import json
import os
import re
import threading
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
EARLY = (3, 6, 9, 12, 0)       # zur Auswahl in den Einstellungen, vorn der Standard
SAME = 3                       # so nah beieinander ist es dieselbe Fassung
SHIFT = 15                     # fehlt so wenig, wurde vermutlich vorn gekürzt
OPENING = 90                   # so lang ist das Intro eines Anime
STEP = 20                      # AniSkip nennt nur Fassungen, deren Länge höchstens etwa so weit abweicht
LOG = 10                       # so viele Folgen stehen in der Übersicht
PREVIEW = 35                   # was nach dem Abspann noch kommt, ist so kurz nur die Vorschau
VERSION = 2          # ältere Einträge ohne Treffer werden neu gesucht
_ADDED = re.compile(r'\s*[(\[]?\b(?:(?:19|20)\d\d(?=[)\]])|(?:ger(?:man)?|deutsch|eng(?:lisch)?|jap(?:anisch)?)?[\s.\-]*(?:dub(?:bed)?|sub(?:bed)?|omu)|uncut)\b[)\]]?\s*$', re.I)
_EXTRA = re.compile(r'\b(specials?|filme?|movies?|ova|oad|extras?|bonus)\b', re.I)
_ANILIST = ('query($s:String){Page(perPage:10){media(search:$s,type:ANIME){idMal format episodes seasonYear synonyms title{romaji english} '
            'relations{edges{relationType node{idMal format episodes}}}}}}')


def on():
    return store.read('marks_on', {}).get('on', True)


def early():
    """So viele Sekunden vor dem Ende des Intros geht es weiter: Nicht jede Fassung ist gleich geschnitten."""
    return store.read('marks_on', {}).get('early', EARLY[0])


def choose(**what):
    store.write('marks_on', dict(store.read('marks_on', {}), **what))


def _get(url, body=None):
    """Mit Kodis eigenen Mitteln: Die bringen auf jedem Gerät die nötigen Zertifikate mit. -> Antwort oder None"""
    if body:
        data = base64.b64encode(json.dumps(body).encode()).decode()
        url += '|Content-Type=application%2Fjson&Accept=application%2Fjson&postdata=' + urllib.parse.quote(data, safe='')
    # Schickt ein Server die Länge nicht mit, liest xbmcvfs.File nichts. Kopieren geht immer
    path = os.path.join(store.PATH, 'antwort%d.json' % threading.get_ident())
    try:
        if not xbmcvfs.copy(url, path):
            return None
        with open(path, encoding='utf-8', errors='replace') as file:
            return json.loads(file.read() or 'null')
    except (OSError, ValueError):
        return None
    finally:
        if os.path.isfile(path):
            os.remove(path)


# Titel zuordnen -------------------------------------------------------------------------
def show(rows, title, year, anime):
    """Die passende Serie aus der Suche von TVmaze. -> {imdb, runtime}"""
    rows = [r['show'] for r in rows or [] if (r['show'].get('externals') or {}).get('imdb') and (not anime or r['show'].get('type') == 'Animation')]
    if not rows:
        return {}
    exact = [r for r in rows if T.norm(r['name']) == T.norm(title)]
    near = [r for r in exact or [r for r in rows if not T.norm(title).startswith(T.norm(r['name']))] if year and abs(int((r.get('premiered') or '0')[:4]) - year) <= 1]
    # Heißt keine genau so, zählt nur ein einziger Treffer: Dann kennt TVmaze den deutschen Titel
    # „Titel - Final Season“ ist aber nicht die erste Staffel von „Titel“
    single = rows if len(rows) == 1 and not T.norm(title).startswith(T.norm(rows[0]['name'])) else []
    found = near or exact or single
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


def spellings(title):
    """Add-ons hängen an den Titel gern etwas an. -> [(Suchwort, Namen, die alle zu derselben Serie gehören müssen)]"""
    short = _ADDED.sub('', title).strip(' -–|') or title
    out = [(title, [title]), (short, [short])]
    parts = [p.strip() for p in re.split(r'\s+[-–|/]\s+|[()\[\]]', short) if p.strip()]
    if len(parts) == 2:   # „Titel (Originaltitel)“: nur wenn wirklich beide dieselbe Serie sind, „Titel - Staffelname“ wäre eine andere
        out.append((parts[0], parts))
    return [o for n, o in enumerate(out) if o not in out[:n]]


def is_anime(rows, title):
    """Steht ein Anime in den Serien? TVmaze weiß es."""
    return any(T.norm(r['show']['name']) == T.norm(title) and 'Anime' in (r['show'].get('genres') or []) for r in rows or [])


def _ids(entry):
    known = store.read('shows', {}).get(entry['key'])
    if known and known.get('v') == VERSION and (known.get('imdb') or known.get('mal') or time.time() - known['at'] < AGAIN):
        return known
    drawn, names, row, sure = T.area_of(entry['key']) == 'anime_series', spellings(entry['title']), {}, True
    for word, same in names:
        found = _get('https://api.tvmaze.com/search/shows?q=' + urllib.parse.quote(word))
        if found is None:   # kein Netz: später noch einmal
            return {}
        if len(same) == 1:
            row = show(found, word, entry.get('year') or 0, drawn)
        drawn = drawn or is_anime(found, word)
        if row:
            break
    if drawn:
        row['mal'] = []
        for word, same in names:
            reply = _get('https://graphql.anilist.co', {'query': _ANILIST, 'variables': {'s': word}}) or {}
            media = ((reply.get('data') or {}).get('Page') or {}).get('media')
            sure = sure and media is not None
            hits = [anime(media, name) for name in same]
            if hits[0] and all(h == hits[0] for h in hits):
                row['mal'] = hits[0]
                break
    row.update(at=time.time(), v=VERSION)
    if row.get('mal') or sure:   # AniList hat nicht geantwortet: beim nächsten Mal wieder fragen
        store.write('shows', dict(store.read('shows', {}), **{entry['key']: row}))
    else:
        row['open'] = True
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
    out = {'runtime': ids.get('runtime', 0), 'at': time.time(), 'v': VERSION}
    for name in ('intro', 'end'):   # alle Antworten behalten: Welche passt, zeigt sich erst mit der Länge des Videos
        found = [r[name] for r in replies if name in r]
        if found:
            out[name] = found
    if ids.get('open') and 'intro' not in out:
        out['open'] = True
    return out


def find(entry, part):
    """Fragt nach oder nimmt, was schon bekannt ist. Dauert einen Moment, also nie im Player selbst aufrufen. -> {intro, end, runtime}"""
    if not on() or not entry or not part or _EXTRA.search(part.get('tab') or ''):
        return {}
    season, number = seasons._number(part.get('season', 0), part.get('tab') or '') or 1, part.get('number') or 0
    name, known = '%s|%d|%d' % (entry['key'], season, number), store.read('marks', {})
    old = known.get(name) or {}
    if 'intro' in old or 'end' in old or old.get('v') == VERSION and time.time() - old['at'] < AGAIN:
        return old
    row = _ask(entry, season, number)
    if row is None:
        store.write('marks_last', {'text': '%s, Folge %d: Die Datenbanken antworten nicht.' % (entry['title'], number)})
        return {}
    if row.pop('open', False):
        return row
    known = dict(store.read('marks', {}), **{name: row})
    for old in sorted(known, key=lambda n: known[n]['at'])[:-KEEP]:
        del known[old]
    store.write('marks', known)
    loader.log('Staffel %d, Folge %d: Intro %s, Abspann %s' % (season, number, row.get('intro'), row.get('end')), xbmc.LOGINFO)
    return row


def closer(entry, part, duration, row):
    """AniSkip kennt oft mehrere Fassungen einer Folge, nennt aber nur eine. Welche passt, sagt erst die Länge des Videos.
    -> row, ergänzt um die gleich lange Fassung. Gibt es keine, bleibt alles, wie es war"""
    length = round(duration)
    if not on() or not entry or not row.get('at') or length < 60 or length in row.get('asked', []) or any(
            len(s) > 2 and abs(s[2] - duration) <= SAME for s in row.get('intro') or []):
        return row
    season, number = seasons._number(part.get('season', 0), part.get('tab') or '') or 1, part.get('number') or 0
    mal = _ids(entry).get('mal')
    if not mal or season != 1 or mal[1] and number > mal[1]:
        return row
    found, blind = list(row.get('intro') or []), lambda s: s[0] < 1 and abs(s[1] - OPENING) < 1
    for wanted in (length, length - STEP, length + STEP):
        span = from_aniskip(_get('https://api.aniskip.com/v2/skip-times/%d/%d?types[]=op&episodeLength=%d' % (mal[0], number, wanted))).get('intro')
        if span and abs(span[2] - duration) <= SAME:
            # „0 bis 90“ trägt mancher ein, ohne nachzusehen. Kennt jemand eine Stelle mitten in der Folge, zählt die
            if not (blind(span) and any(s[0] > 30 for s in found)):
                found.append(span)
            break
    row = dict(row, asked=row.get('asked', []) + [length], **({'intro': found} if found else {}))
    store.write('marks', dict(store.read('marks', {}), **{'%s|%d|%d' % (entry['key'], season, number): row}))
    loader.log('Folge %d, %d Sekunden lang: Intro %s' % (number, length, found), xbmc.LOGINFO)
    return row


def _here(span, duration):
    """Die Zeiten für dieses Video. None, wenn sie zu einer anderen Fassung gehören"""
    if len(span) < 3:   # wie lang das Video dort war, ist nicht bekannt
        return span
    ratio = duration / span[2]
    if .954 < ratio < .964 or 1.037 < ratio < 1.048:   # 24 und 25 Bilder je Sekunde: alles läuft gleichmäßig schneller
        return [s and s * ratio for s in span[:2]]
    return span[:2] if abs(duration - span[2]) <= 90 else None


def _trust(span, duration):
    """Zuerst die Zeiten, die sicher zu dieser Fassung gehören, dann die ohne Länge, dann die aus einer etwas anderen."""
    return 1 if len(span) < 3 else 0 if _here(span, duration) and (abs(duration - span[2]) <= SAME or _here(span, duration) != span[:2]) else 2


def _opening(span, duration):
    """Wie _here, aber lieber etwas zu früh weiter als zu spät."""
    here = _here(span, duration)
    if not here or not here[1] or len(span) < 3:
        return here
    start, end = here
    if OPENING + 2 < end - start < OPENING + 15:   # ungenau eingetragen. Längenangaben gibt es nur bei Anime
        end = start + OPENING
    missing = span[2] - duration
    if SAME < missing <= SHIFT:
        start, end = max(0, start - missing), end - missing
    return [start, end]


def pick(row, duration):
    """-> (Intro von, bis) oder None und der Eintrag aus der Liste, aus dem es stammt"""
    for span in sorted(row.get('intro') or [], key=lambda s: _trust(s, duration)):
        here = _opening(span, duration)
        if here and here[1] and SHORT <= here[1] - here[0] <= LONG and here[1] < duration * .7:
            return tuple(here), span
    return None, None


def fit(row, duration):
    """-> (Intro von, bis) oder None, Sekunden Abspann vor dem Ende oder 0"""
    usual, intro, rest = row.get('runtime', 0) * 60, pick(row, duration)[0], 0
    # Die nächste Folge startet von selbst, da muss alles passen: die Länge und dass nach dem Abspann höchstens eine Vorschau kommt
    for span in filter(None, (_here(s, duration) for s in row.get('end') or [])):
        left = duration - span[0]
        if not rest and CREDITS[0] <= left <= min(CREDITS[1], duration / 4) and (not span[1] or -10 <= duration - span[1] <= PREVIEW):
            rest = round(left, 1)
    if usual and not .6 < duration / usual < 1.5:
        rest = 0
    return intro, rest


def _clock(seconds):
    return '%d:%02d' % (seconds // 60, seconds % 60)


def _keep(name, text):
    store.write('marks_last', {'text': text})
    store.write('marks_log', ([[name, text]] + [r for r in store.read('marks_log', []) if r[0] != name])[:LOG])


def log():
    """Die letzten Folgen, die neueste zuerst"""
    return '[CR][CR]'.join(text for _, text in store.read('marks_log', []))


def note(title, episode, row, duration, spot):
    """Merkt sich für die Einstellungen, wie es bei der letzten Folge ausging."""
    if spot:
        source = pick(row, duration)[1] or spot
        there = 'von %s bis %s' % (_clock(source[0]), _clock(source[1])) if abs(source[1] - spot[1]) > 1 else ''
        text = 'Intro von %s bis %s (Liste%s%s)' % (_clock(spot[0]), _clock(spot[1]), ' ' + there if there else '', ' bei %s Länge' % _clock(source[2]) if len(source) > 2 else ' ohne Länge')
    elif row.get('intro'):
        there = row['intro'][0]
        text = 'Intro bekannt, passt aber nicht zu diesem Video' + (' (dort %s lang)' % _clock(there[2]) if len(there) > 2 else '')
    else:
        text = 'kein Intro bekannt'
    _keep('%s, %s' % (title, episode), '%s, %s, %s lang: %s.' % (title, episode, _clock(duration), text))


def landed(before, target, at):
    """Ergänzt, wohin „Intro überspringen“ geführt hat."""
    last = store.read('marks_last', {}).get('text', '').split(' Übersprungen')[0]
    text = '%s Übersprungen bei %s, Ziel %s, gelandet bei %s.' % (last, _clock(before), _clock(target), _clock(at))
    name = next((r[0] for r in store.read('marks_log', []) if text.startswith(r[0] + ', ')), '')
    _keep(name or last, text)
