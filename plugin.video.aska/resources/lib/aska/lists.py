"""Stellt die Reihen für den Skin zusammen."""
import collections
import datetime
import random

from . import store
from . import titles as T

LIMIT = 60  # je Reihe; „Alle von A bis Z“ ist unbegrenzt


def runtime(seconds):
    minutes = int(round(seconds / 60.0))
    if minutes < 60:
        return '%d Min.' % minutes
    return '%d Std. %d Min.' % divmod(minutes, 60) if minutes % 60 else '%d Std.' % (minutes // 60)


def meta(entry):
    parts = []
    if entry.get('runtime'):
        parts.append(runtime(entry['runtime']))
    if entry.get('genre'):
        parts.append(', '.join(entry['genre'][:2]))
    return ' · '.join(parts)


def episode_code(episode):
    if not episode:
        return ''
    season, number = episode.get('season') or 0, episode.get('number') or 0
    if season and number:
        return 'S%d F%d' % (season, number)
    return 'Folge %d' % number if number else episode.get('title', '')


def progress_text(row):
    code = episode_code(row.get('episode'))
    if not code:
        code = 'Film' if row['title']['area'] in ('movies', 'anime_movies') else 'Serie'
    left = row.get('dur', 0) - row.get('pos', 0)
    return '%s · %s' % (code, 'noch ' + runtime(max(60, left)) if row.get('pos') else 'Nächste Folge')


def genres(area):
    names, count = {}, collections.Counter()
    for entry in store.titles(area):
        for name in entry['genre']:
            gid = T.slug(name)
            if gid:
                names.setdefault(gid, name)
                count[gid] += 1
    return [(gid, names[gid]) for gid, n in count.most_common(12) if n >= 3]


def _has(entry, gid):
    return any(T.slug(g) == gid for g in entry['genre'])


def _of(area, genre):
    rows = store.titles(area)
    return [e for e in rows if _has(e, genre)] if genre and genre != 'all' else rows


def suggestions(areas=T.AREAS, limit=LIMIT):
    """Gewichtet nach den Genres, die du schaust oder als Favorit hast. Gesehenes fällt raus."""
    history, favs = store.read('history', {}), store.read('favs', {})
    taste = collections.Counter()
    for row in list(history.values()) + list(favs.values()):
        for name in row['title']['genre']:
            taste[T.slug(name)] += 1
    dice = random.Random(datetime.date.today().toordinal())
    scored = []
    for area in areas:
        for pos, entry in enumerate(store.titles(area)):
            if entry['key'] in history or entry['key'] in favs:
                continue
            match = sum(taste[T.slug(g)] for g in entry['genre']) / float(len(entry['genre']) or 1)
            scored.append((match * 2 + entry['rating'] / 5.0 + 1.0 / (1 + pos / 10.0) + dice.random(), entry))
    scored.sort(key=lambda s: -s[0])
    return [e for _, e in scored[:limit]]


def featured():
    rows = suggestions(limit=60)
    good = [e for e in rows if e['art'].get('fanart') and e['plot']]
    return (good or [e for e in rows if e['art'].get('fanart')] or [e for e in rows if e['art'].get('poster')] or rows)[:1]


def rated(area):
    """Lohnt sich die Reihe „Gut bewertet“? Viele Add-ons liefern keine Bewertungen."""
    return sum(1 for e in store.titles(area) if e['rating']) > 2


def get(name, area='', genre='', index=0):
    """-> (Überschrift, Titel)"""
    if name == 'featured':
        return '', featured()
    if name == 'suggest':
        return 'Vorschläge für dich', suggestions()
    if name == 'favs':
        rows = sorted(store.read('favs', {}).values(), key=lambda f: -f['at'])
        return 'Favoriten', [store.title(f['title']['key']) or f['title'] for f in rows]
    if name == 'new':
        return '', _of(area, genre)[:LIMIT]
    if name == 'top':
        return 'Gut bewertet', sorted(_of(area, genre), key=lambda e: -e['rating'])[:LIMIT]
    if name == 'all':
        return 'Alle von A bis Z', sorted(_of(area, genre), key=lambda e: T.norm(e['title']))
    if name == 'genre':
        found = genres(area)
        if genre not in ('', 'all') or index >= len(found):
            return '', []
        gid, label = found[index]
        return label, _of(area, gid)[:LIMIT]
    return '', []


def continue_rows(areas=None):
    rows = [r for r in store.read('history', {}).values() if not r.get('done') and r.get('path')]
    if areas:
        rows = [r for r in rows if r['title']['area'] in areas]
    return sorted(rows, key=lambda r: -r['at'])[:20]


def similar(entry, limit=15):
    wanted = {T.slug(g) for g in entry['genre']}
    scored = []
    for other in store.titles(entry['area']):
        hits = len(wanted & {T.slug(g) for g in other['genre']})
        if hits and other['key'] != entry['key']:
            scored.append((hits + other['rating'] / 20.0, other))
    scored.sort(key=lambda s: -s[0])
    return [e for _, e in scored[:limit]]


def search(text, limit=40):
    """Treffer am Wortanfang zuerst, dann irgendwo im Titel."""
    query = T.norm(text)
    if not query:
        return {}
    out = {}
    for area in T.AREAS:
        first, words, rest = [], [], []
        for entry in store.titles(area):
            name = T.norm(entry['title'])
            if name.startswith(query):
                first.append(entry)
            elif any(T.norm(w).startswith(query) for w in entry['title'].split()):
                words.append(entry)
            elif len(query) > 2 and query in name:
                rest.append(entry)
        out[area] = (first + words + rest)[:limit]
    return out
