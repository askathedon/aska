"""Prüft den gemerkten Anbieter und den Abspann. python3 tests/test_start.py"""
import os, sys, types, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.aska', 'resources', 'lib'))


def module(name, **k):
    sys.modules[name] = types.ModuleType(name); sys.modules[name].__dict__.update(k)


module('xbmc', log=lambda *a: None, LOGINFO=1, LOGERROR=3, LOGWARNING=2, getCondVisibility=lambda c: False, getInfoLabel=lambda x: '')
module('xbmcgui', Window=object); PAGES = {}


class File:
    def __init__(self, path): self.data = PAGES.get(path, b'')
    def readBytes(self, n): return bytearray(self.data[:n])
    def close(self): pass


UNSIZED = {'http://a/unbekannt.m3u8'}   # Server ohne Längenangabe: da, aber Kodi liest nichts
module('xbmcvfs', translatePath=lambda p: p, File=File, exists=lambda p: p in UNSIZED); module('xbmcaddon', Addon=object)
from aska import asking, marks, outro, probe, store  # noqa: E402


class Memory(unittest.TestCase):
    def setUp(self):
        self.data = {}
        for name, call in (('read', lambda n, d: self.data.get(n, d)), ('write', lambda n, d: self.data.__setitem__(n, d))):
            patch = mock.patch.object(store, name, call)
            patch.start()
            self.addCleanup(patch.stop)

    def test_outro(self):
        self.assertFalse(outro.learn('a', 1395, 1400))      # zu spät
        self.assertFalse(outro.learn('a', 600, 1400))       # mitten in der Folge
        self.assertFalse(outro.learn('a', 100, 180))        # kurzes Video
        self.assertTrue(outro.learn('a', 1310, 1400))
        self.assertEqual(outro.length('a'), 90)
        self.assertFalse(outro.learn('a', 1314, 1400))      # der Knopf am Abspann selbst
        self.assertTrue(outro.learn('a', 1340, 1400))
        self.assertEqual((outro.length('a'), outro.length('b')), (60, 0))

    def test_stay(self):
        outro.learn('a', 1310, 1400)
        self.assertFalse(outro.answer('a', False))
        self.assertFalse(outro.answer('a', True))
        self.assertFalse(outro.answer('a', False))
        self.assertEqual(outro.length('a'), 90)
        self.assertTrue(outro.answer('a', False))
        self.assertEqual(outro.length('a'), 0)

    def test_match(self):
        rows = [(x, '') for x in ('Server 1', 'VOE (1080p, 1,2 GB)', 'VOE 720p', 'Vidoza HD', 'Server 2')]
        for wanted, index in {'voe 720p': 2, 'VOE [4K]': 1, 'Vidoza': 3, 'Server 2': 4, 'Server 3': None, '': None, '1080p': None}.items():
            self.assertEqual(asking.match(rows, wanted), index, wanted)

    def start(self, watcher, at, screens):
        """screens: was nacheinander auf dem Schirm ist, None: keine Auswahl. -> gedrückte Zeilen"""
        info, pressed = {'at': at, 'path': 'plugin://plugin.video.x/?a=1'}, []
        watcher.begin(info)
        for rows, focus in screens:
            with mock.patch.object(asking, 'choice', lambda: rows and {'title': '', 'box': 3, 'rows': [(r, '') for r in rows]}), \
                 mock.patch.object(asking, 'choose', lambda i, label: pressed.append(label) or True), \
                 mock.patch.object(asking.xbmc, 'getCondVisibility', lambda c: bool(rows)), \
                 mock.patch.object(asking.xbmc, 'getInfoLabel', lambda c: focus):
                watcher.look()
        return info, pressed

    def test_watcher(self):
        w, none = asking.Watcher(), (None, '')
        info, pressed = self.start(w, 1, [(['Alpha', 'Beta'], 'Alpha'), (['Alpha', 'Beta'], 'Beta'), none])
        self.assertEqual(pressed, [])
        with mock.patch.object(asking.xbmc, 'getCondVisibility', lambda c: False):
            w.started(info)
            self.assertEqual(self.data['answers'], {'plugin.video.x': ['Beta']})
            # beim nächsten Mal von selbst
            info, pressed = self.start(w, 2, [(['Alpha', 'Beta'], 'Alpha'), none])
            self.assertEqual(pressed, ['Beta'])
            w.started(info)
            # gleich noch einmal gestartet: dann war es wohl der falsche, also fragen
            info, pressed = self.start(w, 3, [(['Alpha', 'Beta'], 'Alpha'), none])
            self.assertEqual(pressed, [])
            w.started(info)
            self.assertEqual(self.data['answers'], {'plugin.video.x': ['Alpha']})
            info, pressed = self.start(w, 4, [(['Alpha', 'Beta'], 'Beta'), none])
            self.assertEqual(pressed, ['Alpha'])
            self.assertTrue(w.failed(info))
            info, pressed = self.start(w, 5, [(['Alpha', 'Beta'], 'Beta'), none])
            self.assertEqual((pressed, w.failed(info)), ([], False))
            # der gemerkte Anbieter fehlt
            w.trust(info['path'])
            self.assertEqual(self.start(w, 6, [(['Gamma', 'Beta'], 'Gamma'), none])[1], [])


    def test_probe(self):
        PAGES.update({'http://a/1.mp4': b'\0\0\0 ftypmp42', 'http://a/404': b'<!DOCTYPE html><title>404', 'http://a/x|Referer=b': b'\x1aE',
                      'http://a/l.m3u8': b'#EXTM3U\n#EXT-X-STREAM-INF:B=1\nhttp://a/weg.m3u8\n', 'http://a/r.m3u8': b'#EXTM3U\n#EXTINF:4,\nteil1.ts\n',
                      'http://a/g.m3u8': b'#EXTM3U\n#EXTINF:4,\nhttp://a/1.mp4\n', 'http://a/e.m3u8': b'#EXTM3U\n', 'http://a/j': b'{"error": 1}'})
        for path, good in {'http://a/1.mp4': True, 'http://a/404': False, 'http://a/x|Referer=b': True, 'http://a/x': False, 'http://a/l.m3u8': False,
                           'http://a/r.m3u8': True, 'http://a/g.m3u8': True, 'http://a/e.m3u8': False, 'http://a/j': False, '/sdcard/film.mkv': True, 'http://a/unbekannt.m3u8': True, 'plugin://x/': True}.items():
            self.assertEqual(not probe.dead(path), good, path)

    def test_put_away(self):
        """Aus „Weiterschauen“ entfernt: weg aus der Reihe, Gesehenes bleibt, beim nächsten Schauen wieder da."""
        from aska import lists
        entry = {'key': 's1', 'title': 'Eins', 'area': 'series'}
        play = {'path': 'p', 'episode': {'id': 'f1'}}
        store.save_progress(entry, play, 50, 100, False)
        self.assertEqual(len(lists.continue_rows()), 1)
        store.put_away('s1')
        self.assertEqual((lists.continue_rows(), store.progress('s1')['seen']), ([], {'f1': [50, 100]}))
        store.save_progress(entry, play, 60, 100, False)
        self.assertEqual(len(lists.continue_rows()), 1)

    def test_spare(self):
        rows = ['voe deutsch', 'voe english', 'vidoza deutsch', 'trailer', 'mixdrop']
        self.assertEqual(probe.spare(rows, 'voe deutsch', ['voe deutsch']), ['vidoza deutsch', 'mixdrop'])


    def test_show(self):
        row = lambda name, imdb, year, kind='Scripted': {'show': {'name': name, 'type': kind, 'premiered': '%d-01-01' % year, 'averageRuntime': 50, 'externals': {'imdb': imdb}}}
        self.assertEqual(marks.show([row('La Casa de Papel', 'tt1', 2017)], 'Haus des Geldes', 0, False)['imdb'], 'tt1')
        dark = [row('Dark Matter', 'tt2', 2015), row('Dark', 'tt3', 2017)]
        self.assertEqual(marks.show(dark, 'Dark', 0, False)['imdb'], 'tt3')
        self.assertEqual(marks.show(dark, 'Finsternis', 0, False), {})        # mehrere, keine passt: lieber nichts
        self.assertEqual(marks.show([row('Attack on Titan', 'tt9', 2013)], 'Attack on Titan - Final Season', 0, False), {})
        self.assertEqual(marks.show(dark, 'Dark', 0, True), {})               # Anime muss gezeichnet sein
        self.assertEqual(marks.show([row('Totserie', 'a', 2019), row('Totserie', 'b', 2023)], 'Totserie', 2023, False)['imdb'], 'b')

    def test_anime(self):
        row = lambda mal, form, year, english, *more: {'idMal': mal, 'format': form, 'episodes': 12, 'seasonYear': year, 'title': {'romaji': 'X', 'english': english}, 'synonyms': more}
        rows = [row(1, 'TV_SHORT', 2016, 'Onigiri', 'Demon Slayer'), row(3, 'TV', 2021, 'Demon Slayer: Mugen Train Arc'), row(2, 'TV', 2019, 'Demon Slayer: Kimetsu no Yaiba')]
        self.assertEqual(marks.anime(rows, 'Demon Slayer'), [2, 12])
        self.assertEqual(marks.anime(rows, 'Naruto'), [])
        for title, last in (("Girls' Last Tour (2017)", "Girls' Last Tour"), ("Girls' Last Tour Ger Dub", "Girls' Last Tour"), ('Dark [German Dubbed]', 'Dark'), ('Dark', 'Dark'), ('Sub Zero', 'Sub Zero')):
            self.assertEqual(marks.spellings(title)[-1], (last, [last]))
        self.assertEqual(marks.spellings('Haus (Casa)')[-1], ('Haus', ['Haus', 'Casa']))
        self.assertTrue(marks.is_anime([{'show': {'name': "Girls' Last Tour", 'genres': ['Anime']}}], 'Girls Last Tour'))

    def test_fit(self):
        self.assertEqual(marks.fit({'intro': [[47.4, 137.4, 1420]], 'end': [[1330, 1419, 1420]]}, 1421), ((47.4, 137.4), 91))
        self.assertEqual(marks.fit({'intro': [[100, 190, 1420]]}, 1362)[0][0], 100 * 1362 / 1420)       # 25 Bilder je Sekunde
        self.assertEqual(marks.fit({'intro': [[100, 190, 1420]]}, 2000), (None, 0))                      # anderes Video
        self.assertEqual(marks.fit({'intro': [[314.5, 331]], 'end': [[2848, None]], 'runtime': 60}, 2900), ((314.5, 331), 52))
        self.assertEqual(marks.fit({'end': [[1300, 1370]]}, 1420), (None, 0))                            # danach kommt noch eine Szene
        self.assertEqual(marks.fit({'end': [[1300, None]], 'runtime': 60}, 1400), (None, 0))             # Folge viel kürzer als üblich
        self.assertEqual(marks.fit({}, 1400), (None, 0))
        self.assertEqual(marks.fit({'intro': [[10, 100, 2000], [50, 140]]}, 1420)[0], (50, 140))            # die erste gehört zu einer anderen Fassung
        titan = {'intro': [[54.3, 144.3, 1450], [43.2, 135.7]]}   # Attack on Titan 2: Die Datenbanken meinen zwei Fassungen
        self.assertEqual([marks.fit(titan, d)[0] for d in (1451, 1444, 1420)], [(54.3, 144.3), (43.2, 135.7), (43.2, 135.7)])
        self.assertEqual(marks.fit({'intro': [[62.6, 156.9, 1422]]}, 1422)[0], (62.6, 152.6))               # Intro eines Anime dauert 90 Sekunden
        self.assertEqual(marks.fit({'intro': [[60, 150, 1422]]}, 1416)[0], (54, 144))                       # vorn gekürzt
        self.assertEqual(marks.fit({'intro': [[60, 150, 1422]]}, 1400)[0], (60, 150))

    def test_closer(self):
        asked, data = [], {'shows': {'k': {'mal': [5, 25], 'v': marks.VERSION, 'at': 0}}}
        def reply(url, body=None):
            asked.append(int(url.rsplit('=', 1)[1]))
            return {'results': [{'skipType': 'op', 'interval': {'startTime': 33, 'endTime': 123}, 'episodeLength': 1435}]} if asked[-1] <= 1430 else None
        row = {'at': 1, 'intro': [[54.3, 144.3, 1450]]}
        with mock.patch.object(marks, '_get', reply), mock.patch.object(store, 'read', lambda n, d: data.get(n, d)), mock.patch.object(store, 'write', data.__setitem__), mock.patch.object(marks.loader, 'log', lambda *a: None):
            new = marks.closer({'key': 'k', 'title': 'T'}, {'number': 2, 'season': 1}, 1436.2, row)
            self.assertEqual((new['intro'][-1], asked), ([33, 123, 1435], [1436, 1416]))
            marks.closer({'key': 'k', 'title': 'T'}, {'number': 2, 'season': 1}, 1436.2, new)      # nicht noch einmal
            marks.closer({'key': 'k', 'title': 'T'}, {'number': 2, 'season': 1}, 1451, row)        # passt schon
            self.assertEqual(len(asked), 2)

    def test_choose(self):
        self.assertEqual(outro.choose('a', 80), 80)
        outro.learn('a', 1310, 1400)
        self.assertEqual((outro.choose('a', 0), outro.choose('a', 60), outro.choose('a', 200)), (90, 60, 90))
        outro.answer('a', False), outro.answer('a', False)
        self.assertEqual(outro.choose('a', 60), 0)


unittest.main(argv=['x'], exit=False, verbosity=0)
