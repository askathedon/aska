"""Fenster von Aska. Das Aussehen liegt im Skin (script-aska-*.xml), hier steckt nur das Verhalten."""
import threading
import time

import xbmc
import xbmcgui

from . import items, lists, loader, store
from . import titles as T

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

    def onAction(self, action):
        if action.getId() in BACK:
            self.close()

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
    def setup(self, entry):
        self.entry, self.other, self.ready = entry, '', False
        self.is_series = entry['area'] in ('series', 'anime_series') and entry['src'][0]['dir']
        saved = store.progress(entry['key']) or {}
        names = [s['name'] for s in entry['src']]
        self.source = names.index(saved['source']) if saved.get('source') in names else 0
        self.tabs, self.episodes, self.tab, self.job = [], [], 0, 0
        return self

    # Aufbau ------------------------------------------------------------------------------
    def onInit(self):
        if self.ready:  # zurück aus der Wiedergabe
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
        self.update_buttons()
        self.focus(201)
        rows = [items.title_item(e) for e in lists.similar(entry)]
        self.setProperty('similar', '1' if rows else '')
        self.fill(500, rows)
        if self.is_series:
            self.load_source()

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
        if work == self.read_tabs:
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

    def load_source(self):
        self.tabs, self.episodes = [], []
        self.fill(300, [])
        self.fill(400, [])
        self.background(self.read_tabs, self.entry['src'][self.source]['path'])

    def read_tabs(self, path):
        rows = [r for r in loader.folder(path) or [] if not T.is_navigation(r.get('label', ''))]
        folders = [r for r in rows if r.get('filetype') == 'directory' and not r.get('episode', 0) > 0]
        files = [r for r in rows if r not in folders]
        tabs = [{'label': T.clean(r['label']), 'path': r['file'], 'season': max(0, r.get('season', 0))}
                for r in folders if not T.clean(r['label']).startswith('*')]
        if files:
            tabs.insert(0, {'label': 'Folgen', 'rows': self.to_episodes(files, 0, 'Folgen')})
        return tabs

    def open_tab(self, index):
        self.tab = index
        self.setProperty('tab', self.tabs[index]['label'])
        self.background(self.read_episodes, index)

    def read_episodes(self, index):
        tab = self.tabs[index]
        if 'rows' not in tab:
            rows = loader.folder(tab['path'])
            if rows is None:
                return None
            rows = [r for r in rows if not T.is_navigation(r.get('label', ''))]
            tab['rows'] = self.to_episodes(rows, tab['season'], tab['label'])
        return tab['rows']

    def to_episodes(self, rows, season, tab):
        out = []
        for pos, row in enumerate(rows):
            number = row.get('episode') or 0
            number = number if number > 0 else pos + 1
            season_no = row.get('season') or 0
            season_no = season_no if season_no > 0 else season
            data = loader.to_row(row)
            out.append({'id': '%s|%s' % (T.norm(tab), number), 'tab': tab, 'season': season_no, 'number': number,
                        'title': data['title'], 'path': data['path'], 'dir': data['dir'], 'plot': data['plot'],
                        'runtime': data['runtime'], 'thumb': data['art'].get('landscape', '')})
        return out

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
    def clicked(self, control):
        from . import play
        saved = store.progress(self.entry['key']) or {}
        going = bool(saved.get('path')) and not saved.get('done')
        if control == 201:
            if going and saved.get('episode'):
                self.play_episode(saved['episode'], saved.get('pos', 0))
            elif self.is_series:
                if self.episodes:
                    self.play_episode(self.episodes[0], 0)
            else:
                play.movie(self.entry, resume=going)
        elif control == 202:
            if self.is_series:
                self.play_episode(saved.get('episode') or self.episodes[0], 0)
            else:
                name = saved.get('source', '')
                play.movie(self.entry, play.choose_source(self.entry, name))
        elif control == 203:
            store.toggle_fav(self.entry)
            loader.bump_history()
            self.update_buttons()
        elif control == 204:
            chosen = play.choose_source(self.entry)
            if chosen:
                self.source = self.entry['src'].index(chosen)
                self.update_buttons()
                if self.is_series:
                    self.load_source()
                else:
                    play.movie(self.entry, chosen)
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
    text, digits, ready, found = '', False, False, None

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

    def show(self):
        self.setProperty('text', self.text)
        found = lists.search(self.text)
        total = 0
        for control, area in ((711, 'movies'), (712, 'series'), (713, 'anime_series'), (714, 'anime_movies')):
            rows = found.get(area, []) if self.text else lists.suggestions((area,), 20)
            total += len(rows)
            self.setProperty('count%d' % control, (str(len(rows)) if self.text else ' ') if rows else '')
            self.fill(control, [items.title_item(e) for e in rows])
        self.setProperty('none', '1' if self.text and not total else '')
        recent = store.read('searches', [])
        self.setProperty('recent', '1' if recent else '')
        self.fill(720, [_item(t) for t in recent[:3]])

    def type(self, text):
        self.text = text.lstrip()
        self.show()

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
        elif control in (711, 712, 713, 714):
            item = self.getControl(control).getSelectedItem()
            name = item.getLabel()
            if self.text:
                old = [t for t in store.read('searches', []) if t != name]
                store.write('searches', [name] + old[:9])
            self.target = detail(item.getProperty('key'))
            if self.target:
                self.close()


class Settings(Window):
    ENTRIES = (
        ('sources', 'Quellen', 'layers', ''),
        ('reload', 'Inhalte neu laden', 'refresh-cw',
         'Liest alle Quellen sofort neu ein. Aska macht das sonst beim Start und alle sechs Stunden.'),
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
        version = __import__('xbmcaddon').Addon(store.ADDON_ID).getAddonInfo('version')
        about = ('Aska %s (Testversion)[CR][CR]Aska zeigt nur, was deine installierten Add-ons liefern, und enthält '
                 'selbst keine Filme oder Serien.[CR][CR]Der Skin basiert auf Estuary von phil65 und Ichabod Fletchman '
                 '(CC BY-SA 4.0). Schrift: Inter (OFL). Symbole: Lucide (ISC).[CR][CR]%s' % (version, self.status()))
        self.fill(800, [_item(label, id=key, icon='aska/icons/%s.png' % icon, text=text or about)
                        for key, label, icon, text in self.ENTRIES])
        self.focus(810 if not store.sources() else 800)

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
        error = loader.home().getProperty('aska.error')
        return text + ('[CR]' + error if error else '')

    def rows(self):
        self.groups = []
        for source in store.sources():
            group = next((g for g in self.groups if g['addon'] == source['addon']), None)
            if not group:
                group = {'addon': source['addon'], 'name': source['name'], 'sources': []}
                self.groups.append(group)
            group['sources'].append(source)
        rows = []
        for group in self.groups:
            areas = {s['area'] for s in group['sources']}
            counts = [s.get('count') for s in group['sources']]
            if None in counts:
                info = 'Wird eingelesen …'
            elif -1 in counts:
                info = 'Antwortet nicht vollständig'
            else:
                info = '%d Titel' % sum(counts)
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
            elif key == 'reload':
                loader.request_refresh()
                xbmcgui.Dialog().notification('Aska', 'Inhalte werden neu geladen …', xbmcgui.NOTIFICATION_INFO, 3000)
                threading.Thread(target=self.follow, daemon=True).start()
            elif key == 'history':
                if xbmcgui.Dialog().yesno('Verlauf löschen', 'Alle gemerkten Positionen löschen?'):
                    store.write('history', {})
                    loader.bump_history()
            elif key in ('addons', 'open', 'kodi'):
                self.target = key
                self.close()

    def follow(self):
        """Zähler aktualisieren, sobald der Dienst fertig gelesen hat."""
        xbmc.sleep(1500)
        for _ in range(240):
            if not loader.home().getProperty('aska.loading'):
                break
            xbmc.sleep(500)
        try:
            self.rows()
        except RuntimeError:
            pass  # Fenster ist schon zu


def _open(cls, xml):
    return cls('script-aska-%s.xml' % xml, store.addon_path(), 'Default', '1080i')


def detail(key):
    """Zeigt einen Titel, auch weiter zu ähnlichen Titeln und zurück. -> gewählter Menüpunkt"""
    trail = [key]
    while trail:
        entry = store.title(trail[-1])
        if not entry:
            xbmcgui.Dialog().notification('Aska', 'Dieser Titel ist nicht mehr verfügbar.', xbmcgui.NOTIFICATION_WARNING)
            return ''
        window = _open(Detail, 'detail').setup(entry)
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
