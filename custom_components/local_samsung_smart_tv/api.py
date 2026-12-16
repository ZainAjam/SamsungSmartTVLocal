"""Client for the Samsung TV "IP Remote" JSON-RPC service (HTTPS, port 1516).

The protocol is not published by Samsung; this follows community observations.
This module only needs the standard library so it can be used outside
Home Assistant (see scripts/).
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import ssl
from typing import Any

DEFAULT_PORT = 1516
# Older sets listen on 1515.
PORTS = (DEFAULT_PORT, 1515)
COMMAND_TIMEOUT = 8.0
# The TV holds the pairing request open until the on-screen prompt is answered.
PAIRING_TIMEOUT = 75.0
MAX_RESPONSE = 64 * 1024

ERR_NOT_SUPPORTED = -32001
ERR_NOT_APPLICABLE = -32002
ERR_NO_METHOD = -32601
ERR_UNAUTHORIZED = -32010
ERR_PARSE = -32700


class SamsungIPError(Exception):
    """Base error."""


class SamsungIPConnectionError(SamsungIPError):
    """The TV could not be reached or did not speak the protocol."""


class SamsungIPCertificateError(SamsungIPError):
    """The TV certificate differs from the one recorded at pairing."""


class SamsungIPAuthError(SamsungIPError):
    """The access token was rejected, or pairing was not accepted."""


class SamsungIPResponseError(SamsungIPError):
    """The TV rejected a command."""

    def __init__(self, code: int | None, message: str) -> None:
        """Keep the JSON-RPC error code."""
        super().__init__(f"{message} (code {code})")
        self.code = code


def _ssl_context() -> ssl.SSLContext:
    """Return a context that accepts the TV's self-signed certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # Some older sets only offer a 1024-bit DH key.
    context.set_ciphers("DEFAULT:@SECLEVEL=0")
    return context


class SamsungIPClient:
    """One TV. Requests are serialized because the TV server is small."""

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        token: str | None = None,
        fingerprint: str | None = None,
    ) -> None:
        """Initialize the client."""
        self.host = host
        self.port = port
        self.token = token
        self.fingerprint = fingerprint
        self._context: ssl.SSLContext | None = None
        self._lock = asyncio.Lock()
        self._ids = itertools.count(1)

    async def _post(self, body: bytes) -> bytes:
        """Send one HTTP request and return the response body."""
        if self._context is None:
            # Loading the OpenSSL configuration can block.
            self._context = await asyncio.to_thread(_ssl_context)
        reader, writer = await asyncio.open_connection(
            self.host, self.port, ssl=self._context
        )
        try:
            certificate = writer.get_extra_info("ssl_object").getpeercert(True)
            fingerprint = hashlib.sha256(certificate).hexdigest()
            # Check before writing so the token never reaches another device.
            if self.fingerprint and fingerprint != self.fingerprint:
                raise SamsungIPCertificateError("TV certificate has changed")
            self.fingerprint = fingerprint

            head = (
                "POST / HTTP/1.1\r\n"
                f"Host: {self.host}:{self.port}\r\n"
                "Accept: application/json\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n"
            )
            writer.write(head.encode() + body)
            await writer.drain()

            header = await reader.readuntil(b"\r\n\r\n")
            status_line, *lines = header.decode("latin-1").split("\r\n")
            status = status_line.split()
            if len(status) < 2 or status[1] != "200":
                raise SamsungIPConnectionError(f"Unexpected reply: {status_line}")
            length = None
            for line in lines:
                name, _, value = line.partition(":")
                if name.strip().lower() == "content-length":
                    length = int(value)
            if length is None:
                data = await reader.read(MAX_RESPONSE)
            elif 0 <= length <= MAX_RESPONSE:
                data = await reader.readexactly(length)
            else:
                raise SamsungIPConnectionError("Response too large")
            return data
        finally:
            writer.close()

    async def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        authenticate: bool = True,
        timeout: float = COMMAND_TIMEOUT,
    ) -> dict[str, Any]:
        """Call a JSON-RPC method and return its result."""
        request_id = str(next(self._ids))
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if authenticate:
            if not self.token:
                raise SamsungIPAuthError("Not paired")
            payload["params"] = {"AccessToken": self.token, **(params or {})}
        elif params:
            payload["params"] = params

        try:
            async with self._lock:
                async with asyncio.timeout(timeout):
                    raw = await self._post(json.dumps(payload).encode())
            reply = json.loads(raw)
        except (OSError, TimeoutError, EOFError, ValueError, asyncio.LimitOverrunError) as err:
            raise SamsungIPConnectionError(
                f"Cannot talk to {self.host}:{self.port}: {err!r}"
            ) from err
        if not isinstance(reply, dict):
            raise SamsungIPConnectionError("Reply is not a JSON object")

        # Errors come either wrapped in "error" or as a bare {code, message}.
        error = reply.get("error")
        if error is None and "code" in reply and "result" not in reply:
            error = reply
        if error is not None:
            code = error.get("code")
            message = str(error.get("message", "Unknown error"))
            # A stale token is reported as a parse error.
            if code == ERR_UNAUTHORIZED or (code == ERR_PARSE and authenticate):
                raise SamsungIPAuthError(f"{message} (code {code})")
            raise SamsungIPResponseError(code, message)

        result = reply.get("result")
        if not isinstance(result, dict):
            raise SamsungIPConnectionError("Reply has no result")
        return result

    async def pair(self) -> str:
        """Ask for a token. The user must press Allow on the TV.

        The TV keeps only one token, so this invalidates any earlier pairing.
        """
        result = await self.request(
            "createAccessToken", authenticate=False, timeout=PAIRING_TIMEOUT
        )
        token = result.get("AccessToken")
        if not token:
            raise SamsungIPAuthError("The TV did not return a token")
        self.token = str(token)
        return self.token

    async def get_power(self) -> bool:
        """Return True if the screen is on, False in standby."""
        return (await self.request("powerControl")).get("power") == "powerOn"

    async def set_power(self, on: bool) -> None:
        """Turn the TV on, or put it in standby."""
        try:
            await self.request("powerControl", {"power": "powerOn" if on else "powerOff"})
        except SamsungIPResponseError as err:
            # A waking TV answers "not applicable" while it carries on waking.
            if not on or err.code != ERR_NOT_APPLICABLE:
                raise

    async def get_tv_states(self) -> dict[str, Any]:
        """Return input, volume, mute, picture and sound state."""
        return await self.request("getTVStates")

    async def get_video_states(self) -> dict[str, Any]:
        """Return picture adjustments such as brightness and contrast."""
        return await self.request("getVideoStates")

    async def set_volume(self, volume: int) -> None:
        """Set the volume, 0-100."""
        await self.request("directVolumeControl", {"volume": volume})

    async def volume_step(self, up: bool) -> None:
        """Step the volume."""
        await self.request(
            "volumeUpDnControl", {"control": "volumeUp" if up else "volumeDn"}
        )

    async def set_mute(self, mute: bool) -> None:
        """Mute or unmute."""
        await self.request("muteControl", {"mute": "muteOn" if mute else "muteOff"})

    async def channel_step(self, up: bool) -> None:
        """Step the channel."""
        await self.request(
            "channelUpDnControl", {"control": "channelUp" if up else "channelDn"}
        )

    async def set_source(self, source: str) -> None:
        """Select an input, e.g. HDMI1 or TV."""
        await self.request("inputSourceControl", {"inputSource": source})

    async def send_key(self, key: str) -> None:
        """Press a remote key."""
        await self.request("remoteKeyControl", {"remoteKey": key})

    async def launch_app(self, app: str) -> None:
        """Start one of the apps the protocol knows about."""
        await self.request("directAccessControl", {"applicationName": app})
