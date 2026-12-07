#!/usr/bin/env python3
"""VELMARA: The Ninth Sigil -- pilot for an 80s New Age space-magic series.

Everything is procedural and original: the hooded traveller, the nebulae,
the chrome monoliths, the star-manta, the sigil rings and the synth score
are all drawn/synthesised by this program (PIL + numpy + ffmpeg).
Output: video.mp4, 1080x1920, 56s, H.264 + AAC.
"""
import math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920            # output frame
CW, CH = 1180, 2080          # scene canvas (extra margin for slow pans)
FPS, DUR = 24, 56.0
BEAT = DUR / 8.0             # 8 beats of 7s; stills sample mid-beat
rng = np.random.default_rng(1986)

# 80s New Age palette
INDIGO = (16, 8, 44); VIOLET = (58, 16, 110); MAGENTA = (255, 43, 214)
CYAN = (0, 229, 255); GOLD = (255, 196, 64); PINK = (255, 110, 199)
TEAL = (0, 255, 204); WHITE = (255, 255, 255)

SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def vgrad(w, h, stops):
    """Vertical gradient image from [(pos0..1, (r,g,b)), ...]."""
    ys = np.linspace(0, 1, h)
    cols = np.zeros((h, 3), np.float32)
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        m = (ys >= p0) & (ys <= p1)
        t = ((ys[m] - p0) / max(p1 - p0, 1e-6))[:, None]
        cols[m] = np.array(c0) * (1 - t) + np.array(c1) * t
    cols[ys < stops[0][0]] = stops[0][1]; cols[ys > stops[-1][0]] = stops[-1][1]
    return Image.fromarray(np.repeat(cols[:, None, :], w, 1).astype(np.uint8))

def nebula(base, palette, blobs=26, seed=1, strength=0.42):
    """Additive soft nebula clouds over an RGB image."""
    r = np.random.default_rng(seed)
    small = np.zeros((90, 52, 3), np.float32)
    yy, xx = np.mgrid[0:90, 0:52]
    for _ in range(blobs):
        cx, cy = r.uniform(0, 52), r.uniform(0, 90)
        rad = r.uniform(7, 24); col = np.array(palette[r.integers(len(palette))], np.float32)
        g = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad ** 2))
        small += g[:, :, None] * col[None, None, :] * r.uniform(0.25, 0.8)
    cloud = Image.fromarray(np.clip(small, 0, 255).astype(np.uint8)).resize(
        base.size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(30))
    arr = np.asarray(base).astype(np.float32) + np.asarray(cloud).astype(np.float32) * strength
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

def stars(img, n=700, seed=2, bright=1.0):
    r = np.random.default_rng(seed); d = ImageDraw.Draw(img, "RGBA")
    for _ in range(n):
        x, y = r.uniform(0, img.width), r.uniform(0, img.height)
        s = r.choice([1, 1, 1, 2, 2, 3]); a = int(r.uniform(90, 255) * bright)
        tint = r.choice([(255, 255, 255), (180, 240, 255), (255, 220, 240), (255, 240, 200)])
        d.ellipse([x - s, y - s, x + s, y + s], fill=tuple(tint) + (a,))
        if s == 3:  # sparkle cross on the brightest
            d.line([x - 9, y, x + 9, y], fill=tuple(tint) + (110,), width=2)
            d.line([x, y - 9, x, y + 9], fill=tuple(tint) + (110,), width=2)
    return img

def glow_layer(size, draw_fn, blur=28):
    """RGBA layer: draw_fn(draw) paints shapes; returned blurred for additive glow."""
    lay = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(lay, "RGBA"))
    return lay.filter(ImageFilter.GaussianBlur(blur))

def sigil_ring(d, cx, cy, rad, color, width=6, runes=24, seed=7, alpha=255):
    """Invented rune ring: circles + glyph ticks (lines, dots, triangles)."""
    r = np.random.default_rng(seed)
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=color + (alpha,), width=width)
    d.ellipse([cx - rad * .86, cy - rad * .86, cx + rad * .86, cy + rad * .86],
              outline=color + (int(alpha * .8),), width=max(2, width - 2))
    for i in range(runes):
        a = 2 * math.pi * i / runes
        x0, y0 = cx + math.cos(a) * rad * .93, cy + math.sin(a) * rad * .93
        kind = r.integers(3)
        if kind == 0:
            x1, y1 = cx + math.cos(a) * rad * .80, cy + math.sin(a) * rad * .80
            d.line([x0, y0, x1, y1], fill=color + (alpha,), width=width - 1)
        elif kind == 1:
            d.ellipse([x0 - 7, y0 - 7, x0 + 7, y0 + 7], fill=color + (alpha,))
        else:
            px, py = -math.sin(a) * 13, math.cos(a) * 13
            d.polygon([(x0 + px, y0 + py), (x0 - px, y0 - py),
                       (cx + math.cos(a) * rad * .79, cy + math.sin(a) * rad * .79)],
                      fill=color + (alpha,))

def chrome_text(text, font_path, size, tracking=0):
    """80s chrome lettering: vertical metal gradient clipped to the glyphs."""
    font = ImageFont.truetype(font_path, size)
    widths = [font.getlength(c) + tracking for c in text]
    w, h = int(sum(widths)) + 8, int(size * 1.45)
    mask = Image.new("L", (w, h), 0); md = ImageDraw.Draw(mask)
    x = 4
    for c, cw in zip(text, widths):
        md.text((x, size * .18), c, font=font, fill=255); x += cw
    metal = vgrad(w, h, [(0.0, (240, 252, 255)), (0.32, (140, 220, 255)),
                         (0.48, (255, 255, 255)), (0.52, (30, 10, 70)),
                         (0.66, (255, 90, 220)), (0.85, (255, 190, 90)),
                         (1.0, (120, 40, 160))])
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(metal, (0, 0), mask)
    edge = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    edge.paste(Image.new("RGB", (w, h), (10, 0, 30)), (0, 0),
               mask.filter(ImageFilter.MaxFilter(7)))
    edge.alpha_composite(out)
    return edge

def traveller(height=1100, pose="staff", rim=True):
    """The hooded traveller: indigo cloak, magenta scarf, gold chest sigil,
    cyan eyes, staff with a glowing orb. Poses: staff / raised / wide / ride."""
    s = height / 1100.0; w = int(760 * s)
    img = Image.new("RGBA", (w, height), (0, 0, 0, 0))
    cx = w // 2
    def P(x, y): return (cx + x * s, y * s)
    # silhouette path (local coords, origin top-centre, 1100 tall)
    cloak = [P(-58, 118), P(-118, 210), P(-150, 420), P(-196, 760), P(-238, 1088),
             P(-120, 1062), P(-40, 1092), P(50, 1064), P(150, 1090), P(238, 1088),
             P(198, 740), P(152, 420), P(120, 210), P(60, 116), P(0, 74)]
    if rim:  # neon rim light: offset silhouettes behind
        for dx, col in [(-11, MAGENTA), (11, CYAN)]:
            lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(lay).polygon([(x + dx * s, y) for x, y in cloak], fill=col + (255,))
            img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(5 * s)))
    grad = vgrad(w, height, [(0, (52, 24, 104)), (0.45, (30, 14, 72)), (1, (8, 4, 30))])
    mask = Image.new("L", img.size, 0); ImageDraw.Draw(mask).polygon(cloak, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img, "RGBA")
    # cloak fold shading
    for fx, a in [(-120, 26), (-45, 18), (55, 22), (130, 30)]:
        d.line([P(fx * .55, 300), P(fx, 1075)], fill=(96, 48, 176, a), width=max(2, int(11 * s)))
    # hood + shadowed face + glowing eyes
    d.ellipse([P(-92, 60), P(92, 268)], fill=(38, 18, 86, 255))
    d.polygon([P(-92, 150), P(0, 30), P(92, 150), P(60, 96), P(-60, 96)], fill=(46, 22, 98, 255))
    d.ellipse([P(-62, 118), P(62, 262)], fill=(4, 2, 18, 255))
    for ex in (-30, 30):
        d.ellipse([P(ex - 13, 178), P(ex + 13, 192)], fill=CYAN + (255,))
    d.arc([P(-92, 60), P(92, 268)], 200, 340, fill=MAGENTA + (255,), width=max(2, int(7 * s)))
    d.arc([P(-92, 60), P(92, 268)], -20, 120, fill=CYAN + (255,), width=max(2, int(7 * s)))
    # magenta scarf streaming to the left (the memorable colour pop)
    scarf = [P(-40, 262), P(-210, 300), P(-330, 262), P(-268, 338), P(-352, 372),
             P(-200, 392), P(-60, 350)]
    d.polygon(scarf, fill=(214, 24, 150, 255))
    d.polygon([P(-40, 262), P(-210, 300), P(-268, 338), P(-60, 330)], fill=(255, 70, 200, 255))
    d.ellipse([P(-74, 252), P(74, 318)], fill=(190, 18, 132, 255))  # scarf wrap
    # gold chest sigil
    gx, gy = P(0, 452)
    d.ellipse([gx - 52 * s, gy - 52 * s, gx + 52 * s, gy + 52 * s],
              outline=GOLD + (255,), width=max(2, int(9 * s)))
    d.polygon([P(0, 408), P(40, 486), P(-40, 486)], outline=GOLD + (255,),
              width=max(2, int(8 * s)))
    d.ellipse([gx - 11 * s, gy - 11 * s, gx + 11 * s, gy + 11 * s], fill=GOLD + (255,))
    # gold sash
    d.polygon([P(-128, 640), P(128, 612), P(136, 660), P(-120, 688)], fill=(196, 138, 28, 255))
    # arms + staff per pose
    if pose in ("staff", "ride"):
        d.polygon([P(96, 380), P(196, 560), P(238, 640), P(168, 668), P(104, 520)],
                  fill=(34, 16, 78, 255))                       # right sleeve
        d.line([P(228, 300), P(258, 1050)], fill=(120, 82, 40, 255), width=max(2, int(17 * s)))
        ox, oy = P(224, 262)
    elif pose == "raised":
        d.polygon([P(96, 360), P(226, 190), P(272, 128), P(212, 96), P(120, 250)],
                  fill=(34, 16, 78, 255))
        d.line([P(258, 560), P(282, 60)], fill=(120, 82, 40, 255), width=max(2, int(17 * s)))
        ox, oy = P(284, 44)
    else:  # wide: both arms out, orb floating above head handled by caller
        d.polygon([P(-96, 380), P(-268, 268), P(-322, 216), P(-282, 160), P(-120, 280)],
                  fill=(34, 16, 78, 255))
        d.polygon([P(96, 380), P(268, 268), P(322, 216), P(282, 160), P(120, 280)],
                  fill=(34, 16, 78, 255))
        ox, oy = P(0, -40)
    if pose != "wide":
        for rad, a in [(64, 70), (40, 130), (24, 255)]:
            d.ellipse([ox - rad * s, oy - rad * s, ox + rad * s, oy + rad * s],
                      fill=(255, 214, 110, a) if rad > 24 else (255, 240, 200, 255))
        sigil_ring(d, ox, oy, 92 * s, GOLD, width=max(2, int(6 * s)), runes=12, seed=11)
    return img

def planet(cx, cy, rad, bands, ring=None, seed=3):
    """Banded planet sprite with terminator shading and optional ring."""
    size = int(rad * 2 * (2.6 if ring else 1.15))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0)); c = size // 2
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx, dy = (xx - c) / rad, (yy - c) / rad
    inside = dx ** 2 + dy ** 2 <= 1
    band = 0.5 + 0.5 * np.sin(dy * 9 + 1.6 * np.sin(dx * 2.2))
    cols = np.zeros((size, size, 3), np.float32)
    for i in range(len(bands) - 1):
        m = (band >= i / (len(bands) - 1)) & (band <= (i + 1) / (len(bands) - 1))
        t = (band[m] * (len(bands) - 1) - i)[:, None]
        cols[m] = np.array(bands[i]) * (1 - t) + np.array(bands[i + 1]) * t
    light = np.clip(0.25 + 0.95 * (-dx * .72 - dy * .45 + .35), 0.06, 1.25)
    cols *= light[:, :, None]
    arr = np.dstack([cols, np.where(inside, 255, 0)]).astype(np.uint8)
    img = Image.fromarray(arr, "RGBA")
    if ring:
        rd = ImageDraw.Draw(img, "RGBA")
        for k, (rr, col, wd) in enumerate(ring):
            rd.ellipse([c - rad * rr, c - rad * rr * .30, c + rad * rr, c + rad * rr * .30],
                       outline=col + (235 - k * 40,), width=int(wd))
        # redraw front half of planet over ring's back arc
        front = img.crop((c - int(rad), c, c + int(rad), c + int(rad)))
        img.paste(front, (c - int(rad), c), front)
    return img, (cx - c, cy - c)

def rock_ledge(w, h, top_y, seed=5, tint=(26, 14, 58)):
    """Floating-rock foreground silhouette with neon rim on its top edge."""
    r = np.random.default_rng(seed)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(img, "RGBA")
    pts = [(-60, top_y + 60)]
    x = -60
    while x < w + 60:
        x += r.uniform(90, 200); pts.append((x, top_y + r.uniform(-26, 26)))
    edge = pts[:]
    pts += [(w * .72, h * .99), (w * .52, h + 80), (w * .30, h * .97)]
    d.polygon(pts, fill=tint + (255,))
    d.line(edge, fill=CYAN + (255,), width=7)
    d.line([(x, y + 12) for x, y in edge], fill=MAGENTA + (160,), width=4)
    for _ in range(46):  # crystal glints on the rock
        gx, gy = r.uniform(0, w), r.uniform(top_y + 40, h - 60)
        d.polygon([(gx, gy - 16), (gx + 8, gy), (gx, gy + 16), (gx - 8, gy)],
                  fill=tuple(r.choice([CYAN, MAGENTA, GOLD])) + (200,))
    return img

def scene1_opening():
    base = vgrad(CW, CH, [(0, (6, 2, 30)), (0.55, (30, 8, 78)), (1, (58, 6, 66))])
    base = nebula(base, [(120, 30, 200), (255, 43, 214), (0, 120, 255)], seed=11)
    base = stars(base, 650, seed=12)
    d = ImageDraw.Draw(base, "RGBA")
    sigil_ring(d, CW // 2, 760, 430, GOLD, width=10, runes=28, seed=13)   # halo ring
    sigil_ring(d, CW // 2, 760, 500, MAGENTA, width=5, runes=36, seed=14, alpha=190)
    glow = glow_layer((CW, CH), lambda g: sigil_ring(g, CW // 2, 760, 430, GOLD, 16, 28, 13), 34)
    fg = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    trav = traveller(1280, "staff")
    fg.alpha_composite(trav, (CW // 2 - trav.width // 2, 330))
    title = chrome_text("VELMARA", SERIF, 168, tracking=6)
    fg.alpha_composite(title, (CW // 2 - title.width // 2, 1660))
    sub = chrome_text("THE NINTH SIGIL", SANS, 54, tracking=26)
    fg.alpha_composite(sub, (CW // 2 - sub.width // 2, 1905))
    return dict(base=base, fg=fg, glow=glow, pan=(0, -26), zoom=0.035)

def scene2_vista():
    base = vgrad(CW, CH, [(0, (3, 6, 36)), (0.6, (14, 20, 84)), (1, (46, 10, 84))])
    base = nebula(base, [(0, 200, 255), (255, 43, 214), (90, 40, 220)], seed=21)
    base = stars(base, 800, seed=22)
    pl, pos = planet(CW // 2 + 60, 720, 400,
                     [(255, 200, 140), (240, 110, 200), (140, 70, 220), (90, 60, 190),
                      (255, 170, 190)],
                     ring=[(1.55, CYAN, 26), (1.78, MAGENTA, 16), (1.98, GOLD, 9)])
    base.paste(pl, pos, pl)
    moon, mpos = planet(240, 300, 92, [(200, 240, 255), (120, 160, 255), (230, 200, 255)])
    base.paste(moon, mpos, moon)
    glow = glow_layer((CW, CH), lambda g: g.ellipse(
        [CW // 2 - 340, 380, CW // 2 + 460, 1060], fill=(255, 120, 220, 120)), 90)
    fg = rock_ledge(CW, CH, 1560, seed=23)
    trav = traveller(620, "staff")
    fg.alpha_composite(trav, (CW // 2 - 300, 1560 - 600))
    return dict(base=base, fg=fg, glow=glow, pan=(-30, 0), zoom=0.03)

def chrome_poly(img, pts, stops):
    mask = Image.new("L", img.size, 0); ImageDraw.Draw(mask).polygon(pts, fill=255)
    img.paste(vgrad(img.width, img.height, stops), (0, 0), mask)
    ImageDraw.Draw(img, "RGBA").line(pts + [pts[0]], fill=(255, 255, 255, 220), width=4)

def scene3_monoliths():
    base = vgrad(CW, CH, [(0, (8, 2, 34)), (0.52, (90, 14, 110)), (0.72, (255, 80, 160)),
                          (1, (20, 4, 50))])
    base = stars(base, 420, seed=31, bright=0.8)
    d = ImageDraw.Draw(base, "RGBA")
    # striped synth sun
    sun = vgrad(760, 760, [(0, (255, 236, 150)), (0.55, (255, 130, 90)),
                           (1, (255, 43, 160))]).convert("RGBA")
    sm = Image.new("L", (760, 760), 0); smd = ImageDraw.Draw(sm)
    smd.ellipse([0, 0, 760, 760], fill=255)
    for i, y in enumerate(range(440, 760, 46)):   # scanline cuts in lower half
        smd.rectangle([0, y, 760, y + 7 + i * 6], fill=0)
    sun.putalpha(sm)
    base.paste(sun, (CW // 2 - 380, 330), sun)
    chrome = [(0, (235, 250, 255)), (0.4, (120, 200, 255)), (0.55, (24, 8, 60)),
              (0.75, (255, 110, 220)), (1, (70, 20, 130))]
    chrome_poly(base, [(150, 1480), (430, 620), (700, 1480)], chrome)          # pyramid
    chrome_poly(base, [(760, 1480), (880, 760), (1000, 1480)], chrome)         # obelisk
    chrome_poly(base, [(30, 1480), (120, 980), (215, 1480)], chrome)           # shard
    sigil_ring(d, 430, 1010, 120, GOLD, width=8, runes=16, seed=33)            # pyramid sigil
    # perspective grid floor
    d.rectangle([0, 1480, CW, CH], fill=(12, 2, 40, 255))
    for i in range(-8, 9):
        d.line([CW // 2 + i * 46, 1480, CW // 2 + i * 260, CH], fill=MAGENTA + (255,), width=5)
    for i in range(9):
        y = 1480 + int((i / 8) ** 1.7 * (CH - 1480))
        d.line([0, y, CW, y], fill=CYAN + (255,), width=5)
    glow = glow_layer((CW, CH), lambda g: g.ellipse(
        [CW // 2 - 380, 330, CW // 2 + 380, 1090], fill=(255, 90, 180, 110)), 80)
    fg = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    trav = traveller(760, "staff")
    fg.alpha_composite(trav, (CW // 2 + 40, 1180))
    return dict(base=base, fg=fg, glow=glow, pan=(26, 0), zoom=0.03)

def scene4_ritual():
    base = vgrad(CW, CH, [(0, (3, 10, 40)), (0.6, (10, 28, 74)), (1, (30, 8, 64))])
    base = nebula(base, [(0, 229, 255), (0, 255, 204), (80, 60, 220)], seed=41)
    base = stars(base, 750, seed=42)
    d = ImageDraw.Draw(base, "RGBA")
    for rad, col, wd, rn in [(520, GOLD, 9, 32), (420, CYAN, 6, 24), (318, MAGENTA, 6, 20)]:
        sigil_ring(d, CW // 2, 880, rad, col, width=wd, runes=rn, seed=40 + rad)
    # light beam from raised orb to the sky
    beam = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); bd = ImageDraw.Draw(beam)
    bd.polygon([(CW // 2 + 214, 690), (CW // 2 + 272, 690), (CW // 2 + 400, -40),
                (CW // 2 + 90, -40)], fill=(255, 230, 160, 150))
    base.paste(beam.filter(ImageFilter.GaussianBlur(16)), (0, 0),
               beam.filter(ImageFilter.GaussianBlur(16)))
    glow = glow_layer((CW, CH), lambda g: sigil_ring(g, CW // 2, 880, 520, GOLD, 18, 32, 560), 36)
    fg = rock_ledge(CW, CH, 1620, seed=43, tint=(14, 22, 56))
    trav = traveller(1050, "raised")
    fg.alpha_composite(trav, (CW // 2 - trav.width // 2 - 30, 640))
    return dict(base=base, fg=fg, glow=glow, pan=(0, 30), zoom=0.04)

def scene5_manta():
    base = vgrad(CW, CH, [(0, (2, 16, 42)), (0.55, (4, 44, 78)), (1, (26, 8, 70))])
    base = nebula(base, [(0, 255, 204), (0, 180, 255), (150, 60, 230)], seed=51)
    base = stars(base, 650, seed=52)
    pl, pos = planet(930, 360, 210, [(150, 240, 255), (70, 150, 255), (170, 120, 255),
                                     (255, 210, 180)], ring=[(1.5, TEAL, 14), (1.72, GOLD, 8)])
    base.paste(pl, pos, pl)
    # the star-manta: vast winged creature with glowing constellation spots
    fg = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); d = ImageDraw.Draw(fg, "RGBA")
    body = [(-60, 1080), (180, 950), (470, 880), (740, 900), (1010, 800), (1260, 860),
            (1120, 1060), (880, 1200), (600, 1280), (320, 1300), (80, 1240)]
    d.polygon(body, fill=(12, 34, 84, 255))
    d.polygon([(80, 1240), (320, 1300), (600, 1280), (880, 1200), (760, 1330),
               (420, 1390), (160, 1340)], fill=(8, 20, 58, 255))   # belly shade
    d.line(body[:6], fill=TEAL + (255,), width=10)                   # wing rim light
    tail = [(420, 1360), (560, 1580), (520, 1820), (600, 2040)]
    d.line(tail, fill=(12, 34, 84, 255), width=20)                   # ribbon tail
    d.line(tail, fill=CYAN + (220,), width=5)
    r = np.random.default_rng(53)
    for _ in range(90):                                              # constellation spots
        x, y = r.uniform(60, 1120), r.uniform(920, 1280)
        s = r.uniform(3, 10)
        d.ellipse([x - s, y - s, x + s, y + s],
                  fill=tuple(r.choice([CYAN, TEAL, GOLD, WHITE])) + (235,))
    d.ellipse([880, 960, 940, 1020], fill=(255, 240, 200, 255))      # great eye
    d.ellipse([898, 978, 922, 1002], fill=(6, 10, 40, 255))
    trav = traveller(640, "ride")
    fg.alpha_composite(trav, (380, 262))
    glow = glow_layer((CW, CH), lambda g: g.ellipse([40, 860, 1180, 1360],
                                                     fill=(0, 255, 204, 80)), 70)
    return dict(base=base, fg=fg, glow=glow, pan=(-34, -14), zoom=0.03)

def scene6_portal():
    base = vgrad(CW, CH, [(0, (8, 3, 32)), (0.6, (36, 10, 80)), (1, (64, 10, 66))])
    base = nebula(base, [(255, 43, 214), (120, 40, 230), (0, 160, 255)], seed=61)
    base = stars(base, 700, seed=62)
    d = ImageDraw.Draw(base, "RGBA")
    cx, cy = CW // 2, 800
    for rad, col in [(560, (255, 110, 199)), (500, (255, 170, 90)), (440, (255, 230, 160))]:
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col + (255,), width=26)
    iris = nebula(vgrad(880, 880, [(0, (6, 22, 84)), (0.6, (34, 12, 96)),
                                   (1, (88, 18, 104))]),
                  [(0, 229, 255), (255, 196, 64), (255, 43, 214)], seed=63, strength=0.34)
    m = Image.new("L", (880, 880), 0); ImageDraw.Draw(m).ellipse([0, 0, 880, 880], fill=255)
    base.paste(iris, (cx - 440, cy - 440), m)
    d.ellipse([cx - 150, cy - 150, cx + 150, cy + 150], fill=(4, 2, 20, 255))  # pupil void
    sigil_ring(d, cx, cy, 196, GOLD, width=9, runes=20, seed=64)
    for i in range(16):  # light rays
        a = 2 * math.pi * i / 16 + .2
        d.line([cx + math.cos(a) * 590, cy + math.sin(a) * 590,
                cx + math.cos(a) * 760, cy + math.sin(a) * 760],
               fill=(255, 220, 170, 170), width=10)
    glow = glow_layer((CW, CH), lambda g: g.ellipse(
        [cx - 560, cy - 560, cx + 560, cy + 560], fill=(255, 150, 220, 120)), 70)
    fg = rock_ledge(CW, CH, 1700, seed=65)
    trav = traveller(560, "staff")
    fg.alpha_composite(trav, (CW // 2 - trav.width // 2, 1700 - 545))
    return dict(base=base, fg=fg, glow=glow, pan=(0, -20), zoom=0.045)

def scene7_climax():
    base = vgrad(CW, CH, [(0, (16, 3, 46)), (0.5, (72, 10, 92)), (1, (150, 30, 84))])
    base = nebula(base, [(255, 196, 64), (255, 43, 214), (255, 120, 90)], seed=71)
    base = stars(base, 500, seed=72)
    d = ImageDraw.Draw(base, "RGBA"); cx, cy = CW // 2, 860
    r = np.random.default_rng(73)
    for i in range(42):  # radial light shards
        a = 2 * math.pi * i / 42 + r.uniform(-.04, .04)
        ln = r.uniform(480, 900); wd = r.uniform(10, 34)
        px, py = -math.sin(a) * wd, math.cos(a) * wd
        col = tuple(r.choice([GOLD, (255, 240, 200), PINK, CYAN]))
        d.polygon([(cx + px, cy + py), (cx - px, cy - py),
                   (cx + math.cos(a) * ln, cy + math.sin(a) * ln)], fill=col + (215,))
    sigil_ring(d, cx, cy, 470, GOLD, width=12, runes=36, seed=74)
    sigil_ring(d, cx, cy, 560, WHITE, width=6, runes=44, seed=75, alpha=220)
    chrome = [(0, (240, 252, 255)), (0.45, (140, 220, 255)), (0.55, (30, 10, 70)),
              (0.8, (255, 110, 220)), (1, (255, 190, 90))]
    for pts in [[(90, 1560), (210, 1120), (330, 1560)], [(880, 1560), (990, 1180), (1100, 1560)]]:
        chrome_poly(base, pts, chrome)
    glow = glow_layer((CW, CH), lambda g: g.ellipse(
        [cx - 520, cy - 520, cx + 520, cy + 520], fill=(255, 210, 120, 150)), 80)
    fg = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    trav = traveller(1120, "wide")
    fg.alpha_composite(trav, (CW // 2 - trav.width // 2, 420))
    orb = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); od = ImageDraw.Draw(orb, "RGBA")
    for rad, a in [(120, 80), (74, 150), (44, 255)]:
        od.ellipse([cx - rad, 300 - rad, cx + rad, 300 + rad],
                   fill=(255, 226, 150, a) if rad > 44 else (255, 248, 220, 255))
    sigil_ring(od, cx, 300, 150, GOLD, width=8, runes=16, seed=76)
    fg.alpha_composite(orb)
    return dict(base=base, fg=fg, glow=glow, pan=(0, 0), zoom=0.05)

def scene8_finale():
    base = vgrad(CW, CH, [(0, (5, 4, 34)), (0.55, (28, 10, 76)), (1, (54, 10, 70))])
    base = nebula(base, [(120, 30, 200), (255, 43, 214), (0, 140, 255)], seed=81)
    base = stars(base, 850, seed=82)
    pl, pos = planet(880, 420, 250, [(255, 200, 140), (240, 110, 200), (140, 70, 220),
                                     (90, 90, 220)], ring=[(1.55, CYAN, 18), (1.8, GOLD, 10)])
    base.paste(pl, pos, pl)
    d = ImageDraw.Draw(base, "RGBA")
    sigil_ring(d, 300, 380, 168, GOLD, width=8, runes=20, seed=83)   # sigil moon
    d.ellipse([300 - 120, 380 - 120, 300 + 120, 380 + 120], fill=(240, 226, 255, 255))
    d.ellipse([252, 300, 470, 500], fill=(40, 14, 96, 160))          # crescent shade
    glow = glow_layer((CW, CH), lambda g: sigil_ring(g, 300, 380, 168, GOLD, 14, 20, 83), 30)
    fg = rock_ledge(CW, CH, 1580, seed=84)
    trav = traveller(840, "staff")
    fg.alpha_composite(trav, (CW // 2 - trav.width // 2, 1580 - 822))
    title = chrome_text("VELMARA", SERIF, 118, tracking=8)
    fg.alpha_composite(title, (CW // 2 - title.width // 2, 1726))
    sub = chrome_text("THE PILOT", SANS, 44, tracking=30)
    fg.alpha_composite(sub, (CW // 2 - sub.width // 2, 1908))
    return dict(base=base, fg=fg, glow=glow, pan=(0, -18), zoom=0.03)

SCENES = [scene1_opening, scene2_vista, scene3_monoliths, scene4_ritual,
          scene5_manta, scene6_portal, scene7_climax, scene8_finale]

def synth_audio(path):
    """Original synth score: detuned pad chords, bell arpeggio, climax swell."""
    sr = 44100; n = int(sr * DUR); t = np.arange(n) / sr
    out = np.zeros((n, 2), np.float32)
    chords = [[110.0, 164.81, 261.63, 329.63],    # Am add9-ish
              [87.31, 174.61, 220.0, 349.23],     # F
              [130.81, 196.0, 261.63, 392.0],     # C
              [98.0, 196.0, 246.94, 293.66]]      # G
    for bar in range(8):                          # one chord per beat
        seg = slice(int(bar * BEAT * sr), int((bar + 1) * BEAT * sr))
        tt = t[seg] - bar * BEAT
        env = np.minimum(tt / 1.6, 1) * np.minimum((BEAT - tt) / 1.6, 1)
        for f in chords[bar % 4]:
            for det, ch in [(-4, 0), (4, 1)]:     # detuned stereo pair
                ph = 2 * np.pi * f * 2 ** (det / 1200) * tt
                wave = np.sin(ph) + .38 * np.sin(2 * ph) + .14 * np.sin(3 * ph)
                out[seg, ch] += (wave * env * .085).astype(np.float32)
        root = chords[bar % 4][0] / 2             # sub root
        out[seg] += (np.sin(2 * np.pi * root * tt) * env * .16)[:, None]
    scale = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    r = np.random.default_rng(99)                  # slow bell arpeggio
    for k in range(64):
        start = int((k * DUR / 64 + r.uniform(0, .2)) * sr)
        f = scale[r.integers(len(scale))]; ln = int(1.8 * sr)
        tt = np.arange(min(ln, n - start)) / sr
        bell = (np.sin(2 * np.pi * f * tt) + .5 * np.sin(2 * np.pi * f * 2.76 * tt)) \
            * np.exp(-tt * 2.6) * .12
        pan = r.uniform(.25, .75)
        out[start:start + len(tt), 0] += bell * (1 - pan)
        out[start:start + len(tt), 1] += bell * pan
    swell = np.exp(-((t - 45.5) ** 2) / 18)       # climax noise swell (beat 7)
    noise = np.convolve(r.normal(0, 1, n), np.ones(240) / 240, "same")
    out += (noise * swell * .22)[:, None]
    fade = np.minimum(t / 2.0, 1) * np.minimum((DUR - t) / 3.0, 1)
    out *= fade[:, None]
    out = np.clip(out / max(np.abs(out).max(), 1e-6) * .82, -1, 1)
    import wave
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((out * 32767).astype(np.int16).tobytes())

# ---- frame rendering -------------------------------------------------------
_vig = None
def vignette():
    global _vig
    if _vig is None:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = ((xx - W / 2) / (W * .72)) ** 2 + ((yy - H / 2) / (H * .62)) ** 2
        _vig = np.clip(1.06 - .42 * d, .55, 1.0)[:, :, None].astype(np.float32)
    return _vig

_grain = None
def grain(frame_idx):
    global _grain
    if _grain is None:
        _grain = rng.normal(0, 5.5, (H, W, 1)).astype(np.float32)
    return np.roll(_grain, (frame_idx * 137) % H, axis=0)

_particles = None
def particles(t):
    """Drifting gold/cyan motes, drawn as additive splats."""
    global _particles
    if _particles is None:
        r = np.random.default_rng(7)
        _particles = (r.uniform(0, W, 130), r.uniform(0, H, 130),
                      r.uniform(6, 26, 130), r.uniform(0, 6.28, 130),
                      r.integers(0, 3, 130))
    x0, y0, sp, ph, ci = _particles
    x = (x0 + np.sin(t * .5 + ph) * 26) % W
    y = (y0 - t * sp) % H
    lay = np.zeros((H, W, 3), np.float32)
    cols = np.array([GOLD, CYAN, PINK], np.float32)
    xi, yi = x.astype(int), y.astype(int)
    for dx, dy, a in [(0, 0, .9), (1, 0, .4), (-1, 0, .4), (0, 1, .4), (0, -1, .4),
                      (2, 0, .18), (-2, 0, .18), (0, 2, .18), (0, -2, .18)]:
        lay[(yi + dy) % H, (xi + dx) % W] += cols[ci] * a
    return lay

def render_frame(scene, local_t, frame_idx):
    """Composite one 1080x1920 frame: pan/zoom base, parallax fg, pulsing glow."""
    p = local_t / BEAT
    ease = p * p * (3 - 2 * p)
    zoom = 1.0 + scene["zoom"] * ease
    cw, ch = int(W / zoom), int(H / zoom)
    panx, pany = scene["pan"]
    ox = int((CW - cw) / 2 + panx * (ease - .5))
    oy = int((CH - ch) / 2 + pany * (ease - .5))
    ox = min(max(ox, 0), CW - cw); oy = min(max(oy, 0), CH - ch)
    base = scene["base"].crop((ox, oy, ox + cw, oy + ch)).resize((W, H), Image.BILINEAR)
    frame = np.asarray(base).astype(np.float32)
    if scene["fg"] is not None:  # foreground drifts against the pan (parallax)
        fx = min(max(int((CW - cw) / 2 - panx * .55 * (ease - .5)), 0), CW - cw)
        fy = min(max(int((CH - ch) / 2 - pany * .55 * (ease - .5)), 0), CH - ch)
        fg = scene["fg"].crop((fx, fy, fx + cw, fy + ch)).resize((W, H), Image.BILINEAR)
        fga = np.asarray(fg).astype(np.float32)
        a = fga[:, :, 3:4] / 255.0
        frame = frame * (1 - a) + fga[:, :, :3] * a
    if scene["glow"] is not None:
        gl = scene["glow"].crop((ox, oy, ox + cw, oy + ch)).resize((W, H), Image.BILINEAR)
        pulse = .55 + .45 * math.sin(local_t * 1.7)
        gla = np.asarray(gl).astype(np.float32)
        frame += gla[:, :, :3] * (gla[:, :, 3:4] / 255.0) * pulse * 0.85
    frame += particles(frame_idx / FPS)
    frame = frame * vignette() + grain(frame_idx)
    return np.clip(frame, 0, 255).astype(np.uint8)

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    audio = os.path.join(here, "_score.wav")
    print("synthesising score...", flush=True); synth_audio(audio)
    scenes = []
    for fn in SCENES:
        print("painting", fn.__name__, flush=True); scenes.append(fn())
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", audio,
           "-vf", "hqdn3d=1.5:1.5:6:6",  # tame the film grain so x264 stays small
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "25", "-preset", "slow",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
           os.path.join(here, "video.mp4")]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = int(DUR * FPS); fade = int(0.6 * FPS)
    for i in range(total):
        t = i / FPS; beat = min(int(t // BEAT), 7); local = t - beat * BEAT
        frame = render_frame(scenes[beat], local, i).astype(np.float32)
        if beat < 7 and local > BEAT - 0.6:      # crossfade into next beat
            nxt = render_frame(scenes[beat + 1], local - (BEAT - 0.6), i).astype(np.float32)
            a = (local - (BEAT - 0.6)) / 0.6
            frame = frame * (1 - a) + nxt * a
        proc.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
        if i % 168 == 0:
            print(f"frame {i}/{total}", flush=True)
    proc.stdin.close(); proc.wait()
    os.remove(audio)
    print("done:", os.path.join(here, "video.mp4"))

if __name__ == "__main__":
    main()
