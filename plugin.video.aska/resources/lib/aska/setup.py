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


def add_folders(addon, name):
    with Busy():
        found = suggest(addon)
    if found:
        chosen, more = pick(name, found)
        if chosen is None:
            return False
        changed = _save([_source(addon, name, row['file'], row['label'], area) for row, area in chosen]) if chosen else False
        return manual(addon, name) or changed if more else changed
    return manual(addon, name)


def pick(name, found):
    """Jede Zeile reagiert sofort auf OK, damit man nicht erst zu Kodis Knopf am Rand muss.
    -> (gewählte Ordner oder None, noch einen Ordner selbst suchen?)"""
    on, line = [True] * len(found), 0
    while True:
        rows = [('Fertig: %d Ordner übernehmen' % sum(on) if sum(on) != 1 else 'Fertig: 1 Ordner übernehmen',
                 'Danach lädt Aska die Titel', 'check')]
        rows += [('%s  →  %s' % (T.clean(row['label']), T.AREA_NAMES[area]),
                  'Ausgewählt. OK wählt den Ordner ab.' if on[i] else 'Nicht ausgewählt. OK wählt den Ordner aus.',
                  'circle-check' if on[i] else 'x') for i, (row, area) in enumerate(found)]
        rows.append(('Anderen Ordner selbst auswählen …', 'Durch die Ordner des Add-ons blättern', 'folder'))
        items = []
        for label, text, icon in rows:
            item = xbmcgui.ListItem(label, text)
            icon = 'special://home/addons/skin.aska/media/aska/icons/%s.png' % icon
            item.setArt({'icon': icon, 'thumb': icon})
            items.append(item)
        line = xbmcgui.Dialog().select('%s: Was soll in Aska erscheinen?' % name, items, preselect=line, useDetails=True)
        if line < 0:
            return None, False
        if line in (0, len(rows) - 1):
            return [f for f, wanted in zip(found, on) if wanted], line > 0
        on[line - 1] = not on[line - 1]


def manual(addon, name, area=''):
    if not area:
        index = xbmcgui.Dialog().select('In welchen Bereich gehört der Ordner?', [T.AREA_NAMES[a] for a in ORDER])
        if index < 0:
            return False
        area = ORDER[index]
    folder = browse('plugin://%s/' % addon, name, area)
    if not folder:
        return False
    return _save([_source(addon, name, folder[0], folder[1], area)])


def browse(path, name, area):
    trail = [(path, name)]
    while trail:
        path, label = trail[-1]
        with Busy():
            rows = loader.folder(path)
        if rows is None:
            xbmcgui.Dialog().ok('Aska', 'Das Add-on hat nicht geantwortet. Öffne es einmal normal und prüfe, '
                                        'ob es funktioniert oder eine Anmeldung braucht.')
            trail.pop()
            continue
        folders = [r for r in rows if r.get('filetype') == 'directory']
        options = ['[B]✓  Diesen Ordner für „%s“ nehmen (%d Einträge)[/B]' % (T.AREA_NAMES[area], len(rows))]
        options += [T.clean(r['label']) for r in folders]
        index = xbmcgui.Dialog().select(label, options)
        if index < 0:
            trail.pop()
        elif index == 0:
            return path, label
        else:
            trail.append((folders[index - 1]['file'], T.clean(folders[index - 1]['label'])))
    return None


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
        return manual(group['addon'], group['name'])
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
