"""Hält die Titellisten aktuell und merkt sich, wo man aufgehört hat."""
import json
import threading
import time

import xbmc

from . import lists, loader, store, switch

EVERY = 12 * 3600    # Quellen alle zwölf Stunden neu lesen
VERSION = 2          # erhöhen, wenn nach einem Update alles neu gelesen werden soll
START_WINDOW = 180   # so lange darf ein Add-on brauchen, bis das Video läuft
FINISHED = 0.93


class Player(xbmc.Player):
    """Merkt sich die Position aller Titel, die über Aska gestartet wurden."""

    def __init__(self):
        super().__init__()
        self.play_info = None
        self.position = self.duration = 0

    def onAVStarted(self):
        self.finish(False)
        window = loader.home()
        raw = window.getProperty('aska.play')
        window.clearProperty('aska.play')
        if not raw:
            return
        info = json.loads(raw)
        if time.time() - info['at'] > START_WINDOW:
            return
        self.play_info, self.position, self.duration = info, 0, 0
        self.announce(info)
        if info.get('resume', 0) > 5:
            try:
                self.seekTime(info['resume'])
                self.position = info['resume']
            except RuntimeError:
                pass

    @staticmethod
    def announce(info=None):
        """Titel, Folge und „Nächste Folge“ für die Bedienung im Player. Ohne info: alles leeren."""
        title = sub = follow = ''
        entry = info and (store.title(info['key']) or {})
        if entry:
            title, part = entry['title'], info.get('episode')
            code = lists.episode_code(part)
            sub = ' · '.join(dict.fromkeys(x for x in (code, (part or {}).get('title', '')) if x)) if part else str(entry['year'] or '')
            follow = '1' if info.get('queue') else ''
            store.write('now', info)
        for name, value in (('title', title), ('sub', sub), ('next', follow)):
            loader.home().setProperty('aska.now.' + name, value)

    def tick(self):
        # Startet gleich etwas anderes, gehören die Zeiten womöglich schon zum neuen Video
        if self.play_info and not loader.home().getProperty('aska.play'):
            try:
                if self.isPlayingVideo() and self.getTotalTime() > 0:
                    self.position, self.duration = self.getTime(), self.getTotalTime()
            except RuntimeError:
                pass

    def finish(self, ended):
        info, self.play_info = self.play_info, None
        if info:
            self.announce()
        if not info or not self.duration:
            return
        entry = store.title(info['key'])
        # Startet gerade die nächste Folge („Nächste Folge“ im Player), gilt diese als gesehen
        coming = json.loads(loader.home().getProperty('aska.play') or '{}').get('episode') or {}
        ended = ended or bool(info.get('queue')) and coming.get('id') == info['queue'][0]['id']
        ended = ended or self.position / self.duration >= FINISHED
        if entry and (ended or self.position > 30):
            store.save_progress(entry, info, self.position, self.duration, ended)
            loader.bump_history()

    def onPlayBackStopped(self):
        self.finish(False)

    def onPlayBackEnded(self):
        self.finish(True)

    def onPlayBackError(self):
        self.finish(False)


class Monitor(xbmc.Monitor):
    wanted = True

    def onNotification(self, sender, method, data):
        if sender == store.ADDON_ID and method.endswith('refresh'):
            self.wanted = True


SECTIONS = ('start', 'movies', 'series', 'anime', 'favs')
NEEDED = ('alive', 'ready', 'section', 'sources', 'titles', 'rev', 'hist', 'anime')


def lost(window):
    """Welche Merkwerte fehlen? Manche Add-ons löschen alles auf der Startseite, auch Fremdes."""
    gone = [name for name in NEEDED if not window.getProperty('aska.' + name)]
    if 'section' not in gone and window.getProperty('aska.section') not in SECTIONS:
        gone.append('section=' + window.getProperty('aska.section'))
    return gone


def announce(window, section='start'):
    """Setzt alles, was der Skin vom Helfer wissen muss."""
    for name in ('movies', 'series', 'anime'):
        window.setProperty('aska.genre.' + name, 'all')
    if not window.getProperty('aska.anime'):
        window.setProperty('aska.anime', 'anime_series')
    if window.getProperty('aska.section') not in SECTIONS:
        window.setProperty('aska.section', section)
    loader.publish()
    loader.bump_history()
    window.setProperty('aska.ready', '1')


def read(window, monitor, me):
    """Liest alle Quellen. Bricht ab, wenn sich die Quellen geändert haben; dann beginnt die Schleife von vorn."""
    try:
        if loader.refresh(lambda: monitor.abortRequested() or monitor.wanted or window.getProperty('aska.alive') not in ('', me)):
            store.write('scan', {'at': time.time(), 'version': VERSION})
    except Exception as error:  # der Dienst muss weiterlaufen
        loader.log('Einlesen fehlgeschlagen: %r' % error, xbmc.LOGERROR)


def main(window):
    """Läuft als Dienst oder vom Skin gestartet. Der zuletzt gestartete Lauf löst einen älteren ab."""
    me = '%d' % time.time_ns()
    window.setProperty('aska.alive', me)
    monitor, player = Monitor(), Player()
    announce(window)
    threading.Thread(target=switch.check, daemon=True).start()
    last = time.time()
    section, losses, reader = 'start', 0, None
    # Nicht bei jedem Start alles neu lesen, nur nach einem Update oder wenn es zu lange her ist
    scan = store.read('scan', {})
    if scan.get('version') == VERSION and 0 <= time.time() - scan.get('at', 0) < EVERY:
        monitor.wanted, last = False, scan['at']
    store.write('losses', {})
    ticked = noted = 0
    # Beim Lesen löschen Add-ons gern Merkwerte: dann öfter nachsehen, sonst flackert die Startseite
    while not monitor.waitForAbort(.2 if reader and reader.is_alive() else 1):
        alive = window.getProperty('aska.alive')
        if alive and alive != me:
            break
        gone = lost(window)
        if gone and loader.restore():
            losses += 1
            if time.time() - noted > 30:
                noted = time.time()
                store.write('losses', {'count': losses, 'at': time.strftime('%H:%M:%S'), 'names': gone})
            gone = lost(window)
        if gone:
            loader.log('Merkwerte fehlten und werden neu gesetzt: ' + ' '.join(gone))
            losses += 1
            store.write('losses', {'count': losses, 'at': time.strftime('%H:%M:%S'), 'names': gone})
            window.setProperty('aska.alive', me)
            announce(window, section)
        section = window.getProperty('aska.section') or section
        window.setProperty('aska.beat', str(int(time.time())))
        loader.snapshot()
        if time.time() - ticked < .9:
            continue
        ticked = time.time()
        player.tick()
        if reader and reader.is_alive():
            continue
        due = time.time() - last > EVERY and not player.isPlaying()
        if monitor.wanted or due:
            monitor.wanted, last = False, time.time()
            # Eigener Faden: Das Lesen dauert Minuten, so lange muss diese Schleife weiter aufpassen
            reader = threading.Thread(target=read, args=(window, monitor, me), daemon=True)
            reader.start()
    player.finish(False)
