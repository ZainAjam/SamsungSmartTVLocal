"""Client for Samsung TVs that have no IP Remote service.

Keys go over the WebSocket remote channel (8002), volume and mute over the
UPnP media renderer (9197), apps over the REST API (8001). Standard library only.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import socket
import struct
from urllib.parse import quote

from .api import (
    SamsungIPAuthError,
    SamsungIPCertificateError,
    SamsungIPConnectionError,
    _ssl_context,
)

WS_PORT = 8002
REST_PORT = 8001
UPNP_PORT = 9197
TIMEOUT = 8.0
PAIRING_TIMEOUT = 60.0
MAX_MESSAGE = 256 * 1024
CLIENT_NAME = "Home Assistant"
# Any app id will do; only whether the TV answers matters.
PROBE_APP = "20182100011"
PROBE_TIMEOUT = 2.0


def _frame(payload: bytes, opcode: int = 0x1) -> bytes:
    """Build a masked client frame."""
    length = len(payload)
    if length < 126:
        head = struct.pack("!BB", 0x80 | opcode, 0x80 | length)
    else:
        head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, length)
    mask = os.urandom(4)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


async def _read_message(reader: asyncio.StreamReader) -> dict:
    """Read the next JSON text message."""
    data = b""
    while True:
        first, second = await reader.readexactly(2)
        length = second & 0x7F
        if length == 126:
            (length,) = struct.unpack("!H", await reader.readexactly(2))
        elif length == 127:
            (length,) = struct.unpack("!Q", await reader.readexactly(8))
        if length + len(data) > MAX_MESSAGE:
            raise SamsungIPConnectionError("Message too large")
        payload = await reader.readexactly(length)
        opcode = first & 0x0F
        if opcode == 0x8:
            raise SamsungIPConnectionError("The TV closed the connection")
        if opcode in (0x9, 0xA):
            continue
        data += payload
        if first & 0x80:
            return json.loads(data)


async def _http(
    host: str,
    port: int,
    method: str,
    path: str,
    headers: dict,
    body: bytes = b"",
    timeout: float = TIMEOUT,
) -> tuple[int, bytes]:
    """Make one plain HTTP request."""
    try:
        async with asyncio.timeout(timeout):
            reader, writer = await asyncio.open_connection(host, port)
            try:
                lines = [
                    f"{method} {path} HTTP/1.1",
                    f"Host: {host}:{port}",
                    f"Content-Length: {len(body)}",
                    "Connection: close",
                    *(f"{k}: {v}" for k, v in headers.items()),
                ]
                writer.write(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
                await writer.drain()
                head = await reader.readuntil(b"\r\n\r\n")
                status = int(head.split()[1])
                match = re.search(rb"(?i)content-length:\s*(\d+)", head)
                if match and int(match[1]) <= MAX_MESSAGE:
                    reply = await reader.readexactly(int(match[1]))
                else:
                    reply = await reader.read(MAX_MESSAGE)
                return status, reply
            finally:
                writer.close()
    except (OSError, TimeoutError, EOFError, ValueError, IndexError) as err:
        raise SamsungIPConnectionError(f"Cannot talk to {host}:{port}: {err!r}") from err


class SamsungWSClient:
    """One TV without IP Remote."""

    def __init__(
        self,
        host: str,
        token: str | None = None,
        fingerprint: str | None = None,
        mac: str | None = None,
        port: int = WS_PORT,
        upnp_port: int = UPNP_PORT,
        rest_port: int = REST_PORT,
    ) -> None:
        """Initialize the client."""
        self.host = host
        self.token = token
        self.fingerprint = fingerprint
        self.mac = mac
        self.port = port
        self.upnp_port = upnp_port
        self.rest_port = rest_port
        self._context = None
        self._lock = asyncio.Lock()

    async def _session(self, keys: list[str], timeout: float) -> None:
        """Open the remote channel, wait to be accepted, then press keys."""
        if self._context is None:
            self._context = await asyncio.to_thread(_ssl_context)
        reader, writer = await asyncio.open_connection(
            self.host, self.port, ssl=self._context
        )
        try:
            certificate = writer.get_extra_info("ssl_object").getpeercert(True)
            fingerprint = hashlib.sha256(certificate).hexdigest()
            # The token is in the URL, so check before writing anything.
            if self.fingerprint and fingerprint != self.fingerprint:
                raise SamsungIPCertificateError("TV certificate has changed")
            self.fingerprint = fingerprint

            name = base64.b64encode(CLIENT_NAME.encode()).decode()
            path = f"/api/v2/channels/samsung.remote.control?name={quote(name)}"
            if self.token:
                path += f"&token={quote(self.token)}"
            writer.write(
                (
                    f"GET {path} HTTP/1.1\r\n"
                    f"Host: {self.host}:{self.port}\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
                    "Sec-WebSocket-Version: 13\r\n\r\n"
                ).encode()
            )
            head = await reader.readuntil(b"\r\n\r\n")
            if head.split()[1] != b"101":
                raise SamsungIPConnectionError("WebSocket upgrade refused")

            while True:
                message = await _read_message(reader)
                event = message.get("event")
                if event == "ms.channel.connect":
                    break
                if event == "ms.channel.unauthorized":
                    raise SamsungIPAuthError(f"The TV refused the connection: {event}")
                if event == "ms.channel.timeOut":
                    raise SamsungIPConnectionError(f"The TV connection timed out: {event}")
            if token := (message.get("data") or {}).get("token"):
                self.token = str(token)

            for index, key in enumerate(keys):
                if index:
                    await asyncio.sleep(0.3)
                command = {
                    "method": "ms.remote.control",
                    "params": {
                        "Cmd": "Click",
                        "DataOfCmd": key,
                        "Option": "false",
                        "TypeOfRemote": "SendRemoteKey",
                    },
                }
                writer.write(_frame(json.dumps(command).encode()))
                await writer.drain()
            if keys:
                # Closing at once can lose the key press.
                await asyncio.sleep(0.3)
                writer.write(_frame(b"", 0x8))
        finally:
            writer.close()

    async def _remote(self, keys: list[str], timeout: float = TIMEOUT) -> None:
        try:
            async with self._lock:
                async with asyncio.timeout(timeout):
                    await self._session(keys, timeout)
        except (OSError, TimeoutError, EOFError, ValueError, IndexError) as err:
            raise SamsungIPConnectionError(
                f"Cannot talk to {self.host}:{self.port}: {err!r}"
            ) from err

    async def pair(self) -> str | None:
        """Connect and wait for the user to choose Allow."""
        self.token = None
        await self._remote([], PAIRING_TIMEOUT)
        return self.token

    async def send_key(self, key: str) -> None:
        """Press a key such as KEY_HOME."""
        await self._remote([key])

    async def _render(self, action: str, arguments: str = "") -> bytes:
        """Call a RenderingControl action."""
        service = "urn:schemas-upnp-org:service:RenderingControl:1"
        body = (
            '<?xml version="1.0"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{service}"><InstanceID>0</InstanceID>'
            f"<Channel>Master</Channel>{arguments}</u:{action}></s:Body></s:Envelope>"
        ).encode()
        status, reply = await _http(
            self.host,
            self.upnp_port,
            "POST",
            "/upnp/control/RenderingControl1",
            {
                "Content-Type": 'text/xml; charset="utf-8"',
                "SOAPACTION": f'"{service}#{action}"',
            },
            body,
        )
        if status != 200:
            raise SamsungIPConnectionError(f"{action} failed with HTTP {status}")
        return reply

    async def _render_value(self, action: str, tag: str) -> int:
        reply = await self._render(action)
        match = re.search(rf"<{tag}>(\d+)</{tag}>".encode(), reply)
        if not match:
            raise SamsungIPConnectionError(f"{action} returned no value")
        return int(match[1])

    async def get_volume(self) -> int:
        """Return the volume, 0-100."""
        return await self._render_value("GetVolume", "CurrentVolume")

    async def get_mute(self) -> bool:
        """Return True if muted."""
        return bool(await self._render_value("GetMute", "CurrentMute"))

    async def set_volume(self, volume: int) -> None:
        """Set the volume, 0-100."""
        await self._render("SetVolume", f"<DesiredVolume>{volume}</DesiredVolume>")

    async def set_mute(self, mute: bool) -> None:
        """Mute or unmute."""
        await self._render("SetMute", f"<DesiredMute>{int(mute)}</DesiredMute>")

    async def get_aspect_ratio(self) -> str | None:
        """Return the renderer aspect ratio if reported."""
        try:
            reply = await self._render("X_GetAspectRatio", "")
        except SamsungIPConnectionError:
            return None
        match = re.search(rb"<AspectRatio>([^<]+)</AspectRatio>", reply)
        return match[1].decode("utf-8", "replace") if match else None

    async def get_transport_state(self) -> str | None:
        """Return AVTransport state (e.g. NO_MEDIA_PRESENT, PLAYING) if available."""
        service = "urn:schemas-upnp-org:service:AVTransport:1"
        body = (
            '<?xml version="1.0"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:GetTransportInfo xmlns:u="{service}"><InstanceID>0</InstanceID>'
            "</u:GetTransportInfo></s:Body></s:Envelope>"
        ).encode()
        try:
            status, reply = await _http(
                self.host,
                self.upnp_port,
                "POST",
                "/upnp/control/AVTransport1",
                {
                    "Content-Type": 'text/xml; charset="utf-8"',
                    "SOAPACTION": f'"{service}#GetTransportInfo"',
                },
                body,
                timeout=PROBE_TIMEOUT,
            )
        except SamsungIPConnectionError:
            return None
        if status != 200:
            return None
        match = re.search(
            rb"<CurrentTransportState>([^<]+)</CurrentTransportState>", reply
        )
        return match[1].decode("utf-8", "replace") if match else None

    async def launch_app(self, app_id: str) -> None:
        """Start an app by its Tizen id."""
        status, _ = await _http(
            self.host,
            self.rest_port,
            "POST",
            f"/api/v2/applications/{quote(app_id)}",
            {},
        )
        if status >= 300:
            raise SamsungIPConnectionError(f"The TV cannot start that app ({status})")

    async def screen_on(self) -> bool:
        """Return False in standby.

        In standby the TV can still answer the renderer and accept
        connections, but app status requests then hang or return 401.
        """
        try:
            status, _ = await _http(
                self.host,
                self.rest_port,
                "GET",
                f"/api/v2/applications/{PROBE_APP}",
                {},
                timeout=PROBE_TIMEOUT,
            )
        except SamsungIPConnectionError:
            return False
        return status in (200, 404)

    async def has_renderer(self) -> bool:
        """Return True if volume can be read and set."""
        try:
            await self.get_volume()
        except SamsungIPConnectionError:
            return False
        return True

    async def installed_apps(
        self, candidates: dict[str, tuple[str, ...]]
    ) -> dict[str, str]:
        """Return name -> app id for the apps the TV says it has."""
        found: dict[str, str] = {}
        for name, app_ids in candidates.items():
            for app_id in app_ids:
                try:
                    status, _ = await _http(
                        self.host,
                        self.rest_port,
                        "GET",
                        f"/api/v2/applications/{app_id}",
                        {},
                        timeout=PROBE_TIMEOUT,
                    )
                except SamsungIPConnectionError:
                    continue
                if status == 200:
                    found[name] = app_id
                    break
        return found

    async def app_visible(self, app_id: str) -> bool:
        """Return True if the app is the one on screen."""
        try:
            status, reply = await _http(
                self.host,
                self.rest_port,
                "GET",
                f"/api/v2/applications/{quote(app_id)}",
                {},
                timeout=PROBE_TIMEOUT,
            )
            return status == 200 and json.loads(reply).get("visible") is True
        except (SamsungIPConnectionError, ValueError, AttributeError):
            return False

    async def reachable(self) -> bool:
        """Return True if the TV's network is awake, even with the screen off."""
        try:
            await _http(
                self.host, self.rest_port, "GET", "/api/v2/", {}, timeout=PROBE_TIMEOUT
            )
        except SamsungIPConnectionError:
            return False
        return True

    async def wake(self) -> None:
        """Send Wake-on-LAN. The TV needs "Power On with Mobile" switched on."""
        if not self.mac:
            return
        packet = b"\xff" * 6 + bytes.fromhex(re.sub("[^0-9A-Fa-f]", "", self.mac)) * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for address in ("255.255.255.255", self.host.rsplit(".", 1)[0] + ".255"):
                try:
                    sock.sendto(packet, (address, 9))
                except OSError:
                    pass
