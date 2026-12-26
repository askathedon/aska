"""Alle Titel in einer kleinen Datenbank. Eine Reihe holt nur, was sie zeigt, egal ob es 500 oder 500.000 Titel gibt.

Geschrieben wird laufend beim Einlesen, Seite für Seite. Auch was noch zu lesen ist, steht hier: Wird das Gerät
ausgeschaltet, geht es beim nächsten Mal an derselben Stelle weiter."""
import hashlib
import json
import os
import sqlite3
import time
import zlib

from . import titles as T

PATH = ''          # setzt store
NAME = 'library.db'
PLOT = 600         # längere Beschreibungen kürzen, sonst wird die Datei bei sehr vielen Titeln zu groß
HEAD = 1000        # nur vorne in einer Liste wird die Reihenfolge nachgeführt
INDEX = {area: n for n, area in enumerate(T.AREAS)}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS t (pos INTEGER PRIMARY KEY, area INT, key TEXT, norm TEXT, letter TEXT, year INT, rating REAL, place INT);
CREATE INDEX IF NOT EXISTS tk ON t (key);
CREATE INDEX IF NOT EXISTS tl ON t (area, letter, norm);
CREATE INDEX IF NOT EXISTS tn ON t (area, norm);
CREATE INDEX IF NOT EXISTS tr ON t (area, rating DESC, place);
CREATE INDEX IF NOT EXISTS tp ON t (area, place);
CREATE TABLE IF NOT EXISTS d (pos INTEGER PRIMARY KEY, data BLOB);
CREATE TABLE IF NOT EXISTS w (area INT, word TEXT, pos INT, PRIMARY KEY (area, word, pos)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS g (area INT, gid TEXT, place INT, pos INT, letter TEXT, PRIMARY KEY (area, gid, place, pos)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS gl ON g (area, gid, letter);
CREATE INDEX IF NOT EXISTS gp ON g (pos);
CREATE TABLE IF NOT EXISTS s (area INT, shelf TEXT, place INT, pos INT, source TEXT, run INT, PRIMARY KEY (area, shelf, place, source, pos)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS src (hash INTEGER PRIMARY KEY, source TEXT, pos INT, run INT);
CREATE INDEX IF NOT EXISTS ss ON src (source, run);
CREATE TABLE IF NOT EXISTS q (n INTEGER PRIMARY KEY AUTOINCREMENT, rank REAL, source TEXT, job TEXT);
CREATE INDEX IF NOT EXISTS qr ON q (rank, n);
CREATE TABLE IF NOT EXISTS v (hash INTEGER PRIMARY KEY, source TEXT);
CREATE TABLE IF NOT EXISTS p (source TEXT PRIMARY KEY, run INT, full INT, begun REAL, done REAL, lastfull REAL, failed INT);
CREATE TABLE IF NOT EXISTS bad (url TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS m (name TEXT PRIMARY KEY, value TEXT);
'''


def _file():
    return os.path.join(PATH, NAME)


def letter(name):
    return name[0].upper() if name[:1].isascii() and name[:1].isalpha() else '#'


def _code(area):
    return INDEX.get(area, -1)   # gleich nach dem Start fragt der Skin kurz ohne Bereich


def _hash(*parts):
    return int.from_bytes(hashlib.blake2b('\n'.join(parts).encode('utf-8', 'replace'), digest_size=8).digest(), 'big', signed=True)


def _pack(entry):
    return zlib.compress(json.dumps(entry, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 6)


def _unpack(data):
    return json.loads(zlib.decompress(data).decode('utf-8'))


# Lesen --------------------------------------------------------------------------------------
def ask(query, values=()):
    if not os.path.isfile(_file()):
        return []
    base = sqlite3.connect(_file(), timeout=10)
    try:
        return base.execute(query, values).fetchall()
    except sqlite3.DatabaseError:
        return []
    finally:
        base.close()


def _entries(rows):
    return [_unpack(data) for data, in rows]


def _meta(name, default):
    rows = ask('SELECT value FROM m WHERE name = ?', (name,))
    return json.loads(rows[0][0]) if rows else default


def count(area):
    return _meta('info', {}).get(area, {}).get('count', 0)


def info():
    """Anzahl, Genres und Buchstaben je Bereich, beim Einlesen vorausberechnet."""
    return _meta('info', {})


def title(area, key):
    return next(iter(_entries(ask('SELECT d.data FROM t JOIN d ON d.pos = t.pos WHERE t.key = ? LIMIT 1', (key,)))), None)


def page(area, genre='', letter='', order='pos', limit=60, skip=0):
    """order: pos (wie geliefert), top (beste zuerst), name, random (jeden Tag anders)"""
    a, by_genre = _code(area), genre and genre != 'all'
    if order == 'pos' and by_genre and not letter:
        inner, values = 'SELECT pos FROM g WHERE area = ? AND gid = ? ORDER BY place, pos LIMIT ? OFFSET ?', [a, genre, limit, skip]
    elif order == 'random':
        last = (ask('SELECT MAX(pos) FROM t') or [(0,)])[0][0] or 0
        start = (time.time() // 86400 * 7919) % (last or 1) * .8
        inner, values = 'SELECT pos FROM t WHERE pos >= ? AND +area = ? ORDER BY pos LIMIT ? OFFSET ?', [start, a, limit, skip]
    else:
        where, values = ['t.area = ?'], [a]
        if letter:
            where.append('t.letter = ?')
            values.append(letter)
        source = 't'
        if by_genre:
            source = 'g JOIN t ON t.pos = g.pos'
            where = ['g.area = ?', 'g.gid = ?'] + (['g.letter = ?'] if letter else [])
            values = [a, genre] + ([letter] if letter else [])
        by = {'pos': 't.place, t.pos', 'top': 't.rating DESC, t.place', 'name': 't.norm'}[order]
        inner = 'SELECT t.pos FROM %s WHERE %s ORDER BY %s LIMIT ? OFFSET ?' % (source, ' AND '.join(where), by)
        values += [limit, skip]
    return _entries(ask('SELECT d.data FROM (%s) o JOIN d ON d.pos = o.pos' % inner, values))


def shelf(area, name, genre='', limit=60):
    """Was die Add-ons selbst unter „Neu“ oder „Top“ führen, reihum gemischt: erst alle ersten Plätze, dann alle zweiten …"""
    test, values = '', [_code(area), name]
    if genre and genre != 'all':
        test = ' AND EXISTS (SELECT 1 FROM g WHERE g.pos = s.pos AND g.gid = ?)'
        values.append(genre)
    rows = ask('SELECT s.pos, d.data FROM s JOIN d ON d.pos = s.pos WHERE s.area = ? AND s.shelf = ?%s ORDER BY s.place, s.source LIMIT ?' % test, values + [limit * 2])
    found = {}
    for pos, data in rows:
        found.setdefault(pos, data)
    return [_unpack(data) for data in list(found.values())[:limit]]


def genres(area, limit=12, least=3):
    return [(gid, name) for gid, name, n in info().get(area, {}).get('genres', []) if n >= least][:limit]


def letters(area, genre=''):
    """-> [(Buchstabe, Anzahl)]"""
    if genre and genre != 'all':
        return ask('SELECT letter, COUNT(*) FROM g WHERE area = ? AND gid = ? GROUP BY letter ORDER BY letter', (_code(area), genre))
    return [tuple(row) for row in info().get(area, {}).get('letters', [])]


def similar(area, gids, key, limit):
    score = {}
    for gid in gids:
        for pos, rating in ask('SELECT g.pos, t.rating FROM (SELECT pos FROM g WHERE area = ? AND gid = ? ORDER BY place, pos LIMIT 300) g JOIN t ON t.pos = g.pos WHERE t.key != ?', (_code(area), gid, key)):
            score[pos] = score.get(pos, rating / 20.0) + 1
    best = sorted(score, key=lambda pos: (-score[pos], pos))[:limit]
    return [e for pos in best for e in _entries(ask('SELECT data FROM d WHERE pos = ?', (pos,)))]


def search(area, query, limit, deep=False):
    """Treffer am Titelanfang zuerst, dann an jedem Wortanfang. deep sucht auch mitten im Wort, das dauert bei sehr vielen Titeln."""
    a, end, found = _code(area), query + '\U0010ffff', {}
    tries = [('SELECT pos FROM t WHERE area = ? AND norm >= ? AND norm < ? ORDER BY norm LIMIT ?', (a, query, end, limit)),
             ('SELECT pos FROM w WHERE area = ? AND word >= ? AND word < ? ORDER BY word LIMIT ?', (a, query, end, limit))]
    if len(query) > 2 and (deep or count(area) < 30000):
        tries.append(('SELECT pos FROM t WHERE area = ? AND norm LIKE ? LIMIT ?', (a, '%' + query + '%', limit)))
    for sql, values in tries:
        if len(found) < limit:
            for pos, in ask(sql, values):
                found.setdefault(pos)
    marks = list(found)[:limit]
    data = dict(ask('SELECT pos, data FROM d WHERE pos IN (%s)' % ','.join('?' * len(marks)), marks)) if marks else {}
    return [_unpack(data[pos]) for pos in marks if pos in data]


def names():
    """Schlüssel und vereinfachter Name von allem, für Gesprochenes"""
    return ask('SELECT key, norm FROM t')


def sources():
    """-> {Quelle: {count, busy, failed, waits}}"""
    out = {source: {'count': 0, 'busy': not done, 'failed': bool(failed)} for source, done, failed in ask('SELECT source, done, failed FROM p')}
    for source, rank in ask('SELECT source, MIN(rank) FROM q GROUP BY source'):
        if source in out:
            out[source]['waits'] = rank > 10 ** 6   # siehe LATER in crawler.py
    for source in out:
        out[source]['off'] = _meta('off.' + source, 0) > time.time()
    for source, n in ask('SELECT source, COUNT(*) FROM src GROUP BY source'):
        out.setdefault(source, {'busy': False, 'failed': False})['count'] = n
    return out


# Schreiben ----------------------------------------------------------------------------------
class Writer:
    """Nur einer schreibt: der Faden im Dienst, der die Add-ons liest."""

    def __init__(self):
        os.makedirs(PATH, exist_ok=True)
        try:
            self.open()
        except sqlite3.DatabaseError as error:
            if isinstance(error, sqlite3.OperationalError) and 'locked' in str(error):
                raise
            for end in ('', '-journal'):  # beschädigt, zum Beispiel nach einem Stromausfall: neu anfangen
                if os.path.isfile(_file() + end):
                    os.remove(_file() + end)
            self.open()
        self.saved = time.time()

    def open(self):
        self.base = sqlite3.connect(_file(), timeout=30, isolation_level=None, check_same_thread=False)
        self.base.execute('PRAGMA journal_mode=TRUNCATE')
        self.base.execute('PRAGMA synchronous=NORMAL')
        self.base.execute('PRAGMA cache_size=-12000')
        self.base.execute('PRAGMA cache_spill=OFF')   # sonst müssten Leser mitten im Schreiben warten
        self.base.executescript(SCHEMA)
        self.base.execute('SELECT COUNT(*) FROM p').fetchone()

    def run(self, sql, values=()):
        if not self.base.in_transaction:
            self.base.execute('BEGIN IMMEDIATE')
        return self.base.execute(sql, values)

    def one(self, sql, values=(), default=None):
        row = self.run(sql, values).fetchone()
        return default if row is None or row[0] is None else row[0]

    def save(self, wait=0):
        """Schreibt auf die Platte, höchstens alle 'wait' Sekunden."""
        if self.base.in_transaction and time.time() - self.saved >= wait:
            self.base.execute('COMMIT')
            self.saved = time.time()

    def close(self):
        self.save()
        self.base.close()

    # Titel
    def _find(self, area, name, year):
        """Gleicher Name und passendes Jahr. Add-ons liegen beim Jahr oft um eins auseinander."""
        group = self.run('SELECT year, pos FROM t WHERE area = ? AND norm = ?', (area, name)).fetchall()
        if not year:
            bare = [pos for y, pos in group if not y]
            return bare[0] if bare else group[0][1] if len(group) == 1 else None
        for test in (lambda y: y == year, lambda y: y and abs(y - year) == 1, lambda y: not y):
            for y, pos in group:
                if test(y):
                    return pos
        return None

    def add(self, area, row, source, name, run, place, shelf='', shelf_place=0):
        """Nimmt einen Titel auf oder ergänzt einen vorhandenen. -> (für dieses Add-on ganz neu, in diesem Lauf zum ersten Mal, neues Genre)"""
        a, code = INDEX[area], _hash(source, area, row['path'])
        known = self.run('SELECT pos, run FROM src WHERE hash = ?', (code,)).fetchone()
        norm = T.norm(row['title']) or row['title']
        pos = known[0] if known else self._find(a, norm, row['year'])
        old, gained = self.run('SELECT data FROM d WHERE pos = ?', (pos,)).fetchone() if pos else None, False
        row = dict(row, plot=row['plot'] if len(row['plot']) <= PLOT else row['plot'][:PLOT].rsplit(' ', 1)[0] + ' …')
        if old:
            entry = _unpack(old[0])
            before = json.dumps(entry, sort_keys=True)
            if entry['title'].isupper() and not row['title'].isupper() and T.norm(entry['title']) == T.norm(row['title']):
                entry['title'] = row['title']
            for k in ('year', 'plot', 'rating', 'mpaa', 'runtime', 'cast'):
                if not entry[k] and row[k]:
                    entry[k] = row[k]
            if not entry['genre'] or row.get('tagged'):   # Genre-Ordner: ein Titel kann in mehreren stehen
                entry['genre'] = list(dict.fromkeys(entry['genre'] + row['genre']))
            for k, v in row['art'].items():
                if known and entry.get('by') == source or not entry['art'].get(k):
                    entry['art'][k] = v
        else:
            entry = {k: row[k] for k in ('title', 'year', 'plot', 'genre', 'rating', 'mpaa', 'runtime', 'art', 'cast')}
            entry.update(area=area, src=[], key=T.make_key(area, row['title'], row['year']), by=source)
            before = ''
        own = next((s for s in entry['src'] if s['path'] == row['path']), None)
        if not own:
            own = {'name': name, 'path': row['path'], 'dir': row['dir'], 'quality': row['quality'], 'lang': row['lang'], 'ids': []}
            entry['src'].append(own)
        if source not in own['ids']:
            own['ids'] = own['ids'] + [source]
        first = letter(norm)
        if not old:
            pos = self.run('INSERT INTO t (area, key, norm, letter, year, rating, place) VALUES (?,?,?,?,?,?,?)',
                           (a, entry['key'], norm, first, entry['year'], entry['rating'] or 0, place)).lastrowid
            parts = [T.norm(w) for w in entry['title'].split()]
            words = {''.join(parts[n:])[:24] for n in range(1, len(parts))} - {''}
            self.base.executemany('INSERT OR IGNORE INTO w VALUES (?,?,?)', [(a, word, pos) for word in words])
        if json.dumps(entry, sort_keys=True) != before:
            self.run('INSERT OR REPLACE INTO d VALUES (?,?)', (pos, _pack(entry)))
            if old:
                self.run('UPDATE t SET year = ?, rating = ? WHERE pos = ?', (entry['year'], entry['rating'] or 0, pos))
            have = {gid for gid, in self.run('SELECT gid FROM g WHERE pos = ?', (pos,))}
            for genre in entry['genre']:
                gid = T.slug(genre)
                if gid and gid not in have:
                    have.add(gid)
                    gained = bool(row.get('tagged'))
                    self.run('INSERT OR IGNORE INTO g VALUES (?,?,?,?,?)', (a, gid, place, pos, first))
                    self.run('INSERT OR IGNORE INTO m VALUES (?,?)', ('genre.' + gid, json.dumps(genre)))
        if old and place < HEAD:
            self.run('UPDATE t SET place = ? WHERE pos = ? AND place != ?', (place, pos, place))
        if not known:
            self.run('INSERT INTO src VALUES (?,?,?,?)', (code, source, pos, run))
        elif known[1] != run:
            self.run('UPDATE src SET run = ? WHERE hash = ?', (run, code))
        if shelf and shelf_place < 300:
            self.run('INSERT OR REPLACE INTO s VALUES (?,?,?,?,?,?)', (a, shelf, shelf_place, pos, source, run))
        return not known, not known or known[1] != run, gained

    def forget(self, source, before=None):
        """Entfernt, was eine Quelle nicht mehr liefert (seit Lauf 'before'), oder die ganze Quelle."""
        test, values = ('source = ? AND run < ?', (source, before)) if before else ('source = ?', (source,))
        gone = 0
        while True:
            rows = self.run('SELECT hash, pos FROM src WHERE %s LIMIT 500' % test, values).fetchall()
            for code, pos in rows:
                self.run('DELETE FROM src WHERE hash = ?', (code,))
                data = self.run('SELECT data FROM d WHERE pos = ?', (pos,)).fetchone()
                entry = _unpack(data[0]) if data else {'src': []}
                area = entry.get('area')
                for own in entry['src']:
                    if source in own['ids'] and _hash(source, area, own['path']) == code:
                        own['ids'] = [i for i in own['ids'] if i != source]
                entry['src'] = [s for s in entry['src'] if s['ids']]
                if entry['src']:
                    self.run('UPDATE d SET data = ? WHERE pos = ?', (_pack(entry), pos))
                else:
                    self.drop(pos, entry)
                gone += 1
            self.save(1)
            if len(rows) < 500:
                break
            time.sleep(.05)
        if not before:
            for table in ('s', 'q', 'v', 'p'):
                self.run('DELETE FROM %s WHERE source = ?' % table, (source,))
        return gone

    def drop(self, pos, entry):
        row = self.run('SELECT area FROM t WHERE pos = ?', (pos,)).fetchone()
        parts = [T.norm(w) for w in entry.get('title', '').split()]
        for n in range(1, len(parts)):
            if row:
                self.run('DELETE FROM w WHERE area = ? AND word = ? AND pos = ?', (row[0], ''.join(parts[n:])[:24], pos))
        for table in ('t', 'd', 'g'):
            self.run('DELETE FROM %s WHERE pos = ?' % table, (pos,))
        self.run('DELETE FROM s WHERE pos = ?', (pos,))

    def summary(self):
        """Rechnet aus, was die Startseite ständig braucht."""
        out = {}
        for area, a in INDEX.items():
            names = lambda gid: json.loads(self.one('SELECT value FROM m WHERE name = ?', ('genre.' + gid,), json.dumps(gid)))
            top = self.run('SELECT gid, COUNT(*) n FROM g WHERE area = ? GROUP BY gid ORDER BY n DESC, gid LIMIT 20', (a,)).fetchall()
            letters_ = self.run('SELECT letter, COUNT(*) FROM t WHERE area = ? GROUP BY letter ORDER BY letter', (a,)).fetchall()
            few = lambda sql: self.one('SELECT COUNT(*) FROM (%s LIMIT 5)' % sql, (a,), 0)
            out[area] = {'count': sum(n for _, n in letters_), 'letters': letters_, 'genres': [(gid, names(gid), n) for gid, n in top],
                         'rated': few('SELECT 1 FROM t WHERE area = ? AND rating > 0'),
                         'new': few("SELECT 1 FROM s WHERE area = ? AND shelf = 'new'"), 'top': few("SELECT 1 FROM s WHERE area = ? AND shelf = 'top'")}
        self.run('INSERT OR REPLACE INTO m VALUES (?,?)', ('info', json.dumps(out, ensure_ascii=False)))
        self.save()
        return out
