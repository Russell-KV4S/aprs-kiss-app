"""Tests for the Android Auto / notification loopback bridge (aprs_kiss_core.car_bridge)."""

import asyncio
import json
import pathlib
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import car_bridge  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402


def _req(port: int, token: str | None, method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


class CarBridgeTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = pathlib.Path(self._tmp.name)
        conf = Config(callsign="KV4S-9", latitude=33.5, longitude=-86.8, disclaimer_accepted=True).validate()
        self.engine = Engine(conf, self.folder)
        now = time.time()
        self.engine.station.heard["W1AW"] = {
            "call": "W1AW", "latitude": 33.6, "longitude": -86.8,
            "last_heard": now - 60, "last_rf": now - 60, "comment": "Near station", "count": 1,
        }
        self.engine.station.heard["K4FAR"] = {
            "call": "K4FAR", "latitude": 35.0, "longitude": -86.8,
            "last_heard": now - 10, "last_rf": now - 10, "comment": "Recent far", "count": 1,
        }
        self.engine.messages.append({
            "direction": "in", "from": "W1AW", "to": "KV4S-9",
            "text": "Hello from W1AW", "time": now - 30, "msg_no": "1", "via": "radio",
        })
        self.unread = {"W1AW": 1}
        self.config_saved = 0
        self.sent_calls = []

        async def fake_send(to: str, text: str, via: str = "both"):
            self.sent_calls.append((to, text, via))
            self.engine.messages.append({
                "direction": "out", "from": "KV4S-9", "to": to,
                "text": text, "time": time.time(), "msg_no": "99", "via": via,
            })
            return {"to": to, "text": text}

        self.engine.send_aprs_message = fake_send  # type: ignore[method-assign]
        self.bridge = car_bridge.CarBridgeServer(
            self.engine,
            self.folder,
            get_unread=lambda: dict(self.unread),
            mark_read=lambda c: self.unread.pop(c.upper(), None),
            on_config_changed=lambda: setattr(self, "config_saved", self.config_saved + 1),
        )
        self.port = await self.bridge.start()
        self.token = self.bridge.token

    async def asyncTearDown(self):
        await self.bridge.stop()
        self._tmp.cleanup()

    async def test_auth_and_credentials_file(self):
        cred_file = self.folder / car_bridge.BRIDGE_FILE
        self.assertTrue(cred_file.is_file())
        creds = json.loads(cred_file.read_text(encoding="utf-8"))
        self.assertEqual(creds["port"], self.port)
        self.assertEqual(creds["token"], self.token)

        code, _ = await asyncio.to_thread(_req, self.port, None, "GET", "/car/v1/state")
        self.assertEqual(code, 401)
        code, _ = await asyncio.to_thread(_req, self.port, "wrong", "GET", "/car/v1/state")
        self.assertEqual(code, 401)

    async def test_state_and_stations_sorting(self):
        code, state = await asyncio.to_thread(_req, self.port, self.token, "GET", "/car/v1/state")
        self.assertEqual(code, 200)
        self.assertEqual(state["callsign"], "KV4S-9")
        self.assertEqual(state["settings"]["view_radius_mi"], 15)
        self.assertEqual(state["unread_total"], 1)
        self.assertEqual(len(state["radar_products"]), 7)

        code, recent = await asyncio.to_thread(_req, self.port, self.token, "GET", "/car/v1/stations?sort=time")
        self.assertEqual(code, 200)
        self.assertEqual([s["call"] for s in recent["stations"]], ["K4FAR", "W1AW"])

        code, closest = await asyncio.to_thread(_req, self.port, self.token, "GET", "/car/v1/stations?sort=distance")
        self.assertEqual(code, 200)
        self.assertEqual([s["call"] for s in closest["stations"]], ["W1AW", "K4FAR"])

    async def test_messages_send_and_mark_read(self):
        code, thread = await asyncio.to_thread(_req, self.port, self.token, "GET", "/car/v1/messages/W1AW")
        self.assertEqual(code, 200)
        self.assertEqual(thread["call"], "W1AW")
        self.assertEqual(len(thread["messages"]), 1)
        self.assertIn("73 de KV4S-9", thread["quick_messages"])

        code, res = await asyncio.to_thread(
            _req, self.port, self.token, "POST", "/car/v1/messages/send", {"to": "W1AW", "text": "On my way"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(self.sent_calls[0][:2], ("W1AW", "On my way"))
        self.assertEqual(self.unread, {})

        self.unread["K4FAR"] = 2
        code, res = await asyncio.to_thread(
            _req, self.port, self.token, "POST", "/car/v1/messages/mark_read", {"call": "K4FAR"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(self.unread, {})

        code, _ = await asyncio.to_thread(
            _req, self.port, self.token, "POST", "/car/v1/messages/send", {"to": "", "text": "Hi"},
        )
        self.assertEqual(code, 400)

    async def test_patch_settings(self):
        code, updated = await asyncio.to_thread(
            _req, self.port, self.token, "PATCH", "/car/v1/settings",
            {"view_radius_mi": 20, "radar_enabled": False, "radar_product": "n0u", "stations_sort": "distance"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(updated["view_radius_mi"], 20)
        self.assertEqual(updated["radar_product"], "n0u")
        self.assertEqual(updated["stations_sort"], "distance")
        self.assertEqual(self.config_saved, 1)

        code, _ = await asyncio.to_thread(
            _req, self.port, self.token, "PATCH", "/car/v1/settings", {"radar_product": "invalid"},
        )
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
