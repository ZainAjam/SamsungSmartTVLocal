"""Pair with a TV and try commands without Home Assistant.

    python scripts/tv.py <host> pair
    python scripts/tv.py <host> status
    python scripts/tv.py <host> call <method> ['{"name": "value"}']

For a TV without IP Remote: ws-pair, ws-status, ws-key <KEY_NAME>.

The token is saved to .tv_token.json. Keep that file private.
"""

import asyncio
import importlib
import json
from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parent.parent
TOKEN_FILE = ROOT / ".tv_token.json"

# Load the client modules without Home Assistant, which the package imports.
package = types.ModuleType("tvpkg")
package.__path__ = [str(ROOT / "custom_components" / "local_samsung_smart_tv")]
sys.modules["tvpkg"] = package
api = importlib.import_module("tvpkg.api")
ws_api = importlib.import_module("tvpkg.ws_api")


def save(host: str, client) -> None:
    saved = json.loads(TOKEN_FILE.read_text()) if TOKEN_FILE.exists() else {}
    saved[host] = {"token": client.token, "fingerprint": client.fingerprint}
    TOKEN_FILE.write_text(json.dumps(saved))


async def websocket(host: str, saved: dict, action: str, *args: str) -> None:
    client = ws_api.SamsungWSClient(host, **saved)
    if action == "pair":
        print("Choose Allow on the TV now...")
        await client.pair()
        save(host, client)
        print("Paired.")
    elif action == "status":
        print("volume", await client.get_volume(), "muted", await client.get_mute())
    elif action == "key":
        await client.send_key(args[0])
    else:
        sys.exit(__doc__)


async def main(host: str, action: str, *args: str) -> None:
    saved = {}
    if TOKEN_FILE.exists():
        saved = json.loads(TOKEN_FILE.read_text()).get(host, {})
    if action.startswith("ws-"):
        await websocket(host, saved, action[3:], *args)
        return
    client = api.SamsungIPClient(host, **saved)

    if action == "pair":
        print("Choose Allow on the TV now...")
        await client.pair()
        save(host, client)
        print("Paired.")
    elif action == "status":
        for method in ("powerControl", "getTVStates", "getVideoStates"):
            try:
                print(method, await client.request(method))
            except api.SamsungIPResponseError as err:
                print(method, "refused:", err)
    elif action == "call":
        params = json.loads(args[1]) if len(args) > 1 else None
        print(await client.request(args[0], params))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        asyncio.run(main(*sys.argv[1:]))
    except api.SamsungIPError as err:
        sys.exit(f"{type(err).__name__}: {err}")
