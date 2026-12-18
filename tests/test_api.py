"""API client tests against a fake TV. Run: python -m unittest discover tests"""

import asyncio
import importlib
import json
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parent.parent
package = types.ModuleType("tvpkg")
package.__path__ = [str(ROOT / "custom_components" / "local_samsung_smart_tv")]
sys.modules["tvpkg"] = package
api = importlib.import_module("tvpkg.api")
ws_api = importlib.import_module("tvpkg.ws_api")
backends = importlib.import_module("tvpkg.backends")


@unittest.skipUnless(shutil.which("openssl"), "openssl is needed for a test certificate")
class ClientTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.cert = str(Path(cls.dir.name) / "cert.pem")
        cls.key = str(Path(cls.dir.name) / "key.pem")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=fake-tv", "-keyout", cls.key, "-out", cls.cert],
            check=True, capture_output=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    async def asyncSetUp(self):
        self.requests = []
        self.replies = []
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert, self.key)
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0, ssl=context)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()

    async def handle(self, reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            length = int(head.lower().split(b"content-length:")[1].split(b"\r\n")[0])
            self.requests.append(json.loads(await reader.readexactly(length)))
            body = json.dumps(self.replies.pop(0)).encode()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-length:%d\r\n\r\n%s" % (len(body), body))
            await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()

    def client(self, **kwargs):
        return api.SamsungIPClient("127.0.0.1", self.port, **kwargs)

    async def test_pair_then_authenticated_call(self):
        self.replies = [{"result": {"AccessToken": "abc"}}, {"result": {"power": "powerOn"}}]
        client = self.client()
        self.assertEqual(await client.pair(), "abc")
        self.assertNotIn("params", self.requests[0])
        self.assertTrue(await client.get_power())
        self.assertEqual(self.requests[1]["params"], {"AccessToken": "abc"})

    async def test_flat_parse_error_means_stale_token(self):
        self.replies = [{"code": -32700, "message": "Parse error"}]
        with self.assertRaises(api.SamsungIPAuthError):
            await self.client(token="old").get_power()

    async def test_unaccepted_pairing(self):
        self.replies = [{"code": -32010, "message": "Unauthorized access"}]
        with self.assertRaises(api.SamsungIPAuthError):
            await self.client().pair()

    async def test_wrapped_error(self):
        self.replies = [{"error": {"code": -32601, "message": "Method not found"}}]
        with self.assertRaises(api.SamsungIPResponseError) as ctx:
            await self.client(token="t").request("nope")
        self.assertEqual(ctx.exception.code, -32601)

    async def test_power_on_tolerates_waking_but_power_off_does_not(self):
        refusal = {"error": {"code": -32002, "message": "Failed"}}
        self.replies = [refusal, refusal]
        client = self.client(token="t")
        await client.set_power(True)
        with self.assertRaises(api.SamsungIPResponseError):
            await client.set_power(False)

    async def test_changed_certificate_never_gets_the_token(self):
        with self.assertRaises(api.SamsungIPCertificateError):
            await self.client(token="secret", fingerprint="0" * 64).get_power()
        self.assertEqual(self.requests, [])

    async def test_unreachable(self):
        self.server.close()
        await self.server.wait_closed()
        with self.assertRaises(api.SamsungIPConnectionError):
            await self.client(token="t").get_power()

    async def fake_channel(self, event, data=None):
        """Serve the WebSocket remote channel once."""
        self.paths, self.keys = [], []
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert, self.key)

        async def handle(reader, writer):
            try:
                head = await reader.readuntil(b"\r\n\r\n")
            except asyncio.IncompleteReadError:
                writer.close()
                return
            self.paths.append(head.split()[1].decode())
            body = json.dumps({"event": event, "data": data or {}}).encode()
            writer.write(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")
            writer.write(bytes([0x81, len(body)]) + body)
            try:
                while True:
                    first, second = await reader.readexactly(2)
                    length = second & 0x7F
                    if length == 126:
                        length = int.from_bytes(await reader.readexactly(2))
                    mask = await reader.readexactly(4)
                    payload = bytes(
                        b ^ mask[i % 4]
                        for i, b in enumerate(await reader.readexactly(length))
                    )
                    if first & 0x0F == 0x1:
                        self.keys.append(json.loads(payload)["params"]["DataOfCmd"])
            except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError):
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0, ssl=context)
        self.addCleanup(server.close)
        return server.sockets[0].getsockname()[1]

    async def test_websocket_pair_then_key(self):
        port = await self.fake_channel("ms.channel.connect", {"token": "123"})
        client = ws_api.SamsungWSClient("127.0.0.1", port=port)
        self.assertEqual(await client.pair(), "123")
        await client.send_key("KEY_HOME")
        await asyncio.sleep(0.1)
        self.assertNotIn("token=", self.paths[0])
        self.assertIn("token=123", self.paths[1])
        self.assertEqual(self.keys, ["KEY_HOME"])

    async def test_websocket_refused(self):
        port = await self.fake_channel("ms.channel.unauthorized")
        with self.assertRaises(api.SamsungIPAuthError):
            await ws_api.SamsungWSClient("127.0.0.1", port=port).pair()

    async def test_websocket_changed_certificate_never_gets_the_token(self):
        port = await self.fake_channel("ms.channel.connect")
        client = ws_api.SamsungWSClient(
            "127.0.0.1", token="secret", fingerprint="0" * 64, port=port
        )
        with self.assertRaises(api.SamsungIPCertificateError):
            await client.send_key("KEY_HOME")
        self.assertNotIn("secret", "".join(self.paths))

    async def test_hanging_app_query_means_standby(self):
        async def handle(reader, writer):
            await reader.read()  # never answer
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        self.addCleanup(server.close)
        port = server.sockets[0].getsockname()[1]
        client = ws_api.SamsungWSClient("127.0.0.1", rest_port=port)
        with unittest.mock.patch.object(ws_api, "PROBE_TIMEOUT", 0.2):
            self.assertFalse(await client.screen_on())

    async def test_installed_apps_keeps_only_found_ids(self):
        async def handle(reader, writer):
            head = await reader.readuntil(b"\r\n\r\n")
            status = b"200 OK" if b"/11101200001 " in head else b"404 Not Found"
            writer.write(b"HTTP/1.1 %s\r\nContent-Length: 0\r\n\r\n" % status)
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        self.addCleanup(server.close)
        port = server.sockets[0].getsockname()[1]
        client = ws_api.SamsungWSClient("127.0.0.1", rest_port=port)
        found = await client.installed_apps(
            {"netflix": ("999", "11101200001"), "youtube": ("111299001912",)}
        )
        self.assertEqual(found, {"netflix": "11101200001"})


class FakeStandby:
    """A TV that is off, with its network either up or asleep."""

    def __init__(self, network_up):
        self.network_up, self.on, self.sent = network_up, False, []

    async def screen_on(self):
        return self.on

    async def get_volume(self):
        if not (self.network_up or self.on):
            raise api.SamsungIPConnectionError("asleep")
        return 10

    async def get_mute(self):
        return False

    async def get_transport_state(self):
        return None

    async def get_aspect_ratio(self):
        return None

    async def wake(self):
        self.sent.append("wol")
        if not self.network_up:
            self.on = True

    async def send_key(self, key):
        self.sent.append(key)
        self.on = not self.on


class PowerOnTest(unittest.IsolatedAsyncioTestCase):
    async def turn_on(self, network_up):
        tv = FakeStandby(network_up)
        with unittest.mock.patch.object(backends, "WAKE_INTERVAL", 0):
            await backends.WebSocketBackend(tv).set_power(True)
        self.assertTrue(tv.on)
        return tv.sent

    async def test_network_up_uses_power_key(self):
        self.assertEqual(await self.turn_on(True), ["wol", "KEY_POWER"])

    async def test_asleep_uses_wake_on_lan_only(self):
        self.assertEqual(await self.turn_on(False), ["wol"])

    async def test_quick_off_then_on_waits_for_shutdown(self):
        tv = FakeStandby(True)
        tv.on = True
        screen_reads = 0

        async def slow_shutdown_screen():
            nonlocal screen_reads
            screen_reads += 1
            # Still reports True on the first read after KEY_POWER off, then False.
            if screen_reads == 2:
                return True
            return tv.on

        tv.screen_on = slow_shutdown_screen
        backend = backends.WebSocketBackend(tv)
        with unittest.mock.patch.object(backends, "WAKE_INTERVAL", 0):
            await backend.set_power(False)
            self.assertFalse(tv.on)
            await backend.set_power(True)
        self.assertTrue(tv.on)
        self.assertEqual(tv.sent, ["KEY_POWER", "wol", "KEY_POWER"])

    async def test_upnp_transport_and_aspect_ratio(self):
        async def handle(reader, writer):
            head = await reader.readuntil(b"\r\n\r\n")
            if b"#GetTransportInfo" in head:
                body = b"<CurrentTransportState>PLAYING</CurrentTransportState>"
            elif b"#X_GetAspectRatio" in head:
                body = b"<AspectRatio>Default</AspectRatio>"
            else:
                body = b""
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s"
                % (len(body), body)
            )
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        self.addCleanup(server.close)
        port = server.sockets[0].getsockname()[1]
        client = ws_api.SamsungWSClient("127.0.0.1", upnp_port=port)
        self.assertEqual(await client.get_transport_state(), "PLAYING")
        self.assertEqual(await client.get_aspect_ratio(), "Default")

    async def test_ip_backend_step_keys(self):
        calls = []

        class FakeIP:
            async def volume_step(self, up):
                calls.append(("vol", up))

            async def channel_step(self, up):
                calls.append(("ch", up))

            async def send_key(self, key):
                calls.append(("key", key))

        backend = backends.IPRemoteBackend(FakeIP())
        for name in ("volume_up", "volume_down", "channel_up", "channel_down", "home"):
            await backend.send_key(name)
        self.assertEqual(
            calls,
            [
                ("vol", True),
                ("vol", False),
                ("ch", True),
                ("ch", False),
                ("key", "firstScreen"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
