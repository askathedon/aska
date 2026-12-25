import os
import sys
from urllib.parse import parse_qsl, quote

import xbmc
import xbmcgui
import xbmcplugin

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', 'lib'))
from aska import items, library, lists, store  # noqa: E402
from aska import titles as T  # noqa: E402

BASE = 'plugin://plugin.video.aska/'

assert store  # setzt den Ort der Titellisten


def main():
    handle = int(sys.argv[1])
    args = dict(parse_qsl(sys.argv[2].lstrip('?')))
    if args.get('action') in ('on', 'report'):
        xbmc.executebuiltin('RunScript(plugin.video.aska,action=%s)' % args['action'])
        return
    name, area = args.get('list', ''), args.get('area', '')
    rows = []
    if name == 'genres':
        for gid, label in [('all', 'Alle')] + lists.genres(area):
            item = xbmcgui.ListItem(label, offscreen=True)
            item.setProperty('gid', gid)
            rows.append((BASE + '?genre=' + gid, item, False))
        if len(rows) == 1:
            rows = []
    elif name == 'letters':
        for letter, count in library.letters(area, args.get('genre', '')):
            item = xbmcgui.ListItem(letter, offscreen=True)
            item.setProperties({'letter': 'num' if letter == '#' else letter, 'count': '{:,}'.format(count).replace(',', '.'), 'area': area})
            rows.append((BASE + '?letter=' + quote(letter), item, False))
    elif name == 'continue':
        areas = {'': None, 'anime': ('anime_movies', 'anime_series')}.get(area, (area,))
        for row in lists.continue_rows(areas):
            rows.append((BASE + '?key=' + row['title']['key'], items.title_item(row['title'], 'Weiterschauen', row), False))
    elif name:
        header, found = lists.get(name, area, args.get('genre', ''), int(args.get('n', 0)))
        for entry in found:
            rows.append((BASE + '?key=' + entry['key'], items.title_item(entry, header), False))
    else:
        if xbmc.getSkinDir() != 'skin.aska':
            for action, label in (('on', 'Aska einschalten'), ('report', 'Aska-Diagnose')):
                rows.append((BASE + '?action=' + action, xbmcgui.ListItem(label, offscreen=True), False))
        for area, label in T.AREA_NAMES.items():
            rows.append((BASE + '?list=all&area=' + area, xbmcgui.ListItem(label, offscreen=True), True))
    xbmcplugin.addDirectoryItems(handle, rows, len(rows))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)


main()
