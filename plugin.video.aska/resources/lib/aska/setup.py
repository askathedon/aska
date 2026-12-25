"""Quellen hinzufügen und ändern."""
import uuid

import xbmcgui

from . import loader, store
from . import titles as T

LIBRARY = 'library'
ORDER = list(T.AREAS)


def _source(addon, name, path, label, area):
    return {'id': uuid.uuid4().hex[:8], 'addon': addon, 'name': name, 'path': path, 'label': T.clean(label),
            'area': area, 'on': True}


def _save(new):
    known = store.sources()
    fresh = [s for s in new if not any(k['path'] == s['path'] and k['area'] == s['area'] for k in known)]
    store.write('sources', known + fresh)
    return bool(fresh)


class Busy:
    def __enter__(self):
        self.dialog = xbmcgui.DialogProgressBG()
        self.dialog.create('Aska', 'Add-on wird gelesen …')

    def __exit__(self, *_):
        self.dialog.close()


def add():
    addons = loader.video_addons()
    rows = [xbmcgui.ListItem('Eigene Sammlung', 'Filme und Serien aus deiner Kodi-Bibliothek')]
    rows[0].setArt({'icon': 'DefaultMovies.png', 'thumb': 'DefaultMovies.png'})
    for addon in addons:
        item = xbmcgui.ListItem(T.clean(addon['name']), T.clean(addon.get('summary', ''))[:90])
        item.setArt({'icon': addon.get('thumbnail') or 'DefaultAddonVideo.png',
                     'thumb': addon.get('thumbnail') or 'DefaultAddonVideo.png'})
        rows.append(item)
    index = xbmcgui.Dialog().select('Welches Add-on möchtest du hinzufügen?', rows, useDetails=True)
    if index < 0:
        return False
    if index == 0:
        return _save([_source(LIBRARY, 'Eigene Sammlung', 'videodb://movies/titles/', 'Filme', 'movies'),
                      _source(LIBRARY, 'Eigene Sammlung', 'videodb://tvshows/titles/', 'Serien', 'series')])
    addon = addons[index - 1]
    return add_folders(addon['addonid'], T.clean(addon['name']))


def _descend(row, area):
    """Zeigt der Ordner nur Unterlisten (Neu, Beliebt …), die passenden Unterlisten nehmen."""
    children = loader.folder(row['file'])
    if children is None:
        return []
    if not T.looks_like_menu(children):
        return [(row, area)] if children else []
    lists = [c for c in children if c.get('filetype') == 'directory' and T.is_list_folder(c.get('label', ''))
             and not T.is_menu_entry(c.get('label', ''))]
    return [(dict(c, label='%s: %s' % (T.clean(row['label']), T.clean(c['label']))), T.guess_area(c['label']) or area)
            for c in lists[:3]]


def suggest(addon):
    """Sucht im Hauptmenü nach Ordnern, die nach Filmen, Serien oder Anime klingen."""
    root = loader.folder('plugin://%s/' % addon) or []
    found = []
    for row in root:
        area = T.guess_area(row.get('label', ''))
        if area and row.get('filetype') == 'directory':
            found += _descend(row, area)
        if len(found) >= 12:
            break
    return found


def add_folders(addon, name, search=True):
    found = []
    if search:
        with Busy():
            found = suggest(addon)
    chosen = pick(addon, name, found)
    return _save([_source(addon, name, row['file'], row['label'], area) for row, area in chosen]) if chosen else False


def _line(label, text, icon):
    item = xbmcgui.ListItem(label, text)
    icon = 'special://home/addons/skin.aska/media/aska/icons/%s.png' % icon
    item.setArt({'icon': icon, 'thumb': icon})
    return item


def pick(addon, name, found):
    """Sammelliste: vorgeschlagene und selbst gesuchte Ordner, am Ende alle zusammen übernehmen.
    Jede Zeile reagiert sofort auf OK, damit man nicht erst zu Kodis Knopf am Rand muss."""
    found, trail = list(found), [('plugin://%s/' % addon, name)]
    on, line, own = [True] * len(found), 0, False
    if not found:
        line = 1  # nichts vorgeschlagen: gleich suchen lassen
    while True:
        if line == len(found) + 1:
            extra = manual(trail)
            if extra:
                own = True
                same = [i for i, (row, area) in enumerate(found) if (row['file'], area) == (extra[0]['file'], extra[1])]
                if same:
                    on[same[0]] = True
                else:
                    found.append(extra)
                    on.append(True)
            elif not found:
                return []
            line = len(found) + 1
        count = sum(on)
        items = [_line('Fertig: 1 Ordner übernehmen' if count == 1 else 'Fertig: %d Ordner übernehmen' % count,
                       'Danach lädt Aska die Titel', 'check')]
        items += [_line('%s  →  %s' % (T.clean(row['label']), T.AREA_NAMES[area]),
                        'Ausgewählt. OK wählt den Ordner ab.' if on[i] else 'Nicht ausgewählt. OK wählt den Ordner aus.',
                        'circle-check' if on[i] else 'x') for i, (row, area) in enumerate(found)]
        items.append(_line('Weiteren Ordner suchen …', 'Beliebig oft: Jeder Ordner kommt hier in die Liste', 'plus'))
        line = xbmcgui.Dialog().select('%s: Was soll in Aska erscheinen?' % name, items, preselect=line, useDetails=True)
        if line < 0 and not (own and xbmcgui.Dialog().yesno('Aska', 'Ausgewählte Ordner übernehmen?')):
            return []
        if line <= 0:
            return [f for f, wanted in zip(found, on) if wanted]
        if line <= len(found):
            on[line - 1] = not on[line - 1]


def manual(trail):
    """-> (Ordner, Bereich) oder None. trail merkt sich die Stelle, damit der Nachbarordner nicht weit weg ist."""
    folder = browse(trail)
    if not folder:
        return None
    path, label = folder
    guess = T.guess_area(label)
    index = xbmcgui.Dialog().select('Wohin gehört „%s“?' % label, [T.AREA_NAMES[a] for a in ORDER],
                                    preselect=ORDER.index(guess) if guess in ORDER else 0)
    return ({'file': path, 'label': label}, ORDER[index]) if index >= 0 else None


def browse(trail):
    while True:
        path, label = trail[-1]
        with Busy():
            rows = loader.folder(path)
        if rows is None:
            xbmcgui.Dialog().ok('Aska', 'Das Add-on hat nicht geantwortet. Öffne es einmal normal und prüfe, '
                                        'ob es funktioniert oder eine Anmeldung braucht.')
            if len(trail) == 1:
                return None
            trail.pop()
            continue
        folders = [r for r in rows if r.get('filetype') == 'directory']
        items = [_line('Diesen Ordner nehmen', '%s, %d Einträge' % (label, len(rows)), 'check')]
        items += [_line(T.clean(r['label']), 'Ordner öffnen', 'folder') for r in folders]
        line = 1 if len(trail) == 1 and folders else 0  # im Hauptmenü will man fast immer weiter hinein
        index = xbmcgui.Dialog().select(label, items, preselect=line, useDetails=True)
        if index < 0:
            if len(trail) == 1:
                return None
            trail.pop()
        elif index == 0:
            if len(trail) > 1:
                trail.pop()
            return path, label
        else:
            trail.append((folders[index - 1]['file'], T.clean(folders[index - 1]['label'])))


def edit(group):
    active = any(s.get('on', True) for s in group['sources'])
    options = ['Ausschalten' if active else 'Einschalten']
    if group['addon'] != LIBRARY:
        options.append('Ordner hinzufügen')
    options += ['Entfernen:  %s  →  %s' % (s['label'], T.AREA_NAMES[s['area']]) for s in group['sources']]
    options.append('Quelle ganz entfernen')
    index = xbmcgui.Dialog().select(group['name'], options)
    if index < 0:
        return False
    choice = options[index]
    sources = store.sources()
    if index == 0:
        sources = [dict(s, on=not active) if s['addon'] == group['addon'] else s for s in sources]
    elif choice == 'Ordner hinzufügen':
        return add_folders(group['addon'], group['name'], search=False)
    elif index == len(options) - 1:
        if not xbmcgui.Dialog().yesno('Quelle entfernen', '%s aus Aska entfernen? Das Add-on selbst bleibt installiert.'
                                      % group['name']):
            return False
        sources = [s for s in sources if s['addon'] != group['addon']]
    else:
        gone = group['sources'][index - (len(options) - 1 - len(group['sources']))]['id']
        sources = [s for s in sources if s['id'] != gone]
    store.write('sources', sources)
    return True
