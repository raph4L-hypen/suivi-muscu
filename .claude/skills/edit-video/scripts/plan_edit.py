#!/usr/bin/env python3
"""Brouillon d'edit.json : cale les plans sur la musique selon un des trois styles mesurés.

  python plan_edit.py musique.mp3 clips.json --style typo|nuit|rafale -o edit.json [--start S] [--dur D]

Sans --start, choisit l'extrait qui place le plus gros drop au bon endroit du montage.
C'est un point de départ : choisir ensuite les plans à l'œil sur les planches et écrire les textes.
"""
import argparse, json, os
import numpy as np
from audio import features, load

LAG = .045                                               # retard image/basse mesuré sur les références
STYLES = {  # drop = position du drop ; avant/apres = écart mini entre cuts
    "typo": dict(dur=13.5, drop=.62, avant=.9, apres=.2, fx=dict(shake=.35, pulse=.3, rgb=.15, saturation=.85, contrast=1.15, vignette=.35)),
    "nuit": dict(dur=17.5, drop=.5, avant=1.1, apres=99, fx=dict(shake=.2, pulse=.2, rgb=.1, saturation=.8, contrast=1.1, vignette=.45)),
    "rafale": dict(dur=20, drop=.35, avant=.45, apres=.17, fx=dict(shake=.3, pulse=.35, rgb=.1, saturation=1.05, contrast=1.15, vignette=.15))}


def pick(hits, a, b, gap):
    out, last = [], a
    for t in hits:
        if a < t < b - .15 and t - last >= gap: out.append(t); last = t
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("music"); ap.add_argument("clips"); ap.add_argument("--style", choices=STYLES, required=True); ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--start", type=float); ap.add_argument("--dur", type=float); a = ap.parse_args(); st = STYLES[a.style]; D = a.dur or st["dur"]
    start = a.start
    if start is None:
        ft = features(load(a.music)); D = min(D, ft["duration"]); dr = ft["drops"][0][0] if ft["drops"] else D * st["drop"]
        start = round(float(np.clip(dr - D * st["drop"], 0, max(0, ft["duration"] - D))), 3)
    ft = features(load(a.music, start, D)); D = min(D, ft["duration"]); drop = ft["drops"][0][0] if ft["drops"] else None
    if drop is None: print("! aucun drop net dans cet extrait : montage régulier, envisager un autre passage")
    bass = [t for t, _ in ft["hits"]["bass"]]; mid = [t for t, s in ft["hits"]["mid"] if s > .45]; allh = sorted(bass + [m for m in mid if min([abs(m - b) for b in bass] or [9]) > .1])
    d = drop or D
    before = pick(bass if len([b for b in bass if b < d]) > d / 1.5 else allh, 0, d - .3, st["avant"])
    after = [] if drop is None else [drop] + pick(allh if a.style == "rafale" else bass, drop, D, st["apres"])
    clips = json.load(open(a.clips)); pool = [(c["src"], c["dur"], t, s) for c in clips for t, s in (c["action"] or [[c["dur"] / 2, .1]])]; pool.sort(key=lambda p: p[3])
    cuts = [0] + [round(t + LAG, 3) for t in before + after]; ends = cuts[1:] + [D]; shots = []
    order = pool[:len(before) + 1] if len(pool) > len(before) + 1 else pool   # les plans calmes avant, les plus forts après
    hot, prev, seen = pool[::-1], None, {}
    for i, (c, e) in enumerate(zip(cuts, ends)):
        src_pool = hot if drop is not None and c >= drop else order; k = i % len(src_pool)
        cand = sorted(src_pool[k:] + src_pool[:k], key=lambda p: (seen.get((p[0], p[2]), 0), p[0] == prev)); s, dur, t, _ = cand[0]
        seen[s, t] = seen.get((s, t), 0) + 1; prev = s; L = e - c
        shots.append(dict(src=os.path.abspath(s), **{"in": round(float(np.clip(t - .25 * L, 0, max(0, dur - L - .05))), 2)}, at=c, enter="cut", zoom=[1, 1.06]))
    if drop is not None: shots[len(before) + 1]["enter"] = "impact"
    if len(shots) > 3 and a.style != "nuit":             # boucle : la fin reprend la suite du premier plan
        f = shots[0]; shots[-1].update(src=f["src"], **{"in": round(f["in"], 2)}, enter="punch")
    E = dict(size=[1080, 1920], fps=30, duration=round(D, 3), music=dict(file=os.path.abspath(a.music), start=start), fx=st["fx"],
        intensity=[[0, .25], [max(.1, d - .4), .45], [d, 1], [D, .9]] if drop is not None else [[0, .4], [D, .8]], shots=shots, panels=[], texts=[],
        _reperes=dict(drop=drop, basses=bass, voix_ou_caisse=mid, tempo=ft["tempo"]))
    json.dump(E, open(a.out, "w"), ensure_ascii=False, indent=1)
    print(f"{a.out} : extrait {start}-{start + D:.1f}s, drop à {drop}s, {len(shots)} plans\ncuts :", cuts, "\nbasses :", bass, "\nvoix/caisse :", mid)
