"""Liest die Ordner aller Quellen Seite für Seite in die Datenbank.

Es gibt keine feste Grenze: Gelesen wird alles, was ein Add-on anbietet, auch wenn das Stunden dauert. Die Reihenfolge
sorgt dafür, dass „Neu“, „Beliebt“ und die ersten Seiten jeder Liste zuerst da sind. Während der Wiedergabe ist Pause,
und wenn gerade jemand Aska bedient, geht es langsamer. Nach dem Ausschalten geht es an derselben Stelle weiter."""
import collections
import json
import os
import shutil
import socket
import time

import xbmc

from . import finder, library, loader, seasons, store
from . import titles as T

VERSION = 2                # erhöhen, wenn nach einem Update alles neu gelesen werden soll
DAILY = 24 * 3600          # einmal am Tag nach Neuem sehen (nur die vorderen Seiten)
COMPLETE = 30 * 24 * 3600  # einmal im Monat alles durchgehen, damit Verschwundenes verschwindet
DEPTH = 5                  # Ordner in Ordnern
SHOW_EVERY = 15            # Sekunden zwischen Zwischenständen auf der Startseite
SPACE = 300 * 1024 * 1024  # so viel Speicher bleibt auf dem Gerät frei
WAITS = (20, 60, 180, 600, 1800, 3600)   # Sekunden bis zum nächsten Versuch, wenn ein Ordner nicht antwortet
MANY = 8                   # fallen so viele Ordner einer Quelle nacheinander aus, ist sie einen Tag lang nicht dran
GAP = 3 * 24 * 3600        # fehlt am Ende trotzdem etwas, in drei Tagen alles noch einmal lesen
LATER = 10 ** 6            # Ränge darüber sind Uhrzeiten: vorher nicht wieder versuchen
CHECKS = 60                # so viele Filme, die wie eine Serie heißen, werden je Lauf geprüft
OLD = 'alt'                # Titel aus Versionen vor 0.2.0, bis die Quellen einmal gelesen sind


def online():
    """Kommt das Gerät ins Internet? Fragt bekannte Namensserver, ohne etwas zu senden."""
    for address in (('1.1.1.1', 443), ('8.8.8.8', 53), ('9.9.9.9', 53)):
        try:
            socket.create_connection(address, 4).close()
            return True
        except OSError:
            pass
    return False


class Crawler:
    def __init__(self, stop):
        self.stop, self.db = stop, library.Writer()
        self.window = loader.home()
        self.sources = {s['id']: s for s in store.sources() if s.get('on', True)}
        self.counts = {k: v['count'] for k, v in library.sources().items()}
        self.bad = {url for url, in self.db.run('SELECT url FROM bad')}
        self.recent, self.kinds = collections.OrderedDict(), self.db.kinds()
        self.off = {name[4:]: json.loads(value) for name, value in self.db.run("SELECT name, value FROM m WHERE name LIKE 'off.%'")}
        self.misses = {source: MANY - 3 for source in self.off}   # wer schon einmal ausfiel, bekommt weniger Versuche
        self.shown, self.shown_at, self.folders = sum(a['count'] for a in library.info().values()), time.time(), 0

    # Was ist zu tun? ---------------------------------------------------------------------
    def begin(self, source, full):
        run = self.db.one('SELECT run FROM p WHERE source = ?', (source['id'],), 0) + 1
        last = self.db.one('SELECT lastfull FROM p WHERE source = ?', (source['id'],))
        for table in ('q', 'v'):
            self.db.run('DELETE FROM %s WHERE source = ?' % table, (source['id'],))
        self.db.run('INSERT OR REPLACE INTO p VALUES (?,?,?,?,NULL,?,0)', (source['id'], run, int(full), time.time(), last))
        label = T.clean(source.get('label', '')).split(': ')[-1]
        self.push(source['id'], 0, path=source['path'], area=source['area'], kind=T.index_kind(label), shelf=T.shelf(label))

    def push(self, source, rank, **job):
        self.db.run('INSERT INTO q (rank, source, job) VALUES (?,?,?)', (rank, source, json.dumps(job, ensure_ascii=False)))

    def plan(self, everything):
        self.migrate()
        changed = False
        known = {row[0]: row[1:] for row in self.db.run('SELECT source, done, lastfull, failed FROM p').fetchall()}
        for source in set(known) | {s for s, in self.db.run('SELECT DISTINCT source FROM src').fetchall()}:
            if source not in self.sources and source != OLD:
                self.db.forget(source)
                self.db.run('DELETE FROM m WHERE name = ?', ('sig.' + source,))
                known.pop(source, None)
                changed = True
        for source in self.sources.values():
            key, sig = 'sig.' + source['id'], json.dumps([source['path'], source['area'], VERSION])
            old = self.db.one('SELECT value FROM m WHERE name = ?', (key,))
            if old and json.loads(old)[:2] != json.loads(sig)[:2]:
                self.db.forget(source['id'])
                known.pop(source['id'], None)
                changed = True
            done, last, failed = known.get(source['id'], (None, None, 0))
            if source['id'] not in known or old != sig or everything:
                self.begin(source, True)
            elif done and not 0 <= time.time() - done < (3600 if failed else DAILY):
                self.begin(source, not last or time.time() - last > COMPLETE)
            self.db.run('INSERT OR REPLACE INTO m VALUES (?,?)', (key, sig))
        self.db.save()
        if changed:
            self.show()

    def migrate(self):
        """Übernimmt die Listen aus Versionen vor 0.2.0, damit die Startseite nach dem Update nicht leer ist."""
        for area in T.AREAS:
            path = os.path.join(store.PATH, 'titles_%s.json' % area)
            if os.path.isfile(path):
                for place, entry in enumerate(store.read('titles_' + area, [])):
                    for own in entry['src']:
                        self.db.add(area, dict(entry, path=own['path'], dir=own['dir'], quality=own['quality'], lang=own['lang']), OLD, own['name'], 1, place)
                self.db.save()
                os.remove(path)
                self.show()

    # Lesen -------------------------------------------------------------------------------
    def run(self, everything=False):
        """-> True, wenn alles gelesen ist"""
        try:
            self.plan(everything)
            if self.db.one('SELECT 1 FROM q LIMIT 1'):
                self.window.setProperty('aska.loading', '1')
                self.window.clearProperty('aska.note')
            self.moved()
            finder.discover()
            while not self.stop():
                rest = [source for source, until in self.off.items() if 0 < until - time.time() <= DAILY]
                row = self.db.run('SELECT n, rank, source, job FROM q WHERE source NOT IN (%s) ORDER BY rank, n LIMIT 1' % ','.join('?' * len(rest)), rest).fetchone()
                if not row:
                    break
                n, rank, source, job = row
                if rank > LATER and 0 < rank - time.time() <= WAITS[-1]:   # nur noch Ordner, die gerade nicht antworten
                    self.hold('Ein Add-on antwortet gerade nicht. Aska versucht es weiter.', min(5, rank - time.time()))
                    continue
                if not self.pause():
                    break
                self.window.clearProperty('aska.note')
                if source in self.sources:
                    started = time.time()
                    self.read(self.sources[source], rank, json.loads(job))
                    took = time.time() - started
                else:
                    took = 0
                self.db.run('DELETE FROM q WHERE n = ?', (n,))
                self.finish(source)
                self.db.save(3)
                self.report(source)
                self.breathe(took)
            self.sort_out()
            return not self.stop()
        finally:
            self.db.save()
            self.window.clearProperty('aska.loading')
            self.window.clearProperty('aska.progress')
            if self.shown != self.total():
                self.show()
            self.db.close()

    def hold(self, note, seconds):
        """Wartet kurz und sagt in den Einstellungen, warum."""
        self.db.save()
        if self.shown != self.total():   # wer wartet, soll wenigstens sehen, was schon da ist
            self.show()
        self.window.setProperty('aska.note', note)
        until = time.time() + seconds
        while time.time() < until and not self.stop():
            xbmc.sleep(250)

    def content(self, path, needed):
        """Wie loader.parts. Fehlt der Inhalt nur, weil das Internet weg ist, wartet Aska und versucht es dann noch einmal."""
        while True:
            pieces = loader.parts(path)
            first = next(pieces, None)
            if first or self.stop() or online():
                break
            loader.log('Kein Internet, Einlesen wartet')
            while not self.stop() and not online():
                self.hold('Kein Internet. Aska liest weiter, sobald es wieder da ist.', 10)
            if self.stop():
                break
            self.window.clearProperty('aska.note')
        yield None if needed and not first else first   # eine leere Seite nach „Weiter“ ist auch ein Fehler
        yield from pieces

    def pause(self):
        """Während ein Video läuft, wird nicht gelesen."""
        while xbmc.getCondVisibility('Player.HasVideo'):
            self.db.save()
            if self.stop():
                return False
            xbmc.sleep(1000)
        self.folders += 1
        if self.folders % 40 == 1 and shutil.disk_usage(library.PATH).free < SPACE:
            loader.log('Speicher fast voll, Einlesen beendet')
            self.window.setProperty('aska.note', 'Der Speicher des Geräts ist fast voll. Aska liest keine weiteren Titel ein.')
            for table in ('q', 'v'):
                self.db.run('DELETE FROM ' + table)
            self.db.run('UPDATE p SET done = ? WHERE done IS NULL', (time.time(),))
            return False
        return True

    def breathe(self, took):
        """Lässt dem Gerät Luft. Am Anfang zügig, damit bald etwas zu sehen ist; später rücksichtsvoll, wenn jemand davorsitzt."""
        calm = xbmc.getGlobalIdleTime() > 60 or self.total() < 1500
        wait = .1 if calm else min(3, max(.4, took))
        while wait > 0 and not self.stop():
            xbmc.sleep(int(min(wait, .25) * 1000))
            wait -= .25

    def read(self, source, rank, job):
        path, area, kind = job['path'], job['area'], job.get('kind', '')
        genre, page, level, shelf = job.get('genre', ''), job.get('page', 1), job.get('level', 0), job.get('shelf', '')
        code = library._hash(source['id'], path, '' if page > 1 else area)
        if self.db.one('SELECT 1 FROM v WHERE hash = ?', (code,)):
            return
        run, full = self.db.run('SELECT run, full FROM p WHERE source = ?', (source['id'],)).fetchone()
        start = not level and page == 1
        rank = job.pop('usual', rank)   # der Rang vor dem Warten
        place, fresh, following = job.get('place', 0), 0, None
        self.db.save(1)   # nicht mit offenem Schreibvorgang auf das Add-on warten
        for n, items in enumerate(self.content(path, start or page > 1)):
            if items is None:
                if self.stop():
                    return self.push(source['id'], rank, **job)
                return self.missed(source, rank, job)
            if items and not n:
                self.misses[source['id']] = 0
                if self.off.pop(source['id'], None):
                    self.db.run('DELETE FROM m WHERE name = ?', ('off.' + source['id'],))
            if start and not n:
                self.db.run('UPDATE p SET failed = 0 WHERE source = ?', (source['id'],))
            if not n and page == 1 and job.get('origin') and T.is_show_content(items):
                self.keep(source, run, [job['origin']], area, '', 0, '', 0)
                break
            folders, found = T.split_folder(items, kind)
            fresh += self.keep(source, run, found, area, genre, place + (500 if rank >= 2 else 0), shelf, place)
            place += len(found)
            following = following or next((i['file'] for i in items if i.get('filetype') == 'directory' and T.is_next(i.get('label'))
                                           and T.clean(i.get('label'))), None)
            if level < DEPTH:
                for item in folders:
                    name = T.clean(item.get('label', ''))
                    sub = T.index_kind(name)
                    # Der Ordner „Genre“ selbst ist schnell gelesen, erst seine Einträge kosten Zeit
                    step = 2 if kind == 'genre' or sub == 'genre' else 3 if kind or sub else 1
                    origin = {k: item[k] for k in item if k not in ('cast', 'streamdetails')}
                    self.push(source['id'], step, path=item['file'], area=area if kind else T.sub_area(area, name), kind=sub, level=level + 1,
                              genre=T.genre_name(name) if kind == 'genre' else genre, shelf=T.shelf(name) or shelf, origin=origin)
            self.db.save()
            if self.stop():   # mitten in einem riesigen Ordner: beim nächsten Mal noch einmal
                self.push(source['id'], rank, **job)
                return
        self.db.run('INSERT OR IGNORE INTO v VALUES (?,?)', (code, source['id']))   # erst jetzt: Wer unterbrochen wird, liest den Ordner noch einmal
        stale = 0 if fresh else job.get('stale', 0) + 1
        # Kommt seitenlang nichts Neues, ist die Liste schon bekannt oder dreht sich im Kreis
        if following and stale < (5 if full else 3 if shelf else 2):
            # Spätere Seiten hinten anstellen: So kommen alle Listen und Add-ons reihum dran
            self.push(source['id'], max(rank, 1) + .5 + min(page, 400) / 1000.0, **dict(job, path=following, page=page + 1, place=place, stale=stale, origin=None, tries=0))

    def missed(self, source, rank, job):
        """Ordner antwortet nicht: später noch einmal versuchen, mit immer längeren Pausen."""
        tries, start = job.get('tries', 0), not job.get('level', 0) and job.get('page', 1) == 1
        if start:
            self.db.run('UPDATE p SET failed = 1 WHERE source = ?', (source['id'],))
        if not tries:
            self.misses[source['id']] = self.misses.get(source['id'], 0) + 1
            if self.misses[source['id']] >= MANY:
                self.off[source['id']], self.misses[source['id']] = time.time() + DAILY, MANY - 3
                self.db.run('INSERT OR REPLACE INTO m VALUES (?,?)', ('off.' + source['id'], json.dumps(self.off[source['id']])))
                loader.log('%s / %s antwortet nicht, morgen neuer Versuch' % (source['name'], source.get('label')))
                return self.push(source['id'], rank, **job)
        if tries < len(WAITS):
            self.push(source['id'], int(time.time()) + WAITS[tries], **dict(job, tries=tries + 1, usual=rank))
        elif not start:
            self.db.run('UPDATE p SET full = 2 WHERE source = ? AND full = 1', (source['id'],))  # Lücke: nichts löschen
        loader.log('%s, Seite %d antwortet nicht, Versuch %d' % (source['name'], job.get('page', 1), tries + 1))

    def keep(self, source, run, items, area, genre, place, shelf, shelf_place):
        rows = [(T.area_for(area, item), loader.to_row(item)) for item in items]
        for _, row in rows:
            for url in set(row['art'].values()):
                used = self.recent.setdefault(url, set())
                self.recent.move_to_end(url)
                used.add(T.norm(row['title']))
                # Dasselbe Bild bei vielen Titeln ist ein Platzhalter oder das Logo des Add-ons, kein Cover
                if len(used) == 4 and url not in self.bad:
                    self.bad.add(url)
                    self.db.run('INSERT OR IGNORE INTO bad VALUES (?)', (url,))
        while len(self.recent) > 8000:
            self.recent.popitem(last=False)
        fresh = 0
        full = self.db.one('SELECT full FROM p WHERE source = ?', (source['id'],), 1)
        for n, (kind, row) in enumerate(rows):
            row['art'] = {k: v for k, v in row['art'].items() if v not in self.bad}
            if genre and not row['genre']:
                row.update(genre=[genre], tagged=True)
            if area != 'anime_series' and row['dir']:
                real = self.kinds.get(row['path'], library.FILM)
                if real:
                    kind = 'anime_series' if real == library.ANIME else area.replace('movies', 'series')
                if kind != area:   # eine Serie zwischen den Filmen oder ein Anime zwischen den Serien
                    self.counts[source['id']] = self.counts.get(source['id'], 0) - self.db.leave(source['id'], area, row['path'])
                    kind = self.db.place_for(row['title'], row['year']) if kind == 'series' else kind
            new, first, gained = self.db.add(kind, row, source['id'], source['name'], run, place + n, shelf, shelf_place + n)
            self.counts[source['id']] = self.counts.get(source['id'], 0) + new
            fresh += bool(new or gained or full and first)
            if n % 100 == 99:
                xbmc.sleep(5)
        return fresh

    def moved(self):
        """Beim Öffnen hat sich gezeigt, dass ein „Film“ eine Serie ist."""
        paths = store.read('moves', [])
        for path in paths:
            self.found(path, library.SHOW, self.db.where(path))
        if paths:
            store.write('moves', [])
            self.db.save()
            self.show()

    def found(self, path, real, places, into=None):
        self.db.note(path, real)
        self.kinds[path] = real
        for pos in places if real in (library.SHOW, library.ANIME) else []:
            self.db.shift(pos, path, into)

    def sort_out(self):
        """Dasselbe nur einmal zeigen: Serien, die bei den Filmen stehen, und Anime, die auch bei den Serien stehen."""
        moved = 0
        for pos, path in self.db.films_like_shows()[:CHECKS]:
            rows = self.peek(path)
            if self.stop():
                break
            if rows:   # keine Antwort: beim nächsten Mal. Mit Staffeln oder Folgen darin ist es kein Film
                show = T.is_show_content(rows)
                self.found(path, library.SHOW if show else library.FILM, [pos])
                moved += show
        twins = sorted(self.db.twins(), key=lambda t: not t[3])
        sure = sum(t[3] for t in twins)
        for pos, path, into, clear in twins[:sure + CHECKS]:
            if self.stop():
                break
            if not clear:   # Fehlt der Anfang, ist es derselbe Anime. Sonst lieber lassen: Es kann eine Neuverfilmung sein
                rows = self.peek(path)
                clear = bool(rows) and seasons.starts_late(rows)
                if rows and not clear:
                    self.found(path, library.OWN, [])
            if clear:
                self.found(path, library.ANIME, [pos], into)
                moved += 1
        self.db.save()
        if moved:
            loader.log('%d Titel umsortiert' % moved)
            self.show()

    def peek(self, path):
        self.db.save()   # nicht mit offenem Schreibvorgang auf das Add-on warten
        if self.stop() or not self.pause():
            return None
        started = time.time()
        rows = loader.folder(path)
        self.breathe(time.time() - started)
        return rows

    def finish(self, source):
        """Letzter Ordner einer Quelle gelesen?"""
        if self.db.one('SELECT 1 FROM q WHERE source = ? LIMIT 1', (source,)):
            return
        row = self.db.run('SELECT run, full, failed, begun FROM p WHERE source = ?', (source,)).fetchone()
        if not row:
            return
        run, full, failed, begun = row
        gone = 0
        if not failed:
            if full == 1:
                gone = self.db.forget(source, run)
            self.db.run('DELETE FROM s WHERE source = ? AND run < ?', (source, run))
        self.db.run('DELETE FROM v WHERE source = ?', (source,))
        self.db.run('UPDATE p SET done = ?, lastfull = CASE WHEN ? THEN ? ELSE lastfull END WHERE source = ?',
                    (time.time(), int(bool(full and not failed)), time.time() - (COMPLETE - GAP if full == 2 else 0), source))
        self.counts[source] = self.db.one('SELECT COUNT(*) FROM src WHERE source = ?', (source,), 0)
        name = self.sources.get(source, {})
        loader.log('%s / %s: %s Titel in %.0f s, %d entfallen' % (name.get('name'), name.get('label'), 'keine Antwort,' if failed else self.counts[source],
                                                                  time.time() - begun, gone))
        if not self.db.one('SELECT 1 FROM p WHERE done IS NULL LIMIT 1') and not self.db.one('SELECT 1 FROM p WHERE failed = 1 LIMIT 1'):
            self.db.forget(OLD)
            self.counts.pop(OLD, None)
        self.db.save()
        self.show()

    # Anzeigen ----------------------------------------------------------------------------
    def total(self):
        return sum(self.counts.values())

    def report(self, source):
        name = self.sources.get(source, {}).get('name', '')
        self.window.setProperty('aska.progress', '%s: %s Titel' % (name, '{:,}'.format(self.counts.get(source, 0)).replace(',', '.')))
        # Jeder Zwischenstand lädt die Reihen neu: der nächste erst, wenn es spürbar mehr ist
        late = time.time() - self.shown_at
        if late > SHOW_EVERY and self.total() > (1.6 * self.shown if late < 1800 else 1.05 * self.shown):
            self.show()

    def show(self):
        self.db.summary()
        self.shown, self.shown_at = self.total(), time.time()
        loader.publish()
