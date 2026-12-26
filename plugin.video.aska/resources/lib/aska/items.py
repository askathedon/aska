"""Baut ListItems mit den Eigenschaften, die der Skin anzeigt."""
import xbmcgui

from . import lists

# Kartenfarben für Titel ohne Bild
TINTS = ('FF3B2F8F', 'FF6A2C70', 'FF1F5673', 'FF7A3B2E', 'FF2C6E5A', 'FF84425F', 'FF3F4C8A', 'FF6B5A1E')


def title_item(entry, header='', row=None):
    item = xbmcgui.ListItem(entry['title'], offscreen=True)
    art = dict(entry['art'])
    art.setdefault('landscape', art.get('fanart', ''))
    item.setArt({k: v for k, v in art.items() if v})
    props = {'aska.tint': TINTS[int(entry['key'][-6:], 16) % len(TINTS)], 'key': entry['key'], 'aska.meta': lists.meta(entry), 'aska.year': str(entry['year'] or ''),
             'aska.mpaa': entry['mpaa'], 'aska.plot': entry['plot'], 'aska.header': header,
             'aska.sources': str(len(entry['src']))}
    if row:   # langes Drücken auf OK
        item.addContextMenuItems([('Aus der Reihe entfernen', 'RunScript(plugin.video.aska,action=away,key=%s)' % entry['key'])])
        props['aska.sub'] = lists.progress_text(row)
        if row.get('dur'):
            props['aska.percent'] = str(max(2, min(100, int(100.0 * row['pos'] / row['dur']))))
    item.setProperties(props)
    return item
