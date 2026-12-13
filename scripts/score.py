"""Synthesize an original, cut-synced stereo score. Requires Python 3 and NumPy."""
import argparse
import json
import math
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np


RATE = 48000
TAU = 2 * np.pi


def timeline(plan):
    fps = float(plan.get("fps", 48))
    shots = plan["shots"]
    if not math.isfinite(fps) or fps <= 0 or not isinstance(shots, list) or not shots:
        raise ValueError("Use a positive fps and at least one shot")
    frames = [0]
    seconds = 0.0
    for i, shot in enumerate(shots, 1):
        seconds += float(shot["duration"])
        frame = round(seconds * fps)
        if frame <= frames[-1]:
            raise ValueError(f"Shot {i} must occupy at least one frame")
        frames.append(frame)
    return np.array(frames) / fps


def beat_length(cuts):
    # Prefer 120 BPM, rewarding edits that fall on beats or eighth notes.
    bpm = np.arange(108, 144.1, .25)
    score = -.07 * ((bpm - 120) / 12) ** 2
    for cut in cuts[1:-1]:
        pos = cut * bpm / 60
        score += (.58 * np.cos(TAU * pos) + .42 * np.cos(2 * TAU * pos)) / len(cuts)
    return 60 / bpm[score.argmax()]


def clock(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def hz(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def envelope(t, attack, release):
    return np.minimum(t / attack, 1) * np.minimum((t[-1] - t) / release, 1)


def compose(plan, cuts, seed):
    rng = np.random.default_rng(seed)
    end = cuts[-1]
    mix = np.zeros((round(end * RATE), 2), np.float32)
    beat = beat_length(cuts)
    bar = 4 * beat

    def play(at, sound, gain, pan=0):
        i = round(at * RATE)
        start, dest = max(0, -i), max(0, i)
        count = min(len(sound) - start, len(mix) - dest)
        if count <= 0:
            return
        levels = gain * np.sqrt([1 - pan, 1 + pan]) / (np.max(np.abs(sound)) + 1e-9)
        mix[dest:dest + count] += sound[start:start + count, None] * levels

    @lru_cache(None)
    def string(key, bright=False):
        # A variable pick position and a slightly sharp second string.
        f = hz(key)
        t = clock(1.9 if bright else 2.5)
        q = t + .0005 * (1 - np.exp(-t / .07))
        pick = rng.uniform(.10, .16) if bright else rng.uniform(.18, .25)
        x = .07 * rng.normal(size=len(t)) * np.exp(-t / .005)
        for n in range(1, 13):
            phase = TAU * f * n * (1 + .000022 * n**2) * q
            amp = np.sin(np.pi * n * pick) / n * np.exp(-t * np.sqrt(n) / .63)
            x += amp * (np.sin(phase) + .23 * np.sin(phase * 1.0022))
        return x * envelope(t, .0014, .11)

    @lru_cache(None)
    def percussion(kind):
        # Tunable skin drums, paired hardwood taps, a suspended bronze bell.
        f, life, ratios = {
            "low": (69, .18, (1, 1.57, 2.12, 3.6, 5.14)),
            "high": (139, .087, (1, 1.53, 2.5, 3.3, 6.2)),
            "wood": (826, .018, (1, 1.37, 2.57, 4.04)),
            "bell": (587, .54, (1, 1.004, 2.02, 2.78, 4.52, 6.3)),
        }[kind]
        t = clock(6 * life)
        q = t + (.0001 if kind == "bell" else .005) * (1 - np.exp(-t / .018))
        x = .19 * rng.normal(size=len(t)) * np.exp(-t / .006)
        for r in ratios:
            x += np.sin(TAU * f * r * q) * np.exp(-t * r**.6 / life) / r**.8
        if kind == "wood":
            x[337:] += .56 * x[:-337]
        return np.tanh(x) * envelope(t, .0007, .022)

    def flute(melody):
        # Join the notes of a pentatonic response with short breath slides.
        t = clock(bar - .06)
        times, notes, pressure = [], [], []
        for eighth, pitch in melody:
            onset = eighth * beat / 2
            times.extend([onset, onset + .035])
            notes.extend([notes[-1] if notes else pitch - 2, pitch])
            pressure.extend([.67, 1])
        vibrato = .091 * np.sin(TAU * 5.6 * t) * np.minimum(t / .4, 1)
        p = TAU * np.cumsum(hz(np.interp(t, times, notes) + vibrato)) / RATE
        x = np.sin(p) + .21 * np.sin(2 * p) + .093 * np.sin(3 * p)
        x += .032 * rng.normal(size=len(t))
        return x * np.interp(t, times, pressure) * envelope(t, .044, .157)

    # Reserve a final reveal, aiming for a cut near one bar from the end.
    target = end - min(bar, .36 * end)
    candidates = cuts[(cuts >= end * .47) & (cuts <= end - min(.87, .25 * end))]
    close = round(target / beat) * beat
    if len(candidates) and min(abs(candidates - target)) < 1.6 * beat:
        close = candidates[np.argmin(abs(candidates - target))]
    if end < 1.35:
        close = 0

    # Each bar pairs a bass, an open fifth and a lead line in D major.
    phrases = [
        (38, (66, 69, 71, 69, 64)), (35, (66, 62, 59, 62, 64)),
        (43, (71, 74, 76, 74, 71)), (45, (69, 66, 64, 66, 69)),
        (38, (74, 76, 78, 76, 69)), (43, (71, 69, 74, 71, 69)),
        (35, (66, 69, 71, 74, 78)), (45, (76, 74, 71, 69, 64)),
    ]
    for i, down in enumerate(np.arange(0, close - .12, bar)):
        bass, line = phrases[i % len(phrases)]
        lift = .55 + .45 * down / close
        if i % 8 == 4 and down + 2 * bar < close:
            lift = .42  # pull back beneath the high answer
        airy = i % 4 >= 2 and down + bar <= close + .01
        accents = (0, 2, 3, 5, 6) if i % 2 == 0 else (0, 1, 3, 4, 6)
        melody = list(zip(accents, line))
        if airy:
            play(down, flute(melody), .166, .26)
        t = clock(min(bar + .29, close - down + .09))
        p = TAU * hz(bass) * t + .042 * np.sin(TAU * 4.8 * t)
        pad = np.sin(p) + .49 * np.sin(2.004 * p) + .29 * np.sin(3 * p)
        play(down, pad * envelope(t, .16, .38), .212)
        for eighth in range(8):
            at = down + eighth * beat / 2
            if at >= close - .12:
                break
            if eighth in (0, 3, 6):
                key = bass + {0: 12, 3: 19, 6: 24}[eighth]
                play(at, string(key), .32 * lift, -.33)
            if not airy and eighth in accents:
                key = line[accents.index(eighth)]
                play(at + rng.uniform(.001, .009), string(key, True), .31, .19)
            if eighth in (0, 4):
                play(at, percussion("low"), (.55 if not eighth else .39) * lift)
            elif eighth in (2, 5, 7) and (i or eighth == 2):
                play(at, percussion("high"), .28 * lift, -.19)
            if eighth in (3, 6) or (lift > .77 and eighth in (1, 7)):
                play(at, percussion("wood"), rng.uniform(.16, .24) * lift, .36)

    # Swells track camera motion. The percussive accents stay on the cuts.
    fps = float(plan.get("fps", 48))
    lead = round(float(plan.get("lead", 1 / 12)) * fps) / fps
    side = .65 if plan.get("direction", "right") == "right" else -.65
    for i, at in enumerate(cuts[1:-1], 1):
        turn = float(plan["shots"][i - 1].get("turn", plan.get("turn", .52)))
        d = min(.9 * turn, 1.4 * min(at - cuts[i - 1], cuts[i + 1] - at))
        t = clock(d)
        if len(t) < 64:
            continue
        air = np.convolve(rng.normal(size=len(t)), np.hanning(19), mode="same")
        for pos, pan in ((.38, -side), (.62, side)):
            sweep = np.exp(-((t / d - pos) / .18)**2) * envelope(t, .01, .02)
            play(at - lead - d / 2, air * sweep, .107, pan)
        if at >= close - .1:
            continue
        if i % 4 == 0:
            play(at, percussion("bell"), .15, side)
        elif abs(at / beat - round(at / beat)) > .12:
            play(at, percussion("wood"), .21, side)

    # The cadence is a single rolled chord with room for the strings to ring.
    play(close, percussion("low"), .55)
    play(close, percussion("bell"), .18, .25)
    for j, key in enumerate((38, 50, 57, 62, 66, 69, 74)):
        play(close + j * min(.029, (end - close) / 21), string(key), .31 - .018 * j,
             -.36 + .12 * j)
    return mix


def master(mix):
    # Convolve in blocks with two independent, gently damped room responses.
    block = 32768
    t = np.arange(block) / RATE
    rng = np.random.default_rng(19)
    wet = np.zeros_like(mix)
    for ch in (0, 1):
        room = np.convolve(rng.normal(size=block), np.hanning(7), mode="same")
        room *= np.clip((t - .025) / .04, 0, 1) * np.exp(-t / .15)
        room *= .18 / np.linalg.norm(room)
        for delay, gain in ((.021, .15), (.039, -.11), (.065, .08)):
            room[round((delay + ch * .004) * RATE)] += gain
        response = np.fft.rfft(room, 2 * block)
        for i in range(0, len(mix), block):
            signal = np.fft.rfft(mix[i:i + block, 1 - ch], 2 * block)
            dst = wet[i:i + 2 * block, ch]
            dst += np.fft.irfft(response * signal)[:len(dst)]
    mix += wet
    n = min(len(mix) // 2, round(.52 * RATE))
    if n:
        mix[-n:] *= np.cos(np.linspace(0, np.pi / 2, n)[:, None]) ** 2
    scale = np.sqrt(np.mean(mix**2)) + 1e-9
    return np.rint(28500 * np.tanh(mix * (.23 / scale))).astype("<i2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=73)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".wav" or args.output.exists():
        parser.error("Choose a new .wav output path")
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    cuts = timeline(plan)
    pcm = master(compose(plan, cuts, args.seed))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(args.output), "wb") as out:
        out.setparams((2, 2, RATE, len(pcm), "NONE", "not compressed"))
        out.writeframes(pcm.tobytes())
    print(f"{len(pcm)} stereo samples at {RATE} Hz, {60 / beat_length(cuts):.2f} BPM")


if __name__ == "__main__":
    main()
