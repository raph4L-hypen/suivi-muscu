#!/usr/bin/env python3
"""Analyse d'une bande son : tempo, temps, frappes (kick / caisse / aigus), énergie, drops.

  python audio.py musique.mp3 [-o musique.json] [--start 30 --dur 20]

Accepte aussi une vidéo. Tous les instants sont en secondes depuis --start.
"""
import argparse, json, subprocess
import numpy as np
import librosa
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, median_filter
from scipy.signal import find_peaks

SR, HOP = 22050, 220          # courbes à ~100 Hz
FPS = SR / HOP
BANDS = {"low": (30, 150), "mid": (200, 2500), "high": (5000, 10500)}


def load(path, start=0.0, dur=None):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(path)]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    y = np.frombuffer(subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout, np.float32)
    if len(y) < SR:
        raise SystemExit(f"{path} : pas de piste audio exploitable (moins d'une seconde)")
    return y


def norm(x):
    return np.clip(x / (np.percentile(x, 99.5) + 1e-9), 0, 1)


def pick(flux, wait, height):
    """Pics d'attaque qui dépassent nettement leur voisinage. Renvoie [(t, force)]."""
    local = median_filter(flux, int(FPS)) + height
    idx, _ = find_peaks(flux, distance=max(1, int(wait * FPS)), prominence=height * .8)
    return [(round(float(i / FPS), 3), round(float(flux[i]), 3)) for i in idx if flux[i] > local[i]]


def features(y):
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=HOP))
    f = librosa.fft_frequencies(sr=SR, n_fft=1024)
    env, flux, hits = {}, {}, {}
    for name, (a, b) in BANDS.items():
        B = S[(f >= a) & (f < b)]
        env[name] = norm(np.sqrt((B ** 2).mean(0)))
        d = np.maximum(0, np.diff(np.log1p(20 * B / (S.max() + 1e-9) * 50), axis=1, prepend=0)).mean(0)
        flux[name] = norm(gaussian_filter1d(d, 1))
        hits[name] = pick(flux[name], .11, .18)
    # frappes de basse : montée franche du niveau grave, bien plus fiable que l'attaque spectrale
    lo = gaussian_filter1d(env["low"], 1.2)
    rise = np.maximum(np.pad(lo, (0, 5), "edge")[5:] - np.pad(lo, (3, 0), "edge")[:-3], 0)
    pk, _ = find_peaks(rise, height=.22, distance=int(.14 * FPS), prominence=.15)
    hits["bass"] = [(round(float(i / FPS), 3), round(float(min(1, rise[i] * 1.3)), 3)) for i in pk]
    rms = norm(np.sqrt((S ** 2).mean(0)))
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    tempo, bf = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=HOP, trim=False)
    beats = bf / FPS
    # phase de mesure : le temps sur lequel tombe le plus de basse
    fl = maximum_filter1d(flux["low"] + .5 * flux["mid"], 7)
    v = fl[np.clip(bf, 0, len(fl) - 1)] if len(bf) else np.zeros(1)
    phase = int(np.argmax([v[i::4].mean() if len(v[i::4]) else 0 for i in range(4)]))
    # drops : saut d'énergie entre les 1,5 s d'avant et les 1,5 s d'après
    w = int(1.5 * FPS)
    e = .5 * rms + .5 * env["low"]
    c = np.concatenate([[0], np.cumsum(e)])
    n = len(e)
    i = np.arange(n)
    after = (c[np.minimum(i + w, n)] - c[i]) / np.maximum(1, np.minimum(i + w, n) - i)
    before = (c[i] - c[np.maximum(i - w, 0)]) / np.maximum(1, i - np.maximum(i - w, 0))
    jump = after - before
    jump[: int(.5 * FPS)] = 0
    jump[-int(.7 * FPS):] = 0
    pk, _ = find_peaks(jump, height=.12, distance=int(3 * FPS))
    allhits = sorted(t for b in ("bass", "mid") for t, _ in hits[b])
    drops = []
    for p in pk:
        t = p / FPS
        near = [h for h in allhits if abs(h - t) < .2]          # cale le drop sur sa frappe
        drops.append((round(float(min(near, key=lambda h: abs(h - t)) if near else t), 3),
                      round(float(jump[p]), 3)))
    drops.sort(key=lambda d: -d[1])
    return dict(duration=round(len(y) / SR, 3), tempo=round(float(np.atleast_1d(tempo)[0]), 2),
                beats=[round(float(b), 3) for b in beats],
                downbeats=[round(float(b), 3) for b in beats[phase::4]],
                hits=hits, drops=drops,
                curves=dict(rate=FPS, rms=rms, onset=norm(onset), **env,
                            **{k + "_flux": v for k, v in flux.items()}))


def sections(ft, step=2.0):
    """Énergie moyenne par tranche, pour lire la structure d'un coup d'œil."""
    r, n = ft["curves"]["rms"], int(step * FPS)
    return [(round(i / FPS, 1), round(float(r[i:i + n].mean()), 2)) for i in range(0, len(r), n)]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file"); ap.add_argument("-o", "--out")
    ap.add_argument("--start", type=float, default=0); ap.add_argument("--dur", type=float)
    a = ap.parse_args()
    ft = features(load(a.file, a.start, a.dur))
    out = {k: v for k, v in ft.items() if k != "curves"} | {"sections": sections(ft)}
    if a.out:
        json.dump(out, open(a.out, "w"))
    print(f"durée {ft['duration']}s | tempo {ft['tempo']} BPM | temps {len(ft['beats'])} | "
          + " ".join(f"{k}:{len(v)}" for k, v in ft["hits"].items()))
    print("drops (t, saut) :", ft["drops"][:5])
    print("basses (t, force) :", ft["hits"]["bass"][:60])
    print("mesures :", ft["downbeats"][:24])
    print("énergie /2s :", " ".join(f"{t:g}:{e}" for t, e in out["sections"]))
