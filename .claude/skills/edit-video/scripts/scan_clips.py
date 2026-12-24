#!/usr/bin/env python3
"""Repère les bons moments des rushes : pics d'action, zones calmes, passages parlés.

  python scan_clips.py rush1.mp4 rush2.mov ... -o dossier/

Écrit clips.json et une planche datée par rush (à regarder avant de choisir les plans).
"""
import argparse, json, os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks
from analyze_reference import sheet, visual
from render_edit import probe


def scan(a):
    p, out = a; i = probe(p); D = i["dur"]; fps = 15
    V = visual(p, fps, i["w"] / i["h"]); cam = np.hypot(V[:, 3], V[:, 4]); act = gaussian_filter1d(np.minimum(V[:, 0], .3), fps * .2)
    act = act / (act.max() + 1e-9); pk, _ = find_peaks(act, distance=int(fps * .8), prominence=.12)
    best = sorted(pk, key=lambda k: -act[k])[:12]; calm = [round(k / fps, 1) for k in range(fps // 2, len(act) - fps, fps) if act[k:k + fps].max() < .25]
    talk = []
    if i["audio"]:
        from audio import SR, load
        import librosa
        try: y = load(p)
        except SystemExit: y = None
        if y is not None: talk = [[round(float(s / SR), 2), round(float(e / SR), 2)] for s, e in librosa.effects.split(y, top_db=32, frame_length=4096, hop_length=1024) if e - s > .4 * SR]
    name = Path(p).stem; n = int(np.clip(D * 2, 16, 64)); sheet(p, f"{out}/{name}.jpg", D, i["w"] / i["h"], n=n)
    return dict(src=os.path.abspath(p), dur=round(D, 2), size=[i["w"], i["h"]], hdr=i["hdr"],
                action=[[round(k / fps, 2), round(float(act[k]), 2)] for k in best], calme=calm[:20], son=talk[:40],
                camera_instable=round(float(np.percentile(cam, 90)), 3), luminosite=round(float(V[:, 2].mean()), 2), planche=f"{out}/{name}.jpg")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", nargs="+"); ap.add_argument("-o", "--out", required=True); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    with ProcessPoolExecutor(min(3, len(a.clips))) as ex: R = list(ex.map(scan, [(c, a.out) for c in a.clips]))
    json.dump(R, open(f"{a.out}/clips.json", "w"), ensure_ascii=False, indent=1)
    for r in R: print(json.dumps(r, ensure_ascii=False))
