"""Network cameras: pictures from IP cameras on the LAN, paced and scaled by the server.

A camera is read only while someone is watching it. The first request starts a reader thread
that keeps the latest picture, every viewer shares it, and the reader stops once nobody has asked
for a picture for a while. The server sends at most the camera's set frame rate and scales
pictures down to its set height, so a phone on a slow link can watch a 4K camera.

Sources:
- http(s) address of a JPEG snapshot: fetched again for every frame.
- http(s) address of an MJPEG stream (multipart/x-mixed-replace): read continuously.
- rtsp(s) stream, H.264 or H.265: decoded with PyAV (FFmpeg).
- A USB camera on the server itself, by device path such as /dev/video0 (see usbcam.py).
"""

import io
import logging
import random
import socket
import struct
import threading
import time
from dataclasses import dataclass
from urllib.parse import quote, urlsplit, urlunsplit

import httpx
from PIL import Image

from . import usbcam

log = logging.getLogger("vault.camera")

SCHEMES = ("http", "https", "rtsp", "rtsps")
HEIGHTS = (0, 360, 480, 720, 1080, 1440)
MAX_FPS = 30
IDLE_SECONDS = 20  # stop reading after this long with no viewers
WAIT_SECONDS = 12  # how long a request waits for the first picture
RETRY_SECONDS = 3
JPEG_QUALITY = 80
MAX_BUFFER = 16 * 1024 * 1024


class CameraError(Exception):
    pass


@dataclass(frozen=True)
class Source:
    url: str
    username: str = ""
    password: str = ""
    fps: int = 5
    height: int = 0

    def redact(self, text: str) -> str:
        """Error text without the password, which FFmpeg repeats when it quotes the address."""
        for secret in {self.password, quote(self.password, safe="")} - {""}:
            text = text.replace(secret, "***")
        return text


def check_url(url: str) -> str:
    url = url.strip()
    if usbcam.is_device(url):
        if not usbcam.valid_device(url):
            raise CameraError("Enter a camera device, such as /dev/video0")
        return url
    parts = urlsplit(url)
    if parts.scheme.lower() not in SCHEMES or not parts.hostname:
        raise CameraError("Enter the camera's address, starting with http://, https://, rtsp:// or rtsps://, or a USB camera on the server such as /dev/video0")
    return url


def resolve_local(host: str, timeout: float = 2.0) -> str | None:
    """Look up a .local name with one multicast DNS query.

    The container has no mDNS resolver, so names like picam.local that work everywhere else on
    the network don't resolve in it. Responders answer a query from an ordinary port straight
    back to that port, so this needs no daemon and no special port.
    """
    qid = random.randint(0, 0xFFFF)
    name = b"".join(bytes([len(part)]) + part for part in host.rstrip(".").encode("idna").split(b".")) + b"\0"
    query = struct.pack(">HHHHHH", qid, 0, 1, 0, 0, 0) + name + struct.pack(">HH", 1, 1)  # A, IN
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        s.sendto(query, ("224.0.0.251", 5353))
        # Multicast can leave by a VPN or Docker interface, so ask on every network as well.
        for addr in _ipv4_addresses():
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(addr))
                s.sendto(query, ("224.0.0.251", 5353))
            except OSError:
                pass
        try:
            while True:
                data, _ = s.recvfrom(4096)
                ip = _answer(data, qid)
                if ip:
                    return ip
        except (TimeoutError, OSError):
            return None


def _ipv4_addresses() -> list[str]:
    """This machine's IPv4 addresses, other than loopback. Reads them from Linux, where the
    server runs; elsewhere only the default route's address is found."""
    found: list[str] = []
    try:
        import fcntl

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for _, name in socket.if_nameindex():
                try:
                    req = struct.pack("256s", name.encode()[:15])
                    found.append(socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, req)[20:24]))  # SIOCGIFADDR
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    if not found:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))  # sends nothing; picks the default route's address
                found.append(s.getsockname()[0])
        except OSError:
            pass
    return [a for a in dict.fromkeys(found) if not a.startswith("127.")]


def _skip_name(data: bytes, i: int) -> int:
    while i < len(data):
        n = data[i]
        if n == 0:
            return i + 1
        if n >= 0xC0:  # compressed pointer
            return i + 2
        i += n + 1
    raise ValueError("bad name")


def _answer(data: bytes, qid: int) -> str | None:
    """The first IPv4 address in an mDNS response, or None."""
    try:
        rid, _flags, qd, an, _ns, _ar = struct.unpack(">HHHHHH", data[:12])
        if rid not in (qid, 0):
            return None
        i = 12
        for _ in range(qd):
            i = _skip_name(data, i) + 4
        for _ in range(an):
            i = _skip_name(data, i)
            rtype, _cls, _ttl, length = struct.unpack(">HHIH", data[i : i + 10])
            i += 10
            if rtype == 1 and length == 4:
                return socket.inet_ntoa(data[i : i + 4])
            i += length
    except (struct.error, ValueError, IndexError):
        return None
    return None


def _resolved(url: str) -> str:
    """The address with a .local host name swapped for its IP, if the system can't resolve it."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not host.lower().endswith(".local"):
        return url
    try:
        socket.getaddrinfo(host, None)
        return url
    except socket.gaierror:
        pass
    ip = resolve_local(host)
    if ip is None:
        raise CameraError(f"Couldn't find {host} on the network. Check the camera is on, or use its IP address.")
    netloc = parts.netloc.rsplit("@", 1)
    hostport = ip + (f":{parts.port}" if parts.port else "")
    netloc = f"{netloc[0]}@{hostport}" if len(netloc) == 2 else hostport
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def _with_credentials(url: str, username: str, password: str) -> str:
    """RTSP takes the sign-in in the address. One already in the address is kept."""
    parts = urlsplit(url)
    if not username or parts.username:
        return url
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    if parts.port:
        host += f":{parts.port}"
    login = quote(username, safe="") + (":" + quote(password, safe="") if password else "")
    return urlunsplit((parts.scheme, f"{login}@{host}", parts.path, parts.query, parts.fragment))


def _target(width: int, height: int, max_height: int) -> tuple[int, int] | None:
    """The size to scale to, or None to keep the picture as it is."""
    if not max_height or height <= max_height:
        return None
    w = round(width * max_height / height)
    return w - w % 2, max_height


def _encode(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY)
    return out.getvalue()


def _scale_jpeg(data: bytes, max_height: int) -> bytes:
    if not max_height:
        return data
    try:
        img = Image.open(io.BytesIO(data))
        size = _target(img.width, img.height, max_height)
        if size is None:
            return data
        return _encode(img.resize(size, Image.Resampling.BILINEAR))
    except Exception as e:  # noqa: BLE001  a broken picture from the camera
        raise CameraError(f"The camera sent a picture that couldn't be read: {e}") from e


def _jpegs(chunks):
    """Split a stream of bytes into the JPEG pictures in it. Works for MJPEG with any boundary."""
    buf = bytearray()
    for chunk in chunks:
        buf += chunk
        while True:
            start = buf.find(b"\xff\xd8")
            if start < 0:
                del buf[:-1]
                break
            end = buf.find(b"\xff\xd9", start + 2)
            if end < 0:
                del buf[:start]
                if len(buf) > MAX_BUFFER:
                    raise CameraError("The camera stream doesn't contain JPEG pictures")
                break
            yield bytes(buf[start : end + 2])
            del buf[: end + 2]


class Feed(threading.Thread):
    """Reads one camera and keeps its latest picture."""

    def __init__(self, src: Source, name: str = "camera") -> None:
        super().__init__(name=name, daemon=True)
        self.src = src
        self.frame: bytes | None = None
        self.frame_at = 0.0
        self.error = ""
        self.done = False
        self._wanted = time.monotonic()
        self._halt = threading.Event()
        self._cond = threading.Condition()
        self._next = 0.0

    # -------------------------------------------------- used by viewers

    def want(self) -> bool:
        """Note that someone is watching. False once the reader has stopped."""
        with self._cond:
            if self.done:
                return False
            self._wanted = time.monotonic()
            return True

    def wait_frame(self, timeout: float) -> bytes | None:
        with self._cond:
            self._cond.wait_for(lambda: self.frame is not None or self.done or self.error, timeout)
            return self.frame

    def stop(self) -> None:
        self._halt.set()

    # -------------------------------------------------- reader

    def _alive(self) -> bool:
        return not self._halt.is_set() and time.monotonic() - self._wanted < IDLE_SECONDS

    def _due(self) -> bool:
        """Pace pictures to the set frame rate. Ones in between are dropped."""
        now, interval = time.monotonic(), 1 / self.src.fps
        # A little early still counts, or a camera sending at exactly the set rate would lose
        # every other picture to timing jitter.
        if now < self._next - interval / 4:
            return False
        self._next = max(self._next + interval, now + interval / 2)
        return True

    def _publish(self, data: bytes) -> None:
        with self._cond:
            self.frame, self.frame_at, self.error = data, time.monotonic(), ""
            self._cond.notify_all()

    def run(self) -> None:
        while True:
            if self._alive():
                try:
                    if usbcam.is_device(self.src.url):
                        self._read_usb()
                    elif urlsplit(self.src.url).scheme.lower() in ("rtsp", "rtsps"):
                        self._read_rtsp()
                    else:
                        self._read_http()
                except (CameraError, usbcam.UsbCameraError) as e:
                    self._fail(str(e))
                except Exception as e:  # noqa: BLE001  any network or decoding failure
                    self._fail(f"Couldn't read the camera: {e.__class__.__name__}: {e}")
            with self._cond:
                if not self._alive():
                    self.done = True
                    self._cond.notify_all()
                    return

    def _fail(self, message: str) -> None:
        message = self.src.redact(message)
        log.info("%s: %s", self.name, message)
        with self._cond:
            self.error = message
            self._cond.notify_all()
        self._halt.wait(RETRY_SECONDS)

    def _read_http(self) -> None:
        src = self.src
        auth: httpx.Auth | None = httpx.BasicAuth(src.username, src.password) if src.username else None
        # IP cameras on a LAN almost always have self-signed certificates.
        with httpx.Client(timeout=httpx.Timeout(10, read=15), verify=False, follow_redirects=True) as client:
            while self._alive():
                # A snapshot address gives one picture per request, so ask at the frame rate.
                wait = self._next - 1 / src.fps / 4 - time.monotonic()
                if wait > 0:
                    self._halt.wait(wait)
                    continue
                self._due()
                with client.stream("GET", _resolved(src.url), auth=auth) as r:
                    if r.status_code == 401 and src.username and r.headers.get("www-authenticate", "").lower().startswith("digest") and isinstance(auth, httpx.BasicAuth):
                        auth = httpx.DigestAuth(src.username, src.password)
                        self._next = 0.0
                        continue
                    if r.status_code in (401, 403):
                        raise CameraError("The camera refused the user name or password")
                    if r.status_code != 200:
                        raise CameraError(f"The camera answered {r.status_code} {r.reason_phrase}")
                    kind = r.headers.get("content-type", "").lower()
                    if kind.startswith("multipart/"):
                        self._next = 0.0
                        for jpeg in _jpegs(r.iter_bytes()):
                            if not self._alive():
                                return
                            if self._due():
                                self._publish(_scale_jpeg(jpeg, src.height))
                        raise CameraError("The camera stream ended")
                    if not kind.startswith("image/"):
                        raise CameraError("That address doesn't give a picture or an MJPEG stream. Check the camera's manual for its snapshot or stream address.")
                    data = r.read()
                if kind.startswith("image/jpeg") or kind.startswith("image/jpg"):
                    self._publish(_scale_jpeg(data, src.height))
                else:
                    self._publish(_scale_jpeg(_encode(Image.open(io.BytesIO(data))), src.height))

    def _read_usb(self) -> None:
        src = self.src
        for fmt, width, height, data in usbcam.frames(src.url, src.height, src.fps, self._alive):
            if not self._due():
                continue
            if fmt == usbcam.YUYV:
                size = _target(width, height, src.height)

                def encode(img: Image.Image, size=size) -> bytes:
                    return _encode(img.resize(size, Image.Resampling.BILINEAR) if size else img)

                self._publish(usbcam.yuyv_to_jpeg(data, width, height, encode))
            else:
                self._publish(_scale_jpeg(usbcam.with_huffman(data), src.height))

    def _read_rtsp(self) -> None:
        import av  # only needed for RTSP, and slow to import

        src = self.src
        url = _with_credentials(_resolved(src.url), src.username, src.password)
        try:
            box = av.open(url, options={"rtsp_transport": "tcp"}, timeout=(10, 15))
        except av.error.HTTPUnauthorizedError as e:
            raise CameraError("The camera refused the user name or password") from e
        except av.error.FFmpegError as e:
            raise CameraError(f"Couldn't open the stream: {e}") from e
        with box:
            if not box.streams.video:
                raise CameraError("The stream has no video")
            stream = box.streams.video[0]
            stream.thread_type = "AUTO"
            for frame in box.decode(stream):
                if not self._alive():
                    return
                if not self._due():
                    continue
                size = _target(frame.width, frame.height, src.height)
                img = frame.to_image(width=size[0], height=size[1]) if size else frame.to_image()
                self._publish(_encode(img))
        raise CameraError("The camera stream ended")


class Hub:
    """The cameras being watched, by camera id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._feeds: dict[int, Feed] = {}

    def frame(self, camera_id: int, src: Source) -> bytes:
        with self._lock:
            feed = self._feeds.get(camera_id)
            if feed is None or feed.src != src or not feed.want():
                if feed:
                    feed.stop()
                feed = self._feeds[camera_id] = Feed(src, f"camera-{camera_id}")
                feed.start()
        frame = feed.wait_frame(WAIT_SECONDS)
        if frame is None:
            raise CameraError(feed.error or "The camera didn't send a picture in time")
        # A frozen picture is worse than an error, so say why it stopped.
        if feed.error and time.monotonic() - feed.frame_at > max(10.0, 5 / src.fps):
            raise CameraError(feed.error)
        return frame

    def stop(self, camera_id: int) -> None:
        with self._lock:
            feed = self._feeds.pop(camera_id, None)
        if feed:
            feed.stop()


def grab(src: Source) -> bytes:
    """One picture, for testing a camera's settings before they're saved."""
    feed = Feed(src, "camera-test")
    feed.start()
    try:
        frame = feed.wait_frame(WAIT_SECONDS)
        if frame is None:
            # Give the reader a moment to report why, if it failed straight away.
            time.sleep(0.2)
            raise CameraError(feed.error or "The camera didn't send a picture in time")
        return frame
    finally:
        feed.stop()


hub = Hub()
