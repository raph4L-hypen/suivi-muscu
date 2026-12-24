#!/usr/bin/env python3
"""Mesure le lien image / texte / son d'un edit (référence ou rendu maison).

  python analyze_reference.py edit.mp4 -o dossier/ [--text T0,T1,X,Y,W,H[,dark] ...]

Produit report.json, timeline.png (cuts et mouvement sur le son), sheet.jpg (planche datée).
--text : fenêtre (secondes + zone en fractions 0-1) où suivre un texte ; mesure son échelle,
sa vibration et sa luminosité, et les corrèle au son. "dark" ou "red" selon la couleur
(viser une seule lettre dégagée si le sujet passe devant).
--rotate 90|270 redresse une vidéo couchée ; --crop X,Y,W,H (fractions) isole l'image quand
l'edit est posé dans un cadre : sans ça, les cuts sont sous-détectés.
"""
import argparse, json, os, subprocess
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter
from audio import features, load, sections


def probe(p):
    j = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate:format=duration", "-of", "json", p]))
    s = j["streams"][0]; n, d = map(int, s["avg_frame_rate"].split("/"))
    return s["width"], s["height"], n / max(d, 1), float(j["format"]["duration"])


def frames(p, w, h, fps, ss=0, t=None):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(ss), "-i", p] + (["-t", str(t)] if t else [])
    cmd += ["-an", "-vf", f"fps={fps},scale={w}:{h}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=10 ** 8)
    while len(b := pr.stdout.read(w * h * 3)) == w * h * 3:
        yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    pr.wait()


def visual(p, fps, ar):
    """Courbes par image : différence, histogramme, luminosité, déplacement et zoom globaux."""
    w = 180; h = int(round(w / ar / 2) * 2)
    rows, pg, ph = [], None, None
    for f in frames(p, w, h, fps):
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        hs = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [8, 4, 8],
                          [0, 180, 0, 256, 0, 256]).ravel()
        hs /= hs.sum()
        r = [0, 0, g.mean() / 255, 0, 0, 1, 0]
        if pg is not None:
            r[0] = cv2.absdiff(g, pg).mean() / 255
            r[1] = .5 * np.abs(hs - ph).sum()
            pts = cv2.goodFeaturesToTrack(pg, 80, .01, 6)
            if pts is not None and len(pts) > 8:
                q, st, _ = cv2.calcOpticalFlowPyrLK(pg, g, pts, None, winSize=(15, 15), maxLevel=2)
                ok = st.ravel() == 1
                if ok.sum() > 8:
                    M, inl = cv2.estimateAffinePartial2D(pts[ok], q[ok], ransacReprojThreshold=1.5)
                    if M is not None:
                        s = float(np.hypot(M[0, 0], M[1, 0]))
                        c = M @ np.array([w / 2, h / 2, 1]) - [w / 2, h / 2]
                        r[3:7] = [c[0] / w, c[1] / w, s, float(inl.mean())]
        rows.append(r); pg, ph = g, hs
    return np.array(rows, float)


def find_cuts(V, fps):
    """Un cut = image très différente ET dont le contenu précédent n'est plus suivable."""
    d, hd, inl = V[:, 0], V[:, 1], V[:, 6]
    base = median_filter(d, int(fps * .6) | 1)
    score = np.maximum(d - base, 0) * 4 + hd + .35 * (inl < .5)
    cuts, last = [], -9
    for i in np.where(score > .75)[0]:
        if score[i] >= score[max(0, i - 2):i + 3].max() and i - last > .07 * fps:
            cuts.append(i / fps); last = i
    return np.array(cuts), score


def align(ev, grid, dur, tol=.07):
    """Part des événements à moins de tol d'une grille, comparée au hasard (même densité)."""
    ev, grid = np.asarray(ev, float), np.sort(np.asarray(grid, float))
    if not len(ev) or not len(grid):
        return None
    off = lambda e: (lambda d: d[np.arange(len(e)), np.abs(d).argmin(1)])(e[:, None] - grid[None])
    o = off(ev)
    rnd = np.mean(np.abs(off(np.random.default_rng(0).uniform(0, dur, 4000))) <= tol)
    return dict(hit=round(float(np.mean(np.abs(o) <= tol)), 2), chance=round(float(rnd), 2),
                median_ms=round(float(np.median(o[np.abs(o) <= tol]) * 1000) if (np.abs(o) <= tol).any() else 0))


def lag_profile(ev, ft, dur):
    """Retard typique image/son : décalage où le son monte le plus autour des cuts (z > 3 = net)."""
    ev = np.asarray([e for e in ev if .35 < e < dur - .35])
    if len(ev) < 5: return None
    c = ft["curves"]; out = {}; rng = np.random.default_rng(0); lags = np.arange(-.3, .11, .01)
    for n in ("low", "rms", "high_flux"):
        x = gaussian_filter1d(c[n], 2); x = gaussian_filter1d(np.maximum(np.gradient(x), 0) if n != "high_flux" else x, 1.5)
        m = lambda q: np.interp(q, np.arange(len(x)) / c["rate"], x).mean()
        v = np.array([m(ev + l) for l in lags]); nul = [m(rng.uniform(.35, dur - .35, len(ev))) for _ in range(300)]
        z = (v - np.mean(nul)) / (np.std(nul) + 1e-9); k = int(z.argmax()); out[n] = dict(image_apres_son_ms=round(-lags[k] * 1000), z=round(float(z[k]), 1))
    return out


def corr(x, y, fps, maxlag=.2):
    """Meilleure corrélation et retard (ms, positif = l'image suit le son)."""
    n = min(len(x), len(y)); x, y = x[:n] - x[:n].mean(), y[:n] - y[:n].mean()
    L = int(maxlag * fps); best = (0, 0)
    for l in range(-L, L + 1):
        a, b = (x[l:], y[:n - l]) if l >= 0 else (x[:l], y[-l:])
        if len(a) > 5 and a.std() > 1e-9 and b.std() > 1e-9:
            c = float(np.corrcoef(a, b)[0, 1])
            if c > best[0]: best = (c, l)
    return dict(r=round(best[0], 2), lag_ms=round(best[1] / fps * 1000))


def track_text(p, spec, fps, W, H, A):
    q = spec.split(","); t0, t1, x, y, w, h = map(float, q[:6]); dark, red = "dark" in q[6:], "red" in q[6:]
    sw = 540; sh = int(round(sw * H / W / 2) * 2); R = []
    x0, y0, x1, y1 = int(x * sw), int(y * sh), int((x + w) * sw), int((y + h) * sh)
    for f in frames(p, sw, sh, fps, t0, t1 - t0):
        g = f[y0:y1, x0:x1].min(2) if not dark else 255 - f[y0:y1, x0:x1].max(2)
        if red:                                       # texte rouge : écart rouge / autres canaux
            c = f[y0:y1, x0:x1].astype(int); g = c[..., 2] - c[..., :2].max(2)
        m = g > (90 if red else 185)
        ys, xs = np.where(m)
        if len(xs) < 40: R.append([np.nan] * 5); continue
        l, r = np.percentile(xs, [1, 99]); t, b = np.percentile(ys, [1, 99])
        R.append([(l + r) / 2 / sw, (t + b) / 2 / sw, (r - l) / sw, (b - t) / sw, m.mean()])
    R = np.array(R); ok = ~np.isnan(R[:, 0])
    if ok.sum() < 8: return dict(window=[t0, t1], error="texte non suivi, revoir la zone")
    i = np.arange(len(R))
    R = np.stack([np.interp(i, i[ok], R[ok, k]) for k in range(5)], 1)
    jit = np.hypot(*(R[:, k] - gaussian_filter1d(R[:, k], fps * .12) for k in (0, 1)))
    size = np.sqrt(np.maximum(R[:, 2] * R[:, 3], 1e-9))
    pulse = size / np.maximum(gaussian_filter1d(size, fps * .4), 1e-9) - 1
    k = i / fps + t0
    au = {n: np.interp(k, np.arange(len(A[n])) / A["rate"], A[n]) for n in ("low", "rms", "low_flux", "onset")}
    h2 = len(R) // 2
    return dict(window=[t0, t1], visible=round(float(ok.mean()), 2),
        jitter_px1080=dict(moy=round(float(jit.mean() * 1080), 1), max=round(float(jit.max() * 1080), 1),
                           debut=round(float(jit[:h2].mean() * 1080), 1), fin=round(float(jit[h2:].mean() * 1080), 1)),
        size=dict(debut=round(float(np.median(size[:5])), 3), fin=round(float(np.median(size[-5:])), 3),
                  pulse_p95=round(float(np.percentile(pulse, 95)), 3)),
        jitter_vs={n: corr(gaussian_filter1d(jit, 1), v, fps) for n, v in au.items()},
        pulse_vs={n: corr(pulse, v, fps) for n, v in au.items()})


def sheet(p, out, dur, ar, times=None, n=40, cols=8):
    tw = 200; th = int(round(tw / ar / 2) * 2)
    ts = np.linspace(0, dur - .05, n) if times is None else np.asarray(times)
    F = list(frames(p, tw, th, 30))
    rows = int(np.ceil(len(ts) / cols)); S = np.zeros((rows * th, cols * tw, 3), np.uint8)
    for k, t in enumerate(ts):
        im = F[min(int(round(t * 30)), len(F) - 1)].copy()
        cv2.putText(im, f"{t:.2f}", (4, 18), 0, .55, (0, 0, 0), 3); cv2.putText(im, f"{t:.2f}", (4, 18), 0, .55, (0, 255, 255), 1)
        r, c = divmod(k, cols); S[r * th:(r + 1) * th, c * tw:(c + 1) * tw] = im
    cv2.imwrite(out, S, [cv2.IMWRITE_JPEG_QUALITY, 85])


def plot(out, ft, V, cuts, fps):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    A = ft["curves"]; ta = np.arange(len(A["rms"])) / A["rate"]; tv = np.arange(len(V)) / fps
    fig, ax = plt.subplots(4, 1, figsize=(max(14, ft["duration"] * .9), 9), sharex=True)
    ax[0].fill_between(ta, A["rms"], color="#bbb"); ax[0].plot(ta, A["low"], "#c33", lw=.8); ax[0].set_ylabel("énergie / basses")
    ax[1].plot(ta, A["low_flux"], "#c33", lw=.8); ax[1].plot(ta, -A["mid_flux"], "#36c", lw=.8); ax[1].set_ylabel("kick / -caisse")
    ax[2].plot(tv, V[:, 0], "k", lw=.8); ax[2].plot(tv, V[:, 2], "#e90", lw=.8); ax[2].set_ylabel("diff / lumière")
    ax[3].plot(tv, np.hypot(V[:, 3], V[:, 4]), "#284", lw=.8); ax[3].plot(tv, np.abs(V[:, 5] - 1), "#a3a", lw=.8)
    ax[3].set_ylim(0, .15); ax[3].set_ylabel("tremblé / zoom")
    for a in ax:
        for c in cuts: a.axvline(c, color="#0a0", lw=.9, alpha=.8)
    for b in ft["beats"]: ax[1].axvline(b, color="#999", ls=":", lw=.6)
    for d, _ in ft["drops"][:3]: ax[0].axvline(d, color="m", lw=2, ls="--")
    ax[3].set_xlabel("s  (vert = cut, pointillé = temps, magenta = drop)"); plt.tight_layout(); plt.savefig(out, dpi=80); plt.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video"); ap.add_argument("-o", "--out", required=True); ap.add_argument("--text", action="append", default=[])
    ap.add_argument("--rotate", type=int, default=0); ap.add_argument("--crop")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    W, H, sf, dur = probe(a.video); fps = min(sf, 60)
    if a.rotate or a.crop:
        vf = {90: ["transpose=1"], 270: ["transpose=2"]}.get(a.rotate, [])
        if a.crop:
            x, y, w, h = map(float, a.crop.split(",")); vf.append(f"crop=iw*{w}:ih*{h}:iw*{x}:ih*{y}")
        q = f"{a.out}/redresse.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.video, "-vf", ",".join(vf + ["scale=trunc(iw/2)*2:trunc(ih/2)*2"]), "-crf", "16", "-preset", "veryfast", "-c:a", "copy", q], check=True)
        a.video = q; W, H, sf, dur = probe(q)
    ft = features(load(a.video)); A = ft["curves"]
    V = visual(a.video, fps, W / H); cuts, _ = find_cuts(V, fps)
    shake = np.hypot(V[:, 3], V[:, 4]); zoom = np.abs(V[:, 5] - 1)
    for c in cuts:                                  # le cut lui-même n'est pas un tremblé
        i = int(round(c * fps)); shake[max(0, i - 1):i + 2] = 0; zoom[max(0, i - 1):i + 2] = 0
    shake, zoom = np.minimum(shake, .1), np.minimum(zoom, .1)
    tv = np.arange(len(V)) / fps
    au = {n: np.interp(tv, np.arange(len(A[n])) / A["rate"], A[n]) for n in ("low", "rms", "onset", "low_flux")}
    strong = [t for t, _ in ft["hits"]["bass"]]
    allh = sorted([t for b in ("bass", "low", "mid") for t, _ in ft["hits"][b]])
    half = sorted(ft["beats"] + [(x + y) / 2 for x, y in zip(ft["beats"], ft["beats"][1:])])
    drop = ft["drops"][0][0] if ft["drops"] else None
    seg = np.diff(np.concatenate([[0], cuts, [dur]]))
    lum = V[:, 2]; fl = [round(i / fps, 2) for i in range(2, len(lum) - 3) if lum[i] - lum[i - 2] > .22 and lum[i] - lum[min(i + 5, len(lum) - 1)] > .15]
    rep = dict(video=os.path.basename(a.video), size=[W, H], fps=round(sf, 2), duration=round(dur, 2), tempo=ft["tempo"],
        drops=ft["drops"][:4], energie=sections(ft), cuts=[round(float(c), 2) for c in cuts],
        plan_s=dict(median=round(float(np.median(seg)), 2), min=round(float(seg.min()), 2), max=round(float(seg.max()), 2)),
        cuts_par_s={} if drop is None else dict(avant_drop=round(float((cuts < drop - .05).sum() / max(drop, .1)), 2),
                                                 apres_drop=round(float((cuts >= drop - .05).sum() / max(dur - drop, .1)), 2)),
        cuts_sur=dict(temps=align(cuts, ft["beats"], dur), demi_temps=align(cuts, half, dur), mesures=align(cuts, ft["downbeats"], dur),
                      basse=align(cuts, strong, dur), toutes_frappes=align(cuts, allh, dur)),
        retard_cuts=lag_profile(cuts, ft, dur), flashs=fl, tremble_vs={n: corr(shake, v, fps) for n, v in au.items()}, zoom_vs={n: corr(zoom, v, fps) for n, v in au.items()},
        texte=[track_text(a.video, s, fps, W, H, A) for s in a.text])
    json.dump(rep, open(f"{a.out}/report.json", "w"), ensure_ascii=False, indent=1)
    plot(f"{a.out}/timeline.png", ft, V, cuts, fps); sheet(a.video, f"{a.out}/sheet.jpg", dur, W / H)
    print(json.dumps(rep, ensure_ascii=False))
