"""City Arc Skill | build a plan, proof the rim, or render the same cameras to MP4."""
import argparse
from bisect import bisect_right
from pathlib import Path
import json
import os
import re
import subprocess
import tempfile

from imageio_ffmpeg import get_ffmpeg_exe
from orbit import Gate, camera, smooth
from plates import Plates, label


def init(args):
    folder = args.folder.resolve()
    def natural(p):
        return [int(s) if s.isdigit() else s.casefold() for s in re.split(r'(\d+)', p.name)]
    files = sorted((f for f in folder.iterdir() if f.is_file() and
                    f.suffix.lower() in {'.jpg','.jpeg','.png','.webp','.tiff','.tif'}), key=natural)
    if not files:
        raise ValueError('No plates found')
    def relative(f):
        try:
            return Path(os.path.relpath(f, args.plan.parent.resolve())).as_posix()
        except ValueError:  # Windows volumes differ
            return f.as_posix()
    shots = [dict(source=relative(f), duration=1.25, title='', subtitle='', edge=None)
             for f in files]
    shots[0]['duration'] = 2
    shots[-1]['duration'] = 3
    data = dict(aspect=args.aspect, fps=48, direction=args.direction, turn=.52,
                lead=1/12, audio='', shots=shots)
    args.plan.parent.mkdir(parents=True, exist_ok=True)
    with args.plan.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(f'{len(files)} plates. Check order and trace each edge in {args.plan}')


class Film:
    def __init__(self, path, short):
        self.root = path.resolve().parent
        self.plan = p = json.loads(path.read_text(encoding='utf-8-sig'))
        aspect = p.get('aspect','9:16')
        self.direction = p.get('direction', 'right')
        self.fps = fps = p.get('fps', 48)
        if aspect not in ('9:16','16:9') or self.direction not in ('right','left'):
            raise ValueError('Use 9:16 or 16:9 and right or left')
        if not isinstance(fps, int) or not 12 <= fps <= 120:
            raise ValueError('fps must be an integer in [12,120]')
        self.g = Gate(aspect, short)
        shots = p['shots']
        if not isinstance(shots, list) or not shots:
            raise ValueError('Empty shots')
        self.plates = Plates(self.g, self.root, p)
        self.cuts, self.mids, self.turns = [0], [], []
        lead = round(float(p.get('lead',1/12))*fps)
        sec = 0.
        for i, s in enumerate(shots):
            sec += float(s['duration'])
            cut = round(sec*fps)
            if cut-self.cuts[-1] < 4:
                raise ValueError(f'Shot {i+1} needs at least 4 frames')
            self.mids.append((cut+self.cuts[-1])//2)
            self.cuts.append(cut)
            if i == len(shots)-1:
                break
            turn = float(s.get('turn',p.get('turn',.52)))
            travel = float(s.get('travel', p.get('travel',.45)))
            glow = float(s.get('glow',p.get('glow',.68)))
            if not (4 <= turn*fps <= 600 and .18 <= travel <= .50 and 0 <= glow <= 2):
                raise ValueError(f'Invalid turn, travel or glow after shot {i+1}')
            self.turns.append((cut-lead, turn, travel, glow))
        for i, (center, length, _, _) in enumerate(self.turns):
            half = fps*length*.5
            if not (self.mids[i] < center-half <= self.cuts[i+1] <= center+half < self.mids[i+1]):
                raise ValueError(f'Turn {i+1} must include its cut and stay between beat midpoints. '
                                 'Reduce turn or lead, or hold the shots longer.')
        self.total = self.cuts[-1]
        self.audio = (self.root / p['audio']) if p.get('audio') else None
        print(f'{len(shots)} shots, {aspect}, {self.direction}, {self.total} frames, '
              f'{self.total/fps:.3f} s, {fps} fps')

    def drift(self, i, frame):
        duration = self.cuts[i+1]-self.cuts[i]
        amount = float(self.plates.shots[i].get('drift', .007))
        if not 0 <= amount <= .02:
            raise ValueError('drift must be within [0, .02]')
        return amount*max(-1., min(1., (frame-self.mids[i])*2./(duration+.3*self.fps)))

    def draw(self, frame, cam):
        i = bisect_right(self.cuts,frame)-1
        a, matte = self.plates.get(i)
        if frame == self.mids[i]:
            return label(a.copy(), matte, 1.)
        opacity = 1.
        current = None
        for j in (i-1,i):
            if not 0 <= j < len(self.turns):
                continue
            c, length, angle, glow = self.turns[j]
            phase = .5+(frame-c)/(length*self.fps)
            if 0 <= phase <= 1:
                current = (j,phase,length,angle,glow)
            # Screen-locked type clears before the two pictures share the centre.
            fade = min(.16*self.fps, .26*length*self.fps)
            opacity *= smooth((abs(frame-c)-.225*length*self.fps)/fade)
        if i == 0:
            opacity *= smooth(frame/min(.30*self.fps, self.mids[0]))
        if current:
            j, phase, length, angle, glow = current
            a = self.plates.get(j)[0]
            b = self.plates.get(j+1)[0]
            shifts = (self.drift(j,frame), self.drift(j+1,frame))
            result = cam.draw(a,b,shifts,phase,length,angle,glow,self.fps)
        else:
            result = cam.draw(a,None,(self.drift(i,frame),0.),None,1.,0.,0.,self.fps)
        return label(result,matte,opacity)


def export(film, args):
    dest = args.output.resolve()
    if dest.suffix.lower() != '.mp4':
        raise ValueError('Use an .mp4 destination')
    if dest.exists() and not args.replace:
        raise FileExistsError('Choose a new output or explicitly use --replace')
    if film.audio and not film.audio.is_file():
        raise FileNotFoundError(f'Missing soundtrack {film.audio}. Generate or supply it first.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    w,h = film.g.size
    cam = camera(film.g,film.direction,args.backend)
    with tempfile.TemporaryDirectory(prefix='.arc-',dir=dest.parent) as folder:
        part = Path(folder)/'movie.mp4'
        cmd = [get_ffmpeg_exe(), '-loglevel','error','-nostdin','-f','rawvideo','-pix_fmt','bgr24',
               '-s',f'{w}x{h}','-framerate',str(film.fps),'-i','pipe:0']
        if film.audio:
            cmd += ['-i',str(film.audio),'-map','0:v:0','-map','1:a:0','-af','apad',
                    '-c:a','aac','-ar','48000','-ac','2','-b:a','256k']
        cmd += ['-t',f'{film.total/film.fps:.10f}', '-map_metadata','-1',
                '-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                '-c:v','libx264','-preset','fast','-crf','15','-g',str(2*film.fps),
                '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
                '-movflags','+faststart',str(part)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, bufsize=8388608) as ff:
            try:
                for f in range(film.total):
                    ff.stdin.write(memoryview(film.draw(f,cam)).cast('B'))
                    if f % (2*film.fps) == 0:
                        print(f'{f}/{film.total}',flush=True)
            finally:
                ff.stdin.close()
            if ff.wait():
                raise RuntimeError('FFmpeg failed')
        part.replace(dest)
    print(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action',required=True)
    initp = sub.add_parser('init',help='Build an editable UTF-8 plan from a single plates folder')
    initp.add_argument('folder',type=Path)
    initp.add_argument('plan',type=Path)
    initp.add_argument('--aspect',choices=['9:16','16:9'],default='9:16')
    initp.add_argument('--direction',choices=['right','left'],default='right')
    for name in ('proof','render'):
        cmd = sub.add_parser(name)
        cmd.add_argument('plan',type=Path)
        cmd.add_argument('output',type=Path,help='proof directory' if name=='proof' else 'output.mp4')
        cmd.add_argument('--short',type=int,choices=[180,270,360,540,720,1080],default=1080)
    cmd.add_argument('--backend',choices=['auto','cpu','gpu'],default='auto')
    cmd.add_argument('--replace',action='store_true',help='Allow replacement of this MP4 after success')
    args = parser.parse_args()
    if args.action=='init':
        return init(args)
    film = Film(args.plan, args.short)
    if args.action=='render':
        return export(film,args)
    from proof import build
    build(film,args.output)


if __name__=='__main__':
    main()
