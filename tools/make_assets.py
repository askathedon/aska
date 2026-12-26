"""Erzeugt Schriften, Formen und Symbole für skin.aska.
Aufruf: make_assets.py <Inter-var.ttf> <lucide-icons-ordner>"""
import os, subprocess, sys, json
from PIL import Image, ImageDraw
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
SKIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skin.aska')
M = os.path.join(SKIN, 'media', 'aska'); os.makedirs(M + '/icons', exist_ok=True)

for name, wght in (('Regular', 450), ('SemiBold', 620), ('Bold', 760)):
    f = TTFont(sys.argv[1])
    f = instantiateVariableFont(f, {'wght': wght, 'opsz': 28 if name == 'Bold' else 18})
    f.save(os.path.join(SKIN, 'fonts', f'Aska-{name}.ttf'))

SS = 4
def shape(name, w, h, r, fill=True, ring=0, pad=0):
    im = Image.new('L', (w * SS, h * SS), 0); d = ImageDraw.Draw(im)
    p = pad * SS; box = (p, p, w * SS - 1 - p, h * SS - 1 - p)
    if fill: d.rounded_rectangle(box, r * SS, fill=255)
    else: d.rounded_rectangle(box, r * SS, outline=255, width=ring * SS)
    a = im.resize((w, h), Image.LANCZOS)
    out = Image.new('RGBA', (w, h), (255, 255, 255, 0)); out.putalpha(a); out.save(f'{M}/{name}.png')
shape('pill', 128, 128, 64)
for h in (44, 48, 54, 56, 64, 70, 78): shape(f'pill{h}', h + 2, h, h // 2)  # Höhe muss stimmen, Kodi skaliert Ränder nicht
for r in (10, 12, 16, 24): shape(f'r{r}', 64, 64, r)
shape('focus', 72, 72, 18, fill=False, ring=5)      # Rahmen um Poster
shape('outline', 64, 64, 16, fill=False, ring=2)
shape('mask_poster', 212, 318, 12); shape('mask_wide', 340, 191, 12); shape('mask_big', 300, 450, 14)
# Verläufe (weiß, Farbe kommt aus dem Skin)
def grad(name, w, h, f):
    im = Image.new('RGBA', (w, h)); px = im.load()
    for x in range(w):
        for y in range(h): px[x, y] = (255, 255, 255, int(255 * max(0, min(1, f(x / (w - 1), y / (h - 1))))))
    im.save(f'{M}/{name}.png')
ease = lambda t: t * t * (3 - 2 * t)
# 64 statt weniger Pixel: am Rand mischt Kodi sonst sichtbar Transparenz hinein
grad('fade_left', 256, 64, lambda x, y: 1 - ease(min(1, x / .72)))
grad('fade_bottom', 64, 256, lambda x, y: ease(max(0, (y - .35) / .65)))
m = Image.open(f'{M}/fade_bottom.png').resize((212, 318)); mask = Image.open(f'{M}/mask_poster.png')
from PIL import ImageChops
a = ImageChops.multiply(m.getchannel('A'), mask.getchannel('A')); o = Image.new('RGBA', a.size, (255,)*4); o.putalpha(a); o.save(f'{M}/poster_shade.png')
Image.new('RGBA', (64, 64), (255,)*4).save(f'{M}/white.png')

icons = 'search house clapperboard tv sparkles heart settings power play info plus check rotate-ccw layers history star space delete x list film palette refresh-cw trash-2 puzzle folder chevron-right chevron-down circle-check moon log-out smartphone'.split()
fill = {'play', 'star'}
svgs = {}
for i in icons:
    s = open(f'{sys.argv[2]}/{i}.svg').read()
    s = s[s.index('<svg'):].replace('currentColor', '#fff').replace('width="24"', 'width="72"').replace('height="24"', 'height="72"')
    svgs[i] = s
    if i in fill: svgs[i + '-fill'] = s.replace('fill="none"', 'fill="#fff"')
svgs['heart-fill'] = svgs['heart'].replace('fill="none"', 'fill="#fff"')
js = """const {chromium}=require('playwright');(async()=>{const s=JSON.parse(require('fs').readFileSync(0));const b=await chromium.launch();const p=await b.newPage({viewport:{width:72,height:72}});for(const k in s){await p.setContent('<style>*{margin:0}svg{display:block}</style>'+s[k]);await p.screenshot({path:process.argv[1]+'/'+k+'.png',omitBackground:true})}
await p.setViewportSize({width:512,height:512});await p.setContent(`<style>*{margin:0}body{width:512px;height:512px;background:linear-gradient(160deg,#5a3df0,#1b1036 70%,#0a0b1a);display:grid;place-items:center;font:800 300px Inter,sans-serif;color:#fff;letter-spacing:-.04em}@font-face{font-family:Inter;src:url(data:font/ttf;base64,${require('fs').readFileSync(process.argv[2]).toString('base64')})}</style><span>A</span>`);await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(200);await p.screenshot({path:process.argv[3]});
await b.close()})()"""
subprocess.run(['node', '-e', js, M + '/icons', os.path.join(SKIN, 'fonts', 'Aska-Bold.ttf'), os.path.join(SKIN, 'resources', 'icon.png')], input=json.dumps(svgs).encode(), check=True)
