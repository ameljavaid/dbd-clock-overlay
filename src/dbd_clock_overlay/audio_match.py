"""Match short sound clips in a live stereo stream (pure numpy, unit-tested).

Each caption is a reference clip the player records themselves from their own game
(sound_captions/<Caption text>.wav). We compare band-energy spectrograms with
normalised correlation, so it only fires on sounds the PC is actually playing.
"""
from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 16000
FRAME = 512
HOP = 256
BANDS = 32


def to_mono_16k(samples: np.ndarray, rate: int) -> np.ndarray:
    x = samples.mean(axis=1) if samples.ndim == 2 else samples
    if rate != RATE:
        n = int(len(x) * RATE / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x.astype(np.float32)


def band_spectrogram(x: np.ndarray) -> np.ndarray:
    """(frames, BANDS) log band energies."""
    if len(x) < FRAME:
        return np.zeros((0, BANDS), dtype=np.float32)
    n = 1 + (len(x) - FRAME) // HOP
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(FRAME).astype(np.float32)
    mag = np.abs(np.fft.rfft(frames, axis=1))
    edges = np.unique(np.geomspace(2, mag.shape[1] - 1, BANDS + 1).astype(int))
    bands = np.stack([mag[:, a:b].sum(axis=1) for a, b in zip(edges[:-1], edges[1:])], axis=1)
    if bands.shape[1] < BANDS:
        bands = np.pad(bands, ((0, 0), (0, BANDS - bands.shape[1])))
    return np.log1p(bands).astype(np.float32)


def _z(a: np.ndarray) -> np.ndarray:
    v = a.ravel()
    sd = v.std()
    return (v - v.mean()) / sd if sd > 1e-6 else np.zeros_like(v)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    dtype = {1: np.int8, 2: np.int16, 4: np.int32}[width]
    data = np.frombuffer(raw, dtype=dtype).astype(np.float32) / float(np.iinfo(dtype).max)
    return (data.reshape(-1, ch) if ch > 1 else data), rate


@dataclass
class Hit:
    caption: str
    score: float
    direction: str  # "left" | "right" | "centre"


class CaptionMatcher:
    def __init__(self, threshold: float = 0.72, cooldown_s: float = 2.0) -> None:
        self.templates: list[tuple[str, np.ndarray]] = []
        self.threshold, self.cooldown = threshold, cooldown_s
        self.spec = np.zeros((0, BANDS), dtype=np.float32)
        self.stereo: list[tuple[float, float]] = []  # per-hop (left rms, right rms)
        self.tail = np.zeros(0, dtype=np.float32)
        self.t = 0.0
        self.last_fired: dict[str, float] = {}

    def add(self, caption: str, samples: np.ndarray, rate: int) -> None:
        s = band_spectrogram(to_mono_16k(samples, rate))
        # trim silence at both ends so timing of the recording doesn't matter
        energy = s.sum(axis=1)
        keep = np.where(energy > energy.max() * 0.2)[0] if len(energy) else []
        if len(keep):
            s = s[keep[0]:keep[-1] + 1]
        if len(s) >= 3:
            self.templates.append((caption, s))

    def load_folder(self, folder: Path) -> int:
        for f in sorted(folder.glob("*.wav")):
            try:
                data, rate = read_wav(f)
                self.add(f.stem, data, rate)
            except Exception:  # noqa: BLE001
                continue
        return len(self.templates)

    @property
    def max_len(self) -> int:
        return max((len(t) for _, t in self.templates), default=0)

    def feed(self, chunk: np.ndarray, rate: int) -> list[Hit]:
        """chunk: (n, 2) float stereo. Returns captions that fired in this chunk."""
        if not self.templates:
            return []
        self.t += len(chunk) / rate
        if chunk.ndim == 2 and chunk.shape[1] >= 2:
            lr = (float(np.sqrt((chunk[:, 0] ** 2).mean())), float(np.sqrt((chunk[:, 1] ** 2).mean())))
        else:
            r = float(np.sqrt((chunk ** 2).mean()))
            lr = (r, r)
        mono = np.concatenate([self.tail, to_mono_16k(chunk, rate)])
        new = band_spectrogram(mono)
        used = len(new) * HOP
        self.tail = mono[used:] if used else mono
        if not len(new):
            return []
        self.stereo.extend([lr] * len(new))
        keep = self.max_len * 2 + len(new)
        self.spec = np.concatenate([self.spec, new])[-keep:]
        self.stereo = self.stereo[-keep:]

        hits: list[Hit] = []
        for caption, tpl in self.templates:
            n = len(tpl)
            if len(self.spec) < n or self.t - self.last_fired.get(caption, -1e9) < self.cooldown:
                continue
            zt = _z(tpl - tpl.min(axis=0))
            # remove the steady background (noise floor per band) before comparing
            floor = np.percentile(self.spec, 20, axis=0)
            best, best_end = 0.0, 0
            # only test windows that end inside the newly added frames
            for end in range(max(n, len(self.spec) - len(new) + 1), len(self.spec) + 1):
                win = np.clip(self.spec[end - n:end] - floor, 0, None)
                s = float(np.dot(_z(win), zt) / zt.size)
                if s > best:
                    best, best_end = s, end
            if best >= self.threshold:
                seg = self.stereo[best_end - n:best_end]
                left = sum(a for a, _ in seg)
                right = sum(b for _, b in seg)
                tot = left + right or 1.0
                bal = (right - left) / tot
                direction = "right" if bal > 0.2 else "left" if bal < -0.2 else "centre"
                self.last_fired[caption] = self.t
                hits.append(Hit(caption, best, direction))
        return hits
