"""Screen capture + OCR. Reads pixels only - never touches the game process.

Uses Windows' built-in OCR engine (Windows.Media.Ocr), so no Tesseract install is needed.
"""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Callable

import mss

from .maps import MapInfo, match_map


class WindowsOcr:
    def __init__(self) -> None:
        from winrt.windows.media.ocr import OcrEngine

        self.engine = OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError(
                "Windows OCR isn't available. Add an OCR-capable language (e.g. English) in "
                "Settings > Time & language > Language & region.")
        self.max_dim = OcrEngine.max_image_dimension

    async def read(self, bgra: bytes, width: int, height: int) -> str:
        from winrt.windows.graphics.imaging import (BitmapAlphaMode, BitmapPixelFormat,
                                                    SoftwareBitmap)
        from winrt.windows.storage.streams import DataWriter

        writer = DataWriter()
        writer.write_bytes(bgra)
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height,
            BitmapAlphaMode.PREMULTIPLIED)
        result = await self.engine.recognize_async(bitmap)
        return "\n".join(line.text for line in result.lines)


class MapDetector(threading.Thread):
    """Background thread: grab the screen every few seconds, OCR it, report map changes."""

    def __init__(self, maps: list[MapInfo], on_map: Callable[[MapInfo], None],
                 interval: float = 2.0, monitor: int = 1,
                 region: dict | None = None, confirm: int = 2,
                 on_error: Callable[[str], None] | None = None) -> None:
        super().__init__(daemon=True)
        self.maps, self.on_map, self.interval = maps, on_map, interval
        self.monitor, self.region, self.confirm = monitor, region, confirm
        self.on_error = on_error or (lambda msg: None)
        self.enabled = threading.Event()
        self.enabled.set()
        self._stop = threading.Event()
        self._last: str | None = None
        self._pending: tuple[str, int] | None = None

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        asyncio.run(self._loop())

    async def _loop(self) -> None:
        try:
            ocr = WindowsOcr()
        except Exception as e:  # noqa: BLE001
            self.on_error(f"OCR unavailable: {e}")
            return
        with mss.mss() as sct:
            while not self._stop.is_set():
                if self.enabled.is_set():
                    try:
                        await self._scan(sct, ocr)
                    except Exception as e:  # noqa: BLE001
                        self.on_error(f"Scan failed: {e}")
                time.sleep(self.interval)

    async def _scan(self, sct, ocr: WindowsOcr) -> None:
        mon = sct.monitors[self.monitor]
        box = dict(mon)
        if self.region:  # region as fractions of the monitor: {"left":0,"top":0.7,"width":0.5,"height":0.3}
            box = {
                "left": mon["left"] + int(mon["width"] * self.region["left"]),
                "top": mon["top"] + int(mon["height"] * self.region["top"]),
                "width": int(mon["width"] * self.region["width"]),
                "height": int(mon["height"] * self.region["height"]),
            }
        box["width"] = min(box["width"], ocr.max_dim)
        box["height"] = min(box["height"], ocr.max_dim)
        shot = sct.grab(box)
        text = await ocr.read(shot.bgra, shot.width, shot.height)
        found = match_map(text, self.maps)
        if not found or found.name == self._last:
            self._pending = None
            return
        # Require the same map on `confirm` consecutive scans to avoid one-off misreads.
        count = self._pending[1] + 1 if self._pending and self._pending[0] == found.name else 1
        self._pending = (found.name, count)
        if count >= self.confirm:
            self._last, self._pending = found.name, None
            self.on_map(found)
