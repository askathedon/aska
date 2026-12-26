import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.aska', 'resources', 'lib'))
from aska import library, titles as T


def row(title, path, genre=(), rating=0, year=2000, **more):
    return dict(dict(title=title, year=year, plot='', genre=list(genre), rating=rating, mpaa='', runtime=0, art={}, cast=[], path=path, dir=True, quality='', lang=''), **more)


names = lambda rows: [e['title'] for e in rows]


class Library(unittest.TestCase):
    def setUp(self):
        library.PATH = tempfile.mkdtemp()
        self.db = library.Writer()

    def add(self, rows, source='A', run=1, area='movies', shelf=''):
        out = [self.db.add(area, r, source, 'Add-on ' + source, run, n, shelf, n) for n, r in enumerate(rows)]
        self.db.summary()
        return out

    def test_queries(self):
        self.add([row('Über Land', '1', ['Drama']), row('Die Vermessung', '2', ['Drama', 'Krimi'], 7), row('1984', '3'), row('Messung', '4', ['Drama'], 9)])
        self.assertEqual(library.count('movies'), 4)
        self.assertEqual(library.title('movies', T.make_key('movies', '1984', 2000))['title'], '1984')
        self.assertEqual(names(library.page('movies')), ['Über Land', 'Die Vermessung', '1984', 'Messung'])
        self.assertEqual(names(library.page('movies', order='top', limit=2)), ['Messung', 'Die Vermessung'])
        self.assertEqual(names(library.page('movies', genre='krimi')), ['Die Vermessung'])
        self.assertEqual(names(library.page('movies', genre='drama', order='top')), ['Messung', 'Die Vermessung', 'Über Land'])
        self.assertEqual(library.letters('movies'), [('#', 1), ('D', 1), ('M', 1), ('U', 1)])
        self.assertEqual(library.letters('movies', 'drama'), [('D', 1), ('M', 1), ('U', 1)])
        self.assertEqual(names(library.page('movies', letter='U', order='name')), ['Über Land'])
        self.assertEqual(names(library.page('movies', order='name', limit=2, skip=2)), ['Messung', 'Über Land'])
        self.assertEqual(names(library.search('movies', T.norm('mes'), 9)), ['Messung', 'Die Vermessung'])
        self.assertEqual(names(library.search('movies', T.norm('verm'), 9)), ['Die Vermessung'])
        self.assertEqual(library.genres('movies'), [('drama', 'Drama')])
        self.assertEqual(names(library.similar('movies', {'drama', 'krimi'}, T.make_key('movies', 'Messung', 2000), 5)), ['Die Vermessung', 'Über Land'])
        self.assertEqual((library.count('series'), library.page('series'), library.title('series', 'x')), (0, [], None))

    def test_merge(self):
        self.add([row('Der Berg', 'a1', plot='Lang'), row('Tal', 'a2')])
        self.add([row('Der Berg', 'b1', ['Drama'], year=2001, art={'poster': 'p'}), row('Der Berg', 'b2', year=1970)], 'B')
        self.assertEqual(library.count('movies'), 3)
        berg = library.title('movies', T.make_key('movies', 'Der Berg', 2000))
        self.assertEqual([s['name'] for s in berg['src']], ['Add-on A', 'Add-on B'])
        self.assertEqual((berg['plot'], berg['genre'], berg['art']), ('Lang', ['Drama'], {'poster': 'p'}))
        # zweiter Lauf: nichts doppelt; was fehlt, verschwindet; was ein anderes Add-on noch hat, bleibt
        self.assertEqual(self.add([row('Tal', 'a2')], run=2), [(False, True, False)])
        self.assertEqual(self.db.forget('A', 2), 1)
        self.db.summary()
        self.assertEqual([s['name'] for s in library.title('movies', berg['key'])['src']], ['Add-on B'])
        self.db.forget('B'); self.db.summary()
        self.assertEqual(names(library.page('movies')), ['Tal'])
        for table in 'tdgws':
            self.assertEqual(self.db.one('SELECT COUNT(*) FROM %s' % table), 1 if table in 'td' else 0, table)

    def test_shelves(self):
        for text, want in {'New': 'new', 'Neueste Serien': 'new', 'Zuletzt hinzugefügt': 'new', 'Trends': 'top', 'Top 100': 'top', 'Beliebte Filme': 'top', 'Popular TV Shows': 'top', 'Meistgesehen': 'top', 'New Girl': '', 'Top Boy': '', 'Alle Serien': '', 'Drama': ''}.items():
            self.assertEqual(T.shelf(text), want, text)
        self.add([row('Alt', 'a3')], area='series')
        self.add([row('Eins', 'a1'), row('Zwei', 'a2')], area='series', shelf='new')
        self.add([row('Drei', 'b1'), row('Zwei', 'b2')], 'B', area='series', shelf='new')
        self.add([row('Zwei', 'b2'), row('Drei', 'b1')], 'B', area='series', shelf='top')
        self.assertEqual(names(library.shelf('series', 'new')), ['Eins', 'Drei', 'Zwei'])
        self.assertEqual(names(library.shelf('series', 'top')), ['Zwei', 'Drei'])
        self.assertEqual(len(library.shelf('series', 'top')[0]['src']), 2)

    def test_words(self):
        for text, want in {'Global Search': 3, '[B]Globale Suche[/B]': 3, 'Überall suchen': 3, 'Suche': 1, 'Neue Suche': 2, 'Suchverlauf': 0, 'Letzte Suche': 0, 'Search settings': 0, 'Serien': 0, 'Auf der Suche nach dem Glück heute': 0}.items():
            self.assertEqual(T.search_rank(text), want, text)
        for text, want in {'Global Search': True, 'Suche in allen Mediatheken': True, 'Search': True, 'Titelsuche': True, 'Die Suche': False, 'Finding Nemo': False, 'Searching': False, 'New': False, 'Filme': False}.items():
            self.assertEqual(T.is_search(text), want, text)
        self.assertEqual((T.genre_name('Comedy'), T.genre_name('Sci-Fi'), T.genre_name('Heimat')), ('Komödie', 'Science-Fiction', 'Heimat'))

    def test_typos(self):
        self.add([row('Real Steel', '1'), row('Interstellar', '2'), row('Der Herr der Ringe', '3'), row('Dark Knight', '4'), row('Steel Magnolias', '5')])
        self.add([row('Demon Slayer', '6'), row('Dark', '7')], area='anime_series')
        near = lambda text: [e['title'] for rows in library.near(T.norm(text)).values() for e in rows]
        for text, want in {'Reel Steel': 'Real Steel', 'reel st': 'Real Steel', 'Rael Steel': 'Real Steel', 'Real Stel': 'Real Steel', 'Interstelar': 'Interstellar', 'Intersteller': 'Interstellar',
                           'Herr der Rnige': 'Der Herr der Ringe', 'Deamon Slayer': 'Demon Slayer', 'Knihgt': 'Dark Knight'}.items():
            self.assertEqual(near(text), [want], text)
        for text in ('Rel', 'Titanic', 'Steelworkers', ''):
            self.assertEqual(near(text), [], text)

    def test_broken_file(self):
        self.db.close()
        with open(library._file(), 'wb') as fh:
            fh.write(b'kaputt' * 5000)
        self.assertEqual(library.page('movies'), [])
        self.db = library.Writer()
        self.add([row('Neu', '1')])
        self.assertEqual(library.count('movies'), 1)


if __name__ == '__main__':
    unittest.main()
