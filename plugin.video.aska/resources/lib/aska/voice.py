"""Versteht gesprochene Sätze wie „Spiel Signal 9, Staffel 2 Folge 3“ oder „5 Minuten vor“."""
import difflib
import re

from . import titles as T

NUMBERS = {w: n for n, words in enumerate((
    'null', 'ein eins eine einen erste ersten', 'zwei zwo zweite zweiten', 'drei dritte dritten', 'vier vierte vierten', 'fünf fünfte fünften',
    'sechs sechste sechsten', 'sieben siebte siebten', 'acht achte achten', 'neun neunte neunten', 'zehn zehnte zehnten', 'elf elfte elften',
    'zwölf zwölfte zwölften', 'dreizehn', 'vierzehn', 'fünfzehn', 'sechzehn', 'siebzehn', 'achtzehn', 'neunzehn', 'zwanzig')) for w in words.split()}
NUMBERS.update(dreißig=30, vierzig=40, fünfzig=50, sechzig=60, halbe=30)
_N = r'(\d+|%s)' % '|'.join(sorted(NUMBERS, key=len, reverse=True))
_POLITE = re.compile(r'^(?:(?:hey|hallo|ok|okay)\s+)?(?:(?:siri|aska|kodi)\s+)?(?:bitte\s+)?(?:kannst du\s+|könntest du\s+)?(?:bitte\s+|mal\s+|mir\s+)*')
_WHERE = re.compile(r'\s+(?:(?:in|auf|mit|über|bei)\s+(?:kodi|aska)|(?:auf|am|im)\s+(?:dem\s+|meinem\s+|den\s+)?(?:fernseher|fernsehen|tv|shield)|bitte|mal)(?=\s|$)')
_VERB = re.compile(r'^(?:spiele?|starte|öffne|zeige?|schaue?|gucke?|mache?|schalte|lasse?|suche?|ich (?:will|möchte|würde gerne?|mag))\s+(?:(?:bitte|mal|mir|jetzt)\s+)*')
_END = re.compile(r'\s+(?:an|ab|weiter|abspielen|spielen|starten|öffnen|weiterschauen|weitergucken|schauen|gucken|sehen|anschauen|ansehen|anmachen|fortsetzen|laufen)$')
_KIND = re.compile(r'^(?:den|die|das|der|einen|eine|von)?\s*(film|serie|anime)\s+(?=\S)')
_CARDINAL = r'(\d+|%s)' % '|'.join(sorted((w for w in NUMBERS if not re.search('ten?$', w)), key=len, reverse=True))   # „Staffel zwei“, aber nicht „Staffel dritte Folge“
_SEASON = [re.compile(p) for p in (r'\b(?:staffel|season)\s+%s\b' % _CARDINAL, r'\b%s\s+(?:staffel|season)\b' % _N)]
_EPISODE = [re.compile(p) for p in (r'\b(?:folge|episode)\s+%s\b' % _CARDINAL, r'\b%s\s+(?:folge|episode)\b' % _N)]
_JUMP = re.compile(r'^(?:(?:spule?|springe?|geh)\s+)?(?:um\s+)?(?:%s\s+)?(sekunden?|minuten?)\s+(vor|vorwärts|weiter|zurück|rückwärts)(?:spulen)?$' % _N)
SIMPLE = (
    (r'pause|pausieren|pausiere|anhalten|halt|halte an|mach pause|kurz anhalten', 'pause'),
    (r'weiter|weiterspielen|spiel weiter|play|abspielen|fortsetzen|mach weiter|pause beenden', 'go'),
    (r'weiterschauen|weitergucken|schau weiter|letzte (?:serie|folge)|(?:letzten )?film weiter', 'last'),
    (r'(?:die )?nächste(?: folge| episode)?|folge weiter|eine folge weiter', 'next'),
    (r'(?:das )?intro(?: überspringen| weg)?|überspringe?(?: das)? intro|vorspann überspringen', 'intro'),
    (r'lauter|mach(?:e)? lauter', 'louder'), (r'leiser|mach(?:e)? leiser', 'softer'),
    (r'stopp|stop|stoppen|beenden|aufhören|film beenden|serie beenden', 'stop'), (r'startseite|zur startseite|home', 'home'),
    (r'(?:den )?fernseher aus|ausschalten|fernseher ausschalten|(?:schalte|mach) (?:den )?fernseher aus', 'off'))


def _value(word):
    return int(word) if word.isdigit() else NUMBERS[word]


def understand(text):
    """-> {'do': …} für einfache Befehle, sonst {'title': …, 'kind': …, 'season': …, 'episode': …, 'more': weiterschauen}"""
    text = re.sub(r'[„“”"‚‘’!?;:]|[.,](?!\d)', ' ', text.lower())
    text = re.sub(r'\s+', ' ', text).strip()
    text = _POLITE.sub('', text, 1).strip()
    for pattern, name in SIMPLE:
        if re.fullmatch(pattern, text):
            return {'do': name}
    jump = _JUMP.match(text)
    if jump:
        seconds = (_value(jump.group(1)) if jump.group(1) else 1) * (60 if jump.group(2).startswith('minute') else 1)
        return {'do': 'jump', 'by': -seconds if jump.group(3) in ('zurück', 'rückwärts') else seconds}
    text = re.sub(r'\s+', ' ', _WHERE.sub(' ', text + ' ')).strip()
    for pattern, name in SIMPLE:
        if re.fullmatch(pattern, text):
            return {'do': name}
    out = {'season': 0, 'episode': 0, 'kind': '', 'more': bool(re.search(r'\s(?:weiter|weiterschauen|weitergucken|fortsetzen)$', text))}
    spoken = _VERB.match(text)
    text = _VERB.sub('', text, 1)
    if spoken or out['more']:
        text = _END.sub('', _END.sub('', text))
    for name, patterns in (('season', _SEASON), ('episode', _EPISODE)):
        found = patterns[0].search(text) or patterns[1].search(text)
        if found and _value(found.group(1)):
            out[name] = _value(found.group(1))
            text = text[:found.start()] + ' ' + text[found.end():]
    text = re.sub(r'\s+', ' ', text).strip()
    kind = _KIND.match(text)
    if kind:
        out['kind'], text = kind.group(1), text[kind.end():]
    # was beim Herausnehmen von Staffel und Folge übrig bleibt: „… von Signal 9“, „Signal 9 die“, „mit der“
    text = re.sub(r'^(?:(?:die|der|das|den|von|vom|aus)\s+)*(?:von|vom|aus)\s+', '', text)
    if out['season'] or out['episode']:
        text = re.sub(r'(?:\s+(?:die|der|das|und|mit|ab|von|in))+$', '', text)
    return dict(out, title=text.strip())


def spellings(title):
    """Wie man den Titel schreiben könnte: Zahlen als Wort oder Ziffer, mit und ohne Artikel"""
    words = title.split()
    out = [title, ' '.join(str(NUMBERS[w]) if w in NUMBERS and not w.startswith('ein') else w for w in words)]
    out += [' '.join(o.split()[1:]) for o in out if len(o.split()) > 1 and o.split()[0] in ('die', 'der', 'das', 'den', 'the')]
    return list(dict.fromkeys(n for n in map(T.norm, out) if n))


def closeness(title, norms):
    """0 bis 1: wie gut passt ein Titel zum Gesagten? norms: aus spellings"""
    own = T.norm(title)
    best = 0
    for said in norms:
        value = difflib.SequenceMatcher(None, said, own, autojunk=False).ratio()
        if own.startswith(said) and len(said) > 3:
            value = max(value, .8 + .19 * len(said) / len(own))
        best = max(best, value)
    return best


def _grams(text):
    return {text[n:n + 3] for n in range(len(text) - 2)} or {text}


def similar(norms, rows, limit=20):
    """Sucht ohne genauen Treffer nach ähnlich klingenden Titeln. rows: (Schlüssel, Name). -> Schlüssel"""
    wanted = [_grams(n) for n in norms]
    rated = []
    for key, name in rows:
        own = _grams(name)
        shared = max(len(w & own) / max(len(w), len(own)) for w in wanted)
        if shared > .2:
            rated.append((shared, key))
    return [key for _, key in sorted(rated, reverse=True)[:limit]]
