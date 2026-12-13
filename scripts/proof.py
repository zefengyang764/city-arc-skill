"""Clean exposure references, full-bleed overview, guide overlay, native seam crops."""
from pathlib import Path
import cv2 as cv
import numpy as np
from plates import label


def save(path, pixels):
    ok, data = cv.imencode('.jpg', pixels, [cv.IMWRITE_JPEG_QUALITY,98])
    if not ok:
        raise OSError(path)
    data.tofile(path)


def sheets(root, name, tiles, cols, limit):
    for offset in range(0, len(tiles), limit):
        block = tiles[offset:offset+limit]
        rows = (len(block)+cols-1)//cols
        h,w = block[0].shape[:2]
        page = np.full((h*rows,w*cols,3),18,np.uint8)
        for index, item in enumerate(block):
            y,x = divmod(index,cols)
            page[y*h:(y+1)*h,x*w:(x+1)*w] = item
        num = '' if len(tiles)<=limit else f'-{offset//limit+1:02d}'
        save(root/f'{name}{num}.jpg', page)


def build(film, folder):
    folder = Path(folder)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise FileExistsError('Choose an empty proof directory for this revision')
    folder.mkdir(parents=True,exist_ok=True)
    g = film.g
    w,h = g.size
    x = np.arange(w)
    y = np.rint(g.arc(x+.5-w*.5)-.5).astype(np.int32)
    arc = np.stack((x,y),axis=-1).astype(np.int32)
    guide = (176,255,62)
    end = int(y[0])
    half = round(min(.23*w, .24*h))
    left = max(0, end-half//2)
    right = min(h, end+half//2)
    thumb = (270,480) if g.vertical else (480,270)
    seams, frames, marked = [], [], []
    previous = None
    for i, _ in enumerate(film.mids):
        clean, matte = film.plates.get(i)
        rgb = label(clean.copy(), matte, 1.)
        save(folder/f'{i+1:02}.jpg', rgb)
        frames.append(cv.resize(rgb,thumb,interpolation=cv.INTER_AREA))
        guide_frame = clean.copy()
        cv.polylines(guide_frame,[arc],False,guide,max(1,round(w/thumb[0]*1.5)),cv.LINE_AA)
        guide_frame = cv.resize(guide_frame,thumb,interpolation=cv.INTER_AREA)
        cv.rectangle(guide_frame,(0,0),(63,29),(25,20,15),-1)
        cv.putText(guide_frame,f'{i+1:02d}',(10,21),cv.FONT_HERSHEY_SIMPLEX,.6,guide,1,cv.LINE_AA)
        marked.append(guide_frame)
        if previous is not None:
            # For a clockwise move, the incoming plate is on the left of the screen.
            a,b = (clean,previous) if film.direction=='right' else (previous,clean)
            padding = 18
            row = np.full((right-left+38,2*half+2*padding,3),21,np.uint8)
            row[30:-8,padding:padding+half] = a[left:right,-half:]
            row[30:-8,padding+half:-padding] = b[left:right,:half]
            row[30+end-left:32+end-left,:padding] = guide
            row[30+end-left:32+end-left,-padding:] = guide
            cv.putText(row,f'{i:02d} > {i+1:02d}', (9,21),cv.FONT_HERSHEY_SIMPLEX,.48,guide,1,cv.LINE_AA)
            seams.append(row)
        previous = clean
    cols = 5 if g.vertical else 4
    cols = min(cols,len(frames))
    sheets(folder,'board',frames,cols,cols*6)
    sheets(folder,'guide',marked,cols,cols*6)
    if seams:
        sheets(folder,'seams',seams,min(3,len(seams)),30)
    print(f'Proofs in {folder}. Target endpoints at y={end}, zero based.')
