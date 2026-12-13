"""Cameras around an off-screen centre. BGR in and out, row zero is the top."""
from pathlib import Path
import math
import cv2 as cv
import numpy as np


class Gate:
    def __init__(self, aspect, short=1080):
        self.vertical = aspect == '9:16'
        self.w, self.h, self.r, self.cy = ((1080, 1920, 1580, 2540) if self.vertical
                                          else (1920, 1080, 2960, 3505))
        self.scale = short / 1080
        self.size = round(self.w * self.scale), round(self.h * self.scale)

    def arc(self, x):
        """Rim ordinate in output pixels, given distance from centre in pixels."""
        return self.cy * self.scale - np.sqrt((self.r*self.scale)**2 - x*x)


def smooth(x):
    t = np.clip(x, 0., 1.)
    return t*t*(3.-2.*t)


class CPU:
    """Interpolate smooth inverse maps on a sparse grid. Sample original pixels once."""
    def __init__(self, gate, direction):
        self.g = g = gate
        self.sign = -1 if direction == 'right' else 1
        w, h = g.size
        # Grid centres must match OpenCV's half-pixel resize convention.
        nx, ny = max(96, w//4), max(96, h//4)
        x = (np.arange(nx, dtype='f')+.5)*g.w/nx - g.w/2
        y = (np.arange(ny, dtype='f')[:, None]+.5)*g.h/ny
        self.x, self.v = x, g.cy-y
        rim = self.bow(x)
        self.z = (y-rim)/np.where(y < rim, rim, g.h-rim)
        self.ease = smooth((abs(self.z)-.12)/.88)
        radius = np.hypot(x, self.v)
        self.d = radius-g.r
        self.az = self.sign*np.arctan2(x, self.v)
        self.outer = np.arcsin(np.minimum(1., (g.w*.5-.5)/radius))
        self.soft = .019+.109*smooth(abs(self.d)/440)
        self.bend = .044*smooth((abs(self.d)-5)/505)-.008
        self.gloss = (.23*np.exp(-(self.d/6)**2) + .13*np.exp(-(self.d/19)**2)
                      + .05*np.exp(-(self.d/78)**2))

    def bow(self, x):
        return self.g.cy - np.sqrt(np.maximum(0., self.g.r**2-x*x))

    def expand(self, a):
        return cv.resize(np.asarray(a, dtype='f'), self.g.size, interpolation=cv.INTER_CUBIC)

    def project(self, source, angle, drift):
        g = self.g
        a = (angle+drift)*self.sign
        mag = 1. + abs(drift)*(4.84 if g.vertical else 4.08)
        c, s = np.cos(a), np.sin(a)
        raw = self.x*c+self.v*s
        u = raw/mag
        dest = self.bow(u)
        dy = g.cy-self.v*c+self.x*s-self.bow(raw)
        stable = self.z*np.where(self.z<0, dest, g.h-dest)
        py = dest+(dy+(stable-dy)*self.ease)/mag
        mx = self.expand((u+g.w*.5)*g.scale-.5)
        my = self.expand(py*g.scale-.5)
        return cv.remap(source, mx, my, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)

    def draw(self, a, b, drifts, phase, length, travel, glow, fps):
        if phase is None:
            return self.project(a, 0., drifts[0])
        span = np.minimum(travel, 1.73*self.outer)
        # Integrate neighbouring shutter times in angular coordinates.
        out = None
        for dt, weight in ((-.135, .22), (0., .56), (.135, .22)):
            pos = min(1., max(0., phase+dt/(fps*length)))
            p = .5-.5*math.cos(math.pi*pos)
            pulse = math.sin(math.pi*p)
            avail = np.maximum(1e-5, (2*self.outer-span)*min(p, 1-p))
            width = np.minimum(self.soft, avail*.82)
            gap = self.az + (2*p-1)*self.outer - np.clip(self.bend*pulse, width-avail, avail-width)
            t = np.clip(self.expand(smooth(.5+.5*gap/width)), 0, 1)
            left = self.project(a, p*span, drifts[0])
            right = self.project(b, (p-1)*span, drifts[1])
            img = cv.blendLinear(left, right, 1-t, t)
            if glow:
                light = self.expand(pulse*glow*np.exp(-(9.5*gap)**2)*self.gloss)
                for channel, k in enumerate((.46, .81, 1.)):
                    plane = img[:, :, channel]
                    plane[:] = np.clip(plane+(255-plane)*(k*light), 0, 255)
            if out is None:
                out = img.astype('f')*weight
            else:
                cv.addWeighted(out, 1., img, weight, 0., dst=out, dtype=cv.CV_32F)
        return cv.convertScaleAbs(out)


class GPU:
    """OpenGL 3.3 path. The same sign, gate, exposure and time as the CPU camera."""
    def __init__(self, gate, direction):
        import moderngl as gl
        self.g = gate
        self.ctx = ctx = gl.create_standalone_context(require=330)
        frag = Path(__file__).with_name('orbit.frag').read_text(encoding='utf-8-sig')
        if gate.vertical:
            frag = frag.replace('#version 330', '#version 330\n#define VERTICAL 1')
        self.program = pg = ctx.program(vertex_shader="""#version 330
            void main(){
                vec2 v=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
                gl_Position=vec4(2.*v-1.,0.,1.);
            }""", fragment_shader=frag)
        self.va = ctx.vertex_array(pg, [])
        self.fbo = ctx.simple_framebuffer(gate.size, components=4)
        self.fbo.use()
        self.textures = [ctx.texture(gate.size, 3, alignment=1) for _ in range(2)]
        for tex in self.textures:
            tex.filter = (gl.LINEAR, gl.LINEAR)
            tex.repeat_x = tex.repeat_y = False
        self.frames = [None, None]
        pg['outgoing'].value, pg['incoming'].value = 0, 1
        pg['turnSign'].value = -1. if direction == 'right' else 1.
        pg['renderScale'].value = gate.scale
        print('OpenGL:', ctx.info['GL_RENDERER'])

    def draw(self, a, b, drifts, phase, length, travel, glow, fps):
        pg = self.program
        for i, frame in enumerate((a, b)):
            if frame is not None and self.frames[i] is not frame:
                self.textures[i].write(np.ascontiguousarray(frame), alignment=1)
                self.frames[i] = frame
            self.textures[i].use(i)
        pg['phase'].value = -1. if phase is None else phase
        pg['angularStep'].value = .41/(length*fps)
        pg['travel'].value, pg['gleam'].value = travel, glow
        pg['drift'].value = drifts
        pg['zoom'].value = tuple(1.+(4.84 if self.g.vertical else 4.08)*abs(x) for x in drifts)
        self.va.render(vertices=3)
        w, h = self.g.size
        data = self.fbo.read(components=3, alignment=1)
        return np.frombuffer(data, np.uint8).reshape(h, w, 3).copy()


def camera(gate, direction, backend):
    if backend != 'cpu':
        try:
            return GPU(gate, direction)
        except Exception as err:
            if backend == 'gpu':
                raise
            print(f'Using CPU renderer ({err})')
    return CPU(gate, direction)
