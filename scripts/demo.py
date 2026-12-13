"""Draw the four Vela travel prints and a matching plan. Run score.py separately."""

import argparse
import json
from math import cos, pi, sin
from pathlib import Path
from random import Random

import numpy as np
from PIL import Image, ImageColor, ImageDraw

CREAM, GOLD, RED = "#FFF1C9", "#FFB443", "#EC482F"
BLUE, NAVY, SEA = "#204491", "#102848", "#138B92"


class Print:
    """Draw in a 960-unit strip where y=0 is the horizon, then bend the strip."""

    def __init__(self, seed, crest, sag, sky, haze):
        self.seed = seed
        self.rng = Random(seed)
        self.crest, self.sag = crest, sag
        gradient = np.linspace(ImageColor.getrgb(sky), ImageColor.getrgb(haze), 400)
        paper = Image.fromarray(gradient.astype("uint8")[:, None])
        self.image = Image.new("RGB", (3840, 2880), haze)
        self.image.paste(paper.resize((3840, 1600)))
        self.draw = ImageDraw.Draw(self.image)

    @staticmethod
    def point(x, y):
        return round(4 * x), round(4 * (400 + y))

    def shape(self, color, points, width=0):
        path = [self.point(x, y) for x, y in points]
        if width:
            self.draw.line(path, color, round(4 * width), joint="curve")
        else:
            self.draw.polygon(path, color)

    def box(self, color, x, y, w, h):
        self.draw.rectangle([self.point(x, y), self.point(x+w, y+h)], color)

    def oval(self, color, x, y, a, b=None):
        b = b or a
        self.draw.ellipse([self.point(x-a, y-b), self.point(x+a, y+b)], color)

    def band(self, color, y, height):
        self.box(color, 0, y, 960, height)

    def edge(self, t):
        return self.crest + self.sag * (2*t-1)**2

    def save(self, path):
        # Sample the bow densely for the print and every eighth point for the guide.
        edges = [self.edge(i / 128) for i in range(129)]
        mesh = []
        for i in range(128):
            a, b = i * 30, (i+1) * 30
            u, v = (400-edges[i])*4, (400-edges[i+1])*4
            mesh.append(((a, 0, b, 2160), (a, u, a, u+2160, b, v+2160, b, v)))
        bent = self.image.transform((3840, 2160), Image.Transform.MESH, mesh,
                                    resample=Image.Resampling.BILINEAR)
        rgb = bent.resize((1920, 1080), Image.Resampling.LANCZOS)
        grain = np.random.default_rng(self.seed).normal(0, 4, (1080, 1920, 1))
        values = np.asarray(rgb) + grain.astype(np.int16)
        Image.fromarray(values.clip(0, 255).astype("uint8")).save(path, compress_level=2)
        return [round(y / 540, 7) for y in edges[::8]]


def coast(p, colors):
    for index, color in enumerate(colors):
        hills = [(x, -38 + 22*index + 18*sin(x/57+index) + 10*sin(x/24)
                  + p.rng.uniform(-5, 5)) for x in range(0, 961, 8)]
        p.shape(color, [(0, 150), *hills, (960, 150)])
    for x, y, s in [(717, -130, 9), (737, -119, 6), (755, -129, 4), (105, -174, 5)]:
        p.shape(NAVY, [(x+s*u, y+s*v) for u, v in
                       [(-1, -.4), (-.4, -.3), (0, 0), (.5, -.5), (1, -.6)]], 1.3)


def porcelain(p):
    # Cobalt glaze, a gilded lip, and hand-painted citrus sprays.
    p.oval(GOLD, 740, -62, 90)
    for x, y, w in [(91, -120, 127), (165, -129, 83), (785, -94, 98), (855, -87, 120)]:
        p.oval("#FF9157", x, y, w, 2)
    p.band(BLUE, 0, 320)
    for y, h, color in [(0, 6, NAVY), (6, 6, GOLD), (12, 5, CREAM), (18, 16, NAVY),
                        (35, 3, GOLD), (43, 202, CREAM), (253, 5, GOLD)]:
        p.band(color, y, h)
    for x in range(0, 961, 14):
        p.oval(GOLD, x, 26, 2 if x % 42 else 4)
        p.oval(CREAM, x, 269, 3)
    for n, x in enumerate(range(-10, 1040, 140)):
        y = 151 + 15 * (-1)**n
        for a in (-2.65, -1.9, -.62, .55, 2.41):
            length = p.rng.uniform(45, 56) if a == -1.9 else p.rng.uniform(55, 72)
            leaf = []
            for j in range(41):
                t = j*pi / 20
                u, v = 34 + length*(1-cos(t))/2, 14*sin(t)
                leaf.append((x+u*cos(a)-v*sin(a), y+u*sin(a)+v*cos(a)))
            p.shape(SEA if a == -.62 else BLUE, leaf)
            p.shape(CREAM, [(x, y), (x+(24+length)*cos(a), y+(24+length)*sin(a))], 1)
        p.oval(RED, x, y, 46, 43)
        p.oval("#FF821E", x-5, y-4, 40)
        p.shape(NAVY, [(x-4, y-33), (x+5, y-54), (x+15, y-59)], 4)
        for j in range(20):
            p.oval(GOLD, x+p.rng.uniform(-30, -6), y+p.rng.uniform(-20, 9), 1.5)
        for angle in range(6):
            p.oval(GOLD, x+65+7*cos(angle*pi/3), 144+7*sin(angle*pi/3), 5)
        p.oval(RED, x+65, 144, 4)


def viaduct(p):
    coast(p, ["#83C2BE", "#509798", "#266879"])
    p.band(SEA, 52, 268)
    for _ in range(370):
        p.box("#70C9B7", p.rng.randrange(960), p.rng.randrange(55, 300), p.rng.randrange(3, 38), 1)
    # Radial masonry above a row of open spans.
    for x in range(60, 1021, 120):
        def stone(t, r):
            return x-r*cos(t), 88-r*sin(t)
        span = [stone(j*pi/26, 37) for j in range(27)]
        p.shape("#E47241", [(x-60, 0), (x-60, 88), *span, (x+60, 88), (x+60, 0)])
        p.box("#A03832", x-72, 88, 35, 232)
        p.box("#F29557", x-72, 88, 24, 232)
        for j in range(13):
            a, b = j*pi/13, (j+1)*pi/13
            color = p.rng.choice(["#FAAF69", "#FA9452", "#FFD389"])
            p.shape("#A03832", [stone(a, 37), stone(a, 48), stone(b, 48), stone(b, 37)])
            p.shape(color, [stone(a, 48), stone(a, 59), stone(b, 59), stone(b, 48)])
        p.box(GOLD, x-74, 88, 39, 5)
    p.band("#F09557", 0, 21)
    p.band(NAVY, 0, 6)
    p.band(CREAM, 6, 4)
    for x in range(0, 960, 10):
        p.box(NAVY, x, -9, 1, 10)
    p.band(NAVY, -9, 1)
    for x in (387, 487, 587):
        p.box(NAVY, x-2, -8, 100, 8)
        p.box(RED, x, -31, 97, 26)
        p.box(CREAM, x, -29, 97, 15)
        for j in range(8):
            p.box(NAVY, x+3+12*j, -27, 9, 10)
        p.box(NAVY, x+5, -34, 83, 3)
    for x in (123, 227, 302, 790, 893):
        p.box(NAVY, x, -41, 2, 42)
        p.oval(CREAM, x+1, -42, 4)


def salt(p):
    p.oval(CREAM, 275, -74, 57)
    coast(p, ["#CA6864", "#8D4056"])
    p.band(NAVY, 0, 320)
    for y, h, count in [(4, 15, 23), (23, 22, 16), (50, 35, 12),
                        (91, 55, 9), (154, 78, 7), (243, 99, 5)]:
        w = 1050 / count
        ends = [i*w+p.rng.uniform(-w*.21, w*.21) for i in range(-1, count+1)]
        for a, b in zip(ends, ends[1:]):
            hue = p.rng.choice([SEA, "#89D1C6", "#FF885D", GOLD, "#F9C799", "#4888A4"])
            d = (a-480)*h/480
            p.shape(hue, [(a, y), (b-5, y), (b+d-5, y+h), (a+d, y+h)])
            p.box(CREAM, a, y, (b-a)*.72, 1.6)
    # A windmill and salt sheds.
    for x in [315, 356, 426, 730, 791]:
        p.box(CREAM, x, -16, 30, 16)
        p.shape(NAVY, [(x-4, -16), (x+15, -27), (x+34, -16)])
        p.box(NAVY, x+6, -11, 8, 11)
    x = 607
    p.shape(CREAM, [(x-24, 0), (x-15, -72), (x+15, -72), (x+24, 0)])
    p.shape(NAVY, [(x-21, -72), (x, -97), (x+21, -72)])
    p.box(RED, x-6, -17, 12, 17)
    for j in range(4):
        a = pi*(j/2+.12)
        p.shape(NAVY, [(x+u*cos(a)-v*sin(a), -74+u*sin(a)+v*cos(a))
                       for u, v in [(0, 0), (70, 0), (70, 11), (15, 5), (15, 2), (0, 2)]])
    p.oval(RED, x, -74, 5)


def harbour(p):
    for _ in range(230):
        x, y = p.rng.randrange(960), p.rng.randrange(-360, -80)
        p.oval(CREAM, x, y, p.rng.uniform(.3, 1))
    p.oval(CREAM, 690, -169, 28)
    p.oval("#153764", 700, -177, 26)
    p.band("#0D3458", 0, 320)
    for layer in range(2):
        for x in range(0, 960, 30):
            h = p.rng.randint(22, 65) + 25*(1-layer)
            color = p.rng.choice([NAVY, "#174777", "#225793"]) if layer else "#33749C"
            p.box(color, x, -h, 31, h)
            p.shape(color, [(x, -h), (x+15, -h-13), (x+30, -h)])
            for y in range(-h+6, -7, 10):
                for u in (5, 13, 21):
                    if p.rng.random() < .6:
                        p.box(p.rng.choice([GOLD, CREAM, RED]), x+u, y, 4, 6)
            for _ in range(18):
                y = p.rng.random()**2*270
                p.box(p.rng.choice([SEA, BLUE, "#397494", GOLD]), x+p.rng.uniform(-15, 15),
                      y+3, p.rng.uniform(3, 21), p.rng.uniform(.5, 2))
    p.band(GOLD, 0, 4)
    for x, y, s in [(170, 76, .5), (385, 109, .93), (630, 53, .37), (755, 178, 1.18)]:
        for color, points in [(CREAM, [(0, -140), (-62, -12), (0, -12)]),
                              (RED, [(6, -110), (41, -12), (6, -12)]),
                              (NAVY, [(-80, -8), (58, -8), (44, 9), (-63, 9)])]:
            p.shape(color, [(x+u*s, y+v*s) for u, v in points])
        p.box(NAVY, x, y-145*s, 2, 140*s)
        p.oval(CREAM, x+1, y-145*s, 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    dest = parser.parse_args().dest
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        parser.error("Choose an empty directory for the demo")
    (dest / "plates").mkdir(parents=True, exist_ok=True)
    scenes = [
        (porcelain, "First Fire", "Porcelain", 236, 103, "#D12536", "#FF7941", "light", .62),
        (viaduct, "High Line", "The viaduct", 281, 58, "#5EB9DC", "#FFF1C9", "dark", .56),
        (salt, "Sun Salt", "Tidal flats", 251, 81, "#E84354", "#FFB459", "dark", .47),
        (harbour, "Afterglow", "Vela harbour", 277, 69, "#0A153D", "#205F96", "light", .595),
    ]
    shots = []
    for i, (draw, title, sub, crest, sag, sky, haze, ink, center) in enumerate(scenes, 1):
        plate = Print(i, crest, sag, sky, haze)
        draw(plate)
        source = f"plates/{i:02}.png"
        caption_y = .16 if draw is salt else .21  # Leave clearance for the mill sails.
        width = {salt: .531, harbour: .59}.get(draw, .48)
        shots.append(dict(source=source, duration=1.5, edge=plate.save(dest / source),
                          title=title, subtitle=sub, ink=ink, caption=[.5, .21],
                          portrait=dict(center=center, width=width, caption=[.5, caption_y])))
    plan = dict(aspect="16:9", fps=48, direction="right", audio="score.wav", shots=shots)
    path = dest / "plan.json"
    path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
