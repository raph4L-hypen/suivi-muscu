#!/usr/bin/env python3
"""Rend un edit vertical synchronisé à la musique à partir d'un edit.json (format : references/format.md).

  python render_edit.py edit.json -o sortie.mp4 [--draft] [--range T0,T1] [--still T img.jpg]
"""
import argparse, hashlib, json, math, os, subprocess, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from audio import features, load

FONTS = Path(__file__).resolve().parent.parent / "fonts"
IMG = {".jpg", ".jpeg", ".png", ".webp"}
FX = dict(shake=.5, pulse=.5, rgb=.3, flash=.6, contrast=1.12, saturation=1.1, vignette=.25, grain=.0)
REACT = dict(shake=.35, pulse=.35, rgb=.3, glow=.4)
MODELS = Path(os.environ.get("EDIT_MODELS", Path.home() / ".cache/edit-video"))
MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"


def keys(k, t):
    """Images-clés [[t, v], ...] ou constante."""
    if isinstance(k, (int, float)): return float(k)
    return float(np.interp(t, [a for a, _ in k], [b for _, b in k]))


def noise(t, seed, hz):
    """Bruit lisse déterministe dans [-1, 1] : le même quel que soit le découpage du rendu."""
    x = t * hz; i = math.floor(x); f = x - i; f = f * f * (3 - 2 * f)
    r = lambda n: math.modf(math.sin((n + seed * 57.31) * 127.1) * 43758.5453)[0]
    return r(i) * (1 - f) + r(i + 1) * f


class Sound:
    """Traduit la musique en commandes d'effet à l'instant t du montage."""
    def __init__(s, P):
        m = P["music"]; ft = features(load(m["file"], m.get("start", 0), P["duration"]))
        s.c, s.kick, s.snare = ft["curves"], ft["hits"]["bass"], ft["hits"]["mid"]
        s.snare = [h for h in s.snare if h[1] >= .35]
        s.intensity = P.get("intensity") or s.auto(P["duration"])
    def auto(s, D):
        r = s.c["rms"]; n = int(1.0 * s.c["rate"]); r = np.convolve(np.pad(r, n // 2, "edge"), np.ones(n) / n, "valid")
        return [[float(t), float(.2 + .8 * np.clip(np.interp(t, np.arange(len(r)) / s.c["rate"], r) * 1.3, 0, 1) ** 1.5)] for t in np.arange(0, D + .5, .25)]
    def env(s, name, t): return float(np.interp(t, np.arange(len(s.c[name])) / s.c["rate"], s.c[name]))
    def hit(s, L, t, decay):
        """Attaque instantanée puis extinction exponentielle ; tolère une demi-image d'avance."""
        return max([f * math.exp(-max(0, t - h) / decay) for h, f in L if -.017 <= t - h < decay * 5], default=0.)
    def at(s, t):
        g = keys(s.intensity, t); k = s.hit(s.kick, t, .11); n = s.hit(s.snare, t, .08)
        return dict(g=g, kick=k, snare=n, hit=max(k, .8 * n), low=s.env("low", t), i=sum(h <= t + .017 for h, _ in s.kick))


def probe(p):
    j = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height,color_transfer,avg_frame_rate:stream_side_data=rotation:format=duration", "-of", "json", p]))
    v = next(x for x in j["streams"] if x["codec_type"] == "video"); w, h = v["width"], v["height"]
    if any(abs(int(d.get("rotation", 0))) % 180 == 90 for d in v.get("side_data_list", [])): w, h = h, w
    return dict(w=w, h=h, hdr=v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
                audio=any(x["codec_type"] == "audio" for x in j["streams"]), dur=float(j["format"].get("duration", 0)))


def srcpos(sh, u):
    """Temps consommé dans la source après u secondes de plan (speed constant ou [[u, v], ...])."""
    sp = sh.get("speed", 1)
    if isinstance(sp, (int, float)): return u * sp
    x = np.linspace(0, max(u, 1e-6), 200); return float(np.trapezoid([keys(sp, a) for a in x], x))


class Clip:
    """Lecture en avant d'une source, recadrée pour couvrir la sortie."""
    R = 60
    def __init__(s, sh, u0, W, H):
        s.sh, s.pr, s.buf, s.n = sh, None, None, -1
        src = sh.get("src")
        if not src: s.still = np.full((H, W, 3), sh.get("color", [0, 0, 0])[::-1], np.uint8); return
        s.still = None
        if Path(src).suffix.lower() in IMG:
            im = cv2.imread(src)
            if im is None: raise SystemExit(f"image illisible : {src}")
            k = max(W / im.shape[1], H / im.shape[0])
            s.still = cv2.resize(im, (math.ceil(im.shape[1] * k), math.ceil(im.shape[0] * k)), interpolation=cv2.INTER_AREA); return
        i = probe(src); k = max(W / i["w"], H / i["h"])
        s.w, s.h = math.ceil(i["w"] * k / 2) * 2, math.ceil(i["h"] * k / 2) * 2
        s.t0 = min(sh.get("in", 0) + srcpos(sh, u0), max(0, i["dur"] - .15))
        tm = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p," if i["hdr"] else ""
        s.pr = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{s.t0:.4f}", "-i", src, "-an", "-vf",
            f"{tm}fps={s.R},scale={s.w}:{s.h}:flags=bicubic", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, bufsize=10 ** 8)
    def get(s, u):
        if s.still is not None: return s.still
        want = int(round((s.sh.get("in", 0) + srcpos(s.sh, u) - s.t0) * s.R))
        while s.n < want:
            b = s.pr.stdout.read(s.w * s.h * 3)
            if len(b) < s.w * s.h * 3:
                if s.buf is None: raise SystemExit(f"aucune image à in={s.sh.get('in', 0)} dans {s.sh['src']}")
                break                                    # fin de source : on tient la dernière image
            s.buf, s.n = b, s.n + 1
        return np.frombuffer(s.buf, np.uint8).reshape(s.h, s.w, 3)
    def close(s):
        if s.pr: s.pr.kill(); s.pr.wait()


class Matte:
    """Découpe du sujet (réseau u2net) pour glisser le texte derrière lui."""
    net = None
    def __init__(s, draft): s.key, s.m, s.name = None, None, "u2netp" if draft else "u2net_human_seg"
    def get(s, im, key):
        """key = (source, instant source) ; les masques sont gardés sur disque d'un rendu à l'autre."""
        if key == s.key: return s.m
        c = MODELS / "mattes" / (hashlib.md5(repr((s.name, key, os.path.getmtime(key[0]))).encode()).hexdigest() + ".png")
        y = cv2.imread(str(c), 0) if c.exists() else None
        if y is None:
            y = s.infer(im); c.parent.mkdir(parents=True, exist_ok=True); q = c.with_name(f"{c.stem}.{os.getpid()}.png"); cv2.imwrite(str(q), y); q.replace(c)
        y = cv2.resize(y, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_CUBIC); s.key, s.m = key, y; return y
    def infer(s, im):
        if Matte.net is None:
            import onnxruntime as ort
            o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC; Matte.net = ort.InferenceSession(str(model(s.name)), o, providers=["CPUExecutionProvider"])
        x = cv2.resize(im, (320, 320), interpolation=cv2.INTER_AREA)[..., ::-1].astype(np.float32); x = x / max(x.max(), 1)
        x = ((x - [.485, .456, .406]) / [.229, .224, .225]).astype(np.float32).transpose(2, 0, 1)[None]
        y = Matte.net.run(None, {Matte.net.get_inputs()[0].name: x})[0][0, 0]
        return (np.clip((y - .3) / .4, 0, 1) * 255).astype(np.uint8)


def model(name):
    p = MODELS / f"{name}.onnx"
    if not p.exists():
        import urllib.request
        MODELS.mkdir(parents=True, exist_ok=True); print(f"téléchargement du modèle de détourage {name}..."); q = p.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL + p.name, q); q.rename(p)
    return p


def load_font(font, px, weight):
    p = Path(font); f = ImageFont.truetype(str(p if p.exists() else FONTS / f"{font}.ttf"), int(px))
    if weight:
        try: f.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else a["default"] for a in f.get_variation_axes()])
        except OSError: pass
    return f


def layout(txt, font, px, W, weight, align, lead):
    """Place chaque mot une fois pour toutes : rien ne bouge quand un mot s'ajoute."""
    lines = [l.split() for l in txt.split("\n")]
    while True:
        f = load_font(font, px, weight); sp = f.getlength(" "); wid = [sum(f.getlength(w) for w in l) + sp * (len(l) - 1) for l in lines]
        if max(wid) <= W * .92 or px < 14: break
        px *= .96                                        # ne déborde jamais du cadre
    asc, des = f.getmetrics(); lh = px * lead; pad = int(px * .5); bw = max(wid); words = []
    for n, l in enumerate(lines):
        x = pad + dict(left=0, center=(bw - wid[n]) / 2, right=bw - wid[n])[align]
        for w in l: words.append((w, x, pad + n * lh)); x += f.getlength(w) + sp
    return f, words, (int(bw + 2 * pad), int(lh * (len(lines) - 1) + asc + des + 2 * pad)), px


class Text:
    """Modes : block (tout d'un coup), word (un mot à la fois), build (les mots s'ajoutent), karaoke (phrase entière, mot chanté en accent)."""
    def __init__(s, T, P, W, H, seed):
        s.W, s.H, s.seed = W, H, seed; st = P.get("text_style", {}); g = lambda k, d: T.get(k, st.get(k, d))
        bgr = lambda c: np.array(c[::-1], np.float32)
        s.pos, s.scale, s.anim, s.out, s.behind = g("pos", [.5, .5]), g("scale", 1), g("in", "cut"), g("out", 0), g("behind", False)
        s.cols = [bgr(g("color", [255, 255, 255])), bgr(g("accent", [229, 0, 0]))]
        s.react = {**REACT, **st.get("react", {}), **T.get("react", {})}
        txt = T["text"].upper() if g("upper", True) else T["text"]; mode = T.get("mode", "build" if "times" in T else "block")
        n = len(txt.split()); times = T.get("times") or [T["at"]]; key = set(range(n) if T.get("key") is True else T.get("key", []))
        if mode != "block" and len(times) != n: raise SystemExit(f"« {txt} » : {n} mots mais {len(times)} instants dans times")
        big = 1 if isinstance(s.scale, (int, float)) else max(1, *[v for _, v in s.scale])   # place pour la taille finale
        a = (g("font", "Anton-Regular"), g("size", .17) * W, W / big, g("weight", 0), g("align", "center"), g("lead", 1.02)); s.states = []
        if mode == "word": plans = [(layout(w, *a), [0], {0} if i in key else set()) for i, w in enumerate(txt.split())]
        else:
            L = layout(txt, *a)
            plans = {"block": lambda: [(L, range(n), key)], "build": lambda: [(L, range(i + 1), key) for i in range(n)],
                     "karaoke": lambda: [(L, range(n), key | {i}) for i in range(n)]}[mode]()
        for i, (t0, (L, show, acc)) in enumerate(zip(times, plans)):
            f, words, size, px = L; m = [Image.new("L", size), Image.new("L", size)]
            for k in show: w, x, y = words[k]; ImageDraw.Draw(m[k in acc]).text((x, y), w, 255, font=f)
            m = [np.array(z) for z in m]; sh = cv2.GaussianBlur(np.maximum(*m), (0, 0), max(1, px * .13))
            ink = np.where(np.maximum(*m).max(1) > 0)[0]
            if i == 0 or mode == "word": cy = (ink[0] + ink[-1]) / 2 if mode in ("word", "block", "karaoke") else size[1] / 2
            s.states.append((t0, times[i + 1] if i + 1 < len(times) else T["end"], m, sh, cy, i == 0 or mode == "word"))
        s.t0, s.t1 = times[0], T["end"]
    def on(s, t): return s.t0 - 1e-6 <= t < s.t1 - 1e-6
    def draw(s, F, t, a):
        for t0, t1, masks, glow, my, fresh in s.states:
            if not t0 - 1e-6 <= t < t1 - 1e-6: continue
            u, r, W, g = t - t0, s.react, s.W, a["g"]; v = t - s.t0
            k = keys(s.scale, v) * (1 + r["pulse"] * g * .16 * a["hit"]); al = 1.
            if fresh and s.anim == "slam": k *= 1 + .7 * math.exp(-u / .04); al = min(1, .4 + u / .05)
            elif fresh and s.anim == "pop": k *= 1 - .35 * math.exp(-u / .05) * math.cos(u * 32)
            elif fresh and s.anim == "fade": al = min(1, (u + .02) / .15)
            if s.out: al *= min(1, (s.t1 - t) / s.out)
            amp = r["shake"] * g * W * (.003 + .018 * a["hit"] + .006 * a["low"])
            dx, dy = amp * noise(t, s.seed + 1, 24), amp * noise(t, s.seed + 2, 24); rot = r["shake"] * g * a["hit"] * 2.4 * noise(t, s.seed + 3, 18)
            h, w = glow.shape; cx, cy = keys_xy(s.pos, v); cx, cy = cx * W + dx, cy * s.H + dy
            M = cv2.getRotationMatrix2D((w / 2, my), rot, k)
            hw, hh = int(w * k * .56) + 6, int(max(my, h - my) * k * 1.06) + 6 + int(w * k * abs(rot) / 110)
            X0, Y0, X1, Y1 = max(0, int(cx) - hw), max(0, int(cy) - hh), min(W, int(cx) + hw), min(s.H, int(cy) + hh)
            if X1 <= X0 or Y1 <= Y0: continue
            def warp(mask, ox=0):
                N = M.copy(); N[0, 2] += cx - w / 2 - X0 + ox; N[1, 2] += cy - my - Y0
                return cv2.warpAffine(mask, N, (X1 - X0, Y1 - Y0), flags=cv2.INTER_LINEAR).astype(np.float32) / 255
            roi = F[Y0:Y1, X0:X1].astype(np.float32); gl = r["glow"] * (.35 + .65 * g * a["hit"]) * al
            if gl > .02: roi += warp(glow)[..., None] * s.cols[1 if masks[1].any() and not masks[0].any() else 0] * gl
            sp = r["rgb"] * g * a["hit"] * W * .012
            for mk, col in zip(masks, s.cols):
                if not mk.any(): continue
                c = np.dstack([warp(mk, -sp), warp(mk), warp(mk, sp)]) if sp > .6 else warp(mk)[..., None]
                roi = roi * (1 - c * al) + col * c * al
            F[Y0:Y1, X0:X1] = np.clip(roi, 0, 255).astype(np.uint8)


def panel(F, im, p, u, W, H, fx):
    """Bande d'un autre plan plaquée sur l'image : filé vertical + coup de lumière sur 3 images."""
    x, y, w, h = [int(v * d) for v, d in zip(p["box"], (W, H, W, H))]; x, y = max(0, x), max(0, y); w, h = min(w, W - x), min(h, H - y)
    b = cv2.resize(crop_to(im, w / h, p.get("focus", [.5, .5])), (w, h), interpolation=cv2.INTER_AREA); b = grade(b, fx); e = math.exp(-u / .035)
    if e > .05: b = cv2.addWeighted(cv2.blur(b, (1, max(1, int(h * .5 * e)))), 1 + .9 * e, b, 0, 0)
    F[y:y + h, x:x + w] = b


def crop_to(im, ar, f):
    h, w = im.shape[:2]; cw, ch = (w, w / ar) if w / h < ar else (h * ar, h)
    x, y = np.clip(f[0] * w - cw / 2, 0, w - cw), np.clip(f[1] * h - ch / 2, 0, h - ch); return im[int(y):int(y + ch), int(x):int(x + cw)]


def keys_xy(p, u):
    return p if isinstance(p[0], (int, float)) else (keys([[a, x] for a, x, _ in p], u), keys([[a, y] for a, _, y in p], u))


def shot_frame(im, sh, u, t, a, fx, W, H, seed, vig, under=(), matte=None):
    h, w = im.shape[:2]; z = sh.get("zoom", 1); D = sh["dur"]
    z = z[0] + (z[1] - z[0]) * u / D if isinstance(z, list) and isinstance(z[0], (int, float)) else keys(z, u)
    ent, g, blur = sh.get("enter", "cut"), a["g"], 0
    ox = 0.
    if ent == "punch": z *= 1 + .22 * math.exp(-u / .07)
    if ent == "impact":                                  # entrée de drop : sur-zoom flou qui se plaque en 3 images
        e = math.exp(-u / .03); z *= 1 + .9 * e
    if ent == "whip":
        ox = W * .55 * math.exp(-u / .05) * (1 if seed % 2 else -1); blur = int(abs(ox) * .35)
    amp = fx["shake"] * g * W * (.026 * a["hit"] + .004 * a["low"])
    dx, dy = amp * noise(t, 11, 20), amp * noise(t, 12, 20); rot = fx["shake"] * g * a["hit"] * 1.6 * noise(t, 13, 16)
    z *= 1 + fx["pulse"] * g * .09 * a["kick"]
    z = max(z, 1 + 2 * (abs(dx) + abs(dy)) / W + abs(rot) * .032)       # le tremblé ne montre pas les bords
    x, y = keys_xy(sh.get("focus", [.5, .5]), u)
    x, y = np.clip(x * w, W / 2 / z, max(W / 2 / z, w - W / 2 / z)), np.clip(y * h, H / 2 / z, max(H / 2 / z, h - H / 2 / z))
    M = cv2.getRotationMatrix2D((float(x), float(y)), rot, z); M[0, 2] += W / 2 - x + dx + ox; M[1, 2] += H / 2 - y + dy
    F = cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    if blur > 3: F = cv2.blur(F, (blur, 1))
    if ent == "impact" and e > .04: F = cv2.blur(F, (max(1, int(W * .04 * e)),) * 2)
    if sh.get("src"):
        F = grade(F, fx)
        if fx["vignette"]: F = cv2.multiply(F, vig, dtype=cv2.CV_8U)
        s = int(round(fx["rgb"] * g * a["hit"] * W * .012))
        if s:
            B, G, R = cv2.split(F); F = cv2.merge([np.roll(B, -s, 1), G, np.roll(R, s, 1)])
        if fx["grain"]: F = cv2.add(F, np.random.default_rng(int(t * 1000)).normal(0, fx["grain"] * 40, (H, W, 1)).repeat(3, 2).astype(np.float32), dtype=cv2.CV_8U)
    if under:                                            # texte pris entre le décor et le sujet
        m = None if matte is None else cv2.warpAffine(matte, M, (W, H), flags=cv2.INTER_LINEAR).astype(np.float32)[..., None] / 255; B0 = F.copy()
        for T in under: T.draw(F, t, a)
        if m is not None: F = (F * (1 - m) + B0 * m).astype(np.uint8)
    fl = math.exp(-u / .06) * fx["flash"] if ent == "flash" else 0
    if fl > .01: F = cv2.addWeighted(F, 1 - fl, np.full_like(F, 255), fl, 0)
    return F


def grade(F, fx):
    s, c = fx["saturation"], fx["contrast"]
    if s != 1: F = cv2.addWeighted(F, s, cv2.cvtColor(cv2.cvtColor(F, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR), 1 - s, 0)
    if c != 1: F = cv2.convertScaleAbs(F, alpha=c, beta=118 * (1 - c)) if c < 1 else cv2.LUT(F, curve(c))
    return F


def curve(c):
    x = np.linspace(-1, 1, 256); return np.clip((np.tanh(x * c * 1.1) / math.tanh(c * 1.1) * .5 + .5) * .6 * 255 + np.clip(x * c * .5 + .5, 0, 1) * .4 * 255, 0, 255).astype(np.uint8)


def prepare(P, base):
    fix = lambda p: str(p if os.path.isabs(p) else (base / p).resolve())
    P.setdefault("size", [1080, 1920]); P.setdefault("fps", 30); P["music"]["file"] = fix(P["music"]["file"])
    S = P["shots"] = sorted(P["shots"], key=lambda s: s["at"])
    if S[0]["at"] > 0: raise SystemExit("le premier plan doit commencer à at=0")
    for i, s in enumerate(S):
        if s.get("src"):
            s["src"] = fix(s["src"])
            if not os.path.exists(s["src"]): raise SystemExit(f"fichier absent : {s['src']}")
        s["dur"] = round((S[i + 1]["at"] if i + 1 < len(S) else P["duration"]) - s["at"], 4)
        if s["dur"] <= 0: raise SystemExit(f"plan {i} de durée nulle (at={s['at']})")
        if s.get("src") and Path(s["src"]).suffix.lower() not in IMG:
            need, have = s.get("in", 0) + srcpos(s, s["dur"]), probe(s["src"])["dur"]
            if need > have + .05: print(f"! plan {i} (at={s['at']}) : la source finit à {have:.2f}s, il faut {need:.2f}s ; dernière image figée")
    for p in P.get("panels", []): p["src"] = fix(p["src"]); p["dur"] = p["end"] - p["at"]
    for v in P.get("voices", []): v["src"] = fix(v["src"])
    return P


def render_chunk(args):
    P, f0, f1, out, k = args; cv2.setNumThreads(1)
    CW, CH = [int(v * k / 2) * 2 for v in P["size"]]; fps = P["fps"]; fr = P.get("frame"); W, H = CW, CH
    if fr:                                               # edit posé dans un cadre arrondi, titre fixe autour
        W, H = int(fr["box"][2] * CW / 2) * 2, int(fr["box"][3] * CH / 2) * 2; fx0, fy0 = int(fr["box"][0] * CW), int(fr["box"][1] * CH)
        rad = int(fr.get("radius", .02) * CW); im = Image.new("L", (W, H)); ImageDraw.Draw(im).rounded_rectangle((0, 0, W - 1, H - 1), rad, 255); fm = np.array(im, np.float32)[..., None] / 255
    snd = P["_snd"]; S = P["shots"]
    texts = [Text(T, P, *((W, H) if T.get("behind", P.get("text_style", {}).get("behind")) else (CW, CH)), i * 7) for i, T in enumerate(P.get("texts", []))]
    yy, xx = np.mgrid[-1:1:H * 1j, -1:1:W * 1j]; vigs = {}
    enc = None if out is None else subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{CW}x{CH}", "-r", str(fps), "-i", "-",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "veryfast" if k < 1 else "medium", "-crf", "24" if k < 1 else "17", "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-threads", "2", out], stdin=subprocess.PIPE)
    cur, clip, F, mt, pan = -1, None, None, Matte(k < 1), {}
    for f in range(f0, f1):
        t = f / fps; i = max(j for j, s in enumerate(S) if s["at"] <= t + .5 / fps); s = S[i]; u = max(0, t - s["at"])
        if i != cur:
            if clip: clip.close()
            clip, cur = Clip(s, u, W, H), i
        a = snd.at(t); fx = {**FX, **P.get("fx", {}), **s.get("fx", {})}; v = fx["vignette"]
        if v not in vigs: vigs[v] = np.repeat((1 - v * np.clip((xx ** 2 + yy ** 2) / 2, 0, 1)).astype(np.float32)[..., None], 3, 2)
        im = clip.get(u); under = [T for T in texts if T.behind and T.on(t)]; key = (s.get("src"), round(getattr(clip, "t0", 0) + clip.n / clip.R, 2))
        F = shot_frame(im, s, u, t, a, fx, W, H, i, vigs[v], under, mt.get(im, key) if under and s.get("src") else None)
        for n, p in enumerate(P.get("panels", [])):
            if p["at"] <= t + .5 / fps < p["end"]:
                q = max(0, t - p["at"])
                if n not in pan: pan[n] = Clip(p, q, W, H)
                panel(F, pan[n].get(q), p, q, W, H, fx)
            elif n in pan: pan.pop(n).close()
        if fr:
            C = np.full((CH, CW, 3), fr.get("color", [0, 0, 0])[::-1], np.uint8); C[fy0:fy0 + H, fx0:fx0 + W] = (F * fm + C[fy0:fy0 + H, fx0:fx0 + W] * (1 - fm)).astype(np.uint8); F = C
        for T in texts:
            if not T.behind: T.draw(F, t, a)
        if enc: enc.stdin.write(np.ascontiguousarray(F).tobytes())
    for c in [clip, *pan.values()]:
        if c: c.close()
    if enc:
        enc.stdin.close()
        if enc.wait(): raise RuntimeError("échec de l'encodage")
    return F if out is None else out


def mix(P, out):
    """Musique + voix ; la musique s'efface sous la voix, puis niveau final -14 LUFS."""
    D, m = P["duration"], P["music"]; cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(m.get("start", 0)), "-t", str(D), "-i", m["file"]]
    V = [dict(src=s["src"], **{"in": s.get("in", 0)}, dur=s["dur"], at=s["at"], db=s["voice_db"]) for s in P["shots"] if "voice_db" in s and s.get("src")]
    V += [dict(src=v["src"], **{"in": v.get("in", 0)}, dur=v["dur"], at=v["at"], db=v.get("db", 0)) for v in P.get("voices", [])]
    for v in V: cmd += ["-ss", str(v["in"]), "-t", str(v["dur"]), "-i", v["src"]]
    fo = P.get("fade_out", .25); FMT = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    g = [f"[0:a]{FMT},volume={m.get('db', 0)}dB,apad,atrim=0:{D}[m]"]
    if V:
        for i, v in enumerate(V):
            g.append(f"[{i + 1}:a]{FMT},highpass=f=90,afade=t=in:d=0.02,afade=t=out:st={max(0, v['dur'] - .04):.3f}:d=0.04,dynaudnorm=f=200:g=7:p=0.7,volume={v['db']}dB,adelay={int(v['at'] * 1000)}:all=1[v{i}]")
        g.append("".join(f"[v{i}]" for i in range(len(V))) + f"amix={len(V)}:normalize=0,apad,atrim=0:{D},asplit[vo][k]")
        g.append("[m][k]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=250[md];[md][vo]amix=2:normalize=0[x]")
    last = "[x]" if V else "[m]"
    g.append(f"{last}loudnorm=I=-14:TP=-1.5:LRA=20,aresample=48000,afade=t=out:st={max(0, D - fo)}:d={fo}[o]")
    subprocess.run(cmd + ["-filter_complex", ";".join(g), "-map", "[o]", "-c:a", "aac", "-b:a", "256k", out], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit"); ap.add_argument("-o", "--out"); ap.add_argument("--draft", action="store_true", help="demi-taille, rapide")
    ap.add_argument("--range"); ap.add_argument("--still", nargs=2, metavar=("T", "IMG")); a = ap.parse_args()
    P = prepare(json.load(open(a.edit)), Path(a.edit).resolve().parent); fps = P["fps"]; P["_snd"] = Sound(P)
    if any(T.get("behind", P.get("text_style", {}).get("behind")) for T in P.get("texts", [])): model("u2netp" if a.draft else "u2net_human_seg")
    if a.still:
        f = int(float(a.still[0]) * fps); cv2.imwrite(a.still[1], render_chunk((P, f, f + 1, None, 1))); raise SystemExit
    if not a.out: ap.error("-o requis")
    r0, r1 = map(float, a.range.split(",")) if a.range else (0, P["duration"])
    f0, f1 = round(r0 * fps), round(min(r1, P["duration"]) * fps); n = min(os.cpu_count() or 2, max(1, (f1 - f0) // 15)); e = np.linspace(f0, f1, n + 1).astype(int)
    with tempfile.TemporaryDirectory() as d:
        mix(P, f"{d}/a.m4a")
        with ProcessPoolExecutor(n) as ex: parts = list(ex.map(render_chunk, [(P, e[i], e[i + 1], f"{d}/{i}.mp4", .5 if a.draft else 1) for i in range(n)]))
        open(f"{d}/l.txt", "w").write("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", f"{d}/l.txt", "-ss", str(r0), "-t", str((f1 - f0) / fps), "-i", f"{d}/a.m4a",
                        "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", a.out], check=True)
    print(f"{a.out} : {(f1 - f0) / fps:.2f}s, {len(P['shots'])} plans, {len(P.get('texts', []))} textes")
