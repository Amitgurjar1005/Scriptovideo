"""audio_fx.py - background music, sound effects and mixing, all made in code.

Everything here is synthesized offline with numpy (no downloads, no sample files,
no copyrighted melodies). Arrays are mono float32 in [-1, 1] unless noted.

    make_music(mood, seconds)      soft background bed for a mood (see MOODS)
    make_sfx(name)                 a short sound effect (see SFX)
    find_sfx(text) / guess_mood(text)   map free text (English / Hindi) to names
    duck(music, speech_mask)       lower the music while someone speaks
    mix(voice_int16, music, ...)   voice + ducked music + effects -> int16

Check it by ear:  python audio_fx.py demo OUTDIR
"""
import math
import os
import re
import sys
import time
import wave

import numpy as np

SR = 24000
MOODS = ("calm", "happy", "sad", "playful", "adventure", "mystery", "poem")
TAU = 2.0 * np.pi

SFX = {
    "knock": "three wooden knocks on a door",
    "door": "door creaks open, then shuts with a thud",
    "horn": "two-tone car horn, two honks",
    "car": "car engine passing by",
    "bell": "bicycle / school bell ringing",
    "phone": "old telephone ring-ring",
    "laugh": "a short 'ha-ha-ha' laugh",
    "applause": "a group clapping",
    "whistle": "a rising-falling whistle",
    "footsteps": "five soft footsteps",
    "rain": "rain shower",
    "thunder": "thunder crack and rumble",
    "birds": "birds chirping",
    "dog": "dog barking twice",
    "cat": "cat meowing",
    "pop": "a balloon-like pop",
    "whoosh": "a fast whoosh / swoosh",
    "ding": "a bright 'ding' chime",
    "splash": "water splash with bubbles",
    "clock": "clock tick-tock",
    "wind": "wind blowing in gusts",
    "crowd": "crowd murmur",
}


# =========================================================================== small helpers
def _t(n, sr):
    return np.arange(int(n), dtype=np.float64) / sr


def _hz(midi):
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def _norm(x, peak=0.9):
    x = np.nan_to_num(np.asarray(x, dtype=np.float64))
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    if m > 1e-9:
        x = x * (peak / m)
    return x.astype(np.float32)


def _lp_gain(f, fc, order=2):
    return 1.0 / np.sqrt(1.0 + (f / float(fc)) ** (2 * order))


def _hp_gain(f, fc, order=2):
    return 1.0 / np.sqrt(1.0 + (float(fc) / np.maximum(f, 1e-3)) ** (2 * order))


def _filt(x, sr, lo=None, hi=None, order=2, pad=0.25):
    """Zero-phase band filter by FFT (zero padded, so nothing wraps around)."""
    n = len(x)
    p = int(pad * sr)
    xp = np.concatenate([x, np.zeros(p)])
    f = np.fft.rfftfreq(len(xp), 1.0 / sr)
    g = np.ones(len(f))
    if lo:
        g *= _hp_gain(f, lo, order)
    if hi:
        g *= _lp_gain(f, hi, order)
    return np.fft.irfft(np.fft.rfft(xp) * g, len(xp))[:n]


def _tv_band(x, centers, bw_oct, sr, nfft=1024, hop=256):
    """Time-varying band-pass (STFT): `centers` is a per-sample array of centre frequencies."""
    n = len(x)
    xp = np.concatenate([np.zeros(nfft), x, np.zeros(nfft)])
    nfr = 1 + (len(xp) - nfft) // hop
    idx = np.arange(nfft)[None, :] + hop * np.arange(nfr)[:, None]
    win = np.hanning(nfft)
    spec = np.fft.rfft(xp[idx] * win, axis=1)
    f = np.maximum(np.fft.rfftfreq(nfft, 1.0 / sr), 1.0)
    mid = np.clip(hop * np.arange(nfr) + nfft // 2 - nfft, 0, n - 1)
    c = np.asarray(centers, dtype=np.float64)[mid]
    g = np.exp(-0.5 * (np.log2(f[None, :] / c[:, None]) / bw_oct) ** 2)
    y = np.fft.irfft(spec * g, nfft, axis=1) * win
    out = np.zeros(len(xp))
    np.add.at(out, idx, y)
    return out[nfft:nfft + n] / 1.5


def _smooth_rand(rng, n, sr, rate):
    """Smooth random curve in [0, 1] changing about `rate` times per second."""
    k = max(2, int(n / sr * rate) + 2)
    pts = rng.rand(k)
    x = np.linspace(0, k - 1, n)
    y = np.interp(x, np.arange(k), pts)
    w = max(1, int(sr / rate / 2))
    if w > 1 and n > w:                       # moving average via cumulative sum (fast for wide windows)
        c = np.cumsum(np.concatenate([np.full(w // 2, y[0]), y, np.full(w - w // 2, y[-1])]))
        y = (c[w:w + n] - c[:n]) / w
    return y


def _rel_env(n, hold, sr, rel):
    """1 while the note is held, then an exponential release, ending exactly at 0."""
    g = np.ones(n)
    if hold < n:
        k = n - hold
        g[hold:] = np.exp(-np.arange(k) / (max(rel, 1e-3) * sr / 5.0))
    tail = min(64, n)
    if tail:
        g[n - tail:] *= np.linspace(1.0, 0.0, tail)
    return g


def _partials(f, n, sr, parts, attack=0.003):
    """Sum of decaying sine partials: parts = [(ratio, amp, decay_seconds)]."""
    t = _t(n, sr)
    x = np.zeros(n)
    for ratio, amp, tau in parts:
        fk = f * ratio
        if fk >= 0.45 * sr:
            continue
        x += amp * np.sin(TAU * fk * t) * np.exp(-t / tau)
    return x * (1.0 - np.exp(-t / attack))


def _voiced(f0, formants, sr, nharm=24, tilt=0.4):
    """Harmonic 'voice' source shaped by formants. f0 and each formant (F, bw, amp)
    may be scalars or per-sample arrays."""
    f0 = np.asarray(f0, dtype=np.float64)
    n = len(f0)
    ph = TAU * np.cumsum(f0) / sr
    out = np.zeros(n)
    for k in range(1, nharm + 1):
        fk = k * f0
        a = np.zeros(n)
        for F, bw, amp in formants:
            a += amp * np.exp(-0.5 * ((fk - F) / bw) ** 2)
        a *= (fk < 0.45 * sr) / k ** tilt
        out += a * np.sin(k * ph)
    return out


def _place(out, x, start):
    i = int(start)
    if i >= len(out):
        return
    x = x[:len(out) - i]
    out[i:i + len(x)] += x


# =========================================================================== instruments
def _i_piano(f, hold, sr):
    """Soft piano: slightly inharmonic decaying partials with a gently beating fundamental."""
    rel = 0.35
    tau = float(np.clip(2.2 * (220.0 / f) ** 0.6, 0.4, 4.0))
    n = min(hold, int(4 * tau * sr)) + int(rel * sr)
    parts = [(1.0012, 0.5, tau)]
    for k in range(1, 9):
        parts.append((k * math.sqrt(1 + 0.0003 * k * k), (1.0 if k == 1 else 0.8) / k ** 1.5,
                      tau / (1 + 0.7 * (k - 1))))
    return 0.45 * _partials(f, n, sr, parts, attack=0.004) * _rel_env(n, min(hold, n), sr, rel)


def _i_tine(f, hold, sr, bright=1.0):
    """Electric-piano tine: FM (ratio 1) with a decaying index."""
    rel = 0.3
    tau = float(np.clip(1.6 * (261.6 / f) ** 0.5, 0.35, 2.5))
    n = min(hold, int(4 * tau * sr)) + int(rel * sr)
    t = _t(n, sr)
    idx = bright * 1.1 * np.exp(-t / 0.25) + 0.15 * bright
    x = np.sin(TAU * f * t + idx * np.sin(TAU * f * t))
    if 4 * f < 0.45 * sr:
        x += 0.1 * bright * np.sin(TAU * 4 * f * t) * np.exp(-t / 0.05)
    env = (1 - np.exp(-t / 0.003)) * np.exp(-t / tau)
    return 0.45 * x * env * _rel_env(n, min(hold, n), sr, rel)


def _i_tine_bright(f, hold, sr):
    return _i_tine(f, hold, sr, bright=1.7)


def _i_musicbox(f, hold, sr):
    """Music-box comb: sweet sine with a little bell-like shimmer; rings regardless of hold."""
    tau = float(np.clip(1.8 * (880.0 / f) ** 0.5, 0.5, 3.0))
    n = int(min(4 * tau, 3.5) * sr)
    x = _partials(f, n, sr, [(1, 1.0, tau), (2.0, 0.12, tau * 0.35), (5.4, 0.05, 0.05)], attack=0.002)
    return 0.4 * x * _rel_env(n, n, sr, 0.1)


def _i_marimba(f, hold, sr):
    tau = float(np.clip(0.5 * (400.0 / f) ** 0.4, 0.12, 0.8))
    n = int(min(5 * tau, 1.5) * sr)
    x = _partials(f, n, sr, [(1, 1.0, tau), (3.93, 0.25, tau * 0.18), (10.7, 0.04, 0.012)], attack=0.0015)
    return 0.5 * x * _rel_env(n, n, sr, 0.1)


def _i_bass(f, hold, sr):
    rel = 0.12
    n = hold + int(rel * sr)
    t = _t(n, sr)
    x = np.sin(TAU * f * t) + 0.35 * np.sin(2 * TAU * f * t) * np.exp(-t / 0.12) \
        + 0.12 * np.sin(3 * TAU * f * t) * np.exp(-t / 0.06)
    env = (1 - np.exp(-t / 0.008)) * np.exp(-t / 1.2)
    return 0.6 * x * env * _rel_env(n, hold, sr, rel)


def _i_lead(f, hold, sr):
    """Brighter (but rounded) lead: band-limited saw with delayed vibrato."""
    rel = 0.12
    n = hold + int(rel * sr)
    t = _t(n, sr)
    vib = 1 + 0.006 * np.sin(TAU * 5.5 * t) * np.minimum(1, t / 0.3)
    ph = TAU * np.cumsum(f * vib) / sr
    x = np.zeros(n)
    for k in range(1, 13):
        fk = f * k
        if fk > 0.4 * sr:
            break
        x += np.sin(k * ph) / k / (1 + (fk / 2500.0) ** 2)
    env = (1 - np.exp(-t / 0.02)) * (0.75 + 0.25 * np.exp(-t / 0.2))
    return 0.3 * x * env * _rel_env(n, hold, sr, rel)


_INSTR = {"piano": _i_piano, "tine": _i_tine, "tine_bright": _i_tine_bright, "musicbox": _i_musicbox,
          "marimba": _i_marimba, "bass": _i_bass, "lead": _i_lead}

_PAD_CACHE = {}


def _pad(midis, hold, sr):
    """Warm pad: two detuned voices per note, 5 soft harmonics, slow swell."""
    key = (tuple(midis), hold, sr)
    if key in _PAD_CACHE:
        return _PAD_CACHE[key]
    rel = 0.9
    n = hold + int(rel * sr)
    t = _t(n, sr)
    rng = np.random.RandomState(len(midis) * 31 + int(sum(midis)))
    out = np.zeros(n)
    for m in midis:
        f = _hz(m)
        for det in (0.9965, 1.0035):
            for k in range(1, 6):
                fk = f * det * k
                if fk > 0.4 * sr:
                    break
                out += np.sin(TAU * fk * t + rng.rand() * TAU) / k ** 1.6
    att = int(min(0.6 * sr, hold))
    env = np.ones(n)
    if att > 0:
        env[:att] = np.sin(0.5 * np.pi * np.arange(att) / att) ** 2
    env *= (1 + 0.06 * np.sin(TAU * 0.15 * t)) * _rel_env(n, hold, sr, rel)
    out *= env / (2.0 * math.sqrt(2.0 * len(midis)))
    if len(_PAD_CACHE) > 64:
        _PAD_CACHE.clear()
    _PAD_CACHE[key] = out
    return out


def _kick(sr):
    n = int(0.35 * sr)
    t = _t(n, sr)
    f = 45 + 90 * np.exp(-t / 0.04)
    return np.sin(TAU * np.cumsum(f) / sr) * np.exp(-t / 0.16) * (1 - np.exp(-t / 0.002))


def _shaker(sr):
    n = int(0.12 * sr)
    t = _t(n, sr)
    x = _filt(np.random.RandomState(7).randn(n), sr, lo=5000, pad=0.02)
    return 0.5 * x * (1 - np.exp(-t / 0.004)) * np.exp(-t / 0.035)


_IR_CACHE = {}


def _reverb_ir(sr, rt60):
    """Synthetic room: a few early reflections + a decaying noise tail (highs die sooner)."""
    key = (sr, rt60)
    if key in _IR_CACHE:
        return _IR_CACHE[key]
    n = int(rt60 * sr)
    t = _t(n, sr)
    noise = np.random.RandomState(12345).randn(n)
    low = _filt(noise, sr, hi=1500, pad=0.05)
    high = _filt(noise, sr, lo=1500, hi=6000, pad=0.05)
    ir = low * np.exp(-6.9 * t / rt60) + 0.6 * high * np.exp(-6.9 * t / (0.45 * rt60))
    pre = int(0.02 * sr)
    ir[:pre] = 0
    ir[pre:pre + int(0.01 * sr)] *= np.linspace(0, 1, int(0.01 * sr))
    for ms, a in ((11, 0.5), (17, -0.4), (23, 0.35), (31, -0.3), (43, 0.25)):
        ir[int(ms * sr / 1000.0)] += a * 4
    ir /= math.sqrt(np.sum(ir ** 2))
    _IR_CACHE[key] = ir
    return ir


# =========================================================================== mood recipes
_MAJOR = [0, 2, 4, 5, 7, 9, 11]
_MINOR = [0, 2, 3, 5, 7, 8, 10]

# prog: (scale degree from 0, notes in chord: 3 = triad, 4 = seventh)
# rhythms: per-bar melody rhythms [(beat, length_in_beats)]
_MOOD_CFG = {
    "happy": dict(key=60, mode="major", bpm=100, prog=[(0, 3), (4, 3), (5, 3), (3, 3)], bpc=1, passes=4,
                  pad_lo=53, pad_fc=2000, arp="tine", arp_lo=60, rate=2,
                  arp_pats=[[0, 2, 1, 2, 3, 2, 1, 2], [0, 1, 2, 3, 4, 3, 2, 1]],
                  mel="musicbox", mel_lo=76, mel_hi=91, mel_passes=(1, 2), mel_vel=0.55,
                  rhythms=[[(0, 1), (1, .5), (1.5, .5), (2, 1.5)], [(0, .5), (.5, .5), (1, 1), (2, 1), (3, 1)],
                           [(0, 1.5), (1.5, .5), (2, 2)]],
                  bass="pulse", bass_lo=36, drums=None, rt60=1.6, wet=0.28,
                  lv=dict(pad=0.55, keys=0.5, mel=0.5, bass=0.45, drums=0.0)),
    "calm": dict(key=65, mode="major", bpm=76, prog=[(0, 4), (3, 4), (5, 4), (4, 3)], bpc=1, passes=4,
                 pad_lo=53, pad_fc=1700, arp="musicbox", arp_lo=65, rate=2,
                 arp_pats=[[0, 1, 2, 3, 4, 3, 2, 1], [0, 2, 3, 4, 3, 2, 1, 2]],
                 mel="tine", mel_lo=72, mel_hi=86, mel_passes=(1, 2), mel_vel=0.5,
                 rhythms=[[(0, 2), (2, 1), (3, 1)], [(0, 3), (3, 1)], [(0, 1), (1, 1), (2, 2)]],
                 bass="long", bass_lo=36, drums=None, rt60=1.9, wet=0.35,
                 lv=dict(pad=0.6, keys=0.38, mel=0.45, bass=0.4, drums=0.0)),
    "sad": dict(key=57, mode="minor", bpm=70, prog=[(0, 3), (5, 3), (2, 3), (6, 3)], bpc=1, passes=4,
                pad_lo=52, pad_fc=1500, arp="piano", arp_lo=57, rate=2,
                arp_pats=[[0, 2, 3, 2, 4, 2, 3, 2], [0, 1, 2, 3, 2, 1, 2, 1]],
                mel="piano", mel_lo=69, mel_hi=84, mel_passes=(1, 2), mel_vel=0.55,
                rhythms=[[(0, 2), (2, 2)], [(0, 3), (3, 1)], [(0, 1.5), (1.5, .5), (2, 2)]],
                bass="long", bass_lo=33, drums=None, rt60=2.0, wet=0.35,
                lv=dict(pad=0.6, keys=0.45, mel=0.55, bass=0.4, drums=0.0)),
    "poem": dict(key=62, mode="major", bpm=72, prog=[(0, 4), (5, 4), (3, 4), (4, 3)], bpc=2, passes=2,
                 pad_lo=53, pad_fc=1600, arp="piano", arp_lo=57, rate=2,
                 arp_pats=[[0, 2, 3, 4, 3, 2, 3, 2], [0, 1, 2, 3, 4, 3, 2, 1]],
                 mel="musicbox", mel_lo=76, mel_hi=91, mel_passes=(1,), mel_vel=0.4,
                 rhythms=[[(0, 2), (2, 2)], [(0, 4)], [(1, 1), (2, 2)], []],
                 bass="long", bass_lo=38, drums=None, rt60=2.2, wet=0.42,
                 lv=dict(pad=0.65, keys=0.38, mel=0.4, bass=0.35, drums=0.0)),
    "playful": dict(key=67, mode="major", bpm=108, prog=[(0, 3), (5, 3), (3, 3), (4, 4)], bpc=1, passes=4,
                    pad_lo=55, pad_fc=1800, arp="marimba", arp_lo=60, rate=2,
                    arp_pats=[[0, None, 2, 1, None, 3, 2, None], [0, 2, None, 3, None, 2, 4, None]],
                    mel="tine", mel_lo=74, mel_hi=88, mel_passes=(1, 2, 3), mel_vel=0.5,
                    rhythms=[[(0, .5), (.5, .5), (1, .5), (2, .5), (2.5, .5), (3, .5)],
                             [(0, .5), (1, .5), (1.5, .5), (2, 1), (3, .5), (3.5, .5)],
                             [(0, 1), (1, .5), (1.5, .5), (2, 2)]],
                    bass="bounce", bass_lo=36, drums=dict(kick=[0, 2], shaker=2), rt60=1.3, wet=0.18,
                    lv=dict(pad=0.35, keys=0.6, mel=0.45, bass=0.5, drums=0.22)),
    "adventure": dict(key=62, mode="minor", bpm=104, prog=[(0, 3), (5, 3), (6, 3), (0, 3)], bpc=1, passes=4,
                      pad_lo=53, pad_fc=2200, arp="tine_bright", arp_lo=62, rate=2,
                      arp_pats=[[0, 2, 4, 2, 0, 2, 4, 3], [0, 1, 2, 4, 2, 1, 0, 2]],
                      mel="lead", mel_lo=69, mel_hi=84, mel_passes=(1, 2), mel_vel=0.5,
                      rhythms=[[(0, 1), (1, .5), (1.5, .5), (2, 1), (3, 1)], [(0, .75), (.75, .75), (1.5, .5), (2, 2)],
                               [(0, 1.5), (1.5, .5), (2, 1), (3, 1)]],
                      bass="ostinato", bass_lo=38, drums=dict(kick=[0, 2, 2.5], shaker=2), rt60=1.5, wet=0.22,
                      lv=dict(pad=0.45, keys=0.35, mel=0.45, bass=0.55, drums=0.25)),
    "mystery": dict(key=50, mode="minor", bpm=66, prog=[(0, 3), (5, 3), (3, 3), (0, 3)], bpc=2, passes=2,
                    pad_lo=45, pad_fc=900, arp=None, arp_lo=60, rate=1, arp_pats=[[0]],
                    mel="musicbox", mel_lo=74, mel_hi=89, mel_passes=(0, 1), mel_vel=0.45,
                    rhythms=[[(0, 3)], [(1.5, 2)], [(0, 1), (2.5, 1.5)], []],
                    bass="long", bass_lo=31, drums=None, rt60=2.8, wet=0.55,
                    lv=dict(pad=0.7, keys=0.0, mel=0.45, bass=0.45, drums=0.0)),
}

_BASS_STYLES = {  # (beat, semitones above root, length in beats)
    "pulse": [(0, 0, 1.5), (2, 0, 1.0), (3, 7, 0.8)],
    "bounce": [(0, 0, 0.8), (1.5, 12, 0.3), (2, 7, 0.8), (3, 12, 0.3), (3.5, 7, 0.3)],
    "ostinato": [(i * 0.5, s, 0.4) for i, s in enumerate([0, 0, 12, 0, 7, 0, 12, 0])],
}

_BUS_FC = {"pad": None, "keys": 5000, "mel": 4500, "bass": 700, "drums": None}


def _deg(scale, d):
    return scale[d % 7] + 12 * (d // 7)


def _fold(m, lo):
    return lo + ((m - lo) % 12)


def _beat_len(bpm, sr):
    """Samples per beat near 60*sr/bpm, chosen with only 2/3/5 factors (fast FFTs), multiple of 16."""
    target = 60.0 * sr / bpm
    best = None
    for k in range(max(1, int(target * 0.97 / 16)), int(target * 1.03 / 16) + 2):
        r = k
        for p in (2, 3, 5):
            while r % p == 0:
                r //= p
        if r == 1 and (best is None or abs(16 * k - target) < abs(best - target)):
            best = 16 * k
    return best or max(16, int(round(target / 16.0)) * 16)


def _render_section(mood, seed, sr):
    """One loopable section (the whole progression played `passes` times, with variation).
    Notes are added circularly and the reverb is a circular convolution, so the
    section loops with no seam."""
    c = _MOOD_CFG[mood]
    rng = np.random.RandomState((seed * 1000003 + MOODS.index(mood) * 7919 + 17) % (2 ** 31))
    spb = _beat_len(c["bpm"], sr)
    bar = 4 * spb
    prog, bpc = c["prog"], c["bpc"]
    nbars = len(prog) * c["passes"] * bpc
    N = nbars * bar
    buses = {b: np.zeros(N) for b in _BUS_FC}

    def add(bus, pos, x, gain=1.0):
        buf = buses[bus]
        x = x[:N]
        pos = int(pos) % N
        e = pos + len(x)
        if e <= N:
            buf[pos:e] += gain * x
        else:
            k = N - pos
            buf[pos:] += gain * x[:k]
            buf[:e - N] += gain * x[k:]

    cache = {}

    def note(inst, midi, hold):
        k = (inst, midi, hold)
        if k not in cache:
            cache[k] = _INSTR[inst](_hz(midi), hold, sr)
        return cache[k]

    key = c["key"]
    scale = _MAJOR if c["mode"] == "major" else _MINOR
    pcs_scale = set((key + s) % 12 for s in scale)
    arp_pat = c["arp_pats"][rng.randint(len(c["arp_pats"]))]
    mel_notes = [m for m in range(c["mel_lo"], c["mel_hi"] + 1) if m % 12 in pcs_scale]
    rhythms = c["rhythms"]
    enders = [i for i, r in enumerate(rhythms) if r and r[-1][1] >= 1.5] or [0]
    phrase = [0, 0, 0, 0]
    prev = None
    kick, shaker = _kick(sr), _shaker(sr)
    jit = int(0.006 * sr)

    for b in range(nbars):
        ci = b // bpc
        pas = ci // len(prog)
        deg, size = prog[ci % len(prog)]
        chord = [_deg(scale, deg + 2 * i) for i in range(size)]
        root = key + chord[0]
        t0 = b * bar

        if b % bpc == 0:                                         # pad + long bass once per chord
            pad = sorted(set(_fold(key + s, c["pad_lo"]) for s in chord))
            pad = [_fold(root, c["pad_lo"] - 12)] + pad
            add("pad", t0, _pad(pad, bpc * bar, sr))
            if c["bass"] == "long":
                add("bass", t0, note("bass", _fold(root, c["bass_lo"]), int((bpc * 4 - 0.25) * spb)), 0.9)
        if c["bass"] in _BASS_STYLES:
            br = _fold(root, c["bass_lo"])
            for beat, semi, ln in _BASS_STYLES[c["bass"]]:
                v = 1.0 if beat == 0 else 0.75
                add("bass", t0 + int(beat * spb), note("bass", br + semi, int(ln * spb)), v)

        if c["arp"]:                                             # arpeggio
            tones = sorted(_fold(key + s, c["arp_lo"]) for s in chord)
            tones.append(tones[0] + 12)
            steps = 4 * c["rate"]
            step = spb // c["rate"]
            thin = pas == c["passes"] - 1 and c["passes"] > 2       # last pass a little lighter
            for s in range(steps):
                ix = arp_pat[((b % bpc) * steps + s) % len(arp_pat)]
                if ix is None or (thin and s % 2 == 1):
                    continue
                m = tones[min(ix, len(tones) - 1)]
                v = (1.0 if s == 0 else 0.8 if s % c["rate"] == 0 else 0.65) * rng.uniform(0.9, 1.05)
                pos = t0 + s * step + (rng.randint(-jit, jit + 1) if s else 0)
                add("keys", pos, note(c["arp"], m, int(step * 1.6)), v)

        if pas in c["mel_passes"]:                               # melody, in 4-bar phrases
            pb = b % 4
            if pb == 0:
                a, bb = rng.randint(len(rhythms)), rng.randint(len(rhythms))
                phrase = [a, bb, a, enders[rng.randint(len(enders))]]
            pcs = set((key + s) % 12 for s in chord)
            ch_notes = [m for m in mel_notes if m % 12 in pcs] or mel_notes
            rh = rhythms[phrase[pb]]
            for j, (off, ln) in enumerate(rh):
                if prev is None:
                    prev = ch_notes[len(ch_notes) // 2]
                last = pb == 3 and j == len(rh) - 1
                if last:
                    roots = [m for m in ch_notes if m % 12 == root % 12] or ch_notes
                    m = min(roots, key=lambda q: abs(q - prev))
                elif off in (0, 2) or ln >= 2:
                    m = min(ch_notes, key=lambda q: abs(q - prev) + rng.rand() * 4)
                else:
                    i = min(range(len(mel_notes)), key=lambda q: abs(mel_notes[q] - prev))
                    centre = (len(mel_notes) - 1) / 2.0
                    st = rng.choice([1, 1, 2]) * (1 if (rng.rand() < 0.5 + 0.08 * (centre - i)) else -1)
                    m = mel_notes[int(np.clip(i + st, 0, len(mel_notes) - 1))]
                prev = m
                pos = t0 + int(off * spb) + rng.randint(-jit, jit + 1)
                add("mel", pos, note(c["mel"], m, int(ln * spb * 0.95)), c["mel_vel"] * rng.uniform(0.85, 1.05))

        if c["drums"]:
            for beat in c["drums"]["kick"]:
                add("drums", t0 + int(beat * spb), kick, 0.9 if beat == 0 else 0.6)
            r = c["drums"]["shaker"]
            for s in range(4 * r):
                add("drums", t0 + s * (spb // r) + rng.randint(-jit // 2, jit // 2 + 1), shaker,
                    (0.5 if s % 2 else 0.3) * rng.uniform(0.8, 1.1))

    # mix buses in the frequency domain, then a circular reverb, all in one inverse FFT
    f = np.fft.rfftfreq(N, 1.0 / sr)
    X = np.zeros(len(f), dtype=np.complex128)
    for name, buf in buses.items():
        lvl = c["lv"].get(name, 0.0)
        if lvl <= 0 or not buf.any():
            continue
        fc = c["pad_fc"] if name == "pad" else _BUS_FC[name]
        g = lvl * (_lp_gain(f, fc) if fc else 1.0)
        X += np.fft.rfft(buf) * g
    ir = np.zeros(N)
    r = _reverb_ir(sr, c["rt60"])[:N]
    ir[:len(r)] = r
    X *= (1.0 + c["wet"] * np.fft.rfft(ir)) * _hp_gain(f, 40)
    return np.fft.irfft(X, N)


def make_music(mood, seconds, sr=SR, seed=0):
    """Background music bed for `mood`, exactly int(seconds*sr) samples, peak ~0.9."""
    n = int(seconds * sr)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    if mood not in _MOOD_CFG:
        mood = "calm"
    A = _render_section(mood, seed, sr)
    if n <= len(A):
        out = A[:n].copy()
    else:                                   # alternate two variations, crossfading over the bar line
        secs = [A, _render_section(mood, seed + 1, sr)]
        k = int(0.3 * sr)
        out = np.zeros(n + 2 * k + max(len(A), len(secs[1])) + 2 * k)
        ramp = np.sin(0.5 * np.pi * np.arange(2 * k) / (2 * k)) ** 2
        pos, i = 0, 0
        while pos < n:
            s = secs[i % 2]
            L = len(s)
            seg = s[np.arange(-k, L + k) % L]
            seg[:2 * k] *= ramp
            seg[-2 * k:] *= ramp[::-1]
            out[pos:pos + len(seg)] += seg          # out index 0 == time -k
            pos += L
            i += 1
        out = out[k:k + n]
    fi = min(int(1.5 * sr), n // 2)
    fo = min(int(2.5 * sr), n // 2)
    if fi:
        out[:fi] *= np.sin(0.5 * np.pi * np.arange(fi) / fi) ** 2
    if fo:
        out[n - fo:] *= np.cos(0.5 * np.pi * np.arange(1, fo + 1) / fo) ** 2
    return _norm(out, 0.9)


# =========================================================================== sound effects
def _sfx_knock(sr, rng):
    out = np.zeros(int(0.65 * sr))
    n = int(0.15 * sr)
    t = _t(n, sr)
    for i, (st, a) in enumerate(((0.0, 1.0), (0.19, 0.9), (0.37, 0.95))):
        click = _filt(rng.randn(n), sr, lo=300, hi=2500, pad=0.02) * np.exp(-t / 0.006) * 0.4
        body = (np.sin(TAU * 190 * t) * np.exp(-t / 0.05) + 0.5 * np.sin(TAU * 410 * t) * np.exp(-t / 0.03)
                + 0.3 * np.sin(TAU * 820 * t) * np.exp(-t / 0.015)) * (1 - np.exp(-t / 0.001))
        _place(out, a * (click + body), st * sr)
    return out


def _sfx_door(sr, rng):
    nc = int(1.1 * sr)
    t = _t(nc, sr)
    rate = np.interp(t, [0, 0.3, 0.7, 1.1], [25, 55, 35, 70])
    ph = np.cumsum(rate) / sr
    imp = np.diff(np.floor(ph), prepend=0.0) * rng.uniform(0.6, 1.0, nc)
    kt = _t(int(0.03 * sr), sr)
    ker = (np.sin(TAU * 650 * kt) * np.exp(-kt / 0.008) + 0.7 * np.sin(TAU * 1250 * kt) * np.exp(-kt / 0.005)
           + 0.4 * np.sin(TAU * 2300 * kt) * np.exp(-kt / 0.003))
    creak = np.convolve(imp, ker)[:nc] * np.sin(np.pi * t / 1.1) ** 0.5
    nt = int(0.5 * sr)
    tt = _t(nt, sr)
    thud = (np.sin(TAU * 75 * tt) * np.exp(-tt / 0.12) + 0.6 * np.sin(TAU * 120 * tt) * np.exp(-tt / 0.07)
            + 0.5 * _filt(rng.randn(nt), sr, hi=600, pad=0.05) * np.exp(-tt / 0.03)) * (1 - np.exp(-tt / 0.002))
    out = np.zeros(int(1.8 * sr))
    _place(out, 0.5 * creak / (np.max(np.abs(creak)) + 1e-9), 0)
    _place(out, thud / (np.max(np.abs(thud)) + 1e-9), 1.2 * sr)
    return out


def _sfx_horn(sr, rng):
    out = np.zeros(int(1.0 * sr))
    for st, d in ((0.0, 0.22), (0.32, 0.5)):
        n = int(d * sr)
        t = _t(n, sr)
        x = np.zeros(n)
        for f in (405.0, 507.0):                       # two horns a major third apart
            for k in range(1, 16):
                if f * k > 0.42 * sr:
                    break
                x += np.sin(TAU * f * k * t * (1 + 0.002 * np.sin(TAU * 7 * t))) / k
        env = np.minimum(1, t / 0.01) * np.minimum(1, (d - t) / 0.025)
        _place(out, _filt(x, sr, lo=200, hi=3500, pad=0.02) * env, st * sr)
    return out


def _sfx_car(sr, rng):
    n = int(2.5 * sr)
    t = _t(n, sr)
    f0 = 38 + 22 * np.exp(-((t - 1.1) / 0.6) ** 2)            # engine revs as it passes
    ph = TAU * np.cumsum(f0) / sr
    x = np.zeros(n)
    for k in range(1, 30):
        x += np.sin(k * ph + rng.rand() * TAU) / k ** 0.7 * (1 + 0.3 * rng.rand())
    x += 0.5 * _filt(rng.randn(n), sr, lo=150, hi=900)       # tyre / road noise
    x = _filt(x, sr, lo=40, hi=1800)
    dist = np.exp(-((t - 1.1) / 0.75) ** 2)                   # loud as it passes, then fades away
    return x * (0.15 + 0.85 * dist) * np.minimum(1, t / 0.3) * np.minimum(1, (2.5 - t) / 0.4)


def _bell_strike(f0, sr, n, decay=1.2):
    return _partials(f0, n, sr, [(1.0, 1.0, decay), (1.006, 0.8, decay * 0.9), (2.6, 0.4, decay * 0.4),
                                 (2.61, 0.3, decay * 0.35), (4.3, 0.15, decay * 0.15)], attack=0.0008)


def _sfx_bell(sr, rng):
    out = np.zeros(int(2.2 * sr))
    strike = _bell_strike(2100.0, sr, int(1.4 * sr))
    for g0 in (0.0, 0.6):
        for j, a in enumerate((1.0, 0.75, 0.6, 0.5)):
            _place(out, a * strike, (g0 + 0.07 * j) * sr)
    return out


def _sfx_phone(sr, rng):
    out = np.zeros(int(2.4 * sr))
    s1 = _bell_strike(1320.0, sr, int(0.3 * sr), 0.25)
    s2 = _bell_strike(1570.0, sr, int(0.3 * sr), 0.25)
    for g0 in (0.0, 1.2):
        for j in range(20):                                    # 25 Hz bell trill for 0.8 s
            _place(out, (s1 if j % 2 == 0 else s2) * 0.6, (g0 + j * 0.04) * sr)
    return out


def _sfx_laugh(sr, rng):
    out = np.zeros(int(1.2 * sr))
    form = [(800, 90, 1.0), (1200, 110, 0.6), (2600, 160, 0.25)]
    for i in range(5):
        d = 0.13
        n = int(d * sr)
        t = _t(n, sr)
        f0 = (290 - 18 * i) * (1 - 0.12 * t / d) * (1 + 0.01 * rng.randn())
        v = _voiced(np.full(n, 1.0) * f0, form, sr, nharm=24)
        br = _filt(rng.randn(n), sr, lo=500, hi=3000, pad=0.02) * 0.08
        env = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 0.7
        h = int(0.035 * sr)
        hn = _filt(rng.randn(h), sr, lo=800, hi=3500, pad=0.02) * 0.12 * np.hanning(h)
        st = 0.03 + i * 0.2
        a = 1.0 - 0.12 * i
        _place(out, a * hn, (st - 0.03) * sr)
        _place(out, a * (v / 3.0 + br) * env, st * sr)
    return out


def _sfx_applause(sr, rng):
    n = int(2.5 * sr)
    t = _t(n, sr)
    kn = int(0.04 * sr)
    kt = _t(kn, sr)
    out = np.zeros(n)
    for lo, hi in ((600, 1800), (900, 2600), (1200, 3500), (700, 4000)):
        ker = _filt(rng.randn(kn), sr, lo=lo, hi=hi, pad=0.02) * np.exp(-kt / 0.008) * (1 - np.exp(-kt / 0.0008))
        imp = np.zeros(n)
        times = rng.randint(0, n, int(2.5 * 12))
        imp[times] = rng.uniform(0.3, 1.0, len(times))
        L = n + kn
        out += np.fft.irfft(np.fft.rfft(imp, L) * np.fft.rfft(ker, L), L)[:n]
    return out * np.minimum(1, t / 0.2) * np.minimum(1, (2.5 - t) / 0.8)


def _sfx_whistle(sr, rng):
    out = np.zeros(int(1.2 * sr))
    for st, d, pts in ((0.0, 0.35, [1200, 2600]), (0.45, 0.65, [1100, 2700, 900])):
        n = int(d * sr)
        t = _t(n, sr)
        f = np.exp(np.interp(t, np.linspace(0, d, len(pts)), np.log(pts)))
        f *= 1 + 0.004 * np.sin(TAU * 6 * t)
        ph = TAU * np.cumsum(f) / sr
        x = np.sin(ph) + 0.05 * np.sin(2 * ph)
        x += 0.06 * _tv_band(rng.randn(n), f, 0.3, sr)
        env = np.minimum(1, t / 0.02) * np.minimum(1, (d - t) / 0.04)
        _place(out, x * env, st * sr)
    return out


def _sfx_footsteps(sr, rng):
    out = np.zeros(int(2.3 * sr))
    n = int(0.25 * sr)
    t = _t(n, sr)
    for i in range(5):
        f = 70 * (1 - 0.3 * t / 0.25)
        thump = np.sin(TAU * np.cumsum(f) / sr) * np.exp(-t / 0.05) * (1 - np.exp(-t / 0.002))
        heel = _filt(rng.randn(n), sr, lo=200, hi=1500, pad=0.02) * np.exp(-t / 0.012) * 0.5
        scuff = _filt(rng.randn(n), sr, lo=1500, hi=5000, pad=0.02) * np.exp(-np.maximum(t - 0.04, 0) / 0.02) \
            * (t > 0.04) * 0.08
        _place(out, (1.0 if i % 2 == 0 else 0.8) * (thump + heel + scuff), (0.02 + i * 0.42) * sr)
    return out


def _sfx_rain(sr, rng):
    n = int(3.0 * sr)
    t = _t(n, sr)
    hiss = _filt(rng.randn(n), sr, lo=800, hi=7000) * 0.3
    hiss *= 0.8 + 0.2 * _smooth_rand(rng, n, sr, 3)
    drops = np.zeros(n)
    kn = int(0.02 * sr)
    kt = _t(kn, sr)
    for f in (2200.0, 3100.0, 4300.0):
        ker = np.sin(TAU * f * kt * (1 + 2 * kt)) * np.exp(-kt / 0.004)
        imp = np.zeros(n)
        times = rng.randint(0, n, int(3.0 * 45))
        imp[times] = rng.uniform(0.05, 0.35, len(times))
        drops += np.convolve(imp, ker)[:n]
    return (hiss + drops) * np.minimum(1, t / 0.4) * np.minimum(1, (3.0 - t) / 0.8)


def _sfx_thunder(sr, rng):
    n = int(3.0 * sr)
    t = _t(n, sr)
    crack = _filt(rng.randn(n), sr, lo=100, hi=4000) * np.exp(-t / 0.08) * 0.6
    brown = np.cumsum(rng.randn(n))
    rumble = _filt(brown, sr, lo=25, hi=220)
    rumble /= np.max(np.abs(rumble)) + 1e-9
    mod = 0.3 + _smooth_rand(rng, n, sr, 4)
    env = np.minimum(1, t / 0.05) * np.exp(-t / 1.0)
    out = crack + rumble * mod * env * 1.2
    return out * np.minimum(1, (3.0 - t) / 0.3)


def _sfx_birds(sr, rng):
    out = np.zeros(int(1.6 * sr))
    chirps = [(0.0, 0.07, [3200, 4800]), (0.1, 0.07, [3300, 4900]), (0.2, 0.08, [3100, 4700])]
    chirps += [(0.7 + 0.055 * j, 0.04, [4200, 3600]) for j in range(6)]
    chirps += [(1.25, 0.2, [2800, 4600, 3500])]
    for st, d, pts in chirps:
        n = int(d * sr)
        t = _t(n, sr)
        f = np.exp(np.interp(t, np.linspace(0, d, len(pts)), np.log(pts))) * (1 + 0.02 * rng.randn())
        ph = TAU * np.cumsum(f) / sr
        x = (np.sin(ph) + 0.15 * np.sin(2 * ph)) * np.sin(np.pi * t / d) ** 2
        _place(out, x * rng.uniform(0.7, 1.0), st * sr)
    return out


def _sfx_dog(sr, rng):
    out = np.zeros(int(0.75 * sr))
    form = [(600, 200, 1.0), (1300, 250, 0.7), (2400, 300, 0.3)]
    for st, low in ((0.0, 1.0), (0.32, 0.92)):
        d = 0.18
        n = int(d * sr)
        t = _t(n, sr)
        f0 = np.interp(t, [0, 0.04, d], [380, 520, 330]) * low
        f0 = f0 * (1 + 0.05 * (_smooth_rand(rng, n, sr, 80) - 0.5))
        v = _voiced(f0, form, sr, nharm=20, tilt=0.3) / 3.0
        nz = _filt(rng.randn(n), sr, lo=400, hi=2500, pad=0.02) * 0.35
        env = np.minimum(1, t / 0.008) * np.where(t < 0.03, 1.0, np.exp(-(t - 0.03) / 0.06))
        _place(out, (v + nz) * env, st * sr)
    return out


def _sfx_cat(sr, rng):
    d = 0.9
    n = int(d * sr)
    t = _t(n, sr)
    tp = [0, 0.25, 0.6, d]
    f0 = np.interp(t, tp, [480, 640, 560, 420]) * (1 + 0.015 * np.sin(TAU * 6 * t))
    F1 = np.interp(t, tp, [450, 900, 800, 500])
    F2 = np.interp(t, tp, [2100, 1500, 1300, 1000])
    x = _voiced(f0, [(F1, 150, 1.0), (F2, 200, 0.7), (2800, 250, 0.25)], sr, nharm=18, tilt=0.3)
    att = np.sin(0.5 * np.pi * np.clip(t / 0.06, 0, 1))
    rel = np.clip((d - t) / 0.2, 0, 1)
    return x * att * rel


def _sfx_pop(sr, rng):
    n = int(0.15 * sr)
    t = _t(n, sr)
    f = 150 + 750 * np.exp(-t / 0.015)
    x = np.sin(TAU * np.cumsum(f) / sr) * np.exp(-t / 0.02)
    x += _filt(rng.randn(n), sr, lo=1000, pad=0.02) * np.exp(-t / 0.002) * 0.6
    return x * (1 - np.exp(-t / 0.0005))


def _sfx_whoosh(sr, rng):
    d = 0.9
    n = int(d * sr)
    t = _t(n, sr)
    c = np.exp(np.interp(t, [0, 0.4, d], np.log([300, 2500, 600])))
    x = _tv_band(rng.randn(n), c, 0.8, sr)
    env = np.where(t < 0.4, np.sin(0.5 * np.pi * t / 0.4) ** 2, np.cos(0.5 * np.pi * (t - 0.4) / (d - 0.4)) ** 2)
    return x * env


def _sfx_ding(sr, rng):
    n = int(1.5 * sr)
    x = _partials(1318.5, n, sr, [(1, 1.0, 1.2), (2.0, 0.3, 0.6), (2.76, 0.25, 0.35), (5.4, 0.08, 0.12)],
                  attack=0.001)
    return x * _rel_env(n, n, sr, 0.1)


def _sfx_splash(sr, rng):
    n = int(1.3 * sr)
    t = _t(n, sr)
    c = np.exp(np.interp(t, [0, 0.5, 1.3], np.log([3000, 1200, 900])))
    hit = _tv_band(rng.randn(n), c, 1.2, sr) * np.minimum(1, t / 0.005) * np.exp(-t / 0.15)
    out = hit
    for _ in range(40):
        st = rng.uniform(0.08, 1.0)
        d = rng.uniform(0.015, 0.03)
        bn = int(d * 4 * sr)
        bt = _t(bn, sr)
        f0 = rng.uniform(600, 2000)
        b = np.sin(TAU * np.cumsum(f0 * (1 + 0.3 * bt / (4 * d))) / sr) * np.exp(-bt / d)
        _place(out, b * rng.uniform(0.05, 0.25) * np.exp(-st / 0.5), st * sr)
    return out


def _sfx_clock(sr, rng):
    out = np.zeros(int(2.0 * sr))
    n = int(0.06 * sr)
    t = _t(n, sr)
    exc = rng.randn(n) * np.exp(-t / 0.0015)
    tick = (np.sin(TAU * 3200 * t) * np.exp(-t / 0.006) + 0.6 * np.sin(TAU * 5100 * t) * np.exp(-t / 0.004)
            + 0.5 * np.sin(TAU * 1200 * t) * np.exp(-t / 0.01)) + 0.3 * exc
    tock = (np.sin(TAU * 2000 * t) * np.exp(-t / 0.008) + 0.6 * np.sin(TAU * 3300 * t) * np.exp(-t / 0.005)
            + 0.5 * np.sin(TAU * 900 * t) * np.exp(-t / 0.012)) + 0.3 * exc
    for i in range(4):
        _place(out, (tick if i % 2 == 0 else 0.8 * tock), (0.02 + 0.5 * i) * sr)
    return out


def _sfx_wind(sr, rng):
    n = int(3.0 * sr)
    t = _t(n, sr)
    c = 250 + 650 * _smooth_rand(rng, n, sr, 1.5)
    x = _tv_band(rng.randn(n), c, 0.6, sr)
    x += 0.4 * _filt(rng.randn(n), sr, hi=400)
    gust = 0.4 + 0.6 * _smooth_rand(rng, n, sr, 1.2)
    return x * gust * np.minimum(1, t / 0.6) * np.minimum(1, (3.0 - t) / 1.0)


def _sfx_crowd(sr, rng):
    n = int(3.0 * sr)
    t = _t(n, sr)
    vowels = [(800, 1200), (500, 1900), (300, 2300), (500, 900), (350, 800)]
    out = np.zeros(n)
    w = int(0.03 * sr)
    for _ in range(8):
        f0 = rng.uniform(110, 240) * (0.85 + 0.3 * _smooth_rand(rng, n, sr, 2))
        bounds = np.cumsum(rng.uniform(0.12, 0.25, 40))
        bounds = bounds[bounds < 3.0]
        seg = np.searchsorted(bounds, t)
        vi = rng.randint(0, len(vowels), len(bounds) + 1)[seg]
        F1 = np.convolve(np.array([vowels[i][0] for i in range(5)], float)[vi], np.ones(w) / w, "same")
        F2 = np.convolve(np.array([vowels[i][1] for i in range(5)], float)[vi], np.ones(w) / w, "same")
        starts = np.concatenate([[0], bounds])[seg]
        ends = np.concatenate([bounds, [3.0]])[seg]
        syl = np.sin(np.pi * np.clip((t - starts) / np.maximum(ends - starts, 1e-3), 0, 1)) ** 0.8
        talk = _smooth_rand(rng, n, sr, 0.8) > 0.3                    # pauses between phrases
        v = _voiced(f0, [(F1, 120, 1.0), (F2, 150, 0.6)], sr, nharm=14)
        out += v * syl * (0.3 + 0.7 * talk) * rng.uniform(0.4, 1.0)
    out = _filt(out, sr, lo=150, hi=3000)
    out /= np.max(np.abs(out)) + 1e-9
    out += 0.25 * _filt(rng.randn(n), sr, lo=300, hi=2500) * (0.6 + 0.4 * _smooth_rand(rng, n, sr, 4))
    return out * np.minimum(1, t / 0.5) * np.minimum(1, (3.0 - t) / 0.8)


_SFX_FUNCS = {name: globals()["_sfx_" + name] for name in SFX}
_SFX_CACHE = {}


def make_sfx(name, sr=SR):
    """A sound effect by name (see SFX). Raises KeyError for an unknown name."""
    name = str(name).lower().strip()
    fn = _SFX_FUNCS[name]
    key = (name, sr)
    if key not in _SFX_CACHE:
        rng = np.random.RandomState(sum(ord(ch) for ch in name) * 101 + 7)
        x = np.asarray(fn(sr, rng), dtype=np.float64)
        tail = min(len(x), int(0.01 * sr))
        if tail:
            x[-tail:] *= np.linspace(1, 0, tail)
        _SFX_CACHE[key] = _norm(x, 0.9)
    return _SFX_CACHE[key].copy()


# =========================================================================== text -> names
_DEV = "\u0900-\u097F"


def _rx(en=(), hi=()):
    """English fragments get word boundaries; Hindi (Devanagari) stems must start a word."""
    parts = []
    if en:
        parts.append(r"\b(?:%s)\b" % "|".join(en))
    if hi:
        parts.append(r"(?<![%s])(?:%s)" % (_DEV, "|".join(hi)))
    return "|".join(parts)


SFX_WORDS = [
    ("knock", _rx([r"knock(?:s|ed|ing)?", r"rap(?:s|ping)? on", r"dastak", r"khat\s*-?\s*khat", r"thak\s*-?\s*thak"],
                  [r"दस्तक", r"खट\s*-?\s*खट", r"ठक\s*-?\s*ठक", r"खटखट"])),
    ("door", _rx([r"doors?", r"creak(?:s|ing|y|ed)?", r"slam(?:s|med|ming)?", r"darwaz[ae]\w*"],
                 [r"दरवाज़", r"दरवाज", r"किवाड़", r"द्वार"])),
    ("horn", _rx([r"horns?", r"honk(?:s|ed|ing)?", r"beep\s*-?\s*beep", r"pon\s*-?\s*pon"],
                 [r"हॉर्न", r"हार्न", r"होर्न", r"भोंपू", r"पों\s*-?\s*पों"])),
    ("car", _rx([r"cars?", r"engines?", r"vroom\w*", r"traffic", r"motor(?:bike|cycle)?s?", r"scooters?",
                 r"bus(?:es)?", r"trucks?", r"gaadi", r"gadi"],
                [r"गाड़ी", r"गाडी", r"कार(?![%s])" % _DEV, r"इंजन", r"ट्रैफ़िक", r"ट्रैफिक", r"मोटर", r"स्कूटर", r"बस(?![%s])" % _DEV])),
    ("bell", _rx([r"bells?", r"door\s*bells?", r"ding\s*-?\s*dong", r"ghanti"],
                 [r"घंटी", r"घण्टी", r"टन\s*-?\s*टन"])),
    ("phone", _rx([r"(?:tele)?phones?", r"mobiles?", r"cell\s*phones?", r"ring\s*tones?", r"fone"],
                  [r"फ़ोन", r"फोन", r"मोबाइल", r"टेलीफ़ोन", r"टेलीफोन"])),
    ("laugh", _rx([r"laugh\w*", r"giggl\w*", r"chuckl\w*", r"ha\s*-?\s*ha(?:\s*-?\s*ha)*", r"hans(?:na|ta|ti|te|i)", r"has(?:na|ta|ti|te)"],
                  [r"हँस", r"हंस", r"ठहाक", r"हा\s*-?\s*हा", r"खिलखिला"])),
    ("applause", _rx([r"applau\w*", r"clap\w*", r"cheer(?:s|ing|ed)?", r"taali\w*", r"tali(?:yan)?"],
                     [r"ताली", r"तालि", r"तालियां", r"तालियाँ"])),
    ("whistle", _rx([r"whistl\w*", r"seeti", r"siti"], [r"सीटी", r"सिटी"])),
    ("footsteps", _rx([r"foot\s*steps?", r"footfalls?", r"steps?\s+(?:approach\w*|closer|coming)", r"walking",
                       r"kadam\w*", r"aahat"],
                      [r"क़दम", r"कदम", r"आहट", r"पैरों\s+की"])),
    ("rain", _rx([r"rain(?:s|ing|drops?|fall|y|ed)?", r"drizzl\w*", r"downpour", r"baa?rish", r"barsaat"],
                 [r"बारिश", r"बरसात", r"वर्षा", r"बूँद", r"बूंद", r"बरस"])),
    ("thunder", _rx([r"thunder\w*", r"lightning", r"storm\w*", r"garaj\w*"],
                    [r"गरज", r"गड़गड़", r"कड़क", r"तूफ़ान", r"तूफान"])),
    ("birds", _rx([r"birds?", r"chirp\w*", r"tweet\w*", r"sparrows?", r"cuckoo", r"songbirds?", r"chidiya"],
                  [r"चिड़िया", r"चिड़ियों", r"चिड़िय", r"चिडिय", r"पक्षी", r"परिंद", r"चहचह", r"कोयल"])),
    ("dog", _rx([r"dogs?", r"pupp(?:y|ies)", r"bark(?:s|ed|ing)?", r"woof\w*", r"bow\s*-?\s*wow", r"kutt[ae]", r"bhow"],
                [r"कुत्त", r"भौं", r"पिल्ल"])),
    ("cat", _rx([r"cats?", r"kitt(?:en|ens|y|ies)", r"meow\w*", r"miaow\w*", r"billi"],
                [r"बिल्ली", r"म्याऊ", r"म्याउ", r"बिल्लि"])),
    ("pop", _rx([r"pop(?:s|ped|ping)?", r"balloons?", r"bursts?", r"phat"],
                [r"गुब्बार", r"फट(?:ा|ी|े)?(?![%s])" % _DEV])),
    ("whoosh", _rx([r"whoosh\w*", r"swoosh\w*", r"swish\w*", r"zoom(?:s|ed|ing)?", r"whizz?\w*", r"zips?", r"sarr+"],
                   [r"सर्र", r"सन्न", r"सनसन", r"फ़ुर्र", r"फुर्र", r"ज़ूम", r"जूम"])),
    ("ding", _rx([r"ding(?!\s*-?\s*dong)", r"chimes?", r"notifications?", r"ting"], [r"टिंग", r"डिंग"])),
    ("splash", _rx([r"splash\w*", r"plop\w*", r"splosh\w*", r"(?:dives?|jumps?|falls?)\s+in(?:to)?\s+(?:the\s+)?"
                    r"(?:water|river|pond|pool|lake)", r"chhapak", r"chapak"],
                   [r"छपाक", r"छप\s*-?\s*छप", r"छपछप"])),
    ("clock", _rx([r"clocks?", r"tick(?:s|ing)?", r"tock", r"tick\s*-?\s*tock", r"ghadi", r"ghari"],
                  [r"घड़ी", r"घडी", r"टिक"])),
    ("wind", _rx([r"wind(?:s|y)?", r"breeze\w*", r"gusts?", r"gale", r"blizzard", r"storm\w*", r"hawa", r"aandhi"],
                 [r"हवा", r"आंधी", r"आँधी", r"तूफ़ान", r"तूफान", r"सांय", r"साँय", r"सायं\s*-?\s*सायं"])),
    ("crowd", _rx([r"crowds?", r"murmur\w*", r"chatter\w*", r"people\s+talking", r"bustl\w*", r"markets?",
                   r"bazaar", r"bheed", r"shor"],
                  [r"भीड़", r"भीड", r"शोरगुल", r"शोर", r"बाज़ार", r"बाजार", r"मेला", r"मेले"])),
]
_SFX_RX = [(name, re.compile(rx, re.IGNORECASE)) for name, rx in SFX_WORDS]

# when the first sound is found, the second is dropped unless the extra regex also matches
_SUPPRESS = [
    ("knock", "door", re.compile(r"creak|slam|open|close|shut|खुल|बंद", re.I)),
    ("horn", "car", re.compile(r"engine|vroom|traffic|passing|इंजन|ट्रैफ", re.I)),
    ("phone", "bell", re.compile(r"bicycle|cycle|school|temple|church|साइकिल|स्कूल|मंदिर", re.I)),
    ("bell", "door", re.compile(r"creak|slam|open|close|shut|खुल|बंद", re.I)),
    ("thunder", "wind", re.compile(r"wind|breeze|gust|हवा|आंधी|आँधी", re.I)),
]


def find_sfx(text):
    """Sound effects named in a free-text cue, in order of appearance (max 3).
    find_sfx("SFX: car horn honks twice") -> ["horn"]"""
    text = str(text or "")
    hits = []
    for name, rx in _SFX_RX:
        m = rx.search(text)
        if m:
            hits.append((m.start(), name))
    names = [n for _, n in sorted(hits)]
    for keep, drop, unless in _SUPPRESS:
        if keep in names and drop in names and not unless.search(text):
            names.remove(drop)
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out[:3]


_MOOD_WORDS = [  # order = priority when scores tie
    ("sad", _rx([r"sad\w*", r"cr(?:y|ies|ied|ying)", r"tears?", r"lost", r"sorry", r"alone", r"lonely", r"died",
                 r"death", r"dead", r"hurt\w*", r"broken", r"goodbye", r"grief", r"weep\w*", r"unhappy", r"miserable",
                 r"dukh\w*", r"udaas"],
                [r"दुख", r"दुःख", r"उदास", r"रोन", r"रोया", r"रोई", r"रोता", r"रोती", r"रोते", r"रो\s+(?:रह|पड़)",
                 r"आंसू", r"आँसू", r"माफ़", r"माफ", r"अकेल", r"खो\s+(?:गया|गई|गए)", r"खोया", r"दर्द", r"बिछड़", r"गम", r"ग़म"])),
    ("mystery", _rx([r"dark\w*", r"secrets?", r"nights?", r"myster\w*", r"shadows?", r"ghosts?", r"strange", r"whisper\w*",
                     r"hidden", r"clues?", r"detective", r"scar(?:y|ed)", r"fear", r"afraid", r"haunted", r"spooky",
                     r"raat", r"rahasya", r"bhoot"],
                    [r"अंधेर", r"अँधेर", r"रात", r"रहस्य", r"राज़", r"गुप्त", r"साया", r"भूत", r"डर", r"अजीब", r"छुप",
                     r"सुराग", r"जासूस"])),
    ("adventure", _rx([r"adventur\w*", r"run(?:s|ning)?", r"ran", r"race\w*", r"brave\w*", r"hero\w*", r"journey\w*",
                       r"quest", r"explor\w*", r"jungle", r"forest", r"treasure", r"chas(?:e|ed|ing)", r"fight\w*",
                       r"rescue\w*", r"mountains?", r"climb\w*", r"daud", r"bahadur"],
                      [r"दौड़", r"दौड", r"भाग", r"बहादुर", r"साहस", r"हिम्मत", r"रेस", r"जंगल", r"खज़ाना", r"खजाना",
                       r"सफ़र", r"सफर", r"यात्रा", r"खोज", r"पीछा", r"बचा", r"पहाड़", r"वीर"])),
    ("playful", _rx([r"fun", r"funny", r"play\w*", r"party", r"parties", r"danc\w*", r"games?", r"silly", r"jok\w*",
                     r"jump\w*", r"bounc\w*", r"toys?", r"picnic", r"tickl\w*", r"khel\w*", r"masti"],
                    [r"खेल", r"मज़ा", r"मजा", r"मस्ती", r"पार्टी", r"नाच", r"डांस", r"शरारत", r"चुटकुल", r"उछल", r"खिलौन",
                     r"पिकनिक"])),
    ("happy", _rx([r"happ(?:y|ily|iness)", r"joy\w*", r"smil\w*", r"laugh\w*", r"celebrat\w*", r"birthday", r"love\w*",
                   r"wonderful", r"great", r"yay", r"hooray", r"sunny", r"gifts?", r"wins?", r"won", r"glad", r"cheer\w*",
                   r"khush\w*"],
                  [r"खुश", r"ख़ुश", r"मुस्कान", r"मुस्कुरा", r"मुस्करा", r"हँस", r"हंस", r"जन्मदिन", r"बधाई", r"प्यार",
                   r"जीत", r"त्योहार", r"उत्सव", r"आनंद"])),
    ("poem", _rx([r"poem\w*", r"poetry", r"verses?", r"rhym\w*", r"kavita"], [r"कविता", r"ग़ज़ल", r"गज़ल", r"छंद"])),
]
_MOOD_RX = [(m, re.compile(rx, re.IGNORECASE)) for m, rx in _MOOD_WORDS]


def guess_mood(text):
    """Pick a music mood from the words in `text` (English or Hindi); default "calm"."""
    text = str(text or "")
    best, score = "calm", 0
    for mood, rx in _MOOD_RX:
        s = len(rx.findall(text))
        if s > score:
            best, score = mood, s
    return best


# =========================================================================== ducking + mixing
def duck(music, speech_mask, sr=SR, low=0.28, attack=0.08, release=0.5):
    """Lower `music` to `low` gain wherever speech_mask is 1 (smooth attack/release, with
    look-ahead so the music is already down when the voice starts)."""
    music = np.asarray(music, dtype=np.float32)
    n = len(music)
    if n == 0:
        return music.copy()
    mask = np.asarray(speech_mask, dtype=np.float32)[:n]
    if len(mask) < n:
        mask = np.concatenate([mask, np.zeros(n - len(mask), dtype=np.float32)])
    hop = max(1, sr // 200)
    nf = -(-n // hop)
    mf = np.concatenate([mask, np.zeros(nf * hop - n, dtype=np.float32)]).reshape(nf, hop).max(axis=1) > 0.5
    look = int(round(attack * sr / hop))
    if look > 0:
        mf = np.convolve(mf[::-1].astype(np.float32), np.ones(look + 1))[:nf][::-1] > 0
    target = np.where(mf, low, 1.0)
    ca = 1.0 - math.exp(-hop / (max(attack, 1e-3) / 3.0 * sr))
    cr = 1.0 - math.exp(-hop / (max(release, 1e-3) / 3.0 * sr))
    gains = np.empty(nf)
    g = 1.0
    for i in range(nf):
        tg = target[i]
        g += (tg - g) * (ca if tg < g else cr)
        gains[i] = g
    gs = np.interp(np.arange(n), np.arange(nf) * hop + hop / 2.0, gains)
    return (music * gs).astype(np.float32)


def _speech_mask(v, sr):
    """1 where the voice track has speech (short-time energy), holes between words bridged."""
    n = len(v)
    fr = max(1, int(0.02 * sr))
    m = -(-n // fr)
    x = np.concatenate([v, np.zeros(m * fr - n, dtype=v.dtype)]).reshape(m, fr)
    rms = np.sqrt(np.mean(x.astype(np.float64) ** 2, axis=1))
    loud = rms[rms > 1e-5]
    if len(loud) == 0:
        return np.zeros(n, dtype=np.float32)
    thr = max(0.004, 0.06 * float(np.percentile(loud, 95)))
    act = (rms > thr).astype(np.float32)
    hold = max(1, int(0.3 / 0.02))
    act = np.convolve(act, np.ones(hold))[:m] > 0
    return np.repeat(act.astype(np.float32), fr)[:n]


def _limit(x, sr, ceiling=0.9):
    """Gentle limiter: smooth gain reduction on loud 10 ms blocks, then a soft tanh knee."""
    n = len(x)
    if n == 0:
        return x
    fr = max(1, int(0.01 * sr))
    m = -(-n // fr)
    pk = np.abs(np.concatenate([x, np.zeros(m * fr - n)])).reshape(m, fr).max(axis=1)
    g = np.minimum(1.0, ceiling / np.maximum(pk, 1e-9))
    gm = g.copy()
    for s in (1, 2, 3):                              # spread the reduction a little each side
        gm[s:] = np.minimum(gm[s:], g[:-s])
        gm[:-s] = np.minimum(gm[:-s], g[s:])
    gm = np.convolve(np.pad(gm, 3, mode="edge"), np.ones(7) / 7.0, mode="valid")
    x = x * np.interp(np.arange(n), np.arange(m) * fr + fr / 2.0, gm)
    thr = 0.85
    ax = np.abs(x)
    over = ax > thr
    x[over] = np.sign(x[over]) * (thr + (1 - thr) * np.tanh((ax[over] - thr) / (1 - thr)))
    return x


def mix(voice_int16, music=None, music_level=0.16, sfx_events=(), sr=SR):
    """Voice track + ducked music bed + sound effects -> int16, same length as the voice.
    sfx_events: (start_seconds, name, level) tuples (level optional, default 0.5)."""
    v = np.asarray(voice_int16)
    n = len(v)
    if n == 0:
        return np.zeros(0, dtype=np.int16)
    vf = v.astype(np.float32) / 32768.0
    out = vf.astype(np.float64)
    if music is not None and len(music) > 0 and music_level > 0:
        mu = np.asarray(music, dtype=np.float32)
        if len(mu) < n:
            mu = np.tile(mu, -(-n // len(mu)))
        mu = duck(mu[:n], _speech_mask(vf, sr), sr)
        out += music_level * mu
    for ev in sfx_events or ():
        try:
            st, name = float(ev[0]), ev[1]
            level = float(ev[2]) if len(ev) > 2 else 0.5
            s = make_sfx(name, sr) * level
        except (KeyError, ValueError, TypeError, IndexError):
            continue
        i = int(round(st * sr))
        if i < 0:
            s, i = s[-i:], 0
        if i >= n or len(s) == 0:
            continue
        s = s[:n - i]
        out[i:i + len(s)] += s
    out = _limit(np.nan_to_num(out), sr)
    return np.clip(np.round(out * 32767.0), -32767, 32767).astype(np.int16)


# =========================================================================== CLI
def _write_wav(path, x, sr=SR):
    x = np.asarray(x)
    if x.dtype != np.int16:
        x = np.clip(np.round(np.asarray(x, dtype=np.float64) * 32767.0), -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


def _demo(outdir):
    os.makedirs(outdir, exist_ok=True)
    for mood in MOODS:
        t = time.time()
        m = make_music(mood, 20)
        _write_wav(os.path.join(outdir, "music_%s.wav" % mood), m)
        print("music_%-10s %.2fs  peak %.3f  (%.2fs to make)" % (mood, len(m) / SR, np.max(np.abs(m)), time.time() - t))
    for name in SFX:
        t = time.time()
        s = make_sfx(name)
        _write_wav(os.path.join(outdir, "sfx_%s.wav" % name), s)
        print("sfx_%-12s %.2fs  peak %.3f  (%.2fs to make)" % (name, len(s) / SR, np.max(np.abs(s)), time.time() - t))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "demo":
        _demo(sys.argv[2])
    else:
        print("usage: python audio_fx.py demo OUTDIR")
        sys.exit(1)
