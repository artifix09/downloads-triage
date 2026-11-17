"""Windows OCR, offline, for the detectors (G5) and peek_file (M6 B.1).

The binding is pywinrt 3.2.1 (D40), the Windows.Media.Ocr API that is part of
Windows. No admin, no network: the OCR languages are already on the PC.

**This module never opens a file.** The caller reads the image's bytes
read-only (`engine/text.py`) and hands them here; they reach the decoder
through an in-memory stream, never a `StorageFile`. So the one place that reads
file contents stays `engine/text.py`.

**The text is never journaled or stored.** It goes to the detectors, which keep
only the detector id and a hash of the match, and to peek_file's answer. See
`engine/flagging.py`.

**A run's OCR has a time cap** (`Budget`), from `policy.ocr_seconds`: 60 s,
proposed from a measurement on the owner's PC on 2026-11-18. The fixture's 128
and 132 images took 1.57 s and 1.61 s in all; a 4000x3000 photo took 0.33 to
0.41 s and a 6000x4500 photo 0.74 to 0.87 s, so 60 s covers about 70 to 150
full-size photos. An image left when the cap is spent keeps the M3 name-only
check and is counted, as is an image over `policy.ocr_image_bytes` (10 MB).

Off Windows there is no Windows OCR: `available()` is False and the caller
keeps the name-only check.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import platform
import time
from dataclasses import dataclass, field
from typing import Callable

UNAVAILABLE = "Windows OCR is not available on this platform"

# How much of one image's text is kept. The detectors read the first pages of
# a document (`engine/text.MAX_CHARS`); a page of scan is far less than this.
MAX_TEXT_CHARS = 20_000


class OcrUnavailable(RuntimeError):
    """There is no Windows OCR here."""


class OcrFailed(RuntimeError):
    """This image could not be read. The message is a short reason."""


@dataclass
class Budget:
    """One run's OCR time cap and its counts.

    Mutable, because spending is what it is for, like G3's meter. The clock
    starts on the first image, so the scan before it costs nothing.
    """

    seconds: float
    max_bytes: int = 10_000_000
    clock: Callable[[], float] = time.monotonic

    spent: float = 0.0
    read: int = 0
    capped: int = 0
    too_large: int = 0
    failed: int = 0
    unavailable: int = 0
    _started: float | None = field(default=None, repr=False)

    def has_time(self):
        return self.spent < self.seconds

    def charge(self, seconds):
        self.spent += max(0.0, seconds)

    def summary(self):
        return {
            "read": self.read,
            "capped": self.capped,
            "too_large": self.too_large,
            "failed": self.failed,
            "unavailable": self.unavailable,
            "seconds": round(self.spent, 3),
            "cap_seconds": self.seconds,
        }


def available():
    """Is Windows OCR usable in this process?"""
    if platform.system() != "Windows":
        return False
    try:
        return _engine() is not None
    except Exception:  # noqa: BLE001 - an import or WinRT failure means "no"
        return False


_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from winrt.windows.media.ocr import OcrEngine

        _ENGINE = OcrEngine.try_create_from_user_profile_languages()
    return _ENGINE


async def _recognise_async(data):
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapDecoder,
        BitmapInterpolationMode,
        BitmapPixelFormat,
        BitmapTransform,
        ColorManagementMode,
        ExifOrientationMode,
    )
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import Buffer, InMemoryRandomAccessStream

    # The bytes go into a WinRT buffer and an in-memory stream: nothing here
    # names a file, and nothing is written to disk.
    buffer = Buffer(len(data))
    buffer.length = len(data)
    memoryview(buffer)[: len(data)] = data
    stream = InMemoryRandomAccessStream()
    await stream.write_async(buffer)
    stream.seek(0)

    decoder = await BitmapDecoder.create_async(stream)
    width, height = decoder.pixel_width, decoder.pixel_height
    limit = OcrEngine.max_image_dimension

    if max(width, height) > limit:
        # Over Windows OCR's own limit: scale down rather than refuse.
        scale = limit / max(width, height)
        transform = BitmapTransform()
        transform.scaled_width = max(1, int(width * scale))
        transform.scaled_height = max(1, int(height * scale))
        transform.interpolation_mode = BitmapInterpolationMode.FANT
        bitmap = await decoder.get_software_bitmap_transformed_async(
            BitmapPixelFormat.BGRA8,
            BitmapAlphaMode.PREMULTIPLIED,
            transform,
            ExifOrientationMode.RESPECT_EXIF_ORIENTATION,
            ColorManagementMode.DO_NOT_COLOR_MANAGE,
        )
    else:
        bitmap = await decoder.get_software_bitmap_async()

    result = await _engine().recognize_async(bitmap)
    return result.text or ""


def _until_done(coroutine_factory):
    """One coroutine, to the end, on an event loop of its own."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coroutine_factory())
    finally:
        loop.close()


def _wait(coroutine_factory):
    """Wait for a coroutine, from inside an event loop or not.

    The MCP tool server is asyncio, and a loop cannot be started inside a
    running one, so there the work goes to a thread of its own.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _until_done(coroutine_factory)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_until_done, coroutine_factory).result()


def recognise(data):
    """The text Windows OCR reads in these image bytes.

    Raises `OcrUnavailable` off Windows and `OcrFailed` with a short reason
    for an image it cannot decode or read.
    """
    if not available():
        raise OcrUnavailable(UNAVAILABLE)
    try:
        text = _wait(lambda: _recognise_async(bytes(data)))
    except Exception as error:  # noqa: BLE001 - one bad image is a reason
        raise OcrFailed(f"{type(error).__name__}") from error
    return text[:MAX_TEXT_CHARS]


def read_image(path, budget):
    """OCR one image file under the run's budget.

    Returns `(text, reason)`: the text when it was read, else None and why
    not. Never raises. The file is opened read-only, and only after the cap
    and the size have been checked.
    """
    if not available():
        budget.unavailable += 1
        return None, UNAVAILABLE
    if not budget.has_time():
        budget.capped += 1
        return None, "over the OCR time cap"
    try:
        size = path.stat().st_size
    except OSError as error:
        budget.failed += 1
        return None, f"ocr: {type(error).__name__}"
    if size > budget.max_bytes:
        budget.too_large += 1
        return None, "over the OCR size limit"

    started = budget.clock()
    try:
        with open(path, "rb") as handle:
            data = handle.read(budget.max_bytes + 1)
        text = recognise(data)
    except (OSError, OcrFailed) as error:
        budget.failed += 1
        return None, f"ocr: {error}" if isinstance(error, OcrFailed) else f"ocr: {type(error).__name__}"
    finally:
        budget.charge(budget.clock() - started)

    budget.read += 1
    return text, None
