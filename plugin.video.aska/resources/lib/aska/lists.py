"""Stellt die Reihen für den Skin zusammen."""
import collections
import datetime
import random
import re

from . import health, library, store
from . import titles as T

LIMIT = 60  # je Reihe; alles andere steht unter „Alle von A bis Z“


def shown(entries):
    """Ohne selbst ausgeblendete Titel"""
    hidden = store.read('hidden', {})
    return [e for e in entries if store.hidden_id(e) not in hidden] if hidden else entries


def lively(entries):
    """Außerdem ohne Titel, zu denen gerade kein Link funktioniert, und jeden nur einmal"""
    return unique(shown(health.alive(entries)))


def picture(entry):
    """Dateiname des Plakats; Platzhalter zählen nicht, die haben viele Titel."""
    url = entry['art'].get('poster') or ''
    name = url.split('?')[0].rstrip('/').rsplit('/', 1)[-1]
    if re.search(r'no.?(?:cover|image|poster|pic)|default|placeholder|missing|dummy|blank', url, re.I):
        return ''
    return name if len(name) > 20 else url


def unique(entries):
    """Schreibt ein Add-on Jahr oder Staffel anders, steht derselbe Titel mehrfach in der Sammlung. In einer Reihe reicht einer."""
    names, pictures, out = {}, {}, []
    for entry in entries:
        name, image, year = T.base(entry['title']), picture(entry), entry['year']
        rows = names.setdefault((entry['area'], name), [])
        if any(entry['area'].endswith('series') or not year or not y or abs(y - year) < 2 for y in rows):
            continue
        twins = pictures.setdefault(image, []) if image else []
        if any(name.startswith(other) or other.startswith(name) for other in twins):
            continue
        rows.append(year)
        twins.append(name)
        out.append(entry)
    return out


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
    return library.genres(area)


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
        # Nicht alle Titel bewerten, bei Tausenden dauert das: Neues, Gutes, Zufälliges und was zum Geschmack passt
        pool = library.page(area, limit=80) + library.page(area, order='top', limit=80) + library.page(area, order='random', limit=40)
        for gid, _ in taste.most_common(3):
            pool += library.page(area, genre=gid, limit=60)
        known = set()
        for pos, entry in enumerate(pool):
            if entry['key'] in history or entry['key'] in favs or entry['key'] in known:
                continue
            known.add(entry['key'])
            match = sum(taste[T.slug(g)] for g in entry['genre']) / float(len(entry['genre']) or 1)
            scored.append((match * 2 + entry['rating'] / 5.0 + 1.0 / (1 + pos / 10.0) + dice.random(), entry))
    scored.sort(key=lambda s: -s[0])
    return lively([e for _, e in scored])[:limit]


def featured():
    rows = suggestions(limit=60)
    good = [e for e in rows if e['art'].get('fanart') and e['plot']]
    return (good or [e for e in rows if e['art'].get('fanart')] or [e for e in rows if e['art'].get('poster')] or rows)[:1]


def rated(area):
    """Lohnt sich die Reihe „Top“? Dafür braucht es einen Ordner wie „Beliebt“ oder Bewertungen."""
    known = library.info().get(area, {})
    return known.get('top', 0) > 2 or known.get('rated', 0) > 2


def shelf(area, name, genre):
    """„Neu“ und „Top“ aller Add-ons zusammen. Hat keines so einen Ordner: neueste Einträge oder beste Bewertungen."""
    rows = lively(library.shelf(area, name, genre, LIMIT * 2))[:LIMIT]
    if len(rows) < 3:
        known = {e['key'] for e in rows}
        rows += [e for e in lively(library.page(area, genre, order='pos' if name == 'new' else 'top', limit=LIMIT))
                 if e['key'] not in known and (name == 'new' or e['rating'])]
        rows = unique(rows)
    return rows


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
        return '', shelf(area, 'new', genre)
    if name == 'top':
        return 'Top', shelf(area, 'top', genre)
    if name == 'all':
        return 'Alle von A bis Z', shown(library.page(area, genre, order='name', limit=500))
    if name == 'genre':
        found = genres(area)
        if genre not in ('', 'all') or index >= len(found):
            return '', []
        gid, label = found[index]
        return label, lively(library.page(area, gid, limit=LIMIT * 2))[:LIMIT]
    return '', []


def unfinished():
    return [r for r in store.read('history', {}).values() if not r.get('done') and not r.get('off') and r.get('path') and not store.is_hidden(r['title'])]


def continue_rows(areas=None):
    rows = [r for r in unfinished() if not areas or r['title']['area'] in areas]
    return sorted(rows, key=lambda r: -r['at'])[:20]


def similar(entry, limit=15):
    return lively(library.similar(entry['area'], {T.slug(g) for g in entry['genre']}, entry['key'], limit * 2))[:limit]


def search(text, limit=60, deep=False, close=True):
    """close: Kommt kaum etwas, auch ähnlich geschriebene Titel zeigen."""
    query = T.norm(text)
    if not query:
        return {}
    found = {area: library.search(area, query, limit, deep) for area in T.AREAS}
    if close and sum(map(len, found.values())) < (3 if len(query) > 5 else 1):
        for area, rows in library.near(query).items():
            known = {e['key'] for e in found[area]}
            found[area] = found[area] + [e for e in rows if e['key'] not in known]
    return found
