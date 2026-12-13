"""Read-only City Arc QC. Exit 0 on pass, 1 on failure, 2 on uncertain motion or CLI misuse."""

import argparse
import json
import math
import sys
from pathlib import Path

import av
import cv2 as cv
import numpy as np


def timeline(plan):
    fps = float(plan.get("fps", 48))
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("fps must be positive")
    lead = round(float(plan.get("lead", 1 / 12)) * fps)
    shots = plan["shots"]
    if not isinstance(shots, list) or not shots:
        raise ValueError("shots must be a nonempty array")
    elapsed = start = 0
    proofs, turns = {}, []
    for i, shot in enumerate(shots):
        elapsed += float(shot["duration"])
        end = round(elapsed * fps)
        if end <= start:
            raise ValueError(f"shot {i + 1} has no frames")
        proofs[(start + end) // 2] = i
        if i + 1 < len(shots):
            length = fps * float(shot.get("turn", plan.get("turn", 0.52)))
            if not math.isfinite(length) or length <= 0:
                raise ValueError(f"invalid turn after shot {i + 1}")
            turns.append((end - lead, length))
        start = end
    return fps, start, proofs, turns


def arc_map(width, height, portrait):
    # Unroll the circular track to the same strip at preview and master sizes.
    base, cy, radius, step = (1080, 2540, 1580, 2) if portrait else (1920, 3505, 2960, 4)
    theta = np.arange(-215, 216, dtype="f")[None, :] * (step / radius)
    r = radius + np.arange(-47, 48, dtype="f")[:, None] * step
    x = width / 2 - 0.5 + r * np.sin(theta) * (width / base)
    y = (cy - r * np.cos(theta)) * (height / (1920 if portrait else 1080)) - 0.5
    return x, y


def motion(a, b, length):
    # Short turns and low frame rates require a wider displacement search.
    search = min(140, max(40, math.ceil(800 / max(1, length))))
    scores = cv.matchTemplate(b, a[:, search:-search], cv.TM_CCOEFF_NORMED)[0]
    dx = int(scores.argmax()) - search
    best = scores[search + dx]
    opposite = scores[:search + 1] if dx > 0 else scores[search:]
    if 2 <= abs(dx) < search and best >= 0.25 and best - opposite.max() >= 0.10:
        return dx
    return 0


def check_turns(turns, estimates, fps, expected, failures):
    counts = dict(right=0, left=0, uncertain=0)
    for i, ((center, _), values) in enumerate(zip(turns, estimates), 1):
        right = sum(dx > 0 for dx in values)
        left = sum(dx < 0 for dx in values)
        winner = max(right, left)
        result = "right" if right > left else "left"
        # Require support from 60% of all pairs and 80% of confident pairs.
        if winner < max(2, 0.6 * len(values)) or winner < 0.8 * (right + left):
            result = "uncertain"
        counts[result] += 1
        if result != expected:
            print(f"turn {i:02d}->{i+1:02d} @ {center/fps:.3f}s  {result} "
                  f"(R{right}/L{left}, {len(values)} pairs)")
    print(f"turns  expected {expected}  right={counts['right']}  "
          f"left={counts['left']}  uncertain={counts['uncertain']}")
    if counts["left" if expected == "right" else "right"]:
        failures.append("wrong turn direction")
    return counts["uncertain"]


def thumbnail(image, size):
    return cv.resize(image, size, interpolation=cv.INTER_AREA)


def load_proofs(folder, count, size):
    images = []
    for i in range(1, count + 1):
        path = folder / f"{i:02d}.jpg"
        image = cv.imdecode(np.fromfile(path, np.uint8), cv.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"unreadable proof {path}")
        h, w = image.shape[:2]
        if abs(w * size[1] / (h * size[0]) - 1) > 0.01:
            raise ValueError(f"wrong aspect for proof {path}")
        images.append(thumbnail(image, size))
    return images


def luma(frame):
    if frame.format.name in ("yuv420p", "yuvj420p", "nv12"):
        plane = frame.planes[0]
        return np.ndarray((frame.height, frame.width), np.uint8, buffer=plane,
                          strides=(plane.line_size, 1))
    return frame.to_ndarray(format="gray")


def verify(plan, path, folder):
    fps, total, proofs, turns = timeline(plan)
    expected = plan.get("direction", "right")
    aspect = plan.get("aspect", "9:16")
    if expected not in ("right", "left") or aspect not in ("9:16", "16:9"):
        raise ValueError("use direction right/left and aspect 9:16/16:9")
    portrait = aspect == "9:16"
    size = (216, 384) if portrait else (384, 216)
    refs = load_proofs(folder, len(proofs), size) if folder else []
    failures, errors = [], []

    # Each pair is indexed by its second frame. Missing pairs give no vote.
    pairs, needed, estimates = {}, set(), []
    for i, (center, length) in enumerate(turns):
        half = max(1, min(8, round(0.2 * length)))
        estimates.append([0] * (2 * half))
        for j in range(2 * half):
            n = center - half + j + 1
            pairs.setdefault(n, []).append((i, j))
            needed.update((n - 1, n))

    n = samples = corrupt = bad_video = bad_audio = 0
    black = frozen = longest = 0
    video_end = audio_end = peak = energy = 0.0
    previous = band = None
    with av.open(str(path)) as movie:
        if len(movie.streams.video) != 1 or len(movie.streams.audio) > 1:
            raise ValueError("expected one video and at most one audio stream")
        video = movie.streams.video[0]
        video.thread_count = 3
        audio = next(iter(movie.streams.audio), None)
        if plan.get("audio") and audio is None:
            failures.append("missing audio")
        rate = float(video.average_rate or video.guessed_rate or 0)
        w, h = video.width, video.height
        if abs(w * size[1] / (h * size[0]) - 1) > 0.01:
            raise ValueError(f"{w}x{h} does not match {aspect}")
        if abs(rate - fps) > 0.001:
            failures.append("frame rate")
        print(f"video  {w}x{h}  {rate:g} fps  expected {total} frames / {total/fps:.4f}s")
        mx, my = arc_map(w, h, portrait)
        streams = [video, audio] if audio is not None else [video]
        for frame in movie.decode(*streams):
            corrupt += int(frame.is_corrupt)
            duration = getattr(frame, "duration", 0)
            if isinstance(frame, av.AudioFrame):
                sr = frame.sample_rate
                bad_audio += int(frame.pts is None or abs(frame.time * sr - samples) > 1)
                # Respect the last AAC packet's duration, excluding encoder padding.
                used = frame.samples
                if duration:
                    used = min(used, round(duration * frame.time_base * sr))
                data = frame.to_ndarray()
                if not frame.format.is_planar:
                    data = data.reshape(-1, audio.channels).T
                scale = 1 if data.dtype.kind == "f" else 2 ** (8 * data.itemsize - 1)
                offset = scale if data.dtype.kind == "u" else 0
                data = (data[:, :used].astype("float64") - offset) / scale
                peak = max(peak, float(np.max(np.abs(data), initial=0)))
                energy += float(np.sum(data * data))
                samples += used
                audio_end = samples / sr
                continue

            tick = float(frame.time_base)
            bad_video += int(frame.pts is None or abs(frame.time - n / fps) > tick / 2 + 1e-8)
            video_end = (frame.time or 0) + (duration * tick if duration else 1 / fps)
            gray = luma(frame)
            small = thumbnail(gray, size)
            black += int(np.count_nonzero(small <= 20) >= 0.985 * small.size)
            frozen = frozen + 1 if previous is not None and cv.norm(
                previous, small, cv.NORM_L1) < 0.08 * small.size else 0
            longest = max(longest, frozen)
            previous = small
            if n in needed:
                strip = cv.remap(gray, mx, my, cv.INTER_LINEAR)
                # The horizontal derivative suppresses the fixed horizon edge.
                current = cv.Sobel(cv.GaussianBlur(strip, (5, 3), 1), cv.CV_32F, 1, 0)
                if band is not None:
                    for i, j in pairs.get(n, ()):
                        estimates[i][j] = motion(band, current, turns[i][1])
                band = current
            if refs and n in proofs:
                i = proofs[n]
                image = thumbnail(frame.to_ndarray(format="bgr24"), size)
                distances = [cv.norm(image, ref, cv.NORM_L2SQR) for ref in refs]
                nearest = int(np.argmin(distances))
                errors.append(math.sqrt(distances[i] / image.size))
                if distances[nearest] < distances[i] or errors[-1] > 32:
                    failures.append(f"proof {i+1:02d} at frame {n} "
                                    f"(closest {nearest+1:02d}, RGB RMSE {errors[-1]:.1f})")
                elif distances.count(distances[i]) > 1:
                    print(f"WARN  proof {i+1:02d} ties another reference at frame {n}")
            n += 1

        print(f"decoded  {n} frames  end {video_end:.4f}s  PTS errors {bad_video}  corrupt {corrupt}")
        if n != total or bad_video or corrupt or abs(video_end - total / fps) > 0.5 / fps:
            failures.append("timing or decode")
        if audio is not None:
            rms = 10 * math.log10(max(energy / max(1, samples * audio.channels), 1e-15))
            print(f"audio  {audio_end:.4f}s  PTS errors {bad_audio}  RMS {rms:.1f} dBFS  peak {peak:.3f}")
            if bad_audio or not samples or abs(audio_end - total / fps) > 1 / fps:
                failures.append("audio timing")
            if not math.isfinite(rms) or rms < -60:
                failures.append("silent or invalid audio")
            if peak > 1:
                print("WARN  audio sample peak exceeds full scale")
        else:
            print("audio  absent")

    if black or longest >= 0.4 * fps:
        print(f"WARN  {black} near-black frames, longest static interval {longest/fps:.3f}s")
    if refs:
        print(f"proofs  {len(errors)}/{len(refs)}  max RGB RMSE {max(errors, default=0):.2f}/255")
        if len(errors) != len(refs):
            failures.append("missing proof frames")
    else:
        print("proofs  skipped (use --refs DIR to check shot order)")
    uncertain = check_turns(turns, estimates, fps, expected, failures)
    if failures:
        print("FAIL  " + ", ".join(failures))
        return 1
    if uncertain:
        print("REVIEW  insufficient motion evidence")
        return 2
    print("PASS")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--refs", type=Path, metavar="DIR", help="proofs named 01.jpg, 02.jpg, ...")
    args = parser.parse_args()
    cv.setNumThreads(2)
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        return verify(plan, args.movie, args.refs)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError,
            cv.error, av.error.FFmpegError) as exc:
        print(f"FAIL  {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
