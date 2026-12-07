"""Read-only inputs: screen pixels (mss), Windows OCR, and system audio loopback.

Nothing here touches the game process - it only sees what the monitor and speakers show.
"""
from __future__ import annotations

import asyncio

import numpy as np


class Screen:
    """Grab one monitor as an RGB numpy array. Create one per thread (mss is thread-local)."""

    def __init__(self, monitor: int = 1) -> None:
        import mss

        self._sct = mss.mss()
        self.mon = self._sct.monitors[monitor]

    @property
    def size(self) -> tuple[int, int]:
        return self.mon["width"], self.mon["height"]

    def grab(self, box: dict | None = None) -> np.ndarray:
        shot = self._sct.grab(box or self.mon)
        arr = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return arr[..., 2::-1].copy()  # BGRA -> RGB

    def grab_fraction(self, box: list[float]) -> np.ndarray:
        l, t, w, h = box
        m = self.mon
        return self.grab({"left": m["left"] + int(l * m["width"]), "top": m["top"] + int(t * m["height"]),
                          "width": max(1, int(w * m["width"])), "height": max(1, int(h * m["height"]))})


class Ocr:
    """Windows' built-in OCR (Windows.Media.Ocr). Synchronous wrapper; one per thread."""

    def __init__(self) -> None:
        from winrt.windows.media.ocr import OcrEngine

        self.engine = OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError("Windows OCR isn't available. Add an OCR-capable language such as "
                               "English in Settings > Time & language > Language & region.")
        self.max_dim = OcrEngine.max_image_dimension
        self.loop = asyncio.new_event_loop()

    def read(self, rgb: np.ndarray) -> str:
        return self.loop.run_until_complete(self._read(rgb))

    async def _read(self, rgb: np.ndarray) -> str:
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        h, w = rgb.shape[:2]
        if h < 8 or w < 8:
            return ""
        if h < 60:                                   # small UI text: enlarge so OCR can read it
            from PIL import Image as _Im
            k = min(3.0, 60 / h)
            rgb = np.asarray(_Im.fromarray(np.ascontiguousarray(rgb[..., :3])).resize(
                (int(w * k), int(h * k)), _Im.LANCZOS))
        rgb = np.ascontiguousarray(rgb[: self.max_dim, : self.max_dim, :3])
        h, w = rgb.shape[:2]
        bgra = np.empty((h, w, 4), dtype=np.uint8)
        bgra[..., :3] = rgb[..., ::-1]
        bgra[..., 3] = 255
        writer = DataWriter()
        writer.write_bytes(bgra.tobytes())
        bmp = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                     w, h, BitmapAlphaMode.PREMULTIPLIED)
        result = await self.engine.recognize_async(bmp)
        return "\n".join(line.text for line in result.lines)


def game_in_front() -> bool:
    """True when Dead by Daylight is the window in front (so TAB in other apps is ignored).
    Off Windows (tests, demo) it always answers True."""
    import sys

    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        import os
        if pid.value == os.getpid():
            return True                  # the overlay's own menu counts as "in the game"
        h = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return True
        try:
            buf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(520)
            ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        finally:
            kernel32.CloseHandle(h)
        if not ok:
            return True
        exe = buf.value.rsplit("\\", 1)[-1].lower()
        return exe.startswith("deadbydaylight")
    except Exception:  # noqa: BLE001
        return True


class Loopback:
    """Stereo capture of whatever the default speakers/headphones are playing (WASAPI loopback)."""

    def __init__(self, chunk_ms: int = 50) -> None:
        import pyaudiowpatch as pyaudio

        self.pa = pyaudio.PyAudio()
        info = self.pa.get_default_wasapi_loopback()
        self.rate = int(info["defaultSampleRate"])
        self.channels = max(1, min(2, int(info["maxInputChannels"])))
        self.frames = int(self.rate * chunk_ms / 1000)
        self.stream = self.pa.open(format=pyaudio.paFloat32, channels=self.channels, rate=self.rate,
                                   input=True, input_device_index=info["index"],
                                   frames_per_buffer=self.frames)

    def read(self) -> np.ndarray:
        raw = self.stream.read(self.frames, exception_on_overflow=False)
        return np.frombuffer(raw, dtype=np.float32).reshape(-1, self.channels)

    def close(self) -> None:
        self.stream.close()
        self.pa.terminate()
