"""USB cameras plugged into the machine the server runs on, read through Video4Linux (Linux only).

A camera is chosen by its device path, such as /dev/video0. Most USB webcams can send MJPEG,
which is passed through as it is (scaled down if asked). Cameras that only send raw YUYV are
converted to JPEG here. Ribbon-cable camera modules on a Raspberry Pi need libcamera and aren't
supported.

This talks to the kernel directly with ioctl and mmap, because the FFmpeg in the PyAV wheels is
built without Video4Linux. The structure layouts are those of 64-bit Linux (x86_64 and aarch64).
"""

import errno
import fcntl
import io
import mmap
import os
import re
import select
import struct
from collections.abc import Callable, Iterator
from pathlib import Path

PREFIX = "/dev/"

# ioctl numbers for 64-bit Linux, from linux/videodev2.h.
VIDIOC_QUERYCAP = 0x80685600
VIDIOC_ENUM_FMT = 0xC0405602
VIDIOC_S_FMT = 0xC0D05605
VIDIOC_REQBUFS = 0xC0145608
VIDIOC_QUERYBUF = 0xC0585609
VIDIOC_QBUF = 0xC058560F
VIDIOC_DQBUF = 0xC0585611
VIDIOC_STREAMON = 0x40045612
VIDIOC_STREAMOFF = 0x40045613
VIDIOC_S_PARM = 0xC0CC5616
VIDIOC_ENUM_FRAMESIZES = 0xC02C564A

BUF_TYPE_VIDEO_CAPTURE = 1
MEMORY_MMAP = 1
FIELD_ANY = 0
CAP_VIDEO_CAPTURE = 0x00000001
CAP_STREAMING = 0x04000000
CAP_DEVICE_CAPS = 0x80000000
FRMSIZE_TYPE_DISCRETE = 1


def fourcc(code: str) -> int:
    return int.from_bytes(code.encode(), "little")


MJPEG = fourcc("MJPG")
JPEG = fourcc("JPEG")
YUYV = fourcc("YUYV")
FORMATS = (MJPEG, JPEG, YUYV)  # in order of preference
BUFFERS = 4
READ_TIMEOUT = 5.0


class UsbCameraError(Exception):
    pass


# Only video devices may be opened: opening some other devices has side effects (opening
# /dev/watchdog, for one, arms it).
DEVICE = re.compile(r"/dev/(video\d+|v4l/by-(id|path)/[\w.:+-]+)")


def is_device(url: str) -> bool:
    return url.startswith(PREFIX)


def valid_device(path: str) -> bool:
    return DEVICE.fullmatch(path) is not None


def _cstr(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode(errors="replace")


def _ioctl(fd: int, request: int, buf: bytearray) -> bytearray:
    fcntl.ioctl(fd, request, buf)
    return buf


def _querycap(fd: int) -> tuple[str, str, str, int]:
    """Driver, card name, bus and the capabilities of this device node."""
    b = _ioctl(fd, VIDIOC_QUERYCAP, bytearray(104))
    caps, device_caps = struct.unpack_from("<II", b, 84)
    if caps & CAP_DEVICE_CAPS:
        caps = device_caps
    return _cstr(b[0:16]), _cstr(b[16:48]), _cstr(b[48:80]), caps


def _formats(fd: int) -> list[int]:
    found = []
    for i in range(64):
        b = bytearray(64)
        struct.pack_into("<II", b, 0, i, BUF_TYPE_VIDEO_CAPTURE)
        try:
            fcntl.ioctl(fd, VIDIOC_ENUM_FMT, b)
        except OSError:
            break
        found.append(struct.unpack_from("<I", b, 44)[0])
    return found


def _sizes(fd: int, fmt: int) -> list[tuple[int, int]]:
    found = []
    for i in range(128):
        b = bytearray(44)
        struct.pack_into("<II", b, 0, i, fmt)
        try:
            fcntl.ioctl(fd, VIDIOC_ENUM_FRAMESIZES, b)
        except OSError:
            break
        kind, w, h = struct.unpack_from("<III", b, 8)
        if kind != FRMSIZE_TYPE_DISCRETE:
            # Stepwise or continuous: offer the largest it allows.
            _minw, maxw, _sw, _minh, maxh = struct.unpack_from("<IIIII", b, 12)
            found.append((maxw, maxh))
            break
        found.append((w, h))
    return found


def pick_size(sizes: list[tuple[int, int]], max_height: int) -> tuple[int, int] | None:
    """The largest size no taller than max_height (0 means any), or the smallest if all are taller."""
    if not sizes:
        return None
    fits = [s for s in sizes if not max_height or s[1] <= max_height]
    if fits:
        return max(fits, key=lambda s: (s[1], s[0]))
    return min(sizes, key=lambda s: (s[1], s[0]))


def list_devices(root: str = "/sys/class/video4linux") -> list[dict]:
    """Video capture devices this machine can read, with the name each gives itself."""
    out = []
    base = Path(root)
    if not base.is_dir():
        return out
    nodes = sorted(base.iterdir(), key=lambda p: (len(p.name), p.name))
    for node in nodes:
        path = PREFIX + node.name
        try:
            fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except OSError:
            continue
        try:
            driver, card, bus, caps = _querycap(fd)
            if not caps & CAP_VIDEO_CAPTURE or not caps & CAP_STREAMING:
                continue  # a metadata node, a codec or an output
            formats = [f for f in _formats(fd) if f in FORMATS]
            if not formats:
                continue
            out.append({"path": path, "name": card, "driver": driver, "bus": bus, "mjpeg": MJPEG in formats or JPEG in formats})
        except OSError:
            continue
        finally:
            os.close(fd)
    return out


# ------------------------------------------------------------------ JPEG fix-up

_DHT: bytes | None = None


def _standard_dht() -> bytes:
    """The standard Huffman table segments, taken from a JPEG that Pillow writes unoptimised."""
    global _DHT
    if _DHT is None:
        from PIL import Image

        out = io.BytesIO()
        Image.new("RGB", (16, 16), (128, 64, 32)).save(out, "JPEG", optimize=False)
        data = out.getvalue()
        segments, i = [], 2
        while i + 4 <= len(data) and data[i] == 0xFF:
            marker, length = data[i + 1], struct.unpack_from(">H", data, i + 2)[0]
            if marker == 0xC4:
                segments.append(data[i : i + 2 + length])
            if marker == 0xDA:
                break
            i += 2 + length
        _DHT = b"".join(segments)
    return _DHT


def with_huffman(jpeg: bytes) -> bytes:
    """Many webcams leave the Huffman tables out of their MJPEG frames and rely on the standard
    ones, which browsers and image libraries won't assume. Put them back in."""
    sos = jpeg.find(b"\xff\xda")
    if sos < 0 or jpeg.find(b"\xff\xc4", 0, sos) >= 0:
        return jpeg
    return jpeg[:sos] + _standard_dht() + jpeg[sos:]


def yuyv_to_jpeg(data: bytes, width: int, height: int, encode: Callable) -> bytes:
    import numpy as np
    from PIL import Image

    raw = np.frombuffer(data, np.uint8)[: width * height * 2].reshape(height, width // 2, 4)
    ycc = np.empty((height, width, 3), np.uint8)
    ycc[:, 0::2, 0] = raw[:, :, 0]
    ycc[:, 1::2, 0] = raw[:, :, 2]
    ycc[:, :, 1] = np.repeat(raw[:, :, 1], 2, axis=1)
    ycc[:, :, 2] = np.repeat(raw[:, :, 3], 2, axis=1)
    return encode(Image.fromarray(ycc, "YCbCr"))


# ------------------------------------------------------------------ capture


def frames(path: str, max_height: int, fps: int, alive: Callable[[], bool]) -> Iterator[tuple[int, int, int, bytes]]:
    """Yield (format, width, height, data) for each picture until alive() turns false."""
    if not valid_device(path):
        raise UsbCameraError("That isn't a camera device. Use one such as /dev/video0.")
    try:
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except FileNotFoundError as e:
        raise UsbCameraError(f"There's no camera at {path}. Check it's plugged in, and that the add-on or container can see it.") from e
    except PermissionError as e:
        raise UsbCameraError(f"The server isn't allowed to open {path}.") from e
    except OSError as e:
        if e.errno == errno.EBUSY:
            raise UsbCameraError("The camera is in use by something else") from e
        raise UsbCameraError(f"Couldn't open {path}: {e.strerror}") from e
    maps: list[mmap.mmap] = []
    streaming = False
    try:
        try:
            _driver, _card, _bus, caps = _querycap(fd)
        except OSError as e:
            raise UsbCameraError(f"{path} isn't a video device") from e
        if not caps & CAP_VIDEO_CAPTURE or not caps & CAP_STREAMING:
            raise UsbCameraError(f"{path} isn't a camera. A USB camera usually has two devices; try the other one.")
        offered = _formats(fd)
        fmt = next((f for f in FORMATS if f in offered), None)
        if fmt is None:
            raise UsbCameraError("The camera doesn't send MJPEG or YUYV pictures, which are the only kinds supported")
        size = pick_size(_sizes(fd, fmt), max_height) or (640, 480)

        b = bytearray(208)
        struct.pack_into("<I", b, 0, BUF_TYPE_VIDEO_CAPTURE)
        struct.pack_into("<IIII", b, 8, size[0], size[1], fmt, FIELD_ANY)
        try:
            _ioctl(fd, VIDIOC_S_FMT, b)
        except OSError as e:
            if e.errno == errno.EBUSY:
                raise UsbCameraError("The camera is in use by something else") from e
            raise
        width, height, fmt = struct.unpack_from("<III", b, 8)

        p = bytearray(204)
        struct.pack_into("<I", p, 0, BUF_TYPE_VIDEO_CAPTURE)
        struct.pack_into("<II", p, 12, 1, max(fps, 1))  # timeperframe
        try:
            _ioctl(fd, VIDIOC_S_PARM, p)
        except OSError:
            pass  # not every camera lets the rate be set; extra pictures are dropped anyway

        r = bytearray(20)
        struct.pack_into("<III", r, 0, BUFFERS, BUF_TYPE_VIDEO_CAPTURE, MEMORY_MMAP)
        _ioctl(fd, VIDIOC_REQBUFS, r)
        count = struct.unpack_from("<I", r, 0)[0]
        if count < 1:
            raise UsbCameraError("The camera gave no picture buffers")
        for i in range(count):
            q = _buffer(i)
            _ioctl(fd, VIDIOC_QUERYBUF, q)
            length, offset = struct.unpack_from("<I", q, 72)[0], struct.unpack_from("<I", q, 64)[0]
            maps.append(mmap.mmap(fd, length, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=offset))
            _ioctl(fd, VIDIOC_QBUF, q)
        _ioctl(fd, VIDIOC_STREAMON, bytearray(struct.pack("<I", BUF_TYPE_VIDEO_CAPTURE)))
        streaming = True

        while alive():
            ready, _, _ = select.select([fd], [], [], READ_TIMEOUT)
            if not ready:
                raise UsbCameraError("The camera stopped sending pictures")
            q = _buffer(0)
            try:
                _ioctl(fd, VIDIOC_DQBUF, q)
            except OSError as e:
                if e.errno == errno.EAGAIN:
                    continue
                if e.errno == errno.ENODEV:
                    raise UsbCameraError("The camera was unplugged") from e
                raise
            index, used = struct.unpack_from("<II", q, 0)
            data = maps[index][:used]
            _ioctl(fd, VIDIOC_QBUF, q)
            if used:
                yield fmt, width, height, data
    finally:
        if streaming:
            try:
                fcntl.ioctl(fd, VIDIOC_STREAMOFF, bytearray(struct.pack("<I", BUF_TYPE_VIDEO_CAPTURE)))
            except OSError:
                pass
        for m in maps:
            m.close()
        os.close(fd)


def _buffer(index: int) -> bytearray:
    q = bytearray(88)
    struct.pack_into("<II", q, 0, index, BUF_TYPE_VIDEO_CAPTURE)
    struct.pack_into("<I", q, 60, MEMORY_MMAP)
    return q
