"""Baut ListItems mit den Eigenschaften, die der Skin anzeigt."""
import xbmcgui

from . import lists


def title_item(entry, header='', row=None):
    item = xbmcgui.ListItem(entry['title'], offscreen=True)
    art = dict(entry['art'])
    art.setdefault('landscape', art.get('fanart', ''))
    item.setArt({k: v for k, v in art.items() if v})
    props = {'key': entry['key'], 'aska.meta': lists.meta(entry), 'aska.year': str(entry['year'] or ''),
             'aska.mpaa': entry['mpaa'], 'aska.plot': entry['plot'], 'aska.header': header,
             'aska.sources': str(len(entry['src']))}
    if row:
        props['aska.sub'] = lists.progress_text(row)
        if row.get('dur'):
            props['aska.percent'] = str(max(2, min(100, int(100.0 * row['pos'] / row['dur']))))
    item.setProperties(props)
    return item
