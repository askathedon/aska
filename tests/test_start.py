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


module('xbmcvfs', translatePath=lambda p: p, File=File); module('xbmcaddon', Addon=object)
from aska import asking, outro, probe, store  # noqa: E402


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
                           'http://a/r.m3u8': True, 'http://a/g.m3u8': True, 'http://a/e.m3u8': False, 'http://a/j': False, '/sdcard/film.mkv': True, 'plugin://x/': True}.items():
            self.assertEqual(not probe.dead(path), good, path)

    def test_spare(self):
        rows = ['voe deutsch', 'voe english', 'vidoza deutsch', 'trailer', 'mixdrop']
        self.assertEqual(probe.spare(rows, 'voe deutsch', ['voe deutsch']), ['vidoza deutsch', 'mixdrop'])


unittest.main(argv=['x'], exit=False, verbosity=0)
