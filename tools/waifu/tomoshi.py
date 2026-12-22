"""Draw Captain Tomoshi and write src/cli/waifu_art.fk.

She is an original FREAK character (flight captain, 27). This file is her only
source: the vector drawing below becomes a 240x240 Sixel image, and a 32x32
pixel version whose eyes and mouth are redrawn by hand (FACE).

Needs Node with Playwright's Chromium, Pillow and NumPy. Only run it to change
the drawing; the generated file is committed, so builds never need any of them.

    python3 tools/waifu/tomoshi.py [preview.png]
"""
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "src/cli/waifu_art.fk"
# Order of the CLI_WAIFU_* moods in src/cli/waifu.fk.
MOODS = ["idle", "talk", "blink", "dere", "judge", "happy", "wink", "rage"]
SIZE = 240         # 24x12 cells of the 10x20 pixels Windows Terminal gives Sixel
BAND = 6           # pixel rows in one Sixel band
IMAGE_COLORS = 40  # shared by every mood; more only adds bytes
PIXELS = 32
PIXEL_COLORS = 48
BACKDROP = (18, 18, 28)
# Only this part of the image may change with her mood: left, top, right, bottom.
# The top is a multiple of BAND. Anything else is stray anti-aliasing.
FACE_BOX = (64, 78, 178, 174)
INKS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"  # one per colour


def eye(cx,cy,m,flip):
    # drawn for the viewer's left eye; flip mirrors it
    tr=f'translate({cx} {cy}) scale({-1 if flip else 1} 1)'
    lash='#2a1436'
    if m=='happy':
        return f'<g transform="{tr}"><path d="M-25 6 Q-2 -22 23 5" fill="none" stroke="{lash}" stroke-width="7" stroke-linecap="round"/><path d="M-24 5 l-9 -5 M-19 -1 l-8 -7" stroke="{lash}" stroke-width="4" stroke-linecap="round"/></g>'
    if m=='blink':
        return f'<g transform="{tr}"><path d="M-25 2 Q-2 16 23 4" fill="none" stroke="{lash}" stroke-width="7" stroke-linecap="round"/><path d="M-24 3 l-9 3 M-18 8 l-6 6" stroke="{lash}" stroke-width="4" stroke-linecap="round"/></g>'
    half=m in('judge','dere','rage'); top=-6 if half else -18
    look={'judge':0,'dere':(9 if flip else -9)}.get(m,2)
    cid=f'c{int(cx)}{m}'
    white=f'M-25 2 Q-20 {top} 0 {top-2} Q19 {top} 23 6 Q17 19 0 19 Q-17 19 -25 2Z'
    ir=f'''<clipPath id="{cid}"><path d="{white}"/></clipPath><path d="{white}" fill="#fff"/>
    <g clip-path="url(#{cid})"><rect x="-30" y="-24" width="60" height="12" y2="0" fill="#b9b4dc" transform="translate(0 {0 if not half else 12})"/>
    <ellipse cx="{look}" cy="0" rx="14.5" ry="19" fill="#0d4f9e"/><ellipse cx="{look}" cy="3" rx="12" ry="15" fill="url(#iris)"/>
    <ellipse cx="{look}" cy="-1" rx="5.5" ry="8" fill="#0b1c4a"/><path d="M{look-10} 9 Q{look} 19 {look+10} 9 Q{look} 13 {look-10} 9" fill="#c8fbff"/></g>
    <circle cx="{look-5}" cy="{-7 if not half else 0}" r="4.6" fill="#fff"/><circle cx="{look+6}" cy="8" r="2.4" fill="#fff"/>'''
    lid=f'<path d="M-32 1 Q-24 {top-7} 0 {top-7} Q20 {top-5} 26 7 Q18 {top+2} 0 {top+1} Q-19 {top+3} -25 4 Z" fill="{lash}"/><path d="M-26 1 l-11 -7 l9 13z" fill="{lash}"/><path d="M-14 20 Q0 23 14 19" fill="none" stroke="#b56a74" stroke-width="2.4" stroke-linecap="round"/>'
    crease=f'<path d="M-20 {top-11} Q0 {top-18} 19 {top-9}" fill="none" stroke="#cf8b84" stroke-width="2.4" stroke-linecap="round"/>'
    return f'<g transform="{tr}">{ir}{lid}{crease}</g>'
def brow(cx,m,flip):
    s=-1 if flip else 1
    d={'judge':'M-24 -9 Q0 -6 22 7','rage':'M-26 -15 Q0 -8 24 13','happy':'M-24 0 Q-2 -14 22 -4','dere':'M-24 4 Q0 -6 22 -5'}.get(m,'M-25 -1 Q-2 -9 22 3')
    y={'judge':196,'rage':198,'happy':186}.get(m,190)
    return f'<path transform="translate({cx} {y}) scale({s} 1)" d="{d}" fill="none" stroke="#8c1f68" stroke-width="5.5" stroke-linecap="round"/>'
MOUTH={'idle':'<path d="M226 297 Q240 302 256 295" fill="none" stroke="#a83650" stroke-width="4.5" stroke-linecap="round"/><path d="M233 306 Q241 309 249 305" fill="none" stroke="#e59a92" stroke-width="3" stroke-linecap="round"/>',
'talk':'<path d="M224 292 Q241 286 258 292 Q254 315 241 315 Q228 315 224 292Z" fill="#8e2440"/><path d="M229 293 Q241 289 253 293 L251 297 H231Z" fill="#fff"/><path d="M231 308 Q241 301 251 308 Q247 315 241 315 Q235 315 231 308" fill="#f0788a"/>',
'happy':'<path d="M212 288 Q240 298 268 288 Q264 320 240 321 Q216 320 212 288Z" fill="#8e2440"/><path d="M216 290 Q240 299 264 290 L262 298 Q240 305 218 298Z" fill="#fff"/><path d="M224 312 Q240 300 256 312 Q250 321 240 321 Q230 321 224 312" fill="#f0788a"/>',
'judge':'<path d="M225 303 Q240 290 257 302" fill="none" stroke="#a83650" stroke-width="5" stroke-linecap="round"/>',
'dere':'<path d="M225 299 Q232 293 240 299 Q248 305 256 298" fill="none" stroke="#a83650" stroke-width="4.5" stroke-linecap="round"/>'}
MOUTH['rage']='<path d="M212 292 Q226 280 240 286 Q254 280 268 292 Q272 322 240 323 Q208 322 212 292Z" fill="#8e2440"/><path d="M216 292 Q240 282 264 292 L262 300 L254 296 L240 299 L226 296 L218 300Z" fill="#fff"/><path d="M224 315 Q240 302 256 315 Q250 322 240 322 Q230 322 224 315Z" fill="#f0788a"/>';MOUTH['blink']=MOUTH['idle'];MOUTH['wink']=MOUTH['idle'].replace('256 295','262 288')
def svg(m,hair=('#ff4fa3','#c22b86','#7d1c66','#ffb0dc')):
    H,h,D,L=hair
    el,er=(m,m) if m!='wink' else ('idle','happy')
    blush={'dere':.75,'rage':1,'happy':.5}.get(m,.16)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 480" width="480" height="480">
<defs><linearGradient id="iris" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0f6fd0"/><stop offset=".55" stop-color="#23c4ff"/><stop offset="1" stop-color="#9ff6ff"/></linearGradient>
<linearGradient id="hair" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{H}"/><stop offset=".62" stop-color="{H}"/><stop offset="1" stop-color="{h}"/></linearGradient>
<linearGradient id="coat" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f6f8ff"/><stop offset="1" stop-color="#b9c2ea"/></linearGradient>
<linearGradient id="cap" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#c9d0f2"/></linearGradient>
<linearGradient id="gold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff0a0"/><stop offset="1" stop-color="#e69a1e"/></linearGradient>
<radialGradient id="bl"><stop offset="0" stop-color="#ff5a6e" stop-opacity="{blush}"/><stop offset="1" stop-color="#ff5a6e" stop-opacity="0"/></radialGradient></defs>
<!-- back hair -->
<path d="M240 70 C130 70 112 160 116 240 C118 320 96 380 62 440 C54 456 44 470 38 482 L442 482 C436 470 426 456 418 440 C384 380 362 320 364 240 C368 160 350 70 240 70Z" fill="{h}"/>
<path d="M128 260 C130 340 104 410 72 482 H150 C160 410 156 330 150 270Z M352 260 C350 340 376 410 408 482 H330 C320 410 324 330 330 270Z" fill="{D}" opacity=".55"/>
<!-- neck -->
<path d="M208 310 L206 386 Q240 420 274 386 L272 310Z" fill="#f3bda6"/><path d="M208 326 Q240 366 272 326 L272 350 Q240 384 207 352Z" fill="#d98f80"/>
<!-- coat -->
<path d="M196 380 Q240 408 284 380 L262 440 H218Z" fill="#1b1f42"/>
<path d="M206 374 C160 388 104 396 84 424 C74 440 70 462 68 482 H412 C410 462 406 440 396 424 C376 396 320 388 274 374 L240 430Z" fill="url(#coat)"/>
<path d="M206 370 L190 386 L228 452 L240 430Z M274 370 L290 386 L252 452 L240 430Z" fill="#2b3160"/><path d="M190 386 L228 452 M290 386 L252 452" stroke="#ffc845" stroke-width="4"/>
<path d="M222 420 L240 432 L258 420 L254 482 H226Z" fill="#1b1f42"/><path d="M234 434 h12 l6 48 h-24z" fill="#ff3f7f"/>
<path d="M88 420 Q118 398 160 392 L166 408 Q124 416 96 440Z M392 420 Q362 398 320 392 L314 408 Q356 416 384 440Z" fill="url(#gold)"/>
<path d="M150 482 L176 420 M330 482 L304 420" stroke="#8f9bd0" stroke-width="3" fill="none"/>
<circle cx="196" cy="462" r="5" fill="url(#gold)"/><circle cx="284" cy="462" r="5" fill="url(#gold)"/><path d="M318 446 h34 v7 h-34z" fill="#23c4ff"/><path d="M318 453 h34 v6 h-34z" fill="#ffc845"/>
<!-- face -->
<path d="M160 190 C156 250 166 284 194 312 C212 330 228 341 240 342 C252 341 268 330 286 312 C314 284 324 250 320 190 C316 130 280 110 240 110 C200 110 164 130 160 190Z" fill="#ffe0d0"/>
<path d="M160 200 C156 250 166 284 194 312 C212 330 228 341 240 342 C222 326 190 300 180 262 C174 238 172 220 174 200Z" fill="#f7c3ad" opacity=".8"/>
<path d="M160 150 H320 L318 196 Q300 176 284 196 Q262 176 246 204 Q226 176 208 198 Q186 176 163 200Z" fill="#eda892" opacity=".75"/>
<ellipse cx="190" cy="268" rx="30" ry="16" fill="url(#bl)"/><ellipse cx="290" cy="268" rx="30" ry="16" fill="url(#bl)"/>
{'<path d="M178 264 l-6 11 M190 264 l-6 11 M202 264 l-6 11 M286 264 l-6 11 M298 264 l-6 11 M310 264 l-6 11" stroke="#e8506a" stroke-width="3" stroke-linecap="round"/>' if m=='dere' else ''}
{'<path d="M160 190 C156 250 166 284 194 312 C212 330 228 341 240 342 C252 341 268 330 286 312 C314 284 324 250 320 190Z" fill="#ff3b4e" opacity=".28"/>' if m=='rage' else ''}
{eye(202,232,el,False)}{eye(278,232,er,True)}
<path d="M239 258 Q236 270 241 273" fill="none" stroke="#d98f80" stroke-width="3" stroke-linecap="round"/>
{MOUTH[m]}<circle cx="272" cy="308" r="2.6" fill="#5a2438"/>
<!-- fringe -->
<path d="M240 92 C178 88 146 118 142 176 C140 216 146 246 154 266 C160 240 162 216 172 196 C176 206 180 214 186 220 C188 200 196 180 208 164 C210 184 216 202 230 218 C232 196 240 176 254 160 C258 182 268 200 284 214 C286 200 288 188 292 178 C304 200 316 226 326 266 C336 240 340 210 338 176 C334 118 302 88 240 92Z" fill="url(#hair)"/>
<path d="M172 196 C178 166 190 148 206 134 M208 164 C216 146 226 136 238 126 M254 160 C262 142 268 134 276 128 M292 178 C292 158 296 146 300 138" fill="none" stroke="{h}" stroke-width="4" stroke-linecap="round"/>
<path d="M158 168 Q176 142 204 146 Q186 156 172 178 Q164 170 158 168Z M256 146 Q296 138 322 166 Q312 168 306 178 Q288 156 256 146Z" fill="{L}" opacity=".85"/>
{brow(202,m,False)}{brow(278,m,True)}
{'<g stroke="#e0142c" stroke-width="7" stroke-linecap="round" fill="none" transform="translate(292 178)"><path d="M-15 -5 Q-4 -4 -5 -16 M15 -5 Q4 -4 5 -16 M-15 6 Q-4 5 -5 17 M15 6 Q4 5 5 17"/></g>' if m=='rage' else ''}
<!-- side locks -->
<path d="M150 170 C134 220 142 290 132 350 C128 380 118 402 106 420 C136 408 156 376 160 336 C164 296 158 260 160 226Z" fill="url(#hair)"/><path d="M330 170 C346 220 338 290 348 350 C352 380 362 402 374 420 C344 408 324 376 320 336 C316 296 322 260 320 226Z" fill="url(#hair)"/>
<path d="M146 220 C142 290 146 340 126 396 M334 220 C338 290 334 340 354 396" fill="none" stroke="{L}" stroke-width="4" opacity=".7" stroke-linecap="round"/>
<!-- headset -->
<rect x="122" y="206" width="26" height="58" rx="12" fill="#2b3160"/><rect x="127" y="216" width="11" height="38" rx="5" fill="#35d6ff"/><rect x="332" y="206" width="26" height="58" rx="12" fill="#2b3160"/><rect x="342" y="216" width="11" height="38" rx="5" fill="#35d6ff"/>
<path d="M136 262 C140 306 172 326 206 322" fill="none" stroke="#2b3160" stroke-width="6" stroke-linecap="round"/><ellipse cx="208" cy="321" rx="11" ry="6.5" fill="#1b1f42"/>
<!-- cap -->
<path d="M126 130 C104 70 150 26 240 22 C330 26 376 70 354 130 Q300 104 240 104 Q180 104 126 130Z" fill="url(#cap)"/><path d="M126 130 C116 100 122 76 140 58 C136 84 142 104 152 120Z" fill="#a9b3e0"/>
<path d="M130 130 Q180 98 240 98 Q300 98 350 130 L346 152 Q296 122 240 122 Q184 122 134 152Z" fill="#2b3160"/><path d="M134 147 Q184 117 240 117 Q296 117 346 147" fill="none" stroke="#ffc845" stroke-width="4"/>
<path d="M134 152 Q184 122 240 122 Q296 122 346 152 Q320 158 300 152 Q240 138 180 152 Q160 158 134 152Z" fill="#141733"/><path d="M170 141 Q200 131 236 130" stroke="#6470b8" stroke-width="4" fill="none" stroke-linecap="round"/>
<path d="M240 46 l10 20 l30 -8 l-20 22 l-20 14 l-20 -14 l-20 -22 l30 8z" fill="url(#gold)" stroke="#a8641a" stroke-width="2"/><circle cx="240" cy="76" r="7" fill="#ff3f7f"/>
</svg>'''

# Hand-drawn pixels, from column 9 of the row they are keyed by.
INK_RGB = {'E':'2a1436','W':'ffffff','C':'35d6ff','c':'1470d0','D':'0b2a6a','S':'ffe0d0','s':'f0b8a4','M':'a83650','m':'f0788a','B':'ff9aa0','b':'e8506a','P':'8c1f68','.':None}
FACE = {

'idle': {17:'  EEEE  EEEE  ',18:' EWcDW  WDcWE ',19:'  WCcW  WcCW  ',20:'  SCCS  SCCS  ',21:'SSSSSSSSSSSSSS',24:'     MMMM     '},
'talk': {17:'  EEEE  EEEE  ',18:' EWcDW  WDcWE ',19:'  WCcW  WcCW  ',20:'  SCCS  SCCS  ',21:'SSSSSSSSSSSSSS',24:'     MWWM     ',25:'      mm      '},
'blink':{17:'  SSSS  SSSS  ',18:'  SSSS  SSSS  ',19:' EEEEE  EEEEE ',20:'  SSSS  SSSS  ',21:'SSSSSSSSSSSSSS',24:'     MMMM     '},
'dere': {17:'  SSSS  SSSS  ',18:' EEEEE  EEEEE ',19:'  DcWW  DcWW  ',20:'  CCSS  CCSS  ',21:'SBbBbS  SBbBbS',24:'     MsMs     ',23:'              '},
'judge':{16:'  PPS    SPP  ',17:'  SSPP  PPSS  ',18:' EEEEE  EEEEE ',19:'  WDcW  WcDW  ',20:'  SCSS  SSCS  ',21:'SSSSSSSSSSSSSS',24:'     SMMS     ',25:'    SMSSMS    '},
'rage': {16:' PPS      SPP ',17:'  SPPP  PPPS  ',18:' EEEEE  EEEEE ',19:'  WDcW  WcDW  ',20:'  SCSS  SSCS  ',21:'bBBBSSSSSSBBBb',23:'     MMMM     ',24:'    MWWWWM    ',25:'    MmmmmM    '},
'happy':{17:'  SSSS  SSSS  ',18:'  SEES  SEES  ',19:'  ESSE  ESSE  ',20:' ESSSSSSSSSSE ',21:'SBBBSSSSSSBBBS',24:'    MWWWWM    ',25:'     mmmm     '},
'wink': {17:'  EEEE  SSSS  ',18:' EWcDW  SEES  ',19:'  WCcW  ESSE  ',20:'  SCCS SSSSSE ',21:'SSSSSSSSSSSSSS',24:'     MMMM     ',23:'         M    '}}


def render():
    """Every mood at 480x480."""
    spans = []
    for mood in MOODS:
        drawing = svg(mood).replace("url(#", "url(#" + mood).replace('id="', 'id="' + mood)
        spans.append(f'<div style="height:480px;overflow:hidden">{drawing}</div>')
    page = '<body style="margin:0;background:rgb%s">%s' % (BACKDROP, "".join(spans))
    with tempfile.TemporaryDirectory() as folder:
        shot = Path(folder) / "faces.png"
        script = """const{chromium}=require('playwright');(async()=>{const b=await chromium.launch();
const p=await b.newPage({viewport:{width:480,height:%d}});await p.setContent(%s);
await p.screenshot({path:%s});await b.close()})()""" % (480 * len(MOODS), json.dumps(page), json.dumps(str(shot)))
        subprocess.run(["node", "-e", script], check=True)
        sheet = Image.open(io.BytesIO(shot.read_bytes())).convert("RGB")
    return [sheet.crop((0, 480 * i, 480, 480 * i + 480)) for i in range(len(MOODS))]


def image_face(drawing, idle=None):
    a = np.array(drawing.crop((20, 10, 460, 450)).resize((SIZE, SIZE), Image.LANCZOS))
    if idle is None:
        return a
    left, top, right, bottom = FACE_BOX
    whole = image_face(idle)
    whole[top:bottom, left:right] = a[top:bottom, left:right]
    return whole


def pixel_face(drawing, mood):
    a = np.array(drawing.crop((50, 12, 430, 392)).resize((PIXELS, PIXELS), Image.BOX))
    a[a.sum(2) < 110] = BACKDROP
    for y, row in FACE[mood].items():
        for x, ink in enumerate(row):
            if ink != " ":
                a[y, 9 + x] = [int(INK_RGB[ink][j:j + 2], 16) for j in (0, 2, 4)]
    return a


def quantize(faces, colors):
    """Shared palette for all moods, with the backdrop as index 0."""
    strip = np.concatenate(faces, axis=1)
    # Weigh colours by the square root of their area, or her eyes and the gold
    # badge lose to large areas of hair.
    shades, counts = np.unique(strip.reshape(-1, 3) // 4 * 4 + 2, axis=0, return_counts=True)
    sample = np.repeat(shades, np.ceil(np.sqrt(counts)).astype(int), axis=0).astype("uint8")
    # The backdrop stays exact and gets its own entry.
    table = Image.fromarray(sample[None]).quantize(colors - 1, kmeans=8, dither=Image.Dither.NONE)
    palette = np.vstack([np.array(table.getpalette()[:(colors - 1) * 3]).reshape(-1, 3), BACKDROP])
    index = ((strip[:, :, None].astype(int) - palette) ** 2).sum(3).argmin(2)
    backdrop = index[0, 0]
    swapped = index.copy()
    swapped[index == 0], swapped[index == backdrop] = backdrop, 0
    palette[[0, backdrop]] = palette[[backdrop, 0]]
    return np.split(swapped, len(faces), axis=1), palette


def sixel_bands(face):
    bands = []
    for top in range(0, SIZE, BAND):
        block, planes = face[top:top + BAND], []
        for color in np.unique(block):
            if color == 0:
                continue
            bits = ((block == color) * (1 << np.arange(BAND))[:, None]).sum(0)
            end, text, at = np.flatnonzero(bits)[-1] + 1, "", 0
            while at < end:
                stop = at
                while stop < end and bits[stop] == bits[at]:
                    stop += 1
                run, char = stop - at, chr(63 + bits[at])
                text += f"!{run}{char}" if run > 3 else char * run
                at = stop
            planes.append(f"#{color}{text}")
        bands.append("$".join(planes))
    return bands


def literal(text):
    for char in "\\{}\"":
        text = text.replace(char, "\\" + char)
    return f'"{text}"'


def rows_task(name, rows, other):
    lines = [f"task {name}(y: int) -> word {{"]
    lines += [f"    if y == {y} {{ give back {literal(row)} }}" for y, row in rows]
    return "\n".join(lines + [f"    give back {other}", "}", ""])


def by_mood(name, prefix, base):
    lines = [f"task {name}(mood: int, y: int) -> word {{"]
    lines += [f"    if mood == {i} {{ give back {prefix}_{mood}(y) }}" for i, mood in enumerate(MOODS) if i]
    return "\n".join(lines + [f"    give back {base}(y)", "}", ""])


def main():
    drawings = render()
    pixels, pixel_palette = quantize([pixel_face(d, m) for d, m in zip(drawings, MOODS)], PIXEL_COLORS)
    images, image_palette = quantize([image_face(d, drawings[0]) for d in drawings], IMAGE_COLORS)
    out = ["-- Generated by tools/waifu/tomoshi.py. Do not edit; change the drawing there.", "",
           f"pilot CLI_WAIFU_ART = {PIXELS}         -- pixel portrait, both sides",
           f"pilot CLI_WAIFU_IMAGE = {SIZE}      -- Sixel portrait, both sides",
           f"pilot CLI_WAIFU_BANDS = {SIZE // BAND}       -- Sixel bands in it",
           f'pilot CLI_WAIFU_INKS = "{INKS[:PIXEL_COLORS - 1]}"', "",
           "task cli_waifu_palette() -> void {"]
    out += ["    cli_fx_add(%d, %d, %d)" % tuple(rgb) for rgb in pixel_palette[1:]] + ["}", ""]
    text = [["".join("." if v == 0 else INKS[v - 1] for v in row) for row in face] for face in pixels]
    bands = [sixel_bands(face) for face in images]
    percent = "".join("#%d;2;%d;%d;%d" % (i, *(round(v * 100 / 255) for v in rgb)) for i, rgb in enumerate(image_palette) if i)
    for name, rows in (("pixels", text), ("bands", bands)):
        base = f"cli_waifu_{name}_idle"
        out.append(rows_task(base, list(enumerate(rows[0][:-1])), literal(rows[0][-1])))
        for mood, mine in list(zip(MOODS, rows))[1:]:
            changed = [(y, row) for y, row in enumerate(mine) if row != rows[0][y]]
            out.append(rows_task(f"cli_waifu_{name}_{mood}", changed, f"{base}(y)"))
        out.append(by_mood(f"cli_waifu_{name}", f"cli_waifu_{name}", base))
    # Bands a change of mood has to redraw.
    changed = [y for y in range(SIZE // BAND) if len({mine[y] for mine in bands}) > 1]
    out += [f"pilot CLI_WAIFU_FACE_FROM = {changed[0]}   -- first and last band that differ between moods",
            f"pilot CLI_WAIFU_FACE_TO = {changed[-1]}", f'pilot CLI_WAIFU_COLORS = "{percent}"', ""]
    OUT.write_text("\n".join(out), encoding="utf-8")
    print(OUT.name, OUT.stat().st_size, "bytes; bands", changed[0], "to", changed[-1])
    if len(sys.argv) > 1:
        lut = image_palette.astype("uint8")
        Image.fromarray(np.concatenate([lut[f] for f in images], axis=1)).save(sys.argv[1])


if __name__ == "__main__":
    main()
