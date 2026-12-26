"""Prüft das Einlesen mit einem nachgemachten Kodi: Aussetzer, Internetausfall, leere Seiten. python3 tests/test_crawler.py"""
import json, os, sys, tempfile, time, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'plugin.video.aska', 'resources', 'lib'))
DIR, PROPS, CLOCK = tempfile.mkdtemp() + '/', {}, [0]


class Window:
    def __init__(self, *_): pass
    def setProperty(self, k, v): PROPS[k] = v
    def getProperty(self, k): return PROPS.get(k, '')
    def clearProperty(self, k): PROPS.pop(k, None)


def module(name, **k):
    sys.modules[name] = types.ModuleType(name); sys.modules[name].__dict__.update(k)


module('xbmc', log=lambda *a: LOG.append(a[0]), LOGINFO=1, LOGERROR=3, LOGWARNING=2, getCondVisibility=lambda c: False, getGlobalIdleTime=lambda: 999,
       sleep=lambda ms: CLOCK.__setitem__(0, CLOCK[0] + ms / 1000), executeJSONRPC=lambda t: '{}', Monitor=object, getInfoLabel=lambda x: '')
module('xbmcgui', Window=Window, DialogProgressBG=object, ListItem=object, Dialog=object, WindowXMLDialog=object, WindowXML=object)
module('xbmcvfs', translatePath=lambda p: DIR); module('xbmcaddon', Addon=object)
LOG = []
from aska import crawler, finder, library, loader, store  # noqa: E402
real = time.time
crawler.time = types.SimpleNamespace(time=lambda: real() + CLOCK[0])
finder.discover = lambda: None
PAGES = 30


class Reading(unittest.TestCase):
    def setUp(self):
        for f in os.listdir(DIR): os.remove(DIR + f)
        library.close() if hasattr(library, 'close') else None
        LOG.clear(); PROPS.clear(); CLOCK[0] = 0
        store.write('sources', [{'id': 'a', 'addon': 'x', 'name': 'X', 'path': 'p1', 'label': 'Alle Filme', 'area': 'movies', 'on': True}])
        self.online, self.reply, self.reads = lambda: True, lambda n: 'ok', []
        crawler.online = lambda: self.online()
        loader.parts = self.parts

    def parts(self, path):
        n = int(path[1:]); self.reads.append(n)
        what = self.reply(n)
        if what == 'weg': yield None; return
        if what == 'leer': yield []; return
        if n >= 100:   # Hauptordner mit vielen toten Unterordnern
            yield [{'label': 'Ordner %d' % i, 'file': 'p%d' % (200 + i), 'filetype': 'directory'} for i in range(30)] if n == 100 else None
            return
        items = [{'label': 'Film %d' % (n * 20 + i), 'title': 'Film %d' % (n * 20 + i), 'file': 'f%d' % (n * 20 + i), 'filetype': 'file', 'type': 'movie'} for i in range(20)]
        if n < PAGES: items.append({'label': 'Next page >>> (%d/%d)' % (n, PAGES), 'file': 'p%d' % (n + 1), 'filetype': 'directory'})
        yield items

    def go(self, everything=False, stop=lambda: False):
        return crawler.Crawler(stop).run(everything)

    def state(self):
        w = library.Writer()
        row = w.run('SELECT full, failed, done, lastfull FROM p').fetchone(); n = w.one('SELECT COUNT(*) FROM src'); w.close()
        return row, n

    def test_plain(self):
        self.assertTrue(self.go()); self.assertEqual(self.state()[1], PAGES * 20); self.assertEqual(len(self.reads), PAGES)

    def test_hiccup(self):
        for how in ('weg', 'leer'):
            with self.subTest(how):
                self.setUp(); self.reply = lambda n: how if n == 8 and self.reads.count(8) < 4 else 'ok'
                self.go(); self.assertEqual((self.state()[1], self.reads.count(8), self.state()[0][:2]), (PAGES * 20, 4, (1, 0)))

    def test_offline(self):
        """Internet drei Stunden weg: Es geht an derselben Stelle weiter, ohne Versuche zu verbrauchen."""
        off = lambda: 1 < CLOCK[0] < 3 * 3600
        self.online, self.reply = (lambda: not off()), lambda n: 'leer' if off() else 'ok'
        self.go(); self.assertEqual(self.state()[1], PAGES * 20); self.assertGreater(CLOCK[0], 3 * 3600); self.assertFalse(PROPS.get('aska.note'))

    def test_dead_page(self):
        """Seite 8 bleibt tot: nichts wird gelöscht, in drei Tagen neuer Versuch."""
        self.go(); self.reply = lambda n: 'weg' if n == 8 else 'ok'
        self.go(True); row, n = self.state()
        self.assertEqual((n, row[0], row[1]), (PAGES * 20, 2, 0)); self.assertEqual(self.reads.count(8), 1 + 1 + len(crawler.WAITS))
        self.assertAlmostEqual(row[2] - row[3], crawler.COMPLETE - crawler.GAP, delta=5)

    def test_dead_start(self):
        self.go(); self.reply = lambda n: 'leer'; self.go(True)
        row, n = self.state(); self.assertEqual((n, row[1]), (PAGES * 20, 1))

    def test_dead_vendor(self):
        """Viele Ordner hintereinander tot: einen Tag Pause für diesen Anbieter, die anderen laufen weiter."""
        rows = store.read('sources', []) + [{'id': 'b', 'addon': 'y', 'name': 'Y', 'path': 'p100', 'label': 'Genre', 'area': 'movies', 'on': True}]
        store.write('sources', rows)
        self.go(); dead = [n for n in self.reads if n >= 200]
        self.assertEqual(len(dead), crawler.MANY); self.assertEqual(self.state()[1], PAGES * 20)
        self.assertTrue(library.sources()['b']['off']); self.assertFalse(library.sources()['a']['off'])
        self.go(); self.assertEqual(len([n for n in self.reads if n >= 200]), len(dead))
        CLOCK[0] += crawler.DAILY + 5
        self.go(); self.assertEqual(len([n for n in self.reads if n >= 200]), len(dead) + 3)

    def test_restart(self):
        """Mitten im Warten ausgeschaltet: Danach geht es weiter."""
        self.reply = lambda n: 'weg' if n == 8 else 'ok'
        self.go(stop=lambda: CLOCK[0] > 10); self.assertEqual(self.state()[1], 140)
        self.assertEqual(PROPS['aska.titles'], '140')
        self.assertTrue(library.sources()['a']['waits'] and library.sources()['a']['busy'])
        self.reply = lambda n: 'ok'; self.go(); self.assertEqual(self.state()[1], PAGES * 20)


class Mixed(unittest.TestCase):
    """Ein Add-on zeigt Serien zwischen seinen Filmen."""

    def setUp(self):
        for f in os.listdir(DIR): os.remove(DIR + f)
        CLOCK[0], self.type, self.asked = 0, '', []
        source = lambda i, area: {'id': i, 'addon': i, 'name': i.upper(), 'path': i, 'label': 'Liste', 'area': area, 'on': True}
        store.write('sources', [source('film', 'movies'), source('show', 'series'), source('ani', 'anime_series')])
        crawler.online = lambda: True
        loader.parts = lambda path: iter([self.rows(path)])
        loader.folder = self.folder

    def rows(self, path):
        d = lambda name, year=0, **k: dict({'label': name, 'title': name, 'file': path + '/' + name, 'filetype': 'directory', 'year': year, 'plot': 'x'}, **k)
        return {'film': [d('Reise', type=self.type), d('Fargo', 1996), d('Kino'), d('Solo', type=self.type), d('Tot')],
                'show': [d('Fargo', 2014), d('Dark'), d('Tot')], 'ani': [d('Reise', 2017), d('Naruto')]}[path]

    def folder(self, path):
        self.asked.append(path)
        name = path.split('/')[1]
        return None if name == 'Tot' else [{'label': 'Staffel 1'}, {'label': 'Staffel 2'}] if name in ('Reise', 'Solo') else [{'label': 'Server A'}]

    def names(self, area):
        return sorted(e['title'] for e in library.page(area, limit=50))

    def go(self, everything=False):
        crawler.Crawler(lambda: False).run(everything)

    def test_content(self):
        """Ohne Angabe: nur Gleichnamiges prüfen, und das nur einmal."""
        self.go()
        self.assertEqual(self.names('movies'), ['Fargo', 'Kino', 'Solo', 'Tot'])
        self.assertEqual(self.names('anime_series'), ['Naruto', 'Reise'])
        self.assertEqual(self.names('series'), ['Dark', 'Fargo', 'Tot'])
        self.assertEqual([s['name'] for s in library.title('anime_series', library.show_of('Reise', 0)[1])['src']], ['ANI', 'FILM'])
        self.assertEqual(sorted(self.asked), ['film/Fargo', 'film/Reise', 'film/Tot'])
        self.asked.clear(); self.go(True)
        self.assertEqual((self.asked, self.names('movies'), self.names('anime_series')), (['film/Tot'], ['Fargo', 'Kino', 'Solo', 'Tot'], ['Naruto', 'Reise']))

    def test_type(self):
        """Das Add-on sagt es selbst, auch für Titel aus einem älteren Stand."""
        self.go(); self.type = 'tvshow'; self.go(True)
        self.assertEqual(self.names('movies'), ['Fargo', 'Kino', 'Tot'])
        self.assertEqual((self.names('series'), self.names('anime_series')), (['Dark', 'Fargo', 'Solo', 'Tot'], ['Naruto', 'Reise']))

    def test_opened(self):
        """Beim Öffnen bemerkt: bleibt auch nach dem nächsten Einlesen eine Serie."""
        self.go(); store.write('moves', ['film/Solo']); self.go()
        self.assertEqual((self.names('movies'), store.read('moves', [])), (['Fargo', 'Kino', 'Tot'], []))
        self.assertIn('Solo', self.names('series')); self.go(True)
        self.assertNotIn('Solo', self.names('movies')); self.assertIn('Solo', self.names('series'))
        self.assertEqual(library.sources()['film']['count'], 5)

    def test_twins(self):
        """Ein Anime steht bei einem anderen Anbieter unter Serien, oft nur mit einer Staffel."""
        d = lambda path, name, year=0: {'label': name, 'title': name, 'file': path + '/' + name, 'filetype': 'directory', 'year': year, 'plot': 'x'}
        lists_ = {'film': [d('film', 'Kino')], 'show': [d('show', 'Spy x Family', 2025), d('show', 'Naruto', 2002), d('show', 'One Piece', 2023), d('show', 'Death Note'), d('show', 'Bleach Staffel 2', 2024), d('show', 'Dark', 2017)],
                  'ani': [d('ani', 'Spy Family', 2022), d('ani', 'Naruto', 2002), d('ani', 'One Piece', 1999), d('ani', 'Bleach', 2004), d('ani', 'Death Note', 2006)]}
        loader.parts = lambda path: iter([lists_[path]])
        loader.folder = lambda path: self.asked.append(path) or ([{'label': 'Staffel 3'}] if 'Spy' in path else [{'label': 'Staffel 1'}, {'label': 'Staffel 2'}])
        for everything in (False, True, True):   # bleibt auch nach neuem Einlesen so
            self.go(everything)
            self.assertEqual(self.names('series'), ['Dark', 'Death Note', 'One Piece'])
            self.assertEqual(self.names('anime_series'), ['Bleach', 'Death Note', 'Naruto', 'One Piece', 'Spy Family'])
        self.assertEqual(sorted(self.asked), ['show/Death Note', 'show/One Piece', 'show/Spy x Family'])
        spy = library.title('anime_series', library.show_of('Spy Family', 2022)[1])
        self.assertEqual([s['path'] for s in spy['src']], ['ani/Spy Family', 'show/Spy x Family'])   # der vollständige zuerst

    def test_search(self):
        """Treffer aus der Suche in den Add-ons"""
        self.go()
        hit = lambda name, year=0: ('', loader.to_row({'label': name, 'file': 'film/' + name, 'filetype': 'directory', 'year': year}))
        found = finder.tidy(finder.collect([({'name': 'F'}, [hit('Reise'), hit('Fargo', 1996), hit('Neu')])]))
        self.assertEqual([(e['title'], e['area']) for e in found], [('Reise', 'anime_series'), ('Fargo', 'movies'), ('Neu', 'movies')])
        self.assertEqual(found[0]['key'], library.show_of('Reise', 0)[1])


if __name__ == '__main__':
    unittest.main()
