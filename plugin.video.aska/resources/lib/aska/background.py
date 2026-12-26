"""Hält die Titellisten aktuell und merkt sich, wo man aufgehört hat."""
import json
import os
import threading
import time

import xbmc
import xbmcgui

from . import asking, crawler, health, intro, keys, lists, loader, marks, outro, play, probe, remote, seasons, speech, store, switch, ui

LOOK = 600           # so oft nachsehen, ob wieder etwas zu lesen ist
START_WINDOW = 180   # so lange darf ein Add-on brauchen, bis das Video läuft
FINISHED = 0.93
ALONE = 4 * 3600     # so lange keine Taste gedrückt: vermutlich schläft jemand, dann ist Schluss
INTRO = 600          # so lange nach Beginn einer Folge gibt es „Intro überspringen“
WORKS = 60           # läuft ein Link so lange, funktioniert er
QUIET = 3            # so lange passiert nach dem Start gar nichts: der Link geht nicht
SOON = 20            # so lange nach dem Start bereitet Aska schon die nächste Folge vor
AHEAD = 180          # so lange vor dem Abspann oder Ende holt Aska ihren Link noch einmal frisch
FRESH = 600          # jünger als das: Der Link reicht noch
SERVERS = 4          # so viele Server einer Auswahl prüft Aska für die nächste Folge


class Player(xbmc.Player):
    """Merkt sich die Position aller Titel, die über Aska gestartet wurden."""

    def __init__(self):
        super().__init__()
        self.play_info = None
        self.position = self.duration = 0
        self.over = None   # Folge, deren Intro schon übersprungen ist
        self.learner, self.own = None, 0   # own: so viele Sprünge macht Aska gleich selbst
        self.ahead = None   # die vorbereitete nächste Folge
        self.asked = asking.Watcher()
        self.landing = 0   # hier ging es nach dem Intro weiter
        self.early, self.jumped = marks.early(), None   # jumped: Sprung über das Intro, der noch nicht notiert ist
        self.marks, self.spot = {}, None   # Zeiten dieser Folge aus der Datenbank, spot: Intro von, bis
        self.leaving = None   # läuft noch, soll aber der nächsten Folge Platz machen
        self.begun = 0   # Startzeit des letzten Versuchs, der ein Bild brachte

    @staticmethod
    def hush():
        """Fragt das Add-on nach dem Abbruch noch nach dem Anbieter, gehört die Frage gleich wieder weg."""
        home = loader.home()
        since = home.getProperty('aska.stop')
        if since and time.time() - float(since) < 60 and not home.getProperty('aska.busy') and xbmc.getCondVisibility(asking.OPEN):
            loader.rpc('Input.Back')

    def unwanted(self):
        """Der Start wurde beim Laden abgebrochen, siehe play.cancel"""
        since = loader.home().getProperty('aska.stop')
        loader.home().clearProperty('aska.stop')
        if not since or time.time() - float(since) > 60 or loader.home().getProperty('aska.play'):
            return False
        self.stop()
        return True

    def onAVStarted(self):
        self.finish(False)
        if self.unwanted():
            return
        window = loader.home()
        raw = window.getProperty('aska.play')
        window.clearProperty('aska.play')
        window.clearProperty('aska.left')
        if not raw:
            return
        info = json.loads(raw)
        if time.time() - info['at'] > START_WINDOW or info['at'] <= self.begun:
            return
        self.begun = info['at']
        self.asked.started(info)
        self.play_info, self.position, self.duration = info, 0, 0
        self.learner, self.own = intro.Learner(info['key']) if info.get('episode') else None, 0
        if self.learner:   # dieselbe Folge fortgesetzt: der Knopf bleibt weg
            self.learner.over = info.get('resume', 0) > 5 and self.over == (info['key'], info['episode'].get('id'))
        self.early, self.jumped, self.landing = marks.early(), None, 0
        self.marks, self.spot = {}, None
        self.announce(info)
        if info.get('episode'):
            threading.Thread(target=self.look_up, args=(info,), daemon=True).start()
        self.german()
        threading.Thread(target=self.watch, args=(info,), daemon=True).start()
        if info.get('resume', 0) > 5:
            try:
                self.own = 1
                self.seekTime(info['resume'])
                self.position = info['resume']
            except RuntimeError:
                pass

    def watch(self, info):
        """Begleitet ein laufendes Video.

        „Zurück“ im Player beendet es und merkt sich die Stelle, Kodi ließe es sonst im Hintergrund weiterlaufen."""
        shown, gone, learner = 0, 0, self.learner
        good, more = False, bool(info.get('queue')) or not info.get('episode')
        fetched, trusted, ending, beginning = 0, False, Ending(self, info), Beginning(self, info)   # fetched: wann der Link der nächsten Folge geholt wurde
        while self.play_info is info and not xbmc.Monitor().abortRequested():
            if xbmc.getCondVisibility('VideoPlayer.IsFullscreen'):
                shown, gone = 1, 0
            elif shown and not loader.home().getProperty('aska.play') and not xbmc.getCondVisibility('System.ScreenSaverActive'):
                gone += 1
                if gone > 1:
                    self.stop()
                    break
            self.tick()
            self.opening(info)
            if self.jumped:
                self.arrive()
            ending.look()
            beginning.look()
            if not trusted and self.position - info.get('resume', 0) > asking.TRUST:
                trusted = True
                self.asked.trust(info['path'])
            if not good and self.position - info.get('resume', 0) > WORKS:
                good = True
                self.works(info)
            if not more and self.position - info.get('resume', 0) > 20:
                more = True
                threading.Thread(target=self.look_ahead, args=(info,), daemon=True).start()
            late = self.duration - self.position < AHEAD + ending.rest
            if info.get('queue') and self.duration and (late and time.time() - fetched > FRESH or not fetched and self.position - info.get('resume', 0) > SOON):
                fetched = time.time()
                if loader.idle() + AHEAD < ALONE:
                    threading.Thread(target=self.prepare, args=(info,), daemon=True).start()
            if self.ahead and self.duration and self.position > self.duration - 1 and loader.idle() < ALONE:
                play.go_ahead(self.ahead)   # solange das Bild noch steht: So blitzt die Startseite nicht auf
                self.ahead = None
            xbmc.sleep(80 if ending.window else 150)
        ending.close()
        beginning.close()
        if learner:   # gleich nach dem Überspringen aufgehört: trotzdem merken
            learner.done(False, True)
        if self.play_info in (None, info):
            loader.home().clearProperty('aska.now.intro')

    def look_up(self, info):
        try:
            found = marks.find(store.title(info['key']), info['episode'])
            if self.play_info is info:
                self.marks = found
            for _ in range(60):   # die Länge steht erst fest, wenn das Video läuft
                if self.play_info is not info or self.duration:
                    break
                xbmc.sleep(250)
            if self.play_info is info and self.duration:
                found = marks.closer(store.title(info['key']), info['episode'], self.duration, found)
                if self.play_info is info:
                    self.marks = found
        except Exception as error:
            loader.log('Intro nachsehen: %r' % error, xbmc.LOGERROR)

    def opening(self, info):
        """„Intro überspringen“: Steht in aska.now.intro etwas, zeigt der Skin den Knopf."""
        window = loader.home()
        learner = self.learner
        if learner:
            go = bool(window.getProperty('aska.now.go'))
            pressed = go or bool(window.getProperty('aska.now.skip'))   # skip: der Skin bis 0.3.4 springt selbst
            if pressed:
                window.clearProperty('aska.now.go')
                window.clearProperty('aska.now.skip')
            exact = go and self.spot and self.spot[0] - 2 <= self.position < self.spot[1]
            if exact:   # die Stelle steht fest, zu lernen gibt es nichts
                learner.over, self.own, go = True, 1, False
                target = max(self.position, self.spot[1] - self.early)
                self.jumped = self.position, target, time.time(), 0
                self.leap(target - self.getTime())
                pressed = False
            if go:
                learner.restart()
            learner.look(self.position, not xbmc.getCondVisibility('Player.Caching | Player.Seeking'))
            if learner.done(pressed):
                loader.log('Intro dieser Serie: %.1f Sekunden' % intro.length(info['key']))
            if go:
                self.leap(intro.length(info['key']))
            if learner.over:
                self.over = (info['key'], info['episode'].get('id'))
        inside = self.inside()
        seconds = round(self.spot[1] - self.spot[0]) if inside else intro.length(info['key']) if learner and not learner.over and self.position < INTRO < self.duration else 0
        text = str(seconds or '')
        if window.getProperty('aska.now.intro') != text:
            window.setProperty('aska.now.intro', text)

    def arrive(self):
        """Nach dem Sprung über das Intro: Manche Streams rasten erst an der nächsten festen Stelle ein, oft Sekunden später.

        Liegt sie hinter dem Intro, geht es auf die Stelle davor zurück."""
        before, target, since, tries = self.jumped
        if time.time() - since < 1.2 or xbmc.getCondVisibility('Player.Caching | Player.Seeking'):
            return
        if self.spot and self.position > self.spot[1] + 2 and tries < 2:
            tries += 1
            self.jumped, self.own = (before, target, time.time(), tries), 1
            try:
                self.seekTime(max(before, target - 6 * tries))
            except RuntimeError:
                self.jumped = None
            return
        self.jumped, self.landing = None, self.position
        marks.landed(before, target, self.position)

    def inside(self):
        """Läuft gerade das Intro? Nicht mehr, wenn es schon übersprungen ist, außer man spult davor zurück."""
        return (self.spot and self.learner and self.spot[0] - .5 <= self.position < self.spot[1] - self.early - 3
                and not self.jumped and not (self.landing and self.position >= self.landing - 2))

    def leap(self, seconds):
        """seekTime() trifft die Stelle genau, der Befehl Seek() landet erst am nächsten Einstiegspunkt des Videos."""
        try:
            if seconds:
                self.seekTime(min(self.getTime() + seconds, self.getTotalTime() - 5))
        except RuntimeError:
            pass

    def onPlayBackSeek(self, at, offset):
        if self.own:
            self.own = 0
        elif self.learner and (at - offset) / 1000 < INTRO:
            self.learner.jump((at - offset) / 1000, at / 1000)

    @staticmethod
    def works(info):
        if health.worked(info):
            loader.publish()   # ein Anbieter oder Titel ist wieder da

    def look_ahead(self, info):
        """Letzte Folge der Staffel: Gibt es noch eine Staffel?"""
        try:
            queue = seasons.after(info['own'], info['episode']) if info.get('own') else []
        except Exception as error:
            loader.log('Nächste Staffel: %r' % error, xbmc.LOGERROR)
            return
        if queue and self.play_info is info:
            info['queue'] = queue
            self.announce(info)

    def prepare(self, info):
        """Die nächste Folge samt Link holen und prüfen, ob er geht. Klappt es nicht, geht es am Ende weiter wie immer."""
        try:
            loader.home().setProperty('aska.ahead.busy', '1')
            entry, usual = store.title(info['key']), play.homeward(info)
            part, own = usual['queue'][0], {'name': usual['source'], 'path': usual.get('own', ''), 'ids': usual.get('ids')}
            target = entry and play.first(part['path'], part['dir'], like=usual.get('label') or '')
            following = entry and play.describe(entry, target or {'path': part['path']}, own, part, usual['queue'][1:])
            if entry and not target:
                following = play.another(following)
            begin = following
            while following and self.play_info is info:
                if self.fetch(info, following):
                    return self.keep(info, following)
                if not crawler.online():
                    break
                following = play.another(following)
            # Nichts bestanden? Vielleicht lag es an der Prüfung: dann den ersten nehmen wie er ist
            if begin and not self.ahead and self.play_info is info and self.fetch(info, begin, check=False):
                loader.log('Nächste Folge: kein geprüfter Link')
                self.keep(info, begin)
        except Exception as error:
            loader.log('Nächste Folge vorbereiten: %r' % error, xbmc.LOGERROR)
        finally:
            if self.play_info is info:
                loader.home().clearProperty('aska.ahead.busy')

    def keep(self, info, following):
        if self.play_info is info:
            self.ahead = dict(following, prepared=True)
            threading.Thread(target=self.warm, args=(following,), daemon=True).start()
            loader.home().setProperty('aska.ahead.ready', json.dumps(self.ahead))
            loader.log('Nächste Folge ist vorbereitet')

    @staticmethod
    def warm(following):
        """Die Zeiten der nächsten Folge schon nachsehen: Manches Intro beginnt sofort."""
        try:
            marks.find(store.title(following['key']), following['episode'])
        except Exception as error:
            loader.log('Intro nachsehen: %r' % error, xbmc.LOGERROR)

    def fetch(self, info, following, check=True):
        """Legt das Video in Kodis Wiedergabeliste. Bietet das Add-on mehrere Server an, kommen nacheinander ein paar davon dran."""
        path = following['path']
        if not path.startswith('plugin://'):
            why = probe.dead(path) if check else ''
            if why:
                loader.log('Nächste Folge, Link geht nicht: %s' % why)
            elif self.play_info is info:
                queue = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
                queue.clear()
                queue.add(path, xbmcgui.ListItem(path=path))
            return not why
        like, tried = asking.remembered(path) or [following.get('label') or info.get('label', '')], []
        while self.play_info is info:
            answer = self.ask_ahead(path, like, check)
            if answer.get('ok') or not check:
                return bool(answer.get('ok'))
            chosen = answer.get('chosen') or []
            loader.log('Nächste Folge, Link geht nicht: %s %s' % (' / '.join(chosen), answer.get('why', '')))
            tried += chosen[-1:]
            left = probe.spare(answer.get('rows') or [], chosen[-1], tried) if chosen and answer.get('why') else []
            if not left or len(tried) >= SERVERS or not crawler.online():
                return False
            like = chosen[:-1] + left[:1]
        return False

    def ask_ahead(self, path, like, check):
        """Lässt das Add-on seinen Link auflösen, siehe ahead.py. -> {ok, why, chosen, rows}"""
        window, file, own = loader.home(), self.getPlayingFile(), str(time.time())
        window.clearProperty('aska.ahead.done')
        window.setProperty('aska.ahead', json.dumps({'id': own, 'path': path, 'file': file, 'like': like, 'check': check}))
        xbmc.executebuiltin('RunScript(%s)' % os.path.join(store.addon_path(), 'ahead.py'))
        for _ in range(4 * 60):
            xbmc.sleep(250)
            done = json.loads(window.getProperty('aska.ahead.done') or '{}')
            if done.get('id') == own:
                return done
            if not self.play_info:
                break
        window.clearProperty('aska.ahead')   # dauert zu lange: Das Ergebnis zählt nicht mehr
        return {}

    def german(self):
        """Hat das Video mehrere Tonspuren, läuft die deutsche."""
        try:
            index = speech.german(self.getAvailableAudioStreams())
            if index is not None and index != speech.current('audiostream'):
                self.setAudioStream(index)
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
        info, self.play_info, self.ahead = self.play_info, None, None
        for name in ('aska.ahead', 'aska.ahead.ready', 'aska.ahead.busy'):
            loader.home().clearProperty(name)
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
        ran = self.play_info and self.duration   # sonst brach nur das Laden ab
        self.finish(False)
        if ran:
            self.left()

    @staticmethod
    def left():
        """Es kommt nichts mehr nach: Darauf wartet ui.Detail.accompany."""
        if not loader.home().getProperty('aska.play'):
            loader.home().setProperty('aska.left', '1')

    def onPlayBackEnded(self):
        info, position, duration, ahead = self.play_info, self.position, self.duration, self.ahead
        if not info:
            return
        # Manche Anbieter zeigen statt des Videos einen kurzen Hinweis, andere brechen mittendrin ab
        hint = 0 < duration < 60 and ((info.get('episode') or {}).get('runtime') or (store.title(info['key']) or {}).get('runtime') or 0) >= 300
        end = position / duration >= .9 if duration else time.time() - info['at'] > 300
        self.finish(end and not hint)
        if hint or not end:
            threading.Thread(target=self.broken, args=(info, 0 if hint else position), daemon=True).start()
            return
        if position <= WORKS:
            self.works(info)
        if ahead and self.free() and loader.idle() < ALONE:   # früher zu Ende als angegeben
            play.go_ahead(ahead)
        elif info.get('episode') and loader.idle() < ALONE:
            threading.Thread(target=self.follow, args=(info,), daemon=True).start()
        else:
            self.left()

    def onPlayBackError(self):
        info, position = self.play_info, self.position
        self.finish(False)
        if info:
            threading.Thread(target=self.broken, args=(info, position), daemon=True).start()

    # Wie es weitergeht -------------------------------------------------------------------
    def free(self):
        """Startet oder läuft gerade nichts anderes?"""
        return not loader.home().getProperty('aska.play') and (not self.isPlaying() or self.outgoing(time.time()))

    def outgoing(self, at):
        """Läuft noch das Video von vorher, obwohl danach (at) schon etwas Neues gestartet wurde? Das Neue lieferte dann noch kein Bild."""
        try:
            return bool(self.leaving and self.play_info is self.leaving and self.leaving['at'] < at and self.duration
                        and abs(self.getTotalTime() - self.duration) < 1 and self.getTime() >= self.position - 1)
        except RuntimeError:
            return False

    def follow(self, info):
        try:
            if not info.get('queue') and info.get('own'):   # die nächste Staffel war noch nicht nachgesehen
                info['queue'] = seasons.after(info['own'], info['episode'])
            if not info.get('queue'):
                return self.left()   # letzte Folge der Serie
            if self.free() and not play.follow(info, self.free) and self.free():
                self.silent('Die nächste Folge lässt sich gerade nicht abspielen.')
                self.left()
        except Exception as error:
            loader.log('Nächste Folge: %r' % error, xbmc.LOGERROR)

    def broken(self, info, position=0):
        """Ein Link geht nicht: merken und den nächsten versuchen."""
        try:
            xbmc.sleep(300)
            if not self.free():
                return
            if not crawler.online():
                self.silent('Kein Internet.')
                return
            if position <= WORKS and self.asked.failed(info):   # der gemerkte Anbieter geht hier nicht: jetzt doch fragen
                loader.log('Der gemerkte Anbieter geht hier nicht')
                play.again(info, position)
                return
            if info.get('prepared') and position <= WORKS:   # der vorbereitete Link gilt vielleicht nur kurz: denselben frisch holen
                loader.log('Vorbereiteter Link geht nicht, noch einmal')
                play.again(info, position)
                return
            info = dict(info, resume=position if position > 30 else info.get('resume', 0))
            loader.log('Link geht nicht: %s, %s' % (info['source'], info.get('label') or info['key']))
            # Wer schon eine Weile lief, ist nicht kaputt, da ist nur die Leitung abgerissen
            if position <= WORKS and health.failed(info):
                loader.log('%s ist nach vielen Fehlern einen Tag lang draußen' % info['source'])
                loader.publish()
            if play.other(info, self.free) or not self.free():
                return
            # Von einer Serie lief schon einmal etwas? Dann ist nur diese Folge kaputt
            if not (info.get('episode') and store.progress(info['key'])) and position <= WORKS and len(info['tried']) + 1 < play.TRIES:
                health.hopeless(info['key'])
                loader.publish()
            self.silent('Dazu funktioniert gerade kein Link.')
        except Exception as error:
            loader.log('Nächster Link: %r' % error, xbmc.LOGERROR)

    tell = None   # gibt Meldungen ans Handy weiter

    def silent(self, text):
        loader.home().setProperty('aska.left', 'fail')
        if self.tell:
            self.tell(text)
        xbmcgui.Dialog().notification('Aska', text, xbmcgui.NOTIFICATION_INFO, 4000, False)

    def attend(self, running):
        """Kodi meldet nicht, wenn ein Link nichts liefert. Hier fällt es auf: gestartet, aber es passiert nichts."""
        at = said = 0
        quiet, cancelled, message, busy, pressed = None, False, '', None, False
        while running():
            xbmc.sleep(60 if self.asked.now else 250)   # eine Auswahl ist offen: genau mitlesen, was gewählt wird
            raw = loader.home().getProperty('aska.play')
            if not raw:
                self.hush()
                continue
            info = json.loads(raw)
            if info['at'] <= self.begun:      # von einem Add-on gelöscht und wieder eingesetzt
                loader.home().clearProperty('aska.play')
                continue
            if info['at'] != at:
                at, quiet, cancelled, message, said = info['at'], None, False, '', 0
                busy, pressed = None, False
                self.asked.begin(info)
                self.leaving = self.play_info
            self.asked.look()
            see, age, idle = xbmc.getCondVisibility, time.time() - at, xbmc.getGlobalIdleTime()
            # „Zurück“ bricht das Laden ab, Kodi zeigt das aber erst, wenn das Add-on fertig ist. Also Tasten am Ladekreis merken
            busy = (busy or time.time()) if see('Window.IsTopMost(busydialog)') else None
            pressed = pressed or bool(busy) and time.time() - idle - 1 > busy
            if see('Window.IsActive(okdialog)'):
                own = xbmc.getInfoLabel('Control.GetLabel(1)') == xbmc.getLocalizedString(16026)
                said, message, quiet, pressed = said + 1 if own else 0, 'ok', None, False
                if said > 2:   # Kodis eigene Meldung „Wiedergabe fehlgeschlagen“
                    xbmc.executebuiltin('Dialog.Close(okdialog,true)')
                    self.give_up(raw, info, False)
                continue
            media = see('Player.HasMedia') and not self.outgoing(info['at'])
            if media or see('System.HasActiveModalDialog'):
                quiet, message = None, '' if media else message
                continue
            if quiet is None:
                # Gerade eben eine Taste gedrückt? Dann hat jemand abgebrochen. Ein „OK“ unter einer Meldung zählt nicht
                quiet, cancelled = time.time(), pressed or message != 'ok' and idle < 2 and idle + 1 < age
            if time.time() - quiet > QUIET:
                self.give_up(raw, info, cancelled)

    def give_up(self, raw, info, cancelled):
        if loader.home().getProperty('aska.play') != raw:
            return
        loader.home().clearProperty('aska.play')
        if cancelled:
            loader.home().setProperty('aska.left', 'fail')
        else:
            threading.Thread(target=self.broken, args=(info,), daemon=True).start()


CALM = 'VideoPlayer.IsFullscreen + !System.HasModalDialog + !Window.IsVisible(videoosd) + !Player.Paused + !Player.Caching + !Player.Seeking'


class Ending:
    """Der Abspann: An der gemerkten Stelle erscheint „Nächste Folge“ und startet sie gleich von selbst."""

    def __init__(self, player, info):
        self.player, self.info, self.window = player, info, None
        self.rest = outro.length(info['key']) if info.get('episode') else 0
        self.since, self.over, self.known = None, False, None

    def measure(self):
        """Sobald Dauer und Zeiten da sind: Wo liegen Intro und Abspann in diesem Video?"""
        player = self.player
        if player.marks and player.duration and self.known != (id(player.marks), player.duration):
            self.known = id(player.marks), player.duration
            player.spot, end = marks.fit(player.marks, player.duration)
            self.rest = outro.choose(self.info['key'], end) if self.info.get('episode') else 0
            marks.note((store.title(self.info['key']) or {}).get('title', ''), 'Folge %s' % (self.info.get('episode') or {}).get('number', '?'), player.marks, player.duration, player.spot)

    def look(self):
        """Regelmäßig aufrufen, immer aus demselben Faden: Nur dort kommen die Tasten des Fensters an."""
        self.measure()
        at, home = self.player.position, loader.home()
        inside = self.rest and self.info.get('queue') and 0 < self.player.duration - at < self.rest and at > 60
        if not inside or self.over or loader.home().getProperty('aska.play'):
            self.over = self.over and bool(inside)   # zurückgespult: dann noch einmal
            return self.close()
        said = home.getProperty('aska.now.outro.go') or self.window and self.window.said
        if not self.window:
            if loader.idle() >= ALONE or not xbmc.getCondVisibility(CALM):
                return None
            home.clearProperty('aska.now.outro.go')
            home.setProperty('aska.now.outro', '1')
            self.since = at
            self.window = ui.Outro('script-aska-outro.xml', store.addon_path(), 'Default', '1080i')
            self.window.show()
            return None
        part = (at - self.since) / outro.WAIT
        if part < 0 or part > 3:   # gespult: von hier an neu zählen
            self.since, part = at, 0
        self.window.fill(part)
        if not said and part < 1:
            return None
        self.over = True
        self.close()
        if outro.answer(self.info['key'], said != 'stay'):
            self.player.silent('Der Abspann läuft bei dieser Serie wieder normal.')
        if said != 'stay':
            ahead, self.player.ahead = self.player.ahead, None
            if ahead:
                play.go_ahead(ahead)
            else:
                threading.Thread(target=self.follow, daemon=True).start()
        return None

    def follow(self):
        if not play.follow(self.info):
            self.player.silent('Die nächste Folge lässt sich gerade nicht abspielen.')

    def close(self):
        if self.window:
            self.window.close()
            self.window = None
            for name in ('outro', 'outro.go'):
                loader.home().clearProperty('aska.now.' + name)


class Beginning:
    """Das Intro: „Intro überspringen“ erscheint für ein paar Sekunden von selbst. Danach steht der Knopf noch in der Leiste."""
    STAY = 10

    def __init__(self, player, info):
        self.player, self.info, self.window = player, info, None
        self.since, self.over = 0, False

    def look(self):
        """Regelmäßig aufrufen, aus demselben Faden wie bei Ending.

        Steht die Stelle fest, zählt nur sie: Wer zurückspult, bekommt den Knopf wieder, auch wenn er das Intro schon einmal übersprungen hat."""
        player, home = self.player, loader.home()
        inside = player.inside() and not home.getProperty('aska.play')
        if not inside or self.over:
            self.over = self.over and bool(inside)
            return self.close()
        if not self.window:
            if xbmc.getCondVisibility(CALM):
                self.since = time.time()
                self.window = ui.Intro('script-aska-intro.xml', store.addon_path(), 'Default', '1080i')
                self.window.show()
            return None
        said = self.window.said
        if not said and time.time() - self.since < self.STAY:
            return None
        self.over = True
        self.close()
        if said == 'go':
            home.setProperty('aska.now.go', '1')
        elif said != 'zu' and said:   # eine andere Taste gilt dem Video, als wäre der Knopf nicht da
            for _ in range(20):   # erst wenn er wirklich weg ist, sonst geht die Taste verloren
                if not xbmc.getCondVisibility('System.HasModalDialog'):
                    break
                xbmc.sleep(50)
            if said == 'osd':
                xbmc.executebuiltin('ActivateWindow(videoosd)')
            else:
                player.leap(-10 if said == 'left' else 10)
        return None

    def close(self):
        if self.window:
            self.window.close()
            self.window = None


class Monitor(xbmc.Monitor):
    wanted = 'refresh'   # beim Start weiterlesen, wo es aufgehört hat

    def onNotification(self, sender, method, data):
        if sender == store.ADDON_ID and method.endswith(('refresh', 'reload')):
            self.wanted = 'reload' if method.endswith('reload') or self.wanted == 'reload' else 'refresh'


SECTIONS = ('start', 'movies', 'series', 'anime', 'favs')


def lost(window):
    """Welche Merkwerte fehlen? Manche Add-ons löschen alles auf der Startseite, auch Fremdes."""
    gone = [name for name in loader.FIXED if not window.getProperty('aska.' + name)]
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


def read(window, monitor, me, everything):
    """Liest, was zu lesen ist. Bricht ab, wenn sich die Quellen geändert haben; die Schleife startet dann neu."""
    try:
        crawler.Crawler(lambda: monitor.abortRequested() or monitor.wanted or window.getProperty('aska.alive') not in ('', me)).run(everything)
    except Exception as error:  # der Dienst muss weiterlaufen
        loader.log('Einlesen fehlgeschlagen: %r' % error, xbmc.LOGERROR)


def main(window):
    """Läuft als Dienst oder vom Skin gestartet. Der zuletzt gestartete Lauf löst einen älteren ab."""
    me = '%d' % time.time_ns()
    window.setProperty('aska.alive', me)
    window.clearProperty('aska.pause')
    monitor, player = Monitor(), Player()
    phone = remote.Remote(player)
    announce(window)
    threading.Thread(target=switch.check, daemon=True).start()
    intro.tidy()
    keys.check()
    threading.Thread(target=player.attend, args=(lambda: not monitor.abortRequested() and window.getProperty('aska.alive') in ('', me),), daemon=True).start()
    last = time.time()
    section, losses, reader = 'start', 0, None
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
        typing = window.getProperty('aska.typing')
        if typing.isdigit() and time.time() - int(typing) > 15:
            window.clearProperty('aska.typing')  # Suche abgebrochen: Tastatur wieder sichtbar machen
        player.tick()
        phone.tick()
        if reader and reader.is_alive():
            continue
        if monitor.wanted or time.time() - last > LOOK and not player.isPlaying():
            everything, monitor.wanted, last = monitor.wanted == 'reload', '', time.time()
            # Eigener Faden: Das Lesen dauert Minuten, so lange muss diese Schleife weiter aufpassen
            reader = threading.Thread(target=read, args=(window, monitor, me, everything), daemon=True)
            reader.start()
    if monitor.abortRequested():
        # Kodi tauscht den Helfer gleich aus: Die Reihen dürfen ihn so lange nicht fragen
        window.setProperty('aska.pause', '1')
    phone.stop()
    player.finish(False)
