"""Schreibt die Aska-Fenster von skin.aska. Wiederkehrende Teile stehen hier nur einmal."""
import re
import os
X = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skin.aska', 'xml')
P = 'plugin://plugin.video.aska/?'
HOME = 'Window(home).Property(%s)'


def pill(w, h):
    return ('aska/pill.png', '') if w == h else (f'aska/pill{h}.png', f'{h // 2},0,{h // 2},0')


def img(x, y, w, h, tex, color='', border='', vis='', extra='', diffuse='', aspect='', fade=''):
    if tex == 'aska/pill.png': tex, border = pill(w, h)
    a = (f' colordiffuse="{color}"' if color else '') + (f' border="{border}"' if border else '') + (f' diffuse="{diffuse}"' if diffuse else '')
    a += ' background="true"' if '$' in tex else ''
    return (f'<control type="image"><left>{x}</left><top>{y}</top><width>{w}</width><height>{h}</height>'
            + (f'<aspectratio>{aspect}</aspectratio>' if aspect else '') + (f'<fadetime>{fade}</fadetime>' if fade else '')
            + f'<texture{a}>{tex}</texture>' + (f'<visible>{vis}</visible>' if vis else '') + extra + '</control>')


def label(x, y, w, h, text, font, color='aska_text', align='left', vis='', kind='label', extra='', wrap=False, scroll=False, id=''):
    return (f'<control type="{kind}"' + (f' id="{id}"' if id else '') + f'><left>{x}</left><top>{y}</top><width>{w}</width><height>{h}</height><font>{font}</font>'
            f'<textcolor>{color}</textcolor><align>{align}</align>' + ('<aligny>center</aligny>' if kind == 'label' else '')
            + f'<label>{text}</label>' + ('<wrapmultiline>true</wrapmultiline>' if wrap else '') + ('<scroll>true</scroll>' if scroll else '')
            + (f'<visible>{vis}</visible>' if vis else '') + extra + '</control>')


def group(inner, x=0, y=0, w='', h='', id='', vis='', extra=''):
    return ('<control type="group"' + (f' id="{id}"' if id else '') + f'><left>{x}</left><top>{y}</top>' + (f'<width>{w}</width>' if w else '')
            + (f'<height>{h}</height>' if h else '') + ''.join(f'<visible>{v}</visible>' for v in ([vis] if isinstance(vis, str) else vis) if v) + extra + inner + '</control>')


def moves(left='', right='', up='', down='', back=''):
    out = ''
    for tag, val in (('onleft', left), ('onright', right), ('onup', up), ('ondown', down), ('onback', back)):
        for v in (val if isinstance(val, list) else [val]):
            if isinstance(v, tuple): out += f'<{tag} condition="{v[0]}">{v[1]}</{tag}>'
            elif v != '': out += f'<{tag}>{v}</{tag}>'
    return out


def button(id, x, w, text, icon, nav, click='', vis='', h=68, y=0, primary=False):
    """Weißer Knopf im Fokus, sonst halbtransparent."""
    clicks = ''.join(f'<onclick>{c}</onclick>' for c in ([click] if isinstance(click, str) else click) if c)
    foc = f'Control.HasFocus({id})'
    return group(
        f'<control type="button" id="{id}"><left>0</left><top>0</top><width>{w}</width><height>{h}</height><label></label>'
        f'<texturefocus colordiffuse="FFFFFFFF" border="14">aska/r12.png</texturefocus><texturenofocus colordiffuse="aska_button" border="14">aska/r12.png</texturenofocus>'
        + nav + clicks + '</control>'
        + img(28, (h - 30) // 2, 30, 30, icon, 'aska_bg', vis=foc) + img(28, (h - 30) // 2, 30, 30, icon, 'aska_text', vis='!' + foc)
        + label(72, 0, w - 84, h, text, 'aska_button', 'aska_bg', vis=foc) + label(72, 0, w - 84, h, text, 'aska_button', vis='!' + foc),
        x, y, w, h, vis=vis)


# Seitenleiste ---------------------------------------------------------------------------
NAV = [(9001, 'search', 'Suche', 'search', 146), (9002, 'start', 'Start', 'house', 224), (9003, 'movies', 'Filme', 'clapperboard', 302),
       (9004, 'series', 'Serien', 'tv', 380), (9005, 'anime', 'Anime', 'sparkles', 458), (9006, 'favs', 'Favoriten', 'heart', 536),
       (9007, 'settings', 'Einstellungen', 'settings', 898), (9008, 'power', 'Ausschalten', 'power', 976)]


def nav(right, current=None):
    """current=None: Startseite (Bereich steht in aska.section), sonst fester Menüpunkt eines Fensters."""
    is_home, opened = current is None, 'ControlGroup(9000).HasFocus'
    anim = '<animation effect="fade" start="0" end="100" time="180">Visible</animation><animation effect="fade" start="100" end="0" time="120">Hidden</animation>'
    out = ''
    out += label(45, 40, 200, 72, 'A', 'aska_dialog', vis='!' + opened) + label(45, 40, 260, 72, 'ASKA', 'aska_dialog', vis=opened, extra=anim)
    buttons = ''
    for n, (id, key, text, icon, top) in enumerate(NAV):
        sel = (START if key == 'start' else f'String.IsEqual({HOME % "aska.section"},{key})') if is_home else ('true' if key == current else 'false')
        foc = f'Control.HasFocus({id})'
        up, down = NAV[n - 1][0], NAV[(n + 1) % len(NAV)][0]
        click = ''
        if is_home:
            click = {'search': 'RunScript(plugin.video.aska,action=search)', 'settings': 'RunScript(plugin.video.aska,action=settings)',
                     'power': 'ActivateWindow(shutdownmenu)'}.get(key, f'SetProperty(aska.section,{key},home)')
            click = f'<onclick>{click}</onclick>'
        i = f'aska/icons/{icon}.png'
        inner = (img(0, 0, 64, 64, 'aska/pill.png', 'aska_violet', vis=f'{sel} + !{opened}') + img(0, 0, 282, 64, 'aska/pill.png', 'aska_violet', '64', vis=f'{sel} + {opened} + !{foc}')
                 + f'<control type="button" id="{id}"><left>0</left><top>0</top><width>282</width><height>64</height><label></label>'
                 '<texturefocus colordiffuse="FFFFFFFF" border="32,0,32,0">aska/pill64.png</texturefocus><texturenofocus/>' + moves('noop', right, up, down) + click + '</control>'
                 + img(16, 16, 32, 32, i, 'aska_bg', vis=foc) + img(16, 16, 32, 32, i, 'aska_text', vis=f'!{foc} + {sel}') + img(16, 16, 32, 32, i, 'aska_dim', vis=f'!{foc} + !{sel}')
                 + label(70, 0, 205, 64, text, 'aska_button', 'aska_bg', vis=foc) + label(70, 0, 205, 64, text, 'aska_button', vis=f'!{foc} + {opened}', extra=anim))
        buttons += group(inner, 28, top, 282, 64)
    default = '<defaultcontrol>%d</defaultcontrol>' % next((b[0] for b in NAV if b[1] == current), 9002)
    return out + group(buttons, id=9000, extra=default)


# Reihen ---------------------------------------------------------------------------------
def poster(focus, id=0):
    art = '$INFO[ListItem.Art(poster)]'
    none = 'String.IsEmpty(ListItem.Art(poster))'
    out = (img(8, 8, 212, 318, 'aska/mask_poster.png', 'aska_field') + img(8, 8, 212, 318, 'aska/mask_poster.png', '$INFO[ListItem.Property(aska.tint)]', vis=none) + img(8, 8, 212, 318, 'aska/poster_shade.png', 'C005060F', vis=none)
           + label(24, 60, 180, 214, '$INFO[ListItem.Label]', 'aska_button', align='center', kind='textbox', vis=none, extra='<aligny>center</aligny>'))
    out += img(8, 8, 212, 318, art, diffuse='aska/mask_poster.png', aspect='scale', fade=200)
    if focus:
        foc = f'Control.HasFocus({id}) + !String.IsEmpty(ListItem.Art(poster))'
        out += img(8, 8, 212, 318, 'aska/poster_shade.png', 'E605060F', vis=foc) + label(20, 270, 188, 48, '$INFO[ListItem.Label]', 'aska_info', vis=foc, scroll=True)
        out += img(0, 0, 228, 334, 'aska/focus.png', 'FFFFFFFF', '24', vis=f'Control.HasFocus({id})')
    return out


def line(x, y, w, info, color, bg='00FFFFFF', vis=''):
    """Schmaler Fortschrittsbalken mit runden Enden. Zur Breite w gehört ein Bild line<w>.png."""
    return (f'<control type="progress"><left>{x}</left><top>{y}</top><width>{w}</width><height>6</height><info>{info}</info>'
            f'<texturebg colordiffuse="{bg}">aska/line{w}.png</texturebg><lefttexture colordiffuse="{color}">aska/line_l.png</lefttexture>'
            f'<midtexture colordiffuse="{color}">aska/line_m.png</midtexture><righttexture colordiffuse="{color}">aska/line_r.png</righttexture><overlaytexture/>'
            + (f'<visible>{vis}</visible>' if vis else '') + '</control>')


def wide(focus, id=0, sub='$INFO[ListItem.Property(aska.sub)]', percent='ListItem.Property(aska.percent)'):
    out = img(8, 8, 340, 191, 'aska/mask_wide.png', 'aska_field')
    none = 'String.IsEmpty(ListItem.Art(landscape)) + !String.IsEmpty(ListItem.Property(aska.tint))'
    out += img(8, 8, 340, 191, 'aska/mask_wide.png', '$INFO[ListItem.Property(aska.tint)]', vis=none) + label(28, 40, 300, 100, '$INFO[ListItem.Label]', 'aska_button', align='center', vis=none + (f' + !Control.HasFocus({id})' if focus else ''))
    out += img(8, 8, 340, 191, '$INFO[ListItem.Art(landscape)]', diffuse='aska/mask_wide.png', aspect='scale', fade=200)
    vis = f'!String.IsEmpty({percent})'
    out += line(22, 181, 312, percent, 'aska_bar', '59FFFFFF', vis)
    if focus:
        foc = f'Control.HasFocus({id})'
        out += img(0, 0, 356, 207, 'aska/focus.png', 'FFFFFFFF', '24', vis=foc)
        out += img(144, 70, 68, 68, 'aska/pill.png', 'FFFFFFFF', vis=foc) + img(165, 90, 28, 28, 'aska/icons/play-fill.png', 'aska_bg', vis=foc)
    out += label(10, 212, 336, 32, '$INFO[ListItem.Label]', 'aska_info', scroll=focus)
    out += label(10, 244, 336, 28, sub, 'aska_small', 'aska_dim')
    return out


def tile(focus, id=0):
    foc = f'Control.HasFocus({id})'
    lit = lambda on: (img(8, 8, 144, 144, 'aska/r16.png', 'FFFFFFFF' if on else 'aska_field', '18') + label(8, 26, 144, 80, '$INFO[ListItem.Label]', 'aska_title', 'aska_bg' if on else 'aska_text', 'center')
                      + label(8, 104, 144, 32, '$INFO[ListItem.Property(count)]', 'aska_small', 'FF44476B' if on else 'aska_dim', 'center'))
    return group(lit(True), vis=foc) + group(lit(False), vis='!' + foc) if focus else lit(False)


SIZE = {'poster': (236, 340, poster), 'wide': (364, 280, wide), 'tile': (160, 170, tile)}


def items(kind, id, x, y, w, nav_, click='', content='', layout=None):
    iw, ih, fn = SIZE[kind]
    fn = layout or fn
    return (f'<control type="list" id="{id}"><left>{x}</left><top>{y}</top><width>{w}</width><height>{ih}</height>{nav_}'
            + ''.join(f'<onclick>{c}</onclick>' for c in ([click] if click else []))
            + '<orientation>horizontal</orientation><scrolltime tween="cubic" easing="out">350</scrolltime><preloaditems>2</preloaditems>'
            f'<itemlayout width="{iw}" height="{ih}">{fn(False, id)}</itemlayout><focusedlayout width="{iw}" height="{ih}">{fn(True, id)}</focusedlayout>'
            + (f'<content>{content}</content>' if content else '') + '</control>')


KEY = 'key=$INFO[ListItem.Property(key)]'
OPEN = f'RunScript(plugin.video.aska,action=detail,{KEY})'
REV = '&amp;r=$INFO[' + HOME % 'aska.rev' + ']'
HIST = REV + '-$INFO[' + HOME % 'aska.hist' + ']'


GAP = 50   # Die Reihen überlappen um diese Höhe, damit beim Scrollen auch die Überschrift sichtbar bleibt


def going(sec=''):
    return f'!String.IsEmpty({HOME % ("aska.going" + sec)})'


def flag(name, area, more=0):
    """Wahr, wenn der Helfer für den Bereich mehr als 'more' meldet. anime: je nach gewähltem Reiter."""
    one = lambda a: f'Integer.IsGreater({HOME % f"aska.{name}.{a}"},{more})'
    if area != 'anime':
        return one(area)
    return '[' + ' | '.join(f'[String.IsEqual({HOME % "aska.anime"},{a}) + {one(a)}]' for a in ('anime_series', 'anime_movies')) + ']'


def row(id, head, content='', kind='poster', click=OPEN, vis='', show=''):
    """show darf nicht am Inhalt der Liste hängen: Kodi lädt ausgeblendete Listen nie nach.
    Überschrift und Liste als direkte Kinder der grouplist, nur so verkettet Kodi hoch/runter selbst."""
    iw, ih, fn = SIZE[kind]
    vis = f'{show} + [{vis}]' if vis else show
    SIZE['_'] = (iw, GAP + ih + 14 + GAP, lambda f, i: group(fn(f, i), 0, GAP))
    return (label(58, 0, 1000, GAP, head, 'aska_head', vis=vis, id=f'{id}6')  # ohne id bricht die Kette hoch/runter ab
            + items('_', id, 50, 0, 1770, moves(9000, back=f'zurück {id}'), click, content).replace('<orientation>', f'<visible>{vis}</visible><orientation>', 1))


def rows(id, inner, y, h, vis='', nav_=None):
    return (f'<control type="grouplist" id="{id}"><left>100</left><top>{y}</top><width>1820</width><height>{h}</height><orientation>vertical</orientation>'
            f'<itemgap>-{GAP}</itemgap><usecontrolcoords>true</usecontrolcoords><scrolltime tween="cubic" easing="out">400</scrolltime>' + (nav_ or moves(9000, up=id, down=id))
            + inner + (f'<visible>{vis}</visible>' if vis else '') + '</control>')


IN = '<animation effect="fade" start="0" end="100" time="250">Visible</animation>'


def backdrop(art, dim='', alpha=''):
    a = f'<animation effect="fade" start="100" end="25" time="300" condition="{dim}">Conditional</animation>' if dim else ''
    return group(img(420, 0, 1500, 844, art, alpha, aspect='scale', fade=400, extra=a) + img(419, -30, 1530, 910, 'aska/fade_left.png', 'aska_bg') + img(380, 0, 1600, 850, 'aska/fade_bottom.png', 'aska_bg'))


def choice(id, focus, w, h, text, font, selected):
    """Pille in einer Auswahlreihe: weiß im Fokus, violett wenn gewählt, sonst dunkel."""
    foc = f'Control.HasFocus({id})'
    rest = lambda: (img(0, 0, w, h, 'aska/pill.png', 'aska_violet', vis=selected) + img(0, 0, w, h, 'aska/pill.png', '1AFFFFFF', vis=f'!{selected}')
                    + label(14, 0, w - 28, h, text, font, 'aska_text', 'center'))
    if not focus:
        return rest()
    return group(rest(), vis='!' + foc) + group(img(0, 0, w, h, 'aska/pill.png', 'FFFFFFFF') + label(14, 0, w - 28, h, text, font, 'aska_bg', 'center', scroll=True), vis=foc)


def chips(id, sec, area):
    sel = f'String.IsEqual(ListItem.Property(gid),{HOME % ("aska.genre." + sec)})'
    def one(focus):
        return choice(id, focus, 196, 54, '$INFO[ListItem.Label]', 'aska_info', sel)
    return (f'<control type="list" id="{id}"><left>58</left><top>0</top><width>1740</width><height>{64 + GAP}</height>{moves(9000, back=f"zurück {id}")}'
            f'<onclick>SetProperty(aska.genre.{sec},$INFO[ListItem.Property(gid)],home)</onclick><orientation>horizontal</orientation><scrolltime>250</scrolltime>'
            f'<itemlayout width="210" height="{64 + GAP}">{one(False)}</itemlayout><focusedlayout width="210" height="{64 + GAP}">{one(True)}</focusedlayout>'
            f'<content>{P}list=genres&amp;area={area}{REV}</content></control>')


def section(p, sec, title, area, extra_head='', cont=''):
    vis = f'String.IsEqual({HOME % "aska.section"},{sec})'
    genre = '&amp;genre=$INFO[' + HOME % ('aska.genre.' + sec) + ']'
    q = lambda name, more='': f'{P}list={name}&amp;area={area}{genre}{more}{REV}'
    unfiltered = f'String.IsEqual({HOME % ("aska.genre." + sec)},all) | String.IsEmpty({HOME % ("aska.genre." + sec)})'
    head = lambda id: f'$INFO[Container({id}).ListItemAbsolute(0).Property(aska.header)]'
    body = (chips(int(f'{p}050'), sec, area)
            + row(f'{p}100', 'Weiterschauen', f'{P}list=continue&amp;area={cont or sec}{HIST}', 'wide', f'RunScript(plugin.video.aska,action=continue,{KEY})', vis=unfiltered, show=going('.' + sec))
            + row(f'{p}200', {'movies': 'Neue Filme', 'series': 'Neue Serien'}.get(sec, 'Neue Anime'), q('new'), show=flag('count', sec)) + row(f'{p}300', {'movies': 'Top-Filme', 'series': 'Top-Serien'}.get(sec, 'Top-Anime'), q('top'), show=flag('top', sec))
            + ''.join(row(f'{p}{4 + n}00', head(f'{p}{4 + n}00'), q('genre', f'&amp;n={n}'), vis=unfiltered, show=flag('genres', sec, n)) for n in range(3))
            + row(f'{p}700', 'Alle von A bis Z', q('letters'), 'tile', f'RunScript(plugin.video.aska,action=letter,letter=$INFO[ListItem.Property(letter)],area=$INFO[ListItem.Property(area)],genre=$INFO[{HOME % ("aska.genre." + sec)}])', show=flag('count', sec)))
    return group(backdrop(f'$INFO[Container({p}200).ListItem.Art(fanart)]', alpha='48FFFFFF')
                 + label(158, 46, 600, 84, title, 'aska_title') + extra_head
                 + rows(f'{p}000', body, 166, 858, nav_=moves(9000, up=f'{p}090' if extra_head else f'{p}000', down=f'{p}000')), id=f'{p}999', vis=vis, extra=IN)


# Start ist alles, was kein anderer Bereich ist: So kann die Seite nie leer bleiben
START = '![' + ' | '.join(f'String.IsEqual({HOME % "aska.section"},{s})' for s in ('movies', 'series', 'anime', 'favs')) + ']'


HOME_ROWS = (5100, 5200, 5300, 5350, 5400, 5450, 5500, 5550)


def build_home():
    start = START
    f = 'Container(5900).ListItem'
    has = 'Integer.IsGreater(Container(5900).NumItems,0)'
    run = lambda a: f'RunScript(plugin.video.aska,action={a},key=$INFO[{f}.Property(key)])'
    meta = f'$INFO[{f}.Property(aska.year),,   ]$INFO[{f}.Property(aska.mpaa),,   ]$INFO[{f}.Property(aska.meta)]'
    has_row = lambda i: f'Integer.IsGreater(Container({i}).NumItems,0)'
    down = [(has_row(i), i) for i in HOME_ROWS]
    down = [(' + '.join(['!' + has_row(j) for j in HOME_ROWS if j < i] + [c]), i) for c, i in down]
    poor = f'String.IsEmpty({f}.Property(aska.plot))'
    # Ohne Beschreibung rückt der Titel nach unten, damit über den Knöpfen kein Loch bleibt
    low = f'<animation effect="slide" end="0,124" time="0" condition="{poor}">Conditional</animation>'
    hero = group(
        group(img(1330, 70, 340, 510, f'$INFO[{f}.Art(poster)]', diffuse='aska/mask_big.png', aspect='scale', fade=300), vis=f'String.IsEmpty({f}.Art(fanart))') + group(
        label(58, 86, 800, 30, 'EMPFEHLUNG FÜR DICH', 'aska_tag', 'aska_violet_light')
        + label(56, 122, 1100, 104, f'$INFO[{f}.Label]', 'aska_hero', scroll=True) + label(58, 236, 1100, 40, meta, 'aska_meta', 'aska_soft'), extra=low)
        + label(58, 292, 790, 124, f'$INFO[{f}.Property(aska.plot)]', 'aska_body', 'aska_soft', kind='textbox')
        + button(5001, 58, 232, 'Abspielen', 'aska/icons/play-fill.png', moves(9000, 5002, 'noop', down, 9000), run('play'), y=444)
        + button(5002, 306, 240, 'Mehr Infos', 'aska/icons/info.png', moves(5001, 5003, 'noop', down, 9000), run('detail'), y=444)
        + button(5003, 562, 200, 'Favorit', 'aska/icons/plus.png', moves(5002, 'noop', 'noop', down, 9000), run('fav'), y=444),
        w=1820, h=590 + GAP, id=5010, vis=has)
    r = lambda id, head, q, **k: row(id, head, f'{P}{q}', **k)
    body = (hero + r(5100, 'Weiterschauen', 'list=continue' + HIST, kind='wide', click=f'RunScript(plugin.video.aska,action=continue,{KEY})', show=going())
            + r(5200, 'Vorschläge für dich', 'list=suggest' + HIST, show=f'!String.IsEmpty({HOME % "aska.suggest"})')
            + r(5300, 'Neue Serien', 'list=new&amp;area=series' + REV, show=flag('count', 'series')) + r(5350, 'Neue Filme', 'list=new&amp;area=movies' + REV, show=flag('count', 'movies'))
            + r(5400, 'Top-Serien', 'list=top&amp;area=series' + REV, show=flag('top', 'series')) + r(5450, 'Top-Filme', 'list=top&amp;area=movies' + REV, show=flag('top', 'movies'))
            + r(5500, 'Neue Anime-Serien', 'list=new&amp;area=anime_series' + REV, show=flag('count', 'anime_series')) + r(5550, 'Neue Anime-Filme', 'list=new&amp;area=anime_movies' + REV, show=flag('count', 'anime_movies')))
    deep = ' | '.join(f'Control.HasFocus({i})' for i in HOME_ROWS[2:]) + ' | [Control.HasFocus(5200) + Integer.IsGreater(Container(5100).NumItems,0)]'
    none = f'!Integer.IsGreater({HOME % "aska.titles"},0)'
    nosrc = f'String.IsEqual({HOME % "aska.sources"},0)'
    loading = f'!String.IsEmpty({HOME % "aska.loading"})'
    ready = f'!String.IsEmpty({HOME % "aska.ready"})'
    helper = 'System.AddonIsEnabled(plugin.video.aska)'
    welcome = group(
        label(158, 250, 1200, 104, 'Willkommen bei Aska', 'aska_hero')
        + label(158, 376, 900, 170, 'Füge ein Add-on hinzu. Aska sortiert seine Filme, Serien und Anime dann in die passenden Bereiche.', 'aska_body', 'aska_soft', kind='textbox', vis=nosrc)
        + label(158, 376, 900, 170, 'Deine Inhalte werden geladen. Beim ersten Mal kann das einen Moment dauern.', 'aska_body', 'aska_soft', kind='textbox', vis=f'!{nosrc} + {loading}')
        + label(158, 376, 900, 170, 'Deine Quellen liefern gerade keine Titel. Prüfe sie in den Einstellungen oder füge eine weitere hinzu.', 'aska_body', 'aska_soft', kind='textbox', vis=f'!{nosrc} + !{loading}')
        + button(5701, 158, 330, 'Quelle hinzufügen', 'aska/icons/plus.png', moves(9000, 5702, 'noop', 'noop'), 'RunScript(plugin.video.aska,action=add)', y=570)
        + button(5702, 504, 340, 'Add-ons verwalten', 'aska/icons/puzzle.png', moves(5701, 'noop', 'noop', 'noop'), 'ActivateWindow(addonbrowser)', y=570)
        + label(158, 960, 1500, 36, 'Skin $INFO[System.AddonVersion(skin.aska)]   Helfer $INFO[System.AddonVersion(plugin.video.aska)]   '
                + '   '.join(f'{t} [$INFO[{HOME % ("aska." + n)}]]'.replace(' [$', ' „$').replace(']]', ']“') for t, n in (('Bereich', 'section'), ('Quellen', 'sources'), ('Titel', 'titles'), ('Geladen', 'rev'))), 'aska_info', 'aska_dim'),
        id=5700, vis=f'{none} + {start} + {ready} + {helper}')
    missing = group(
        label(158, 250, 1200, 104, 'Der Aska Helfer fehlt', 'aska_hero')
        + label(158, 376, 900, 170, 'Installiere die Datei plugin.video.aska und starte Kodi neu. Ohne sie kann Aska keine Inhalte anzeigen.', 'aska_body', 'aska_soft', kind='textbox')
        + button(5751, 158, 340, 'Add-ons verwalten', 'aska/icons/puzzle.png', moves(9000, 'noop', 'noop', 'noop'), 'ActivateWindow(addonbrowser)', y=570),
        id=5750, vis=f'!{helper} + {none}')
    status = HOME % 'aska.step'
    error = HOME % 'aska.error'
    waiting = group(
        label(158, 250, 1200, 104, 'Aska startet …', 'aska_hero', vis=f'String.IsEmpty({error})')
        + label(158, 250, 1500, 104, 'Der Aska Helfer hat ein Problem', 'aska_hero', vis=f'!String.IsEmpty({error})')
        + label(158, 376, 1200, 80, 'Das kann nach dem Einschalten eine Minute dauern. Hilft Warten nicht, schicke ein Foto dieser Seite.', 'aska_body', 'aska_soft', kind='textbox')
        + label(158, 470, 1500, 36, f'Skin $INFO[System.AddonVersion(skin.aska)]   Helfer $INFO[System.AddonVersion(plugin.video.aska)]   Stand: $INFO[{status}]', 'aska_info', 'aska_dim')
        + label(158, 506, 1500, 90, f'$INFO[{error}]', 'aska_info', 'aska_star', kind='textbox')
        + button(5761, 158, 330, 'Erneut starten', 'aska/icons/rotate-ccw.png', moves(9000, 5762, 'noop', 'noop'), 'RunScript(plugin.video.aska,action=start)', y=620)
        + button(5762, 504, 340, 'Add-ons verwalten', 'aska/icons/puzzle.png', moves(5761, 5763, 'noop', 'noop'), 'ActivateWindow(addonbrowser)', y=620)
        + button(5763, 860, 370, 'Kodi-Einstellungen', 'aska/icons/settings.png', moves(5762, 'noop', 'noop', 'noop'), 'ActivateWindow(settings)', y=620),
        id=5760, vis=f'{helper} + !{ready}', extra='<animation effect="fade" start="0" end="100" delay="2500" time="200">Visible</animation>')
    home = group(backdrop(f'$INFO[{f}.Art(fanart)]', deep)
                 + items('poster', 5900, -3000, 0, 300, '', content=f'{P}list=featured{REV}')
                 + rows(5000, body, 0, 1080, vis=f'Integer.IsGreater({HOME % "aska.titles"},0)'), id=5999, vis=start, extra=IN)

    def tab(id, x, text, value, other_left, other_right):
        sel = f'String.IsEqual({HOME % "aska.anime"},{value})'
        foc = f'Control.HasFocus({id})'
        return group(f'<control type="button" id="{id}"><left>0</left><top>0</top><width>150</width><height>56</height><label></label>'
                     '<texturefocus colordiffuse="FFFFFFFF" border="28,0,28,0">aska/pill56.png</texturefocus><texturenofocus/>' + moves(other_left, other_right, 'noop', 8000, 9000)
                     + f'<onclick>SetProperty(aska.genre.anime,all,home)</onclick><onclick>SetProperty(aska.anime,{value},home)</onclick></control>'
                     + img(0, 0, 150, 56, 'aska/pill.png', 'aska_violet', '28', vis=f'{sel} + !{foc}')
                     + label(0, 0, 150, 56, text, 'aska_button', 'aska_bg', 'center', vis=foc) + label(0, 0, 150, 56, text, 'aska_button', 'aska_text', 'center', vis='!' + foc), x, 7, 150, 56)
    tabs = group(img(0, 0, 322, 70, 'aska/pill.png', '18FFFFFF', '35') + tab(8091, 7, 'Serien', 'anime_series', 9000, 8092) + tab(8092, 165, 'Filme', 'anime_movies', 8091, 'noop'), 380, 54, 322, 70, id=8090)
    favs = (f'<control type="panel" id="4100"><left>150</left><top>150</top><width>1700</width><height>930</height>{moves(9000, "noop", "noop", "noop", "zurück 4100")}'
            f'<onclick>{OPEN}</onclick><orientation>vertical</orientation><scrolltime tween="cubic" easing="out">350</scrolltime>'
            f'<itemlayout width="236" height="350">{poster(False)}</itemlayout><focusedlayout width="236" height="350">{poster(True, 4100)}</focusedlayout>'
            f'<content>{P}list=favs{HIST}</content></control>')
    favs = group(label(158, 46, 600, 84, 'Favoriten', 'aska_title') + favs
                 + label(158, 170, 1100, 100, 'Noch keine Favoriten. Öffne einen Titel und wähle „Favorit“.', 'aska_body', 'aska_soft', kind='textbox', vis='Integer.IsEqual(Container(4100).NumItems,0) + !Container(4100).IsUpdating'),
                 id=4999, vis=f'String.IsEqual({HOME % "aska.section"},favs)', extra=IN)
    is_ = lambda s: f'String.IsEqual({HOME % "aska.section"},{s})'
    right = [(f'!{helper} + {none}', 5750), (f'!{ready}', 5760), (f'{start} + {none}', 5700), (start, 5000), (is_('movies'), 6000), (is_('series'), 7000), (is_('anime'), 8000), (is_('favs'), 4100)]
    def nothing(sec, text):
        empty = lambda area: f'String.IsEqual({HOME % ("aska.count." + area)},0)'
        vis = empty(sec) if sec != 'anime' else ' | '.join(f'[String.IsEqual({HOME % "aska.anime"},{a}) + {empty(a)}]' for a in ('anime_series', 'anime_movies'))
        return label(158, 170, 1200, 100, text, 'aska_body', 'aska_soft', kind='textbox', vis=f'{is_(sec)} + {ready} + [{vis}]')
    hint = 'Hier ist noch nichts. Füge unter Einstellungen → Quellen ein Add-on oder einen Ordner für diesen Bereich hinzu.'
    busy = group(img(0, 0, 36, 36, 'aska/icons/refresh-cw.png', 'aska_dim', extra='<animation effect="rotate" start="0" end="-360" center="18,18" time="1200" loop="true" condition="true">Conditional</animation>')
                 + label(50, 0, 260, 36, 'Wird aktualisiert', 'aska_small', 'aska_dim'), 1640, 40, 300, 36, vis=loading)
    content = shift(home + section('6', 'movies', 'Filme', 'movies') + section('7', 'series', 'Serien', 'series')
           + section('8', 'anime', 'Anime', '$INFO[' + HOME % 'aska.anime' + ']', tabs) + favs + nothing('movies', hint) + nothing('series', hint) + nothing('anime', hint)
           + welcome + missing + waiting)
    # Links und Zurück führen zum Menüpunkt des Bereichs, in dem man gerade ist
    for tag in ('onleft', 'onback'):
        here = ''.join(f'<{tag} condition="String.IsEqual({HOME % "aska.section"},{key})">{id}</{tag}>' for id, key, *_ in NAV if key in ('movies', 'series', 'anime', 'favs'))
        content = content.replace(f'<{tag}>9000</{tag}>', here + f'<{tag}>9002</{tag}>')
    # Zurück in einer Reihe: erst an den Anfang der Reihe, von dort in die Seitenleiste
    def rewind(found):
        far = f'Integer.IsGreater(Container({found[1]}).CurrentItem,1)'
        here = ''.join(f'<onback condition="!{far} + {is_(key)}">{id}</onback>' for id, key, *_ in NAV if key in ('movies', 'series', 'anime', 'favs'))
        return f'<onback condition="{far}">SetFocus({found[1]},0,absolute)</onback>{here}<onback condition="!{far}">9002</onback>'
    content = re.sub(r'<onback>zurück (\d+)</onback>', rewind, content)
    window('Home.xml', 5001, content + busy + nav(right),
           head='<onload>ClearProperty(aska.busy,home)</onload>'
                f'<onload condition="String.IsEmpty({HOME % "aska.section"})">SetProperty(aska.section,start,home)</onload>'
                # Springt ein, falls Kodi den Dienst nicht selbst gestartet hat
                f'<onload condition="String.IsEmpty({HOME % "aska.ready"})">AlarmClock(askastart,RunScript(plugin.video.aska,action=start),00:20,silent)</onload>', always=9002)


def shift(inner):
    """Rückt den Inhalt zur Seite, solange die Seitenleiste offen ist."""
    return group(inner, extra='<animation effect="slide" end="212,0" time="220" tween="cubic" easing="out" condition="ControlGroup(9000).HasFocus">Conditional</animation>')


FEEDS = []


def safe(found):
    """Reihen fragen den Helfer nur, solange er da ist. Sonst meldet Kodi bei jedem Update „Add-on required“."""
    if found.group(1) not in FEEDS:
        FEEDS.append(found.group(1))
    return f'<content>$VAR[AskaFeed{FEEDS.index(found.group(1))}]</content>'


def window(name, default, inner, head='', always='', dialog=False, bg=True, folder=X):
    base = '' if dialog else '<backgroundcolor>aska_bg</backgroundcolor>'
    video = '' if dialog else ('<control type="videowindow"><left>0</left><top>0</top><width>1920</width><height>1080</height><visible>Player.HasVideo</visible></control>'
                               + img(-40, -40, 2000, 1160, 'aska/white.png', 'D00A0B1A', vis='Player.HasVideo') + img(-40, -40, 2000, 1160, 'aska/white.png', 'aska_bg', vis='!Player.HasVideo'))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Erzeugt von tools/make_xml.py -->\n<window>'
           f'<defaultcontrol always="{"true" if always else "false"}">{always or default}</defaultcontrol>{base}{head}<controls>{video}{inner}</controls></window>\n')
    xml = re.sub(r'<content>(plugin://plugin\.video\.aska/[^<]*)</content>', safe, xml)
    import xml.dom.minidom as d
    text = d.parseString(xml).toprettyxml(indent='\t', encoding='UTF-8').decode()
    with open(os.path.join(folder, name), 'w', encoding='utf-8') as fh: fh.write(text)


W = lambda n: f'Window.Property({n})'


def build_detail():
    on = lambda n: f'!String.IsEmpty({W(n)})'
    off = lambda n: f'String.IsEmpty({W(n)})'
    x = 158
    down = [(on('series'), 300), (on('vendors'), 310), 500]
    go = lambda left, right: moves(left, right, 'noop', down)
    acts = ('<control type="grouplist" id="200"><left>158</left><top>478</top><width>1600</width><height>68</height><orientation>horizontal</orientation><itemgap>16</itemgap>'
            +
            button(201, 0, 350, f'$INFO[{W("play")}]', 'aska/icons/play-fill.png', go(9000, [(on('going'), 202), 203]))
            + button(202, 0, 220, 'Von vorn', 'aska/icons/rotate-ccw.png', go(201, 203), vis=on('going'))
            + button(203, 0, 210, 'Favorit', '$VAR[AskaFavIcon]', go([(on('going'), 202), 201], [(on('many') + ' + ' + on('series'), 204), 205]))
            + button(204, 0, 320, 'Anbieter wählen', 'aska/icons/layers.png', go(203, 205), vis=on('many') + ' + ' + on('series'))
            + button(205, 0, 290, f'$INFO[{W("hide")}]', f'$INFO[{W("hideicon")}]', go([(on('many') + ' + ' + on('series'), 204), 203], 'noop')) + '</control>')
    def seasons(focus):
        s = f'String.IsEqual(ListItem.Label,{W("tab")})'
        return choice(300, focus, 190, 56, '$INFO[ListItem.Label]', 'aska_button', s)
    tabs = (f'<control type="list" id="300"><left>{x}</left><top>606</top><width>1660</width><height>56</height>{moves(9000, "", 200, 400)}<orientation>horizontal</orientation><scrolltime>250</scrolltime>'
            f'<itemlayout width="204" height="56">{seasons(False)}</itemlayout><focusedlayout width="204" height="56">{seasons(True)}</focusedlayout><visible>{on("series")}</visible></control>')
    eps = items('wide', 400, 150, 690, 1770, moves(9000, '', 300, 500), layout=lambda f, id: wide(f, id, '$INFO[ListItem.Property(sub)]', 'ListItem.Property(percent)'))
    def vendor(focus):
        return choice(310, focus, 270, 56, '$INFO[ListItem.Label]', 'aska_button', f'String.IsEqual(ListItem.Label,{W("vendor")})')
    def link(focus, id=0):
        foc = f'Control.HasFocus({id})'
        def one(lit):
            col = 'aska_bg' if lit else 'aska_text'
            return (img(0, 0, 330, 72, 'aska/r12.png', 'FFFFFFFF' if lit else 'aska_button', '14') + img(22, 24, 24, 24, 'aska/icons/play-fill.png', col)
                    + label(62, 0, 250, 72, '$INFO[ListItem.Label]$INFO[ListItem.Property(info),  · ]', 'aska_info', col, scroll=lit))
        return group(one(True), vis=foc) + group(one(False), vis='!' + foc) if focus else one(False)
    films = group(label(x, 590, 900, 44, 'Anbieter', 'aska_head')
                  + f'<control type="list" id="310"><left>{x}</left><top>642</top><width>1660</width><height>56</height>{moves(9000, "", 200, [(on("links"), 410), 500])}<orientation>horizontal</orientation><scrolltime>250</scrolltime>'
                  f'<itemlayout width="284" height="56">{vendor(False)}</itemlayout><focusedlayout width="284" height="56">{vendor(True)}</focusedlayout></control>'
                  + group(f'<control type="list" id="410"><left>{x}</left><top>718</top><width>1660</width><height>72</height>{moves(9000, "", 310, 500)}<orientation>horizontal</orientation><scrolltime>250</scrolltime>'
                          f'<itemlayout width="346" height="72">{link(False)}</itemlayout><focusedlayout width="346" height="72">{link(True, 410)}</focusedlayout></control>', vis=on('links')), vis=on('vendors'))
    deep = 'Control.HasFocus(500)'
    slide = f'<animation effect="slide" start="0,0" end="0,-400" time="350" tween="cubic" easing="out" condition="{deep} + [{on("series")} | {on("vendors")}]">Conditional</animation>'
    sim_y = f'<animation effect="slide" end="0,400" time="0" condition="{on("series")}">Conditional</animation><animation effect="slide" end="0,190" time="0" condition="{on("vendors")}">Conditional</animation>'
    sim = group(label(158, 640, 800, 44, 'Ähnliche Titel', 'aska_head') + items('poster', 500, 150, 690, 1770, moves(9000, '', [(on('series'), 400), (on('links'), 410), (on('vendors'), 310), 200], 'noop')), vis=on('similar'), extra=sim_y)
    info = (label(x, 86, 800, 30, f'$INFO[{W("kind")}]', 'aska_tag', 'aska_violet_light') + label(x - 2, 122, 1300, 104, f'$INFO[{W("title")}]', 'aska_hero', scroll=True)
            + label(x, 236, 1100, 40, f'$INFO[{W("year")},,   ]$INFO[{W("mpaa")},,   ]$INFO[{W("meta")},,   ]$INFO[{W("rating")},★ ]', 'aska_meta', 'aska_soft')
            + label(x, 292, 900, 120, f'$INFO[{W("plot")}]', 'aska_body', 'aska_soft', kind='textbox', extra='<autoscroll delay="6000" time="2500" repeat="8000">true</autoscroll>')
            + label(x, 424, 1100, 34, f'$INFO[{W("cast")},[COLOR=aska_text]Besetzung[/COLOR]   ]', 'aska_info', 'aska_dim'))
    msg = (label(x, 700, 900, 40, 'Folgen werden geladen …', 'aska_body', 'aska_dim', vis=on('busy') + ' + ' + on('series')) + label(1100, 494, 600, 40, 'Links werden geladen …', 'aska_info', 'aska_dim', vis=on('busy') + ' + ' + on('film')) + label(x, 700, 1300, 40, 'Dieser Anbieter liefert hier keine Folgen. Versuche einen anderen.', 'aska_body', 'aska_dim', vis=f'{on("empty")} + {off("busy")} + {on("series")}') + label(1100, 494, 700, 40, 'Dieser Anbieter hat hier kein Video.', 'aska_info', 'aska_dim', vis=f'{on("empty")} + {off("busy")} + {on("film")}'))
    # Ladebild beim Weiterschauen: verdeckt die ganze Seite, bis das Video läuft
    cover = group(img(-40, -40, 2000, 1160, 'aska/white.png', 'aska_bg') + backdrop(f'$INFO[{W("fanart")}]')
                  + label(x - 2, 440, 1500, 104, f'$INFO[{W("title")}]', 'aska_hero') + label(x, 560, 1100, 40, f'$INFO[{W("starting")}]', 'aska_body', 'aska_soft')
                  + '<control type="button" id="290"><left>0</left><top>0</top><width>1</width><height>1</height><texturefocus/><texturenofocus/><onclick>noop</onclick></control>', vis=on('starting'))
    page = (shift(backdrop(f'$INFO[{W("fanart")}]', deep) + group(info + acts + tabs + eps + films + msg + sim, extra=slide))
           + nav(200, 'none'))
    window('script-aska-detail.xml', 201, page)
    window('script-aska-weiter.xml', 201, page + cover, folder=os.path.join(HELPER, '1080i'))   # liegt im Helfer: So bleibt der Skin, wie er ist


def build_source():
    def one(f):
        c = img(0, 0, 804, 72, 'aska/r12.png', 'FFFFFFFF', '14') if f else ''
        col = 'aska_bg' if f else 'aska_text'
        return c + img(28, 23, 26, 26, 'aska/icons/play-fill.png', col) + label(76, 0, 430, 72, '$INFO[ListItem.Label]', 'aska_button', col, scroll=f) + label(400, 0, 378, 72, '$INFO[ListItem.Property(info)]', 'aska_info', 'FF44476B' if f else 'aska_dim', 'right')
    box = (img(0, 0, 1240, 560, 'aska/r24.png', 'aska_dialog', '26') + img(44, 55, 300, 450, 'aska/mask_big.png', 'aska_field') + img(44, 55, 300, 450, f'$INFO[{W("poster")}]', diffuse='aska/mask_big.png', aspect='scale')
           + label(392, 46, 804, 56, f'$INFO[{W("title")}]', 'aska_dialog', scroll=True) + label(392, 104, 804, 36, f'$INFO[{W("text")}]', 'aska_info', 'aska_dim')
           + '<control type="list" id="600"><left>392</left><top>158</top><width>804</width><height>360</height>' + moves('noop', 'noop', 600, 600)
           + f'<orientation>vertical</orientation><scrolltime>200</scrolltime><itemlayout width="804" height="72">{one(False)}</itemlayout><focusedlayout width="804" height="72">{one(True)}</focusedlayout></control>')
    window('script-aska-source.xml', 600, img(-40, -40, 2000, 1160, 'aska/white.png', 'CC05060F') + group(box, 340, 260, 1240, 560), dialog=True)


def build_phone():
    """Liegt im Helfer statt im Skin: So geht es auch, bevor der Skin erneuert ist."""
    both = f'!String.IsEmpty({W("both")})'
    steps = (('Handy und Fernseher müssen im selben WLAN sein.', 'Bekommt der Fernseher sein Internet vom Handy, passt es schon.'),
             ('Halte die Kamera auf den Code und tippe auf den Link.', '$INFO[%s]' % W('address')),
             ('Tippe auf Teilen und dann auf „Zum Home-Bildschirm“.', 'Dann liegt Aska wie eine App auf deinem Handy.'))
    text = ''.join(img(0, y, 52, 52, 'aska/pill.png', 'aska_violet') + label(0, y, 52, 52, f'$NUMBER[{n + 1}]', 'aska_button', 'aska_text', 'center')
                   + label(76, y - 6, 700, 40, a, 'aska_button') + label(76, y + 34, 700, 36, b, 'aska_info', 'aska_dim') for n, (y, (a, b)) in enumerate(zip((0, 98, 196), steps)))
    box = (img(0, 0, 1400, 620, 'aska/r24.png', 'aska_dialog', '26') + img(60, 90, 440, 440, 'aska/r16.png', 'FFFFFFFF', '18') + img(70, 100, 420, 420, f'$INFO[{W("code")}]')
           + label(90, 110, 380, 400, f'$INFO[{W("wait")}]', 'aska_button', 'aska_bg', 'center', kind='textbox', extra='<aligny>center</aligny>')
           + label(560, 82, 780, 60, 'Aska auf dem Handy', 'aska_dialog') + group(text, 560, 168, 780, 300)
           + button(600, 560, 164, 'Fertig', 'aska/icons/check.png', moves('noop', 601, 'noop', 'noop'), y=462)
           + button(601, 734, 326, 'Handys abmelden', 'aska/icons/log-out.png', moves(600, [(both, 602), 'noop'], 'noop', 'noop'), y=462)
           # nur mit sicherer Adresse: wechselt zum einfachen Code und zurück
           + button(602, 1070, 270, 'Anderer Code', 'aska/icons/refresh-cw.png', moves(601, 'noop', 'noop', 'noop'), vis=both, y=462))
    window('script-aska-phone.xml', 600, img(-40, -40, 2000, 1160, 'aska/white.png', 'CC05060F') + group(box, 260, 230, 1400, 620), dialog=True,
           folder=os.path.join(X, '..', '..', 'plugin.video.aska', 'resources', 'skins', 'Default', '1080i'))


HELPER = os.path.join(X, '..', '..', 'plugin.video.aska', 'resources', 'skins', 'Default')
APPEAR = ('<animation type="WindowOpen"><effect type="fade" start="0" end="100" time="200"/><effect type="slide" start="0,24" end="0,0" time="250" tween="cubic" easing="out"/></animation>'
          '<animation type="WindowClose"><effect type="fade" start="100" end="0" time="150"/></animation>')


def build_outro():
    """Auch im Helfer, Knöpfe wie in der Leiste des Players. 610 ist die feine Linie, die unten im Knopf durchläuft, siehe ui.Outro."""
    on = 'Control.HasFocus(601)'
    stay = group(f'<control type="button" id="601"><left>0</left><top>0</top><width>294</width><height>68</height><label></label><texturefocus colordiffuse="FFFFFFFF" border="14">aska/r12.png</texturefocus>'
                 f'<texturenofocus colordiffuse="aska_button" border="14">aska/r12.png</texturenofocus>{moves("noop", 600, "noop", "noop")}</control>'
                 + label(0, 0, 294, 68, 'Abspann ansehen', 'aska_button', 'aska_bg', 'center', vis=on) + label(0, 0, 294, 68, 'Abspann ansehen', 'aska_button', 'aska_text', 'center', vis='!' + on), 1226, 836, 294, 68)
    line = ('<control type="progress" id="610"><left>1536</left><top>836</top><width>284</width><height>68</height><texturebg>aska-leer.png</texturebg><lefttexture/><righttexture/><overlaytexture/>'
            '<midtexture>aska-linie.png</midtexture><reveal>true</reveal></control>')
    window('script-aska-outro.xml', 600, group(stay + button(600, 1536, 284, 'Nächste Folge', 'aska/icons/play-fill.png', moves(601, 'noop', 'noop', 'noop'), y=836) + line, extra=APPEAR), dialog=True,
           folder=os.path.join(HELPER, '1080i'))


def build_intro():
    """Auch im Helfer: „Intro überspringen“ über dem Video, siehe ui.Intro."""
    window('script-aska-intro.xml', 600, group(button(600, 1490, 330, 'Intro überspringen', 'aska/icons/fast-forward.png', '', y=836), extra=APPEAR), dialog=True, folder=os.path.join(HELPER, '1080i'))


def build_search():
    on = lambda n: f'!String.IsEmpty({W(n)})'
    def key(f):
        one = lambda lit: img(0, 0, 78, 62, 'aska/r12.png', 'FFFFFFFF' if lit else 'aska_key', '14') + label(0, 0, 78, 62, '$INFO[ListItem.Label]', 'aska_head', 'aska_bg' if lit else 'aska_text', 'center')
        return group(one(True), vis='Control.HasFocus(700)') + group(one(False), vis='!Control.HasFocus(700)') if f else one(False)
    bar = (img(158, 56, 1010, 78, 'aska/pill.png', 'aska_field', '39') + img(188, 78, 34, 34, 'aska/icons/search.png', 'aska_dim')
           + label(242, 56, 900, 78, 'Titel suchen', 'aska_body', 'aska_dim', vis=f'String.IsEmpty({W("text")})') + label(242, 56, 900, 78, f'$INFO[{W("text")}]|', 'aska_head', vis=on('text')))
    keys = (f'<control type="panel" id="700"><left>158</left><top>156</top><width>860</width><height>210</height>{moves(9000, 701, 704, 710)}<orientation>vertical</orientation>'
            f'<itemlayout width="86" height="70">{key(False)}</itemlayout><focusedlayout width="86" height="70">{key(True)}</focusedlayout></control>')
    def special(id, y, inner, up, down):
        foc = f'Control.HasFocus({id})'
        return group(f'<control type="button" id="{id}"><left>0</left><top>0</top><width>142</width><height>62</height><label></label><texturefocus colordiffuse="FFFFFFFF" border="14">aska/r12.png</texturefocus>'
                     f'<texturenofocus colordiffuse="aska_button" border="14">aska/r12.png</texturenofocus>' + moves(700, [(on('recent'), 720), 700], up, down) + '</control>' + inner(foc), 1026, y, 142, 62)
    ic = lambda name: lambda foc: img(56, 16, 30, 30, name, 'aska_bg', vis=foc) + img(56, 16, 30, 30, name, 'aska_text', vis='!' + foc)
    tx = lambda foc: label(0, 0, 142, 62, f'$INFO[{W("switch")}]', 'aska_button', 'aska_bg', 'center', vis=foc) + label(0, 0, 142, 62, f'$INFO[{W("switch")}]', 'aska_button', 'aska_text', 'center', vis='!' + foc)
    go_ = 'Control.HasFocus(704)'
    keys += group(f'<control type="button" id="704"><left>0</left><top>0</top><width>210</width><height>78</height><label></label><texturefocus colordiffuse="FFFFFFFF" border="39,0,39,0">aska/pill78.png</texturefocus>'
                  f'<texturenofocus colordiffuse="aska_violet" border="39,0,39,0">aska/pill78.png</texturenofocus>' + moves(701, [(on('recent'), 720), 'noop'], 'noop', 701) + '</control>'
                  + label(0, 0, 210, 78, 'Suchen', 'aska_button', 'aska_bg', 'center', vis=go_) + label(0, 0, 210, 78, 'Suchen', 'aska_button', 'aska_text', 'center', vis='!' + go_), 1184, 56, 210, 78)
    keys += special(701, 156, ic('aska/icons/space.png'), 704, 702) + special(702, 226, ic('aska/icons/delete.png'), 701, 703) + special(703, 296, tx, 702, 710)
    def rec(f): return group(rec_(True), vis='Control.HasFocus(720)') + group(rec_(False), vis='!Control.HasFocus(720)') if f else rec_(False)
    def rec_(f): return (img(0, 0, 560, 52, 'aska/r12.png', 'FFFFFFFF', '14') if f else '') + img(16, 13, 26, 26, 'aska/icons/history.png', 'aska_bg' if f else 'aska_dim') + label(58, 0, 490, 52, '$INFO[ListItem.Label]', 'aska_body', 'aska_bg' if f else 'aska_text')
    recent = group(label(1248, 156, 500, 40, 'Zuletzt gesucht', 'aska_info', 'aska_dim') + f'<control type="list" id="720"><left>1232</left><top>202</top><width>560</width><height>156</height>{moves(701, 700, "noop", 710)}<orientation>vertical</orientation>'
                   f'<itemlayout width="560" height="52">{rec(False)}</itemlayout><focusedlayout width="560" height="52">{rec(True)}</focusedlayout></control>', vis=on('recent'))
    body = ''
    ring = (img(1420, 77, 36, 36, 'aska/icons/refresh-cw.png', 'aska_violet_light', vis=on('searching'), extra='<animation effect="rotate" start="0" end="-360" center="1438,95" time="1200" loop="true" condition="true">Conditional</animation>')
            + label(1420, 56, 470, 78, f'$INFO[{W("hint")}]', 'aska_info', 'aska_soft', wrap=True, vis=f'!{on("searching")}') + label(1470, 56, 420, 78, f'$INFO[{W("hint")}]', 'aska_info', 'aska_soft', wrap=True, vis=on('searching')))
    bar += ring
    for id, text in ((715, 'Gefunden in deinen Add-ons'), (711, 'Filme'), (712, 'Serien'), (713, 'Anime-Serien'), (714, 'Anime-Filme')):
        body += row(id, f'{text}$INFO[{W("count%d" % id)},  [COLOR=aska_dim],[/COLOR]]', click='', show=on(f'count{id}'))
    none = label(158, 440, 1200, 90, f'Kein Treffer für „$INFO[{W("text")}]“. Mit „Suchen“ fragt Aska auch deine Such-Add-ons.', 'aska_body', 'aska_soft', kind='textbox', vis=on('none'))
    down = 'ControlGroup(710).HasFocus'
    slide = f'<animation effect="slide" end="0,-330" time="300" tween="cubic" easing="out" condition="{down}">Conditional</animation>'
    hide = f'<animation effect="fade" start="100" end="0" time="200" condition="{down}">Conditional</animation>'
    # Zurück regelt hier ui.py (rewind)
    body = re.sub(r'<onback>zurück \d+</onback>', '<onback>noop</onback>', body)
    window('script-aska-search.xml', 700, shift(group(group(bar + keys + recent, extra=hide) + rows(710, body, 400, 1010, nav_=moves(9000, up=700, down=710)) + none, extra=slide)) + nav(700, 'search'))


def build_letters():
    def chip(focus):
        return choice(900, focus, 72, 56, '$INFO[ListItem.Label]', 'aska_button', f'String.IsEqual(ListItem.Label,{W("letter")})')
    inner = (label(158, 46, 900, 84, f'$INFO[{W("title")}]$INFO[{W("letter")},  [COLOR=aska_violet_light],[/COLOR]]', 'aska_title') + label(1300, 60, 480, 56, f'$INFO[{W("count")},, Titel]', 'aska_info', 'aska_dim', 'right')
             + f'<control type="list" id="900"><left>158</left><top>150</top><width>1660</width><height>56</height>{moves(9000, "noop", "noop", 910)}<orientation>horizontal</orientation><scrolltime>200</scrolltime>'
             f'<itemlayout width="82" height="56">{chip(False)}</itemlayout><focusedlayout width="82" height="56">{chip(True)}</focusedlayout></control>'
             f'<control type="panel" id="910"><left>150</left><top>232</top><width>1700</width><height>848</height>{moves(9000, "noop", 900, "noop")}<orientation>vertical</orientation><scrolltime tween="cubic" easing="out">350</scrolltime><preloaditems>1</preloaditems>'
             f'<itemlayout width="236" height="350">{poster(False)}</itemlayout><focusedlayout width="236" height="350">{poster(True, 910)}</focusedlayout></control>')
    window('script-aska-letters.xml', 910, shift(inner) + nav(910, 'none'))


def build_settings():
    def left(f):
        if f:
            dim = img(0, 0, 440, 72, 'aska/r12.png', '1AFFFFFF', '14', vis='!Control.HasFocus(800)')
            foc = 'Control.HasFocus(800)'
            return (img(0, 0, 440, 72, 'aska/r12.png', 'FFFFFFFF', '14', vis=foc) + dim + img(24, 22, 28, 28, '$INFO[ListItem.Property(icon)]', 'aska_bg', vis=foc) + img(24, 22, 28, 28, '$INFO[ListItem.Property(icon)]', 'aska_text', vis='!' + foc)
                    + label(74, 0, 350, 72, '$INFO[ListItem.Label]', 'aska_button', 'aska_bg', vis=foc) + label(74, 0, 350, 72, '$INFO[ListItem.Label]', 'aska_button', vis='!' + foc))
        return img(24, 22, 28, 28, '$INFO[ListItem.Property(icon)]', 'aska_dim') + label(74, 0, 350, 72, '$INFO[ListItem.Label]', 'aska_button', 'aska_dim')
    first = 'String.IsEqual(Container(800).ListItem.Property(id),sources)'
    def src(f):
        add, real = '!String.IsEmpty(ListItem.Property(add))', 'String.IsEmpty(ListItem.Property(add))'
        foc = img(0, 0, 1140, 112, 'aska/focus.png', 'FFFFFFFF', '24', vis='Control.HasFocus(810)') if f else ''
        pill = ''
        for n, (key, text) in enumerate((('movies', 'Filme'), ('series', 'Serien'), ('anime', 'Anime'))):
            has = f'!String.IsEmpty(ListItem.Property({key}))'
            pill += img(510 + n * 156, 32, 142, 48, 'aska/pill.png', 'aska_violet', '24', vis=has) + label(510 + n * 156, 32, 142, 48, text, 'aska_info', 'aska_text', 'center', vis=has)
            pill += img(510 + n * 156, 32, 142, 48, 'aska/pill.png', '10FFFFFF', '24', vis='!' + has) + label(510 + n * 156, 32, 142, 48, text, 'aska_info', 'aska_line', 'center', vis='!' + has)
        lit = '!String.IsEmpty(ListItem.Property(on))'
        toggle = img(1022, 34, 78, 44, 'aska/pill.png', 'aska_violet', '22', vis=lit) + img(1061, 39, 34, 34, 'aska/pill.png', 'FFFFFFFF', vis=lit) + img(1022, 34, 78, 44, 'aska/pill.png', 'FF3A3C58', '22', vis='!' + lit) + img(1027, 39, 34, 34, 'aska/pill.png', 'FFFFFFFF', vis='!' + lit)
        return (group(img(8, 8, 1124, 96, 'aska/r16.png', 'aska_panel', '18') + label(40, 20, 450, 40, '$INFO[ListItem.Label]', 'aska_head', scroll=f) + label(40, 60, 450, 32, '$INFO[ListItem.Property(info)]', 'aska_small', 'aska_dim') + pill + toggle, vis=real)
                + group(img(8, 8, 1124, 96, 'aska/outline.png', 'aska_line', '18') + img(40, 41, 30, 30, 'aska/icons/plus.png', 'aska_text') + label(90, 8, 600, 96, '$INFO[ListItem.Label]', 'aska_button'), vis=add) + foc)
    lst = lambda id, x, y, w, h, iw, ih, fn, mv, vis='': (f'<control type="list" id="{id}"><left>{x}</left><top>{y}</top><width>{w}</width><height>{h}</height>{mv}<orientation>vertical</orientation><scrolltime>200</scrolltime>'
        f'<itemlayout width="{iw}" height="{ih}">{fn(False)}</itemlayout><focusedlayout width="{iw}" height="{ih}">{fn(True)}</focusedlayout>' + (f'<visible>{vis}</visible>' if vis else '') + '</control>')
    inner = (label(158, 46, 600, 84, 'Einstellungen', 'aska_title') + lst(800, 158, 170, 440, 720, 440, 80, left, moves(9000, [(first, 810), 800], 800, 800))
             + group(label(8, 0, 800, 50, 'Quellen', 'aska_dialog') + label(8, 60, 1120, 36, 'Lege fest, welche Add-ons Inhalte liefern und in welchen Bereichen sie erscheinen.', 'aska_info', 'aska_dim')
                     + lst(810, 0, 122, 1140, 812, 1140, 116, src, moves(800, 'noop', 810, 810)), 680, 60, vis=first)
             + group(label(8, 0, 1100, 50, '$INFO[Container(800).ListItem.Label]', 'aska_dialog') + label(8, 76, 1000, 500, '$INFO[Container(800).ListItem.Property(text)]', 'aska_body', 'aska_soft', kind='textbox'), 680, 60, vis='!' + first))
    window('script-aska-settings.xml', 800, shift(inner) + nav(800, 'settings'))


def build_power():
    entries = [('Kodi-Einstellungen', 'settings', 'ActivateWindow(settings)', ''), ('Kodi beenden', 'log-out', 'Quit()', 'System.ShowExitButton'), ('Energie sparen', 'moon', 'Suspend()', 'System.CanSuspend'), ('Ruhezustand', 'moon', 'Hibernate()', 'System.CanHibernate'),
               ('Gerät ausschalten', 'power', 'Powerdown()', 'System.CanPowerDown'), ('Neu starten', 'rotate-ccw', 'Reset()', 'System.CanReboot'), ('Abbrechen', 'x', 'noop', '')]
    rows_ = ''
    for n, (text, icon, act, vis) in enumerate(entries):
        rows_ += f'<item><label>{text}</label><icon>aska/icons/{icon}.png</icon><onclick>Dialog.Close(shutdownmenu)</onclick>' + (f'<onclick>{act}</onclick>' if act != 'noop' else '') + (f'<visible>{vis}</visible>' if vis else '') + '</item>'
    def one(f):
        c = 'aska_bg' if f else 'aska_text'
        return (img(0, 0, 512, 78, 'aska/r12.png', 'FFFFFFFF', '14') if f else '') + img(26, 24, 30, 30, '$INFO[ListItem.Icon]', c) + label(80, 0, 420, 78, '$INFO[ListItem.Label]', 'aska_button', c)
    box = (img(0, 0, 600, 530, 'aska/r24.png', 'aska_dialog', '26') + label(44, 34, 500, 60, 'Ausschalten', 'aska_dialog')
           + '<control type="list" id="9000"><left>44</left><top>112</top><width>512</width><height>390</height>' + moves('noop', 'noop', 9000, 9000)
           + f'<orientation>vertical</orientation><itemlayout width="512" height="78">{one(False)}</itemlayout><focusedlayout width="512" height="78">{one(True)}</focusedlayout><content>{rows_}</content></control>')
    window('DialogButtonMenu.xml', 9000, img(-40, -40, 2000, 1160, 'aska/white.png', 'CC05060F') + group(box, 660, 275, 600, 530), dialog=True)


def build_player():
    """Bedienung während der Wiedergabe: Titel, violetter Streifen mit Zeiten, darunter die Knöpfe."""
    now = lambda n: HOME % f'aska.now.{n}'
    film = 'Window.IsActive(fullscreenvideo) + !VideoPlayer.Content(livetv) + !Player.HasGame'
    known = f'!String.IsEmpty({now("title")})'
    shade = lambda flip='': img(-40, 520, 2000, 600, 'aska/fade_bottom.png', 'F0040409')
    title = (label(100, 716, 1500, 64, f'$INFO[{now("title")}]', 'aska_title', vis=known) + label(100, 716, 1500, 64, '$INFO[VideoPlayer.Title]', 'aska_title', vis='!' + known)
             + label(100, 784, 1500, 40, f'$INFO[{now("sub")}]', 'aska_meta', 'aska_soft', vis=known))
    X0, BAR = 100, 1720
    def knob(size, color, vis):
        c = 854 - size // 2
        return (f'<control type="slider"><left>{X0 - size // 2}</left><top>{c}</top><width>{BAR + size}</width><height>{size}</height><texturesliderbar colordiffuse="00FFFFFF">aska/white.png</texturesliderbar>'
                f'<textureslidernib colordiffuse="{color}">aska/knob.png</textureslidernib><textureslidernibfocus colordiffuse="{color}">aska/knob.png</textureslidernibfocus><info>Player.SeekBar</info><visible>{vis}</visible></control>')
    lit = 'Control.HasFocus(87)'
    bar = line(X0, 851, BAR, 'Player.ProgressCache', '50FFFFFF', '38FFFFFF') + line(X0, 851, BAR, 'Player.SeekBar', 'aska_bar')
    jump = 'Player.Seeking | Player.HasPerformedSeek(1)'
    times = (label(X0, 872, 500, 36, '$INFO[Player.Time]$INFO[Player.Duration,  [COLOR=aska_dim]/ ,[/COLOR]]', 'aska_info', vis=f'![{jump}]')
             + label(X0, 872, 500, 36, '$INFO[Player.SeekTime]$INFO[Player.SeekOffset,   [COLOR=aska_violet_light],[/COLOR]]', 'aska_info', vis=jump)
             + label(X0 + BAR - 700, 872, 700, 36, '$INFO[Player.TimeRemaining,noch ]$INFO[Player.FinishTime,  [COLOR=aska_dim]·  endet um ,[/COLOR]]', 'aska_info', align='right'))
    # Ohne geöffnete Bedienung (Pause, Spulen) derselbe Aufbau, nur ohne Knöpfe
    seek = group(shade() + group(title + bar + knob(20, 'FFFFFFFF', 'Player.SeekEnabled') + times, 0, 90), vis=f'{film} + !Window.IsVisible(videoosd)', extra=IN)

    subs = 'VideoPlayer.HasSubtitles'
    can, live, more = 'Player.SeekEnabled', 'VideoPlayer.Content(livetv)', f'!String.IsEmpty({now("next")})'
    intro = f'!String.IsEmpty({now("intro")}) + {can}'
    # Dreimal schnell hoch oder runter springt zwei Minuten: der erste Druck öffnet die Leiste (keys.py) und startet die Uhr
    clock = lambda name: f'AlarmClock({name},noop,00:02,silent)'
    quick, twice = 'System.HasAlarm(aska_schnell)', 'System.HasAlarm(aska_runter)'
    ahead = [(quick, 'Seek(120)'), (quick, clock('aska_schnell')), (quick, 'SetFocus(602)'), (f'!{quick}', 'noop')]
    back = [(f'{quick} + !{twice}', clock('aska_runter')), (f'{twice} + {can}', 'Seek(-120)'), (f'{twice} + {can}', clock('aska_schnell')), (f'!{quick} + !{twice}', 'noop')]
    # Knöpfe von links nach rechts mit der Bedingung, unter der sie da sind
    order = [(601, can), (602, 'Player.PauseEnabled'), (606, can), (603, ''), (610, intro), (611, more), (612, live), (614, subs), (615, '')]
    def go(id):
        n = [i for i, _ in order].index(id)
        def first(rest):
            out, before = [], []
            for i, vis in rest:
                out.append((' + '.join(before + [f'[{vis}]'] if vis else before) or 'true', i)); before.append(f'![{vis}]')
                if not vis: break
            return out or 'noop'
        return moves(first(order[:n][::-1]), first(order[n + 1:]), (can, 87), back)

    def round_(id, icon, click, vis=''):
        foc = f'Control.HasFocus({id})'
        both = lambda tex, v='': img(24, 24, 32, 32, tex, 'aska_bg', vis=foc + v) + img(24, 24, 32, 32, tex, 'aska_text', vis='!' + foc + v)
        pics = both('aska/icons/play-fill.png', ' + Player.Paused') + both('aska/icons/pause.png', ' + !Player.Paused') if icon == 'toggle' else both(f'aska/icons/{icon}.png')
        return group(f'<control type="button" id="{id}"><left>0</left><top>0</top><width>80</width><height>80</height><label></label><texturefocus colordiffuse="FFFFFFFF">aska/pill.png</texturefocus>'
                     f'<texturenofocus colordiffuse="aska_button">aska/pill.png</texturenofocus>{go(id)}<onclick>{click}</onclick></control>' + pics, 0, 0, 80, 80, vis=vis)
    def lst(id, x, w, inner, nav_, align='left'):
        return (f'<control type="grouplist" id="{id}"><left>{x}</left><top>934</top><width>{w}</width><height>80</height><orientation>horizontal</orientation><align>{align}</align><itemgap>16</itemgap>'
                f'<usecontrolcoords>true</usecontrolcoords>{nav_}{inner}</control>')
    left = (round_(601, 'rewind', 'StepBack', can) + round_(602, 'toggle', 'PlayerControl(Play)', 'Player.PauseEnabled') + round_(606, 'fast-forward', 'StepForward', can)
            + round_(603, 'square', 'PlayerControl(Stop)'))
    pill_ = lambda id, w, text, icon, click, vis='': button(id, 0, w, text, f'aska/icons/{icon}.png', go(id), click, vis, y=6)
    right = (pill_(610, 330, 'Intro überspringen', 'fast-forward', ['SetProperty(aska.now.go,1,home)', 'Dialog.Close(videoosd)'], intro)
             + pill_(611, 284, 'Nächste Folge', 'skip-forward', 'RunScript(plugin.video.aska,action=next)', more)
             + pill_(612, 180, 'Sender', 'tv', 'ActivateWindow(PVROSDChannels)', live)
             + pill_(614, 222, 'Untertitel', 'captions', 'RunScript(plugin.video.aska,action=subtitles)', subs)
             + pill_(615, 150, 'Bild', 'sliders-horizontal', 'ActivateWindow(osdvideosettings)'))
    seekbutton = (f'<control type="button" id="87"><left>{X0}</left><top>836</top><width>{BAR}</width><height>36</height><label></label><texturefocus/><texturenofocus/>'
                  + moves('StepBack', 'StepForward', ahead, 602) + f'<visible>{can}</visible></control>')
    hide = ' | '.join(f'Window.IsVisible({w})' for w in ('sliderdialog', 'osdaudiosettings', 'osdvideosettings', 'osdsubtitlesettings', 'subtitlesearch', 'videobookmarks', 'PVROSDChannels', 'pvrchannelguide', '1110'))
    osd = group(group(shade() + title + bar + knob(20, 'FFFFFFFF', f'{can} + !{lit}') + knob(34, 'FFFFFFFF', f'{can} + {lit}') + times, vis='!' + live)
                + seekbutton + lst(210, X0, 420, left, moves('noop', 220, (can, 87), 'noop')) + lst(220, 560, 1260, right, moves(210, 'noop', (can, 87), 'noop'), 'right'), vis=f'![{hide}]',
                extra='<animation type="WindowOpen"><effect type="fade" start="0" end="100" time="200"/><effect type="slide" start="0,40" end="0,0" time="250" tween="cubic" easing="out"/></animation>'
                      '<animation type="WindowClose"><effect type="fade" start="100" end="0" time="180"/></animation>')
    window('VideoOSD.xml', 602, osd, head=f'<onload>{clock("aska_schnell")}</onload><onload condition="!Player.PauseEnabled">SetFocus(603)</onload>', always=602, dialog=True)
    ring = img(900, 480, 120, 120, 'aska/ring.png', 'aska_bar', extra='<animation effect="rotate" start="0" end="-360" center="960,540" time="900" loop="true" condition="true">Conditional</animation>'
               '<animation effect="fade" start="0" end="100" delay="300" time="200">Visible</animation>', vis='Player.Caching')
    lines = ''.join(label(45, y, 1770, 40, '', 'font12', id=i, extra='<shadowcolor>black</shadowcolor>') for i, y in ((10, 15), (11, 45), (12, 75)))
    window('VideoFullScreen.xml', '', group(lines) + ring, dialog=True)
    return seek


build_home(); build_detail(); build_source(); build_phone(); build_outro(); build_intro(); build_search(); build_letters(); build_settings(); build_power(); seek = build_player()
there = 'System.AddonIsEnabled(plugin.video.aska) + String.IsEmpty(%s)' % (HOME % 'aska.pause')
feeds = ''.join(f'\t<variable name="AskaFeed{i}">\n\t\t<value condition="{there}">{feed}</value>\n\t</variable>\n' for i, feed in enumerate(FEEDS))
with open(os.path.join(X, 'Includes_Aska.xml'), 'w') as fh:
    fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Erzeugt von tools/make_xml.py -->\n<includes>\n\t<variable name="AskaFavIcon">\n'
             '\t\t<value condition="!String.IsEmpty(Window.Property(fav))">aska/icons/heart-fill.png</value>\n\t\t<value>aska/icons/heart.png</value>\n\t</variable>\n' + feeds + '\t<include name="AskaSeekBar">' + seek + '</include>\n</includes>\n')
print('ok')
