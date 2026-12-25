"""Titel säubern, erkennen und zusammenführen (ohne Kodi-Abhängigkeit, damit testbar)."""
import hashlib
import re
import unicodedata

AREAS = ('movies', 'series', 'anime_movies', 'anime_series')
AREA_NAMES = {'movies': 'Filme', 'series': 'Serien',
              'anime_movies': 'Anime-Filme', 'anime_series': 'Anime-Serien'}
PREFIX = {'movies': 'm', 'series': 's', 'anime_movies': 'f', 'anime_series': 'a'}

_TAGS = re.compile(r'\[/?(?:COLOR|B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)(?:[ =][^\]]*)?\]|\[CR\]', re.I)
_YEAR = re.compile(r'[\(\[]((?:19|20)\d\d)[\)\]]')
_QUALITY = re.compile(r'\b(2160p|4k|uhd|1080p|full ?hd|fhd|720p|hd|480p|sd)\b', re.I)
_BRACKET = re.compile(r'[\(\[][^\)\]]*[\)\]]')
_NEXT = re.compile(r'^\W*(n(ä|ae)chste|next|weiter|mehr laden|load more|more|show more)\b.*|^\W*(seite|page)\s*\d+.*|^[\W_]*$', re.I)
_BACK = re.compile(r'^\W*(zur(ü|ue)ck|vorherige|previous|back|hauptmen(ü|ue)|main menu|home|startseite)\b', re.I)
_MENU = re.compile(r'^\W*(suche|search|einstellungen|settings|genres?|a\s?[-–]\s?z|kategorien|categories|'
                   r'login|anmelden|abmelden|logout|favoriten|favou?rites|verlauf|history|filter|jahre?|years?|'
                   r'l(ä|ae)nder|countries|sprachen?|languages?|hilfe|help|info)\b', re.I)
_LISTS = re.compile(r'\b(neu\w*|new\w*|alle|all|beliebt\w*|popul\w+|aktuell\w*|latest|recent\w*|trend\w*|top)\b', re.I)


def clean(label):
    return re.sub(r'\s+', ' ', _TAGS.sub('', label or '')).strip()


def split_title(label):
    """'Titel (2024) [HD]' -> ('Titel', 2024, 'HD')"""
    text = clean(label)
    year = _YEAR.search(text)
    quality = ''
    for part in _BRACKET.findall(text):
        hit = _QUALITY.search(part)
        if hit:
            quality = nice_quality(hit.group(1))
    base = _YEAR.sub('', text)
    base = re.sub(r'[\(\[][^\)\]]*(?:%s|deutsch|german|dub|sub|omu|omdu)[^\)\]]*[\)\]]' % _QUALITY.pattern, '', base, flags=re.I)
    base = re.sub(r'\s+', ' ', base).strip(' -–|')
    return base or text, int(year.group(1)) if year else 0, quality


def nice_quality(raw):
    raw = raw.lower().replace(' ', '')
    return {'2160p': '4K', '4k': '4K', 'uhd': '4K', '1080p': 'Full HD', 'fullhd': 'Full HD', 'fhd': 'Full HD',
            '720p': 'HD', 'hd': 'HD'}.get(raw, 'SD')


def norm(title):
    text = title.lower().replace('ß', 'ss').replace('&', ' und ')
    for a, b in (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue')):
        text = text.replace(a, b)
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'[\W_]+', '', text)


def slug(text):
    return norm(text)[:40]


def is_next(label):
    return bool(_NEXT.match(clean(label)))


def is_navigation(label):
    text = clean(label)
    return bool(_NEXT.match(text) or _BACK.match(text))


def is_menu_entry(label):
    return bool(_MENU.match(clean(label)))


def is_menu_entry_strict(item):
    """Menüpunkte wie 'Suche' aussortieren, aber keine Filme, die zufällig so anfangen."""
    label = clean(item.get('label', ''))
    has_info = item.get('year') or item.get('plot') or _YEAR.search(label)
    return not has_info and len(label.split()) <= 2 and is_menu_entry(label)


def is_list_folder(label):
    return bool(_LISTS.search(clean(label)))


def guess_area(label):
    """Ordnet einen Ordnernamen einem Bereich zu oder gibt '' zurück."""
    text = clean(label).lower()
    if is_menu_entry(text) or is_navigation(text):
        return ''
    film = re.search(r'\b(\w*filme?|movies?|kino|cinema)\b', text)
    show = re.search(r'\b(\w*serien?|tv.?shows?|shows|series)\b', text)
    if re.search(r'\banimes?\b', text):
        return 'anime_movies' if film and not show else 'anime_series'
    if film and show:
        return ''
    return 'movies' if film else 'series' if show else ''


def looks_like_menu(items):
    """True, wenn ein Ordner eher Unterordner (Neu, Beliebt, Genres …) als Titel enthält."""
    items = [i for i in items if not is_navigation(i.get('label', ''))]
    if not items:
        return False
    hits = 0
    for i in items:
        label = clean(i.get('label', ''))
        has_info = i.get('year') or i.get('plot') or _YEAR.search(label) or i.get('filetype') == 'file'
        if not has_info and (is_menu_entry(label) or (is_list_folder(label) and len(label.split()) <= 4)
                             or guess_area(label)):
            hits += 1
    return hits * 2 >= len(items)


def area_for(area, item):
    """Anime-Ordner enthalten oft beides: nach dem Medientyp trennen, wenn er bekannt ist."""
    if area.startswith('anime'):
        kind = item.get('type')
        if kind == 'movie':
            return 'anime_movies'
        if kind in ('tvshow', 'season', 'episode'):
            return 'anime_series'
    return area


def make_key(area, title, year):
    raw = '%s|%s' % (norm(title) or title, year or '')
    return PREFIX[area] + hashlib.sha1(raw.encode('utf-8')).hexdigest()[:12]


def area_of(key):
    for area, prefix in PREFIX.items():
        if key[:1] == prefix:
            return area
    return ''


def _find(index, name, year):
    """Gleicher Name und passendes Jahr. Add-ons liegen beim Jahr oft um eins auseinander."""
    group = index.get(name, [])
    if year:
        for entry in group:
            if entry['year'] == year:
                return entry
        for entry in group:
            if entry['year'] and abs(entry['year'] - year) == 1:
                return entry
        for entry in group:
            if not entry['year']:
                return entry
        return None
    return group[0] if len(group) == 1 else None


def merge(area, batches):
    """batches: Liste von (quelle, einträge). Mischt reihum, damit keine Quelle vorne klebt."""
    index, order = {}, []
    longest = max([len(rows) for _, rows in batches] or [0])
    for pos in range(longest):
        for source, rows in batches:
            if pos >= len(rows):
                continue
            row = rows[pos]
            name = norm(row['title']) or row['title']
            entry = _find(index, name, row['year'])
            if entry is None:
                entry = {k: row[k] for k in ('title', 'year', 'plot', 'genre', 'rating', 'mpaa', 'runtime', 'art', 'cast')}
                entry.update(area=area, src=[])
                index.setdefault(name, []).append(entry)
                order.append(entry)
            else:
                if entry['title'].isupper() and not row['title'].isupper():
                    entry['title'] = row['title']
                for k in ('year', 'plot', 'genre', 'rating', 'mpaa', 'runtime', 'cast'):
                    if not entry[k] and row[k]:
                        entry[k] = row[k]
                for k, v in row['art'].items():
                    entry['art'].setdefault(k, v)
            if not any(s['path'] == row['path'] for s in entry['src']):
                entry['src'].append({'name': source['name'], 'path': row['path'], 'dir': row['dir'],
                                     'quality': row['quality'], 'lang': row['lang']})
    for entry in order:
        entry['key'] = make_key(area, entry['title'], entry['year'])
    return order
