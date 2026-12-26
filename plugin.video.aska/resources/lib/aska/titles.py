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
_LISTS = re.compile(r'\b(neu\w*|new\w*|alle|all|beliebt\w*|popul\w+|aktuell\w*|latest|recent\w*|trend\w*|top|meist\w*|zuletzt|charts|highlights?|empf(?:o|e)hl\w*)\b', re.I)

_LIST_WORD = re.compile(r'^(?:neu\w*|new\w*|alle|all|beliebt\w*|popul\w+|aktuell\w*|latest|recent\w*|trend\w*|top|charts|imdb|tmdb|highlights?|empf(?:o|e)hl\w*|sachen|titel|inhalte|videos?|sendungen|rated|updated?|added|releases?|'
                        r'bewertet\w*|hinzugef\w+|gesehen\w*|meist\w*|most|watched|viewed|zuletzt|k(?:ü|ue)rzlich|episoden?|episodes?|folgen?|staffeln?|'
                        r'\w*filme?|movies?|kino|cinema|im|in|\w*serien?|series|tv|shows?|animes?|der|die|das|des|of|the|by|nach|und|and|'
                        r'woche|week|monats?|month|tages?|today|heute|now|jetzt|\d+)$', re.I)
_INDEX = [(kind, re.compile(r'^\W*(?:%s)\W*$' % words, re.I)) for kind, words in (
    ('genre', r'(?:(?:nach|by|alle|all|film|serien|movie|tv)[\s-]*)?(?:genres?|kategorien?|categor(?:y|ies))'),
    ('letters', r'a\s?[-–]\s?z|(?:by )?letters?|alphabet\w*|(?:nach )?buchstaben?'),
    ('other', r'(?:(?:nach|by|release|erscheinungs)[\s-]*)?(?:jahre?|years?|l(?:ä|ae)nder|land|countr(?:y|ies)|'
              r'(?:movie |film)?(?:collections?|sammlungen|kollektionen|reihen)|networks?|sender|studios?)'))]
# Hier gibt es nichts zu holen, oder das Add-on würde eine Eingabe öffnen
_SKIP = re.compile(r'^\W*(?:suche\w*|search|einstellungen|settings|login|anmelden|abmelden|logout|favoriten|favou?rites|'
                   r'(?:mein|my|meine)\b.*|merkliste|watch ?list|verlauf|history|filter|sprachen?|languages?|hilfe|help|info|'
                   r'downloads?|tools|update\w*|live\b.*|trailers?)\b', re.I)
_SEASON = re.compile(r'^\W*(?:(?:staffel|season|folge|episode)\W*\d+|\d+\W*(?:staffel|season|folge|episode)|s\d+\W*e\d+|specials?)\b', re.I)

_PART = re.compile(r'(?<=\S)[\s\-–:|,(\[]+(?:(?:staffel|season)\s*\d+|\d+\.?\s*staffel|s\d+(?:\s*e\d+)?|\d+x\d+)\b.*$', re.I)
_SEARCH = re.compile(r'\b(\w*suche|suchen|search)\b', re.I)
_GLOBAL = re.compile(r'\b(global\w*|gesamt\w*|alle[ns]?|all|(?:ü|ue)berall|(?:ü|ue)bergreifend\w*|multi\w*|everywhere)\b', re.I)
_SEARCH_WORD = re.compile(r'^(?:\w*suchen?|search|find(?:en)?|global\w*|gesamt\w*|alle[ns]?|all|(?:ü|ue)berall|(?:ü|ue)bergreifend\w*|multi\w*|everywhere|'
                          r'neue?|new|in|nach|by|for|\w*mediathek(?:en)?|\w*filme?n?|movies?|\w*serien?|series|tv|shows?|animes?|titel|title|name|'
                          r'schauspieler\w*|actors?|person\w*|sendern?|videos?)$', re.I)
_NOSEARCH = re.compile(r'einstellung|setting|verlauf|histor|l(?:ö|oe)sch|delete|clear|letzte|last|recent', re.I)

_SHELVES = [(name, re.compile(r'\b(?:%s)\b' % words, re.I)) for name, words in (
    ('top', r'beliebt\w*|popul\w+|trend\w*|top|meist\w*|most|charts|imdb|highlights?|empf(?:o|e)hl\w*|rated|bewertet\w*'),
    ('new', r'neu\w*|new\w*|aktuell\w*|latest|recent\w*|zuletzt|k(?:ü|ue)rzlich|added|hinzugef\w+|updated?|releases?'))]
_GENRES = {other: name for name, others in {
    'Komödie': 'comedy comedies komodie komoedie komoedien', 'Krimi': 'crime kriminalfilm krimis', 'Abenteuer': 'adventure',
    'Science-Fiction': 'scifi sciencefiction sf', 'Dokumentation': 'documentary documentaries doku dokus dokumentarfilm dokumentationen dokumentarisch',
    'Familie': 'family familienfilm', 'Romantik': 'romance liebe liebesfilm romanze romantisch romantic', 'Historie': 'history geschichte historisch historical historienfilm',
    'Krieg': 'war kriegsfilm', 'Musik': 'music musikfilm', 'Mystery': 'mystery', 'Drama': 'drama dramen', 'Action': 'action actionfilm',
    'Horror': 'horror horrorfilm', 'Fantasy': 'fantasy fantasie', 'Thriller': 'thriller', 'Animation': 'animation animationsfilm zeichentrick', 'Western': 'western',
    'Kinder': 'kids children kinderfilm kinderserie', 'Biografie': 'biography biographie biographisch', 'Sport': 'sport sports'}.items() for other in others.split()}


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


def base(title):
    """Serienname ohne „Staffel 3“ oder „S02E05“ am Ende, zum Vergleichen"""
    return norm(_PART.sub('', title)) or norm(title) or title


def slug(text):
    return norm(text)[:40]


def search_rank(label):
    """0 keine Suche, 1 Suche, 2 „Neue Suche“, 3 Suche über alles („Global Search“, „Überall suchen“)"""
    text = clean(label)
    if not _SEARCH.search(text) or _NOSEARCH.search(text) or len(text.split()) > 5:
        return 0
    return 3 if _GLOBAL.search(text) else 2 if re.search(r'\b(neue?|new)\b', text, re.I) else 1


def is_search(label):
    """Ordner, die beim Öffnen eine Tastatur zeigen. Jedes Wort muss passen, damit kein Film „Die Suche“ verschwindet."""
    words = re.findall(r'\w+', clean(label))
    return any(re.match(r'\w*suchen?$|search$|find(?:en)?$', w, re.I) for w in words) and all(_SEARCH_WORD.match(w) for w in words)


def shelf(label):
    """„Neu“ und „Top“ heißen in jedem Add-on anders, gehören aber in dieselbe Reihe. -> 'new', 'top' oder ''"""
    if not is_list_folder(label):
        return ''
    return next((name for name, words in _SHELVES if words.search(clean(label))), '')


def genre_name(name):
    """„Comedy“ und „Komödie“ sind dasselbe Genre."""
    return _GENRES.get(norm(name), name)


def is_next(label):
    return bool(_NEXT.match(clean(label)))


def is_navigation(label):
    text = clean(label)
    return bool(_NEXT.match(text) or _BACK.match(text))


def is_menu_entry(label):
    return bool(_MENU.match(clean(label))) or is_search(label)


def is_menu_entry_strict(item):
    """Menüpunkte wie 'Suche' aussortieren, aber keine Filme, die zufällig so anfangen."""
    label = clean(item.get('label', ''))
    has_info = item.get('year') or item.get('plot') or _YEAR.search(label)
    return not has_info and (len(label.split()) <= 2 and is_menu_entry(label) or is_search(label))


def is_list_folder(label):
    """„Neue Serien“ oder „Top 100“, aber nicht „New Girl“: Jedes Wort muss zu einer Liste passen."""
    words = re.findall(r'\w+', clean(label))
    return bool(_LISTS.search(' '.join(words))) and all(_LIST_WORD.match(w) for w in words)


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


def _year(item):
    return (item.get('year') or 0) >= 1880 or _YEAR.search(clean(item.get('label', '')))  # Kodi meldet 1601 für „unbekannt“


def _is_title(item):
    """Sicher ein Film oder eine Serie, egal wie der Name klingt."""
    return bool(item.get('filetype') == 'file' or _year(item) or item.get('type') in ('movie', 'tvshow', 'season', 'episode'))


def looks_like_menu(items):
    """True, wenn ein Ordner eher Unterordner (Neu, Beliebt, Genres …) als Titel enthält."""
    items = [i for i in items if not is_navigation(i.get('label', ''))]
    hits = sure = 0
    for i in items:
        label = clean(i.get('label', ''))
        if _is_title(i):
            continue
        if is_menu_entry(label) or index_kind(label):
            sure += 1
        elif i.get('plot') or not ((is_list_folder(label) and len(label.split()) <= 4) or guess_area(label)):
            continue
        hits += 1
    return bool(items) and (hits * 2 >= len(items) or (sure > 1 and not any(_is_title(i) for i in items)))


def index_kind(label):
    """Ordner, deren Einträge immer weitere Ordner sind (Genre -> Drama), sonst ''."""
    text = clean(label)
    return next((kind for kind, words in _INDEX if words.match(text)), '')


def split_folder(items, kind=''):
    """Trennt den Inhalt eines Ordners in (Unterordner, Titel). kind: index_kind des Ordners selbst."""
    items = [i for i in items if not is_navigation(i.get('label', ''))]
    if kind == 'letters' and any(len(clean(i.get('label', ''))) > 5 for i in items):
        kind = ''  # „A-Z“ listet manchmal gleich die Titel auf
    if not kind and not looks_like_menu(items):
        return [], [i for i in items if not is_menu_entry_strict(i)]
    folders, titles = [], []
    for i in items:
        if _is_title(i):
            titles.append(i)
        elif not _SKIP.match(clean(i.get('label', ''))) and not is_search(i.get('label', '')):
            folders.append(i)
    return folders, titles


def is_show_content(items):
    """Nur Staffeln oder Folgen: Der Ordner darüber war kein Menü, sondern eine Serie."""
    items = [i for i in items if not is_navigation(i.get('label', ''))]
    return bool(items) and all(i.get('type') in ('season', 'episode') or _SEASON.match(clean(i.get('label', ''))) for i in items)


def sub_area(area, label):
    """Bereich eines Unterordners: „Serien“ in einem Ordner, der als Filme gewählt wurde, bleibt Serien."""
    guess = guess_area(label)
    if area.startswith('anime') and guess in ('movies', 'series'):
        return 'anime_' + guess
    return guess or area


def area_for(area, item):
    """Ordner enthalten oft beides: nach dem Medientyp trennen, wenn er bekannt ist."""
    if area == 'movies' and item.get('filetype') == 'directory' and item.get('type') in ('tvshow', 'season'):
        return 'series'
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
                entry.update(area=area, src=[], shelf={})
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
            for shelf_, place in row.get('shelf', {}).items():
                entry['shelf'][shelf_] = min(place, entry['shelf'].get(shelf_, place))
            if not any(s['path'] == row['path'] for s in entry['src']):
                entry['src'].append({'name': source['name'], 'path': row['path'], 'dir': row['dir'],
                                     'quality': row['quality'], 'lang': row['lang']})
    for entry in order:
        entry['key'] = make_key(area, entry['title'], entry['year'])
    return order
