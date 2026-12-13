"""Inspect native source rims, with optional gradient refinement near a rough trace.

Never writes the plan. The trace is an estimate for visual review, especially at
occlusions where the strongest colour change can belong to the wrong object.
"""
import argparse
import json
from pathlib import Path
import cv2 as cv
import numpy as np
from scipy.interpolate import PchipInterpolator
from plates import read


def estimate(src, seed, window):
    h, w = src.shape[:2]
    x = (np.arange(w)+.5)/w
    baseline = PchipInterpolator(np.linspace(0,1,len(seed)), seed)(x)*h
    levels = np.arange(-window,window+1)[:,None]
    grid = np.clip((baseline[None,:]+levels).round().astype(int),1,h-2)
    lab = cv.cvtColor(cv.GaussianBlur(src,(5,5),1.2),cv.COLOR_BGR2Lab).astype('f')
    delta = lab[grid+1,np.arange(w)]-lab[grid-1,np.arange(w)]
    score = np.minimum(1.,np.linalg.norm(delta,axis=2)/55)
    score = cv.GaussianBlur(score, (0,0), max(3,w/125), sigmaY=1.)
    # Dynamic programming in residual coordinates follows gentle changes in
    # slope while discouraging jumps to buildings, people and ornamentation.
    nodes = np.linspace(0,w-1,65).round().astype(int)
    reward = score[:,nodes]-.15*(levels/window)**2
    penalty = .028*np.abs(levels-levels.T)**1.5
    history = []
    best = reward[:,0]
    for column in reward.T[1:]:
        options = best[None,:]-penalty
        history.append(options.argmax(axis=1))
        best = column + options.max(axis=1)
    idx = [int(best.argmax())]
    for link in reversed(history):
        idx.append(int(link[idx[-1]]))
    y = baseline[nodes] + levels[idx[::-1],0]
    return (np.clip(y[::4]/h,.011,.989)).round(5).tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path)
    parser.add_argument('dest',type=Path)
    parser.add_argument('--shot',type=int,nargs='+',help='One-based shot numbers')
    parser.add_argument('--window',type=float,default=.055,help='Search radius as fraction of height')
    args = parser.parse_args()
    if not 0 < args.window <= .25:
        parser.error('Use --window in (0,.25]')
    if args.dest.exists() and (not args.dest.is_dir() or any(args.dest.iterdir())):
        parser.error('Use an empty review directory')
    plan = json.loads(args.plan.read_text(encoding='utf-8-sig'))
    shots = plan['shots']
    selected = args.shot or range(1,len(shots)+1)
    if not all(1 <= i <= len(shots) for i in selected):
        parser.error('Unknown shot number')
    args.dest.mkdir(parents=True,exist_ok=True)
    result = {}
    side = 'portrait' if plan.get('aspect','9:16')=='9:16' else 'landscape'
    for i in selected:
        shot = {**shots[i-1], **shots[i-1].get(side,{})}
        src = read(args.plan.parent/shot['source'])
        scale = min(1.,1600/max(src.shape[:2]))
        if scale < 1.:
            src = cv.resize(src,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
        h,w = src.shape[:2]
        prior = shot.get('edge')
        if prior is None:
            sag = .05 if w<h else .148
            prior = [.5+sag*(2*x-1)**2 for x in np.linspace(0,1,17)]
        values = estimate(src, prior, max(1,round(h*args.window)))
        result[str(i)] = dict(source=shot['source'], edge=values)
        overlay = src.copy()
        for j in range(1,10):
            yy = round(j*h/10)
            cv.line(overlay,(0,yy),(w,yy),(240,240,240),1)
            cv.putText(overlay,f'.{j}',(0,yy-2),cv.FONT_HERSHEY_SIMPLEX,.5,(255,255,255),2)
        for x in np.linspace(0,w-1,17).round().astype(int):
            cv.line(overlay,(x,0),(x,h),(225,225,225),1)
        img = cv.addWeighted(src,.6,overlay,.4,0.)
        for data,color in ((prior,(20,170,255)),(values,(190,255,20))):
            pts = np.array([(i*(w-1)/(len(data)-1), v*h) for i,v in enumerate(data)])
            cv.polylines(img,[np.rint(pts).astype('int32')],False,color,2,cv.LINE_AA)
        cv.imencode('.jpg',img,[cv.IMWRITE_JPEG_QUALITY,95])[1].tofile(args.dest/f'{i:02d}.jpg')
    (args.dest/'candidates.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Orange = seed, mint = estimate. Inspect the actual contour before adopting candidates.')


if __name__=='__main__':
    main()
