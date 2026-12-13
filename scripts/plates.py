"""Shared framing math for the storyboard and the movie. Coordinates from top left."""
from functools import lru_cache
from pathlib import Path
import os
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from scipy.interpolate import PchipInterpolator


def read(path):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if 'A' in im.getbands() or 'transparency' in im.info:
            rgba = im.convert('RGBA')
            if rgba.getchannel('A').getextrema()[0] < 255:
                raise ValueError(f'Flatten transparent plate onto its intended background: {path}')
        return cv.cvtColor(np.asarray(im.convert('RGB')), cv.COLOR_RGB2BGR)


def fitted_distance(y, extent, available, ratio, knee):
    # Preserve scene scale at the rim. Roll off smoothly at sky/foreground limits.
    direct = y*ratio
    lock = available*knee
    excess = np.maximum(0., direct-lock)
    # Fit the furthest requested sample exactly at the source border when needed.
    # This approaches identity continuously as the required compression vanishes.
    factor = np.maximum(0., 1./(available-lock) - 1./np.maximum(.01, extent*ratio-lock))
    return np.minimum(direct, lock) + excess/(1.+excess*factor)


def registered(g, frame, shot):
    sw, sh = frame.shape[1], frame.shape[0]
    w, h = g.size
    if min(sw, sh) < 16:
        raise ValueError('Plate is too small')
    x = np.arange(w, dtype='f')[None, :] + .5 - w*.5
    y = np.arange(h, dtype='f')[:, None] + .5
    cover = min(1., (w/h)/(sw/sh))
    width = float(shot.get('width', cover))
    center = float(shot.get('center', .5))
    if not (0 < width <= 1 and width*.5-1e-7 <= center <= 1-width*.5+1e-7):
        raise ValueError('Frame extends past source. Adjust width or center.')
    scale = sw*width/w
    sx = sw*center+x*scale
    edge = shot.get('edge')
    if edge is None:
        if width > cover+1e-6:
            raise ValueError('Wide crop needs a measured edge, or a taller source.')
        sy = sh*.5 + (y-h*.5)*scale
    else:
        ys = np.asarray(edge, dtype='f')
        if (ys.ndim != 1 or not 3 <= len(ys) <= 1025
                or not np.all((ys > .01) & (ys < .99))):
            raise ValueError('edge must have 3–1025 evenly spaced y fractions between .01 and .99')
        trace = PchipInterpolator(np.linspace(0, 1, len(ys)), ys)(sx/sw).astype('f')*sh
        arc = g.arc(x)
        knee = float(shot.get('knee', .55))
        if not 0. <= knee <= .93:
            raise ValueError('knee must be in [0,.93]')
        # Fit exactly to the original if bounds permit. No repeated or mirrored borders.
        sy = trace - fitted_distance(np.maximum(0., arc-y), arc, trace, scale, knee)
        sy += fitted_distance(np.maximum(0., y-arc), h-arc, sh-trace, scale, knee)
    return cv.remap(frame, np.broadcast_to(sx-.5, (h,w)).copy(),
                    np.broadcast_to(sy-.5, (h,w)).copy(),
                    cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE)


def font_file(root, override, text):
    if override:
        return str(root / override)
    windows = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    system = Path('/System/Library/Fonts')
    linux = Path('/usr/share/fonts')
    options = [windows/'NotoSerifSC-VF.ttf', windows/'simsun.ttc', windows/'msyh.ttc',
               system/'Supplemental/Songti.ttc', system/'PingFang.ttc',
               linux/'opentype/noto/NotoSerifCJK-Regular.ttc',
               linux/'opentype/noto/NotoSansCJK-Regular.ttc',
               linux/'truetype/wqy/wqy-zenhei.ttc']
    if text.isascii():
        options[:0] = [windows/'georgia.ttf', system/'Supplemental/Georgia.ttf',
                       linux/'truetype/dejavu/DejaVuSerif.ttf']
    for path in options:
        if path.is_file():
            return str(path)
    if text.isascii():
        return 'DejaVuSans.ttf'
    raise ValueError('Set plan.font to a readable font file supporting the caption language.')


def typeset(g, root, font, shot, picture):
    title = shot.get('title', '').strip()
    if not title:
        return None
    sub = shot.get('subtitle', '').strip()
    if '\n' in title+sub or len(title+sub) > 160:
        raise ValueError('Use a short title and an optional single-line subtitle.')
    face = font_file(root, font, title+sub)
    w, h = g.size
    x, y = shot.get('caption', [.47, .245] if g.vertical else [.5, .24])
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError('caption is a normalized [x,y] pair')
    bounds = (.075, .13, .81, .735) if g.vertical else (.055, .065, .945, .935)
    x0, y0, x1, y1 = [round(v*n) for v,n in zip(bounds,(w,h,w,h))]
    scale = 2
    size = float(shot.get('size', 92 if g.vertical else 78))
    if not 24 <= size <= 240:
        raise ValueError('size must be in [24,240] design pixels')
    pt = max(6, round(size*g.scale*scale))

    def layout(pt):
        lines = []
        for text, n in ((title, pt), (sub, round(pt*.53))):
            if not text:
                continue
            f = ImageFont.truetype(face, n)
            if face.endswith('NotoSerifSC-VF.ttf'):
                f.set_variation_by_axes([600])
            left, top, right, bottom = f.getbbox(text)
            lines.append((text, f, left, top, right-left, bottom-top))
        return lines

    lines = layout(pt)
    limit = (x1-x0)*scale
    width = max(a[4] for a in lines)
    if width > limit:
        pt = int(pt*limit/width)-1
        if pt < 24*g.scale*scale:
            raise ValueError(f'Shorten the title: {title}')
        lines = layout(pt)
    gap = round(pt*.35) if sub else 0
    mw = max(a[4] for a in lines)
    mh = sum(a[5] for a in lines)+gap
    pad = max(3, round(12*g.scale))
    mask = Image.new('L', (mw+2*pad*scale, mh+2*pad*scale))
    draw = ImageDraw.Draw(mask)
    baseline = pad*scale
    for text, f, left, top, fw, fh in lines:
        draw.text(((mask.width-fw)//2-left, baseline-top), text, font=f, fill=255)
        baseline += fh+gap
    mask = mask.resize((mask.width//scale, mask.height//scale), Image.Resampling.LANCZOS)
    x = int(np.clip(round(x*w)-mask.width//2, x0-pad, x1+pad-mask.width))
    y = int(np.clip(round(y*h)-mask.height//2, y0-pad, y1+pad-mask.height))
    box = np.s_[y:y+mask.height, x:x+mask.width]
    ink = shot.get('ink','auto')
    if ink not in ('auto', 'light', 'dark'):
        raise ValueError('ink must be auto, light or dark')
    white = ink=='light' or (ink=='auto' and cv.cvtColor(picture[box], cv.COLOR_BGR2GRAY).mean()<146)
    color = np.array([233,245,252] if white else [23,23,19], dtype='f')
    a = np.asarray(mask, dtype='f') / 255.
    shadow = cv.GaussianBlur(a, (0,0), max(1., 4*g.scale))
    return box, a[:,:,None], shadow[:,:,None], color, white


def label(frame, matte, alpha):
    if matte is not None and alpha > .001:
        box, a, shadow, color, white = matte
        roi = frame[box]
        bg = roi*(1.-.76*shadow) if white else roi+(255-roi)*.64*shadow
        roi[:] = np.clip(roi*(1-alpha)+alpha*(bg*(1-a)+color*a), 0, 255)
    return frame


class Plates:
    def __init__(self, gate, root, plan):
        self.g, self.root, self.plan = gate, root, plan
        mode = 'portrait' if gate.vertical else 'landscape'
        self.shots = [{**s, **s.get(mode, {})} for s in plan['shots']]

    @lru_cache(maxsize=3)
    def get(self, i):
        s = self.shots[i]
        try:
            f = registered(self.g, read(self.root/s['source']), s)
            return f, typeset(self.g, self.root, self.plan.get('font'), s, f)
        except Exception as e:
            raise ValueError(f'Shot {i+1:02d}: {e}') from e
