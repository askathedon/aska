import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.aska', 'resources', 'lib'))
from aska import titles as T


def row(title, year=0, **k):
    base = dict(title=title, year=year, plot='', genre=[], rating=0, mpaa='', runtime=0, art={}, cast=[], path=title + str(year) + k.pop('src', ''), dir=False, quality='', lang='')
    base.update(k)
    return base


class Titles(unittest.TestCase):
    def test_split(self):
        for text, want in {'[B]Nordlicht (2021)[/B] [1080p]': ('Nordlicht', 2021, 'Full HD'), '[COLOR red]Asche & Gold[/COLOR]': ('Asche & Gold', 0, ''),
                           '1984': ('1984', 0, ''), '2012 (2009)': ('2012', 2009, ''), 'Film (Extended Cut)': ('Film (Extended Cut)', 0, ''), '(500) Tage': ('(500) Tage', 0, '')}.items():
            self.assertEqual(T.split_title(text), want, text)

    def test_navigation(self):
        for text in ('Nächste Seite >>', '[B]Next Page[/B]', 'Weiter', 'Seite 2', '>>>', 'Zurück'):
            self.assertTrue(T.is_navigation(text), text)
        for text in ('Nordlicht', 'Die nächste Generation', 'Homeland', 'Morepork'):
            self.assertFalse(T.is_navigation(text), text)

    def test_area(self):
        for text, want in {'Filme': 'movies', 'Neue Filme': 'movies', 'Kinofilme': 'movies', 'TV Shows': 'series', 'Serien': 'series', 'Anime': 'anime_series', 'Anime Filme': 'anime_movies',
                           'Filme & Serien': '', 'Suche': '', 'Live TV': '', 'Genres': ''}.items():
            self.assertEqual(T.guess_area(text), want, text)

    def test_menu(self):
        d = lambda *names, **k: [dict(label=n, filetype='directory', **k) for n in names]
        self.assertTrue(T.looks_like_menu(d('Neue Filme', 'Beliebt', 'Genres', 'A-Z')))
        self.assertFalse(T.looks_like_menu(d('Nordlicht', 'Glasstadt', 'Allein im Eis', 'Nächste Seite')))
        self.assertFalse(T.looks_like_menu(d('Neue Welt', 'Top Gang', 'Nordlicht', year=2020)))

    def test_split_folder(self):
        d = lambda *names, **k: [dict(label=n, filetype='directory', **k) for n in names]
        names = lambda rows: [r['label'] for r in rows]
        folders, found = T.split_folder(d('Search', 'New', 'Trends', 'Genre', 'Year', 'Collections', year=1601))
        self.assertEqual((names(folders), found), (['New', 'Trends', 'Genre', 'Year', 'Collections'], []))
        self.assertEqual(names(T.split_folder(d('Drama', 'Krimi'), 'genre')[0]), ['Drama', 'Krimi'])
        self.assertEqual(names(T.split_folder(d('Schichtwechsel', 'Orbit'), 'letters')[1]), ['Schichtwechsel', 'Orbit'])
        self.assertEqual(names(T.split_folder(d('Schichtwechsel', 'New Girl', 'Orbit'))[1]), ['Schichtwechsel', 'New Girl', 'Orbit'])
        self.assertEqual([T.index_kind(x) for x in ('Genres', 'Nach Jahr', 'Collections', 'A-Z', 'Landkrimi', 'Yearbook')], ['genre', 'other', 'other', 'letters', '', ''])
        self.assertTrue(T.is_show_content(d('Staffel 1', 'Season 2')))
        self.assertFalse(T.is_show_content(d('Staffel 1', 'Orbit')))
        self.assertEqual([T.sub_area(a, x) for a, x in (('movies', 'Serien'), ('anime_series', 'Filme'), ('series', 'New'))], ['series', 'anime_movies', 'series'])

    def merged(self, *batches):
        return T.merge('movies', [({'name': n}, rows) for n, rows in batches])

    def test_merge(self):
        out = self.merged(('A', [row('Über Land', 2020)]), ('B', [row('UEBER LAND', 2020, src='b', plot='x')]), ('C', [row('Über Land', src='c')]))
        self.assertEqual((len(out), [s['name'] for s in out[0]['src']], out[0]['title'], out[0]['plot']), (1, ['A', 'B', 'C'], 'Über Land', 'x'))

    def test_caps(self):
        for a, b in (('SIEBEN WELLEN', 'Sieben Wellen'), ('Sieben Wellen', 'SIEBEN WELLEN')):
            self.assertEqual(self.merged(('A', [row(a, 2020)]), ('B', [row(b, 2020, src='b')]))[0]['title'], 'Sieben Wellen')

    def test_remake_stays_separate(self):
        self.assertEqual(len(self.merged(('A', [row('Nordlicht', 1984)]), ('B', [row('Nordlicht', 2021)]))), 2)

    def test_year_off_by_one(self):
        self.assertEqual(len(self.merged(('A', [row('Nordlicht', 2020)]), ('B', [row('Nordlicht', 2021)]))), 1)

    def test_other_alphabets(self):
        self.assertEqual(len(self.merged(('A', [row('東京', 2020), row('大阪', 2020)]))), 2)
        self.assertEqual(len(self.merged(('A', [row('???', 2020), row('!!!', 2020)]))), 2)

    def test_key_area(self):
        for area in T.AREAS:
            self.assertEqual(T.area_of(T.make_key(area, 'x', 1)), area)


unittest.main()
