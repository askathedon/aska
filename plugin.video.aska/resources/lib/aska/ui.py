"""Fenster von Aska. Das Aussehen liegt im Skin (script-aska-*.xml), hier steckt nur das Verhalten."""
import collections
import threading
import time

import xbmc
import xbmcgui

from . import finder, health, items, library, lists, loader, marks, remote, seasons, secure, store
from . import titles as T

COVER = 290   # hält die Auswahl, solange das Ladebild steht
BACK = (9, 10, 92, 216, 247, 257, 275, 61467, 61448)
NAV = {9001: 'search', 9002: 'start', 9003: 'movies', 9004: 'series', 9005: 'anime', 9006: 'favs',
       9007: 'settings', 9008: 'power'}


def _item(label, **props):
    item = xbmcgui.ListItem(label, offscreen=True)
    item.setProperties({k: str(v) for k, v in props.items()})
    return item


class Window(xbmcgui.WindowXML):
    """Gemeinsames Verhalten: Zurück-Taste und Seitenleiste."""
    target = ''
    ROWS = (500, 711, 712, 713, 714, 715)   # Reihen mit Titeln

    def onAction(self, action):
        if action.getId() in BACK and not self.rewind():
            self.close()

    def rewind(self):
        """Zurück in einer Reihe führt erst an ihren Anfang."""
        try:
            box = self.getControl(self.getFocusId()) if self.getFocusId() in self.ROWS else None
            if not box or box.getSelectedPosition() < 1:
                return False
            box.selectItem(0)
            return True
        except RuntimeError:
            return False

    def onClick(self, control):
        if control in NAV:
            self.target = NAV[control]
            self.close()
        else:
            self.clicked(control)

    def clicked(self, control):
        pass

    def fill(self, control, rows):
        box = self.getControl(control)
        box.reset()
        box.addItems(rows)

    def focus(self, control):
        try:
            self.setFocusId(control)
        except RuntimeError:
            pass


class Picker(xbmcgui.WindowXMLDialog):
    index = -1

    def setup(self, entry, text, rows):
        self.entry, self.text, self.rows = entry, text, rows
        return self

    def onInit(self):
        self.setProperty('title', self.entry['title'])
        self.setProperty('text', self.text)
        self.setProperty('poster', self.entry['art'].get('poster', ''))
        box = self.getControl(600)
        box.addItems([_item(a, info=b) for a, b in self.rows])
        self.setFocusId(600)

    def onAction(self, action):
        if action.getId() in BACK:
            self.close()

    def onClick(self, control):
        if control == 600:
            self.index = self.getControl(600).getSelectedPosition()
            self.close()


def pick(entry, text, rows):
    dialog = Picker('script-aska-source.xml', store.addon_path(), 'Default', '1080i').setup(entry, text, rows)
    dialog.doModal()
    index = dialog.index
    del dialog
    return index


class Detail(Window):
    def setup(self, entry, going=False):
        """going: gleich weiterschauen. Statt der Seite steht dann ein Ladebild da, bis das Video läuft. Beim Rausgehen ist die Seite schon da."""
        self.going, self.cover, self.closed = going, False, False
        entry = dict(entry, src=health.usable(entry['src']))   # ausgefallene Anbieter gar nicht erst zeigen
        self.entry, self.other, self.ready = entry, '', False
        self.is_series = entry['area'] in ('series', 'anime_series') and entry['src'][0]['dir']
        saved = store.progress(entry['key']) or {}
        names = [s['name'] for s in entry['src']]
        self.source = names.index(saved['source']) if saved.get('source') in names else 0
        self.tabs, self.episodes, self.links, self.tab, self.job, self.steps = [], [], [], 0, 0, 0
        return self

    # Aufbau ------------------------------------------------------------------------------
    def onInit(self):
        if self.cover:   # das Video war gleich wieder weg: accompany entscheidet
            return
        if self.ready:  # zurück aus der Wiedergabe
            if self.getFocusId() in (0, COVER):
                self.focus(201)
            xbmc.sleep(300)
            self.update_buttons()
            if self.is_series and self.tabs:
                self.show_episodes(keep=True)
            return
        self.ready = True
        entry = self.entry
        kind = T.AREA_NAMES[entry['area']]
        kind = {'Filme': 'FILM', 'Serien': 'SERIE', 'Anime-Filme': 'ANIME-FILM', 'Anime-Serien': 'ANIME-SERIE'}[kind]
        for name, value in (('kind', kind), ('title', entry['title']), ('year', entry['year'] or ''),
                            ('mpaa', entry['mpaa']), ('meta', lists.meta(entry)),
                            ('rating', ('%.1f' % entry['rating']).replace('.', ',') if entry['rating'] else ''),
                            ('plot', entry['plot'] or 'Zu diesem Titel liefert das Add-on keine Beschreibung.'),
                            ('cast', ', '.join(entry['cast'][:4])),
                            ('fanart', entry['art'].get('fanart') or entry['art'].get('landscape', '')),
                            ('series', '1' if self.is_series else ''),
                            ('many', '1' if len(entry['src']) > 1 else '')):
            self.setProperty(name, str(value))
        if self.going:
            self.start()
        else:
            self.present()

    def present(self):
        self.setProperty('starting', '')
        self.update_buttons()
        self.focus(201)
        rows = [items.title_item(e) for e in lists.similar(self.entry)]
        self.setProperty('similar', '1' if rows else '')
        self.fill(500, rows)
        if self.is_series:
            self.load_source()
        else:
            self.vendors()

    def start(self):
        """Aus „Weiterschauen“: sofort die Folge"""
        from . import play
        self.going, self.cover = False, True
        code = lists.episode_code((store.progress(self.entry['key']) or {}).get('episode') or {})
        self.setProperty('starting', '%s wird geladen …' % code if code else 'Wird geladen …')
        self.focus(COVER)
        if play.carry_on(self.entry['key']):
            threading.Thread(target=self.accompany, args=(play.START,), daemon=True).start()
        else:
            self.close()

    def accompany(self, longest):
        """Nimmt das Ladebild weg, sobald das Video davor liegt. Startet keines, geht es zurück zum Start."""
        home, monitor, see = loader.home(), xbmc.Monitor(), xbmc.getCondVisibility
        ran = idle = 0
        while ran < 5:
            if monitor.waitForAbort(.2) or self.closed:
                return
            if see('Window.IsActive(fullscreenvideo)'):
                ran, idle = ran + .2, 0
                continue
            left, idle = home.getProperty('aska.left'), idle + .2
            if left == 'fail' or idle > longest:
                self.close()
                return
            if left and not home.getProperty('aska.play') and not see('Player.HasVideo'):   # gleich wieder verlassen
                break
        self.cover = False
        self.present()

    def close(self):
        if self.cover and not self.closed:   # „Zurück“ beim Laden: Das Video soll nicht später doch noch aufgehen
            from . import play
            play.cancel()
        self.closed = True
        super().close()

    # Anbieter und Links bei Filmen -------------------------------------------------------
    def vendors(self):
        """Oben die Add-ons, die den Film haben, darunter die Links oder Server des gewählten Add-ons."""
        names, rows = collections.Counter(), []
        for own in self.entry['src']:
            name = ' · '.join(x for x in (own['name'], own['quality']) if x)
            names[name] += 1
            rows.append(_item('%s %d' % (name, names[name]) if names[name] > 1 else name))
        self.chips = [r.getLabel() for r in rows]
        self.setProperty('film', '1')
        self.setProperty('vendors', '1' if len(rows) > 1 else '')
        self.fill(310, rows)
        self.getControl(310).selectItem(self.source)
        self.load_links()

    def load_links(self):
        own = self.entry['src'][self.source]
        self.links = []
        self.setProperty('links', '')
        self.setProperty('empty', '')
        self.setProperty('vendor', self.chips[self.source])
        self.update_buttons()
        if own['dir']:
            self.background(self.read_links, own['path'])

    def read_links(self, path):
        from . import play
        return health.order(play.links(path))

    def show_links(self):
        rows = []
        for link in self.links:
            data = loader.to_row(link)
            rows.append(_item(T.clean(link['label']), info=' · '.join(x for x in (data['quality'], data['lang']) if x)))
        self.setProperty('empty', '' if rows else '1')
        self.setProperty('links', '1' if len(rows) > 1 else '')
        if len(rows) > 1:
            self.setProperty('vendors', '1')
        self.fill(410, rows)

    def play_film(self):
        from . import play
        if len(self.links) > 1:
            link = play.choose_link(self.entry, self.links)
            if link:
                play.link(self.entry, self.entry['src'][self.source], link)
        elif self.links:
            play.link(self.entry, self.entry['src'][self.source], self.links[0])
        else:
            play.movie(self.entry, self.entry['src'][self.source])

    def update_buttons(self):
        saved = store.progress(self.entry['key']) or {}
        going = bool(saved.get('path')) and not saved.get('done')
        label = 'Abspielen'
        if going and saved.get('episode'):
            code = lists.episode_code(saved['episode'])
            label = '%s %s' % (code, 'fortsetzen' if saved.get('pos') else 'abspielen')
        elif going:
            label = 'Fortsetzen'
        self.setProperty('play', label)
        self.setProperty('going', '1' if going and saved.get('pos') else '')
        self.setProperty('fav', '1' if store.is_fav(self.entry['key']) else '')
        hidden = store.is_hidden(self.entry)
        self.setProperty('hide', 'Einblenden' if hidden else 'Ausblenden')
        self.setProperty('hideicon', 'aska/icons/%s.png' % ('plus' if hidden else 'x'))
        self.setProperty('source', self.entry['src'][self.source]['name'])

    # Staffeln und Folgen, im Hintergrund geladen -----------------------------------------
    def background(self, work, *args):
        self.job += 1
        job = self.job
        self.setProperty('busy', '1')

        def run():
            try:
                result = work(*args)
            except Exception as error:
                loader.log('Folgen laden: %r' % error, xbmc.LOGERROR)
                result = None
            if job == self.job:  # sonst wurde inzwischen etwas anderes gewählt
                self.setProperty('busy', '')
                self.loaded(work, result)
        threading.Thread(target=run, daemon=True).start()

    def loaded(self, work, result):
        if work == self.read_links:
            if T.is_show_content(result or []):   # das Add-on zeigt eine Serie zwischen seinen Filmen
                return self.turn()
            self.links = result or []
            self.show_links()
        elif work == self.read_tabs:
            self.tabs = result or []
            self.setProperty('empty', '' if self.tabs else '1')
            self.fill(300, [_item(t['label']) for t in self.tabs])
            if self.tabs:
                saved = (store.progress(self.entry['key']) or {}).get('episode') or {}
                self.tab = next((i for i, t in enumerate(self.tabs) if saved.get('tab') == t['label']), 0)
                self.getControl(300).selectItem(self.tab)
                self.open_tab(self.tab)
        else:
            self.episodes = result or []
            self.setProperty('empty', '' if self.episodes else '1')
            self.show_episodes()

    def turn(self):
        """Doch eine Serie: dieselbe Seite noch einmal, mit Staffeln und Folgen."""
        own = self.entry['src'][self.source]
        store.write('moves', list(dict.fromkeys(store.read('moves', []) + [own['path']])))
        loader.request_refresh()
        entry = store.title(finder.as_show(dict(self.entry, src=[own])))
        for name in ('film', 'vendors', 'links', 'empty', 'vendor'):
            self.setProperty(name, '')
        self.setup(entry)
        self.onInit()

    def load_source(self):
        self.tabs, self.episodes = [], []
        self.fill(300, [])
        self.fill(400, [])
        self.background(self.read_tabs, self.entry['src'][self.source]['path'])

    def read_tabs(self, path):
        return seasons.tabs(path)

    def open_tab(self, index):
        self.tab = index
        self.setProperty('tab', self.tabs[index]['label'])
        self.background(self.read_episodes, index)

    def read_episodes(self, index):
        return seasons.episodes(self.tabs[index])

    def show_episodes(self, keep=False):
        saved = store.progress(self.entry['key']) or {}
        seen = saved.get('seen', {})
        rows, current = [], 0
        for pos, ep in enumerate(self.episodes):
            at, total = seen.get(ep['id'], (0, 0))
            percent = int(100 * at / total) if total else 0
            if percent >= 93:
                sub = 'gesehen'
            elif percent:
                sub = 'noch ' + lists.runtime(total - at)
            else:
                sub = lists.runtime(ep['runtime']) if ep['runtime'] else ''
            name = ep['title'] if ep['title'][:1].isdigit() else '%d. %s' % (ep['number'], ep['title'])
            item = _item(name, sub=sub, percent=percent or '')
            item.setArt({'landscape': ep['thumb'] or self.entry['art'].get('landscape', '')})
            rows.append(item)
            if (saved.get('episode') or {}).get('id') == ep['id']:
                current = pos
        box = self.getControl(400)
        if keep:
            current = max(current, 0)
        self.fill(400, rows)
        if rows:
            box.selectItem(current)

    # Bedienung ---------------------------------------------------------------------------
    def onAction(self, action):
        super().onAction(action)
        if self.is_series and not self.cover:   # wer kurz auf einer Folge stehen bleibt, startet sie wohl gleich
            self.steps += 1
            timer = threading.Timer(1, self.warm, (self.steps,))
            timer.daemon = True
            timer.start()

    def warm(self, step):
        """Holt die Links der markierten Folge schon jetzt."""
        from . import play
        try:
            if step != self.steps or self.getFocusId() != 400 or xbmc.getCondVisibility('Player.HasVideo'):
                return
            episode = self.episodes[self.getControl(400).getSelectedPosition()]
            if episode['dir']:
                play.links(episode['path'])
        except (RuntimeError, IndexError):   # Fenster zu oder andere Staffel
            pass

    def clicked(self, control):
        from . import play
        if self.cover:
            return
        saved = store.progress(self.entry['key']) or {}
        going = bool(saved.get('path')) and not saved.get('done')
        if control == 201:
            if going and saved.get('episode'):
                self.play_episode(saved['episode'], saved.get('pos', 0))
            elif self.is_series:
                if self.episodes:
                    self.play_episode(self.episodes[0], 0)
            elif going:
                play.movie(self.entry, resume=True)
            else:
                self.play_film()
        elif control == 202:
            if self.is_series:
                self.play_episode(saved.get('episode') or self.episodes[0], 0)
            else:
                self.play_film()
        elif control == 203:
            store.toggle_fav(self.entry)
            loader.bump_history()
            self.update_buttons()
        elif control == 205:
            store.toggle_hidden(self.entry)
            self.update_buttons()
            loader.publish()
            loader.bump_history()
        elif control == 204:
            chosen = play.choose_source(self.entry)
            if chosen:
                self.source = self.entry['src'].index(chosen)
                self.update_buttons()
                self.load_source()
        elif control == 310:
            self.source = self.getControl(310).getSelectedPosition()
            self.load_links()
        elif control == 410:
            play.link(self.entry, self.entry['src'][self.source], self.links[self.getControl(410).getSelectedPosition()])
        elif control == 300:
            self.open_tab(self.getControl(300).getSelectedPosition())
        elif control == 400:
            ep = self.episodes[self.getControl(400).getSelectedPosition()]
            at, total = saved.get('seen', {}).get(ep['id'], (0, 0))
            self.play_episode(ep, at if total and at / total < 0.93 else 0)
        elif control == 500:
            self.other = self.getControl(500).getSelectedItem().getProperty('key')
            self.close()

    def play_episode(self, ep, resume):
        from . import play
        ids = [e['id'] for e in self.episodes]
        pos = ids.index(ep['id']) if ep['id'] in ids else -1
        queue = self.episodes[pos + 1:pos + 31] if pos >= 0 else []
        if pos < 0:  # Folge aus einer anderen Staffel als der angezeigten
            queue = (store.progress(self.entry['key']) or {}).get('queue')
        play.episode(self.entry, ep, queue, self.entry['src'][self.source]['name'], resume)


class Search(Window):
    LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜß'
    DIGITS = '1234567890.,:!?&-+\'"()/#%*@_=;'
    text, digits, ready, job = '', False, False, 0

    def onInit(self):
        if self.ready:
            return
        self.ready = True
        self.keys()
        self.show()
        self.focus(700)

    def keys(self):
        self.fill(700, [_item(c) for c in (self.DIGITS if self.digits else self.LETTERS)])
        self.setProperty('switch', 'ABC' if self.digits else '123')

    def show(self, deep=False):
        self.setProperty('text', self.text)
        found = lists.search(self.text, deep=deep)
        total, self.shown = 0, set()
        for control, area in ((711, 'movies'), (712, 'series'), (713, 'anime_series'), (714, 'anime_movies')):
            rows = found.get(area, []) if self.text else lists.suggestions((area,), 20)
            total += len(rows)
            self.setProperty('count%d' % control, (str(len(rows)) if self.text else ' ') if rows else '')
            self.shown.update(e['key'] for e in rows)
            self.fill(control, [items.title_item(e) for e in rows])
        self.total = total
        self.setProperty('none', '1' if self.text and not total else '')
        recent = store.read('searches', [])
        self.setProperty('recent', '1' if recent else '')
        self.fill(720, [_item(t) for t in recent[:3]])

    def type(self, text):
        self.text = text.lstrip()
        self.job += 1   # Treffer einer laufenden Suche gehören zum alten Text
        self.extra([], '')
        self.show()

    # Suche in anderen Add-ons, im Hintergrund ---------------------------------------------
    def extra(self, found, hint, busy=False):
        rows = [e for e in found if e['key'] not in self.shown]
        for name, value in (('hint', hint), ('searching', '1' if busy else ''), ('count715', str(len(rows)) if rows else '')):
            self.setProperty(name, value)
        self.fill(715, [items.title_item(e) for e in rows])
        if found or busy:
            self.setProperty('none', '')
        elif self.text and not getattr(self, 'total', 1):
            self.setProperty('none', '1')
        return rows

    def reach(self, control):
        """Kodi zeigt eine Reihe erst einen Augenblick später. Vorher geht der Fokus ins Leere."""
        for _ in range(8):
            xbmc.sleep(150)
            self.focus(control)
            xbmc.sleep(50)
            if self.getFocusId():
                return
        self.focus(704)

    def remember(self, text):
        store.write('searches', [text] + [t for t in store.read('searches', []) if t != text][:9])

    def submit(self):
        text = self.text.strip()
        if not text:
            return
        self.remember(text)
        self.job += 1
        self.show(deep=True)
        chosen = finder.finders()
        if chosen:
            self.extra([], 'Suche läuft …', True)
            threading.Thread(target=self.ask, args=(self.job, text, chosen), daemon=True).start()
        else:
            self.extra([], 'Kein Such-Add-on verbunden. Das geht unter Einstellungen → Such-Add-ons.')
            if self.total:
                self.reach(710)

    def ask(self, job, text, chosen):
        results, silent, found = [], [], []
        for n, one in enumerate(chosen):
            if job != self.job:
                return
            self.setProperty('hint', '%s wird durchsucht …' % one['name'])
            try:
                rows = finder.run(one, text)
            except Exception as error:
                loader.log('Suche in %s: %r' % (one['name'], error), xbmc.LOGERROR)
                rows = None
            if job != self.job:
                return
            loader.log('Suche in %s: %s Treffer' % (one['name'], 'keine Antwort,' if rows is None else len(rows)))
            if rows is None:
                silent.append(one['name'])
            else:
                results.append((one, rows))
            found = finder.collect(results)
            more = n + 1 < len(chosen)
            if not more:
                found = finder.tidy(found)
            hint = '' if found or more else 'Kein weiterer Treffer in deinen Add-ons.'
            if silent and not more:
                hint = 'Keine Antwort: ' + ', '.join(silent)
            try:
                self.extra(found, hint, more)
                if found and self.getFocusId() in (700, 701, 702, 703, 704):
                    self.reach(715 if self.getProperty('count715') else 710)
            except RuntimeError:
                return  # Fenster ist schon zu

    def clicked(self, control):
        if control == 700:
            char = self.getControl(700).getSelectedItem().getLabel()
            self.type(self.text + char)
        elif control == 701:
            self.type(self.text + ' ')
        elif control == 702:
            self.type(self.text[:-1])
        elif control == 703:
            self.digits = not self.digits
            self.keys()
        elif control == 720:
            self.type(self.getControl(720).getSelectedItem().getLabel())
        elif control == 704:
            self.submit()
        elif control in (711, 712, 713, 714, 715):
            item = self.getControl(control).getSelectedItem()
            key = item.getProperty('key')
            if self.text:
                self.remember(item.getLabel())
            if control == 715:
                entry = store.read('found', {}).get(key)
                if entry and entry.get('unsure'):
                    self.setProperty('hint', 'Titel wird geöffnet …')
                    key = finder.settle(entry)
                    item.setProperty('key', key)
                    self.setProperty('hint', '')
            self.target = detail(key)
            if self.target:
                self.close()


class Phone(xbmcgui.WindowXMLDialog):
    """QR-Code, mit dem sich ein Handy verbindet"""
    closed = False

    shown = False

    def onInit(self):
        if self.shown:
            return
        self.shown, self.plain, self.safe = True, False, ''
        threading.Thread(target=self.look, daemon=True).start()
        threading.Thread(target=self.watch, args=(remote.enable(),), daemon=True).start()

    def look(self):
        """Gibt es eine sichere Adresse, und findet dieses Netz sie auch?"""
        monitor = xbmc.Monitor()
        while not self.closed:
            port, _, name = loader.home().getProperty('aska.phone.safe').partition(' ')
            self.safe = '%s:%s' % (name, port) if name and secure.reaches(name, remote.own_address()) else ''
            self.setProperty('both', '1' if self.safe else '')
            for _ in range(12):
                if self.closed or monitor.waitForAbort(.25):
                    return

    def watch(self, token):
        """Zeigt den Code, sobald Netz und Server da sind, und schließt das Fenster, wenn ein Handy die Seite öffnet."""
        home, monitor, since = loader.home(), xbmc.Monitor(), time.time()
        before, current = home.getProperty('aska.phone.seen'), None
        while home.getProperty('aska.phone.safe') and not self.safe and time.time() - since < 2.5 and not monitor.waitForAbort(.1):
            pass     # kurz abwarten, sonst wechselt der Code gleich nach dem Öffnen
        while not self.closed:
            port, host = home.getProperty('aska.phone'), remote.own_address()   # der Dienst setzt den Anschluss jede Sekunde neu
            if host and port.endswith(token[:4]):
                port = port.split(' ')[0]
                safe = '' if self.plain else self.safe
                where = 'https://' + safe if safe else 'http://%s:%s' % (host, port)
                if current != where:
                    current = where
                    self.setProperty('code', remote.qr_image('%s/%s/' % (where, token)))
                    self.setProperty('address', ('Sichere Adresse: ' if safe else 'Einfache Adresse: ' if self.safe else 'Adresse: ') + where.split('//')[1])
                    self.setProperty('wait', '')
            elif not host:
                current = None
                self.setProperty('code', '')
                self.setProperty('address', '')
                self.setProperty('wait', 'Kein Netz[CR]Verbinde den Fernseher mit dem WLAN, dann erscheint der Code von selbst.')
            elif not current:
                self.setProperty('wait', 'Einen Moment …' if time.time() - since < 15 else 'Das dauert zu lange.[CR]Öffne Kodi neu.')
            seen = home.getProperty('aska.phone.seen')
            if seen and seen != before:
                xbmcgui.Dialog().notification('Aska', 'Handy verbunden', xbmcgui.NOTIFICATION_INFO, 3000)
                return self.close()
            if monitor.waitForAbort(.4):
                return

    def close(self):
        self.closed = True
        super().close()

    def onAction(self, action):
        if action.getId() in BACK:
            self.close()

    def onClick(self, control):
        if control == 600:
            self.close()
        elif control == 602:
            self.plain = not self.plain
        elif control == 601 and xbmcgui.Dialog().yesno('Handys abmelden', 'Kein Handy kann den Fernseher dann noch steuern, bis du „Handy verbinden“ wieder öffnest.',
                                                       nolabel='Abbrechen', yeslabel='Abmelden'):
            remote.disable()
            self.close()


class Outro(xbmcgui.WindowXMLDialog):
    """„Nächste Folge“ am Abspann. Unten im Knopf läuft eine feine Linie durch."""
    said = ''

    def onInit(self):
        self.setFocusId(600)

    def fill(self, part):
        try:
            self.getControl(610).setPercent(100 * max(0, min(1, part)))
        except RuntimeError:   # noch nicht offen
            pass

    def onAction(self, action):
        if action.getId() in BACK:
            self.said = 'stay'

    def onClick(self, control):
        self.said = 'next' if control == 600 else 'stay'


class Intro(xbmcgui.WindowXMLDialog):
    """„Intro überspringen“ über dem Video. Jede andere Taste schließt den Knopf und wirkt wie sonst."""
    said = ''
    KEYS = {1: 'left', 2: 'right', 3: 'osd', 4: 'osd'}

    def onInit(self):
        self.setFocusId(600)

    def onAction(self, action):
        if action.getId() in BACK:
            self.said = self.said or 'zu'
        elif action.getId() in self.KEYS:
            self.said = self.said or self.KEYS[action.getId()]

    def onClick(self, control):
        self.said = 'go'


def phone():
    dialog = Phone('script-aska-phone.xml', store.addon_path(), 'Default', '1080i')
    dialog.doModal()
    del dialog


def number(n):
    return '{:,}'.format(n).replace(',', '.')


class Letters(Window):
    """Alle Titel eines Bereichs, Buchstabe für Buchstabe."""
    PART = 210
    ready = False

    def setup(self, area, letter, genre):
        self.area, self.letter, self.genre = area, letter, genre
        return self

    def onInit(self):
        if self.ready:
            return
        self.ready = True
        found = library.letters(self.area, self.genre)
        self.setProperty('title', T.AREA_NAMES[self.area])
        self.fill(900, [_item(name, count=n) for name, n in found])
        names = [name for name, _ in found]
        self.counts = dict(found)
        self.letter = self.letter if self.letter in names else (names or [''])[0]
        self.getControl(900).selectItem(names.index(self.letter) if self.letter in names else 0)
        self.show()
        self.focus(910 if self.getControl(910).size() else 900)

    def show(self):
        self.setProperty('letter', self.letter)
        self.loaded, self.total = 0, self.counts.get(self.letter, 0)
        self.setProperty('count', number(self.total))
        self.getControl(910).reset()
        self.more()

    def more(self):
        """Hinter einem Buchstaben können Tausende Titel stecken: nachladen, sobald man sich dem Ende nähert."""
        rows = library.page(self.area, self.genre, self.letter, 'name', self.PART, self.loaded)
        self.loaded += self.PART
        self.getControl(910).addItems([items.title_item(e) for e in lists.shown(rows)])

    def onAction(self, action):
        super().onAction(action)
        if self.getProperty('letter') and self.loaded < self.total and self.getFocusId() == 910:
            if self.getControl(910).getSelectedPosition() > self.loaded - 5 * 7:
                self.more()

    def clicked(self, control):
        if control == 900:
            self.letter = self.getControl(900).getSelectedItem().getLabel()
            self.show()
        elif control == 910:
            self.target = detail(self.getControl(910).getSelectedItem().getProperty('key'))
            if self.target:
                self.close()


class Settings(Window):
    ENTRIES = (
        ('sources', 'Quellen', 'layers', ''),
        ('finders', 'Such-Add-ons', 'search',
         'Hat ein Add-on eine eigene Suche, zum Beispiel eine „Global Search“, sucht Aska dort im Hintergrund mit. '
         'Tippe in der Suche einen Titel ein und drücke auf „Suchen“.[CR][CR]Bei deinen Quellen verbindet Aska die Suche '
         'von selbst. Drücke OK, um Such-Add-ons hinzuzufügen oder zu entfernen.'),
        ('phone', 'Handy verbinden', 'smartphone',
         'Bediene Aska mit deinem Handy: stöbern, suchen, auf dem Fernseher starten, Pause und spulen. '
         'Drücke OK und halte die Kamera auf den Code.[CR][CR]Es funktioniert nur im eigenen WLAN und solange Kodi offen ist.'),
        ('marks', 'Intro automatisch finden', 'fast-forward', ''),
        ('reload', 'Inhalte neu laden', 'refresh-cw',
         'Liest alle Quellen komplett neu ein. Aska sieht sonst einmal am Tag nach Neuem und liest einmal im Monat alles.'),
        ('history', 'Verlauf löschen', 'history',
         'Leert „Weiterschauen“ und alle gemerkten Positionen. Favoriten bleiben erhalten.'),
        ('addons', 'Add-ons verwalten', 'puzzle',
         'Öffnet die Add-on-Verwaltung von Kodi. Dort installierst und aktualisierst du Add-ons.'),
        ('open', 'Video-Add-ons öffnen', 'folder',
         'Öffnet deine Video-Add-ons in ihrer eigenen Ansicht, zum Beispiel um dich dort anzumelden.'),
        ('kodi', 'Kodi-Einstellungen', 'settings', 'Bild, Ton, Sprache, Netzwerk und alles Weitere von Kodi.'),
        ('about', 'Über Aska', 'info', ''))

    ready = False

    def onInit(self):
        self.rows()
        if self.ready:
            return
        self.ready = True
        self.setProperty('open', '1')
        version = __import__('xbmcaddon').Addon(store.ADDON_ID).getAddonInfo('version')
        about = ('Aska %s (Testversion)[CR][CR]Aska zeigt nur, was deine installierten Add-ons liefern, und enthält '
                 'selbst keine Filme oder Serien.[CR][CR]Der Skin basiert auf Estuary von phil65 und Ichabod Fletchman '
                 '(CC BY-SA 4.0). Schrift: Inter (OFL). Symbole: Lucide (ISC).[CR][CR]%s' % (version, self.status()))
        self.fill(800, [_item(label, id=key, icon='aska/icons/%s.png' % icon, text=text or (self.marks_text() if key == 'marks' else about))
                        for key, label, icon, text in self.ENTRIES])
        self.focus(810 if not store.sources() else 800)

    @staticmethod
    def marks_text():
        last = store.read('marks_last', {}).get('text', '') if marks.on() else ''
        return ('%s[CR][CR]Aska sieht in freien Datenbanken nach, wann bei einer Folge das Intro und der Abspann beginnen, und zeigt dann den Knopf. '
                'Dafür schickt Aska Serientitel, Staffel und Folge an TVmaze, TheIntroDB und IntroDB, bei Anime auch an AniList und AniSkip.[CR][CR]'
                '%s Ausgeschaltet lernt Aska nur aus dem, was du selbst überspringst.'
                % (('Eingeschaltet, nach dem Intro geht es %s weiter.' % ('%d Sekunden früher' % marks.early() if marks.early() else 'genau am Ende'),
                    'Kommst du zu spät oder zu früh raus? Drücke OK, um das zu ändern oder auszuschalten.')
                   if marks.on() else ('Ausgeschaltet.', 'Drücke OK zum Einschalten.'))
                + (('[CR][CR]Zuletzt: ' + last) if last else ''))

    @staticmethod
    def status():
        """Technischer Stand für die Fehlersuche per Foto."""
        value = lambda name: loader.home().getProperty('aska.' + name) or 'leer'
        beat, losses = value('beat'), store.read('losses', {})
        text = 'Skin %s, Bereich %s, Quellen %s, Titel %s, bereit %s, Dienst %s' % (
            xbmc.getInfoLabel('System.AddonVersion(skin.aska)'), value('section'), value('sources'), value('titles'), value('ready'),
            'vor %d s' % (time.time() - int(beat)) if beat.isdigit() else 'läuft nicht')
        if losses.get('count'):
            text += '[CR]Merkwerte %d-mal gelöscht, zuletzt %s: %s' % (losses['count'], losses['at'], ', '.join(losses['names']))
        if loader.home().getProperty('aska.progress'):
            text += '[CR]Liest gerade ' + loader.home().getProperty('aska.progress')
        if loader.home().getProperty('aska.note'):
            text += '[CR]' + loader.home().getProperty('aska.note')
        error = loader.home().getProperty('aska.error')
        return text + ('[CR]' + error if error else '')

    def rows(self):
        self.groups, known, played = [], library.sources(), health.data()
        for source in store.sources():
            group = next((g for g in self.groups if g['addon'] == source['addon']), None)
            if not group:
                group = {'addon': source['addon'], 'name': source['name'], 'sources': []}
                self.groups.append(group)
            group['sources'].append(source)
        rows = []
        for group in self.groups:
            areas = {s['area'] for s in group['sources']}
            states = [known.get(s['id'], {'count': 0, 'busy': s.get('on', True), 'failed': False}) for s in group['sources']]
            info = '%s Titel' % number(sum(s['count'] for s in states))
            busy = [s for s in states if s['busy']]
            if busy and all(s.get('off') for s in busy):
                info += ', antwortet nicht, morgen neuer Versuch'
            elif busy and all(s.get('waits') or s.get('off') for s in busy):
                info += ', wartet auf das Add-on'
            elif busy:
                info += ', liest weiter' if any(s['count'] for s in states) else ''
                info = info if any(s['count'] for s in states) else 'Wird eingelesen …'
            elif any(s['failed'] for s in states):
                info = 'Antwortet nicht vollständig'
            dead = [health.off({'ids': [s['id']]}, played) for s in group['sources']]
            if any(dead):
                info = 'Links gehen %snicht, morgen neuer Versuch' % ('' if all(dead) else 'teils ')
            rows.append(_item(group['name'], info=info, on='1' if any(s.get('on', True) for s in group['sources']) else '',
                              movies='1' if 'movies' in areas else '', series='1' if 'series' in areas else '',
                              anime='1' if areas & {'anime_movies', 'anime_series'} else ''))
        rows.append(_item('Quelle hinzufügen', add='1'))
        box = self.getControl(810)
        pos = box.getSelectedPosition()
        self.fill(810, rows)
        if 0 < pos < len(rows):
            box.selectItem(pos)

    def clicked(self, control):
        from . import setup
        if control == 810:
            pos = self.getControl(810).getSelectedPosition()
            changed = setup.edit(self.groups[pos]) if pos < len(self.groups) else setup.add()
            if changed:
                self.rows()
                loader.request_refresh()
                threading.Thread(target=self.follow, daemon=True).start()
        elif control == 800:
            key = self.getControl(800).getSelectedItem().getProperty('id')
            if key == 'sources':
                self.focus(810)
            elif key == 'finders':
                setup.edit_finders()
            elif key == 'phone':
                phone()
            elif key == 'marks':
                if marks.on():   # vorn steht, was schon gilt: Ein OK beim Nachschauen ändert nichts
                    steps = [marks.early()] + [s for s in sorted(marks.EARLY) if s != marks.early()]
                    names = ['%d Sekunden vor dem Ende weiter' % s if s else 'Genau am Ende weiter' for s in steps]
                    index = xbmcgui.Dialog().select('Intro überspringen', [names[0] + ' (jetzt)'] + names[1:] + ['Keine Intros mehr suchen'])
                    if index < 0:
                        return
                    marks.choose(**({'early': steps[index]} if index < len(steps) else {'on': False}))
                else:
                    marks.choose(on=True)
                self.getControl(800).getSelectedItem().setProperty('text', self.marks_text())
            elif key == 'reload':
                loader.request_refresh(True)
                xbmcgui.Dialog().notification('Aska', 'Inhalte werden neu geladen …', xbmcgui.NOTIFICATION_INFO, 3000)
                threading.Thread(target=self.follow, daemon=True).start()
            elif key == 'history':
                if xbmcgui.Dialog().yesno('Verlauf löschen', 'Alle gemerkten Positionen löschen?', nolabel='Nein', yeslabel='Ja'):
                    store.write('history', {})
                    loader.bump_history()
            elif key in ('addons', 'open', 'kodi'):
                self.target = key
                self.close()

    def follow(self):
        """Zähler aktualisieren, solange der Dienst liest."""
        xbmc.sleep(1500)
        for _ in range(100):
            busy = loader.home().getProperty('aska.loading')
            try:
                if self.target or not self.getProperty('open'):
                    return
                self.rows()
            except RuntimeError:
                return  # Fenster ist schon zu
            if not busy:
                return
            xbmc.sleep(4000)

    def close(self):
        self.setProperty('open', '')
        super().close()


def _open(cls, xml):
    return cls('script-aska-%s.xml' % xml, store.addon_path(), 'Default', '1080i')


def detail(key, going=False):
    """Zeigt einen Titel (going: und schaut gleich weiter), auch weiter zu ähnlichen Titeln und zurück. -> gewählter Menüpunkt"""
    trail = [key]
    while trail:
        entry = store.title(trail[-1])
        if not entry:
            xbmcgui.Dialog().notification('Aska', 'Dieser Titel ist nicht mehr verfügbar.', xbmcgui.NOTIFICATION_WARNING)
            return ''
        window = _open(Detail, 'weiter' if going else 'detail').setup(entry, going)
        going = False
        window.doModal()
        target, other = window.target, window.other
        del window
        if target:
            return target
        if other:
            trail.append(other)
        else:
            trail.pop()
    return ''


def letters(area, letter, genre=''):
    window = _open(Letters, 'letters').setup(area, letter, genre)
    window.doModal()
    target = window.target
    del window
    return target


def search():
    window = _open(Search, 'search')
    window.doModal()
    target = window.target
    del window
    return target


def settings():
    window = _open(Settings, 'settings')
    window.doModal()
    target = window.target
    del window
    return target
