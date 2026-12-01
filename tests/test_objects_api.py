"""The objects' REST API over real HTTP: the key, making, changing, switching, deleting, errors."""

import asyncio
import json
import pathlib
import tempfile
import unittest

from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine
from aprs_kiss_core.objects_api import ObjectsApi, parse_time

KEY = "secret-key"


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.engine = Engine(Config(callsign="OK1SIM-7", latitude=49.7, longitude=13.4).validate(),
                             pathlib.Path(tmp.name))
        self.sent = []

        async def keep(raw):
            self.sent.append(raw)
        self.engine.station._send_frame = keep
        self.engine.station.tx_enabled = True
        from unittest import mock
        for name, value in (("MIN_TX_GAP", 0), ("MAX_TX_PER_10_MIN", 100)):
            patch = mock.patch(f"aprs_kiss_core.station.{name}", value)
            patch.start()
            self.addCleanup(patch.stop)
        self.api = ObjectsApi(self.engine, KEY, port=0)
        await self.api.start()
        self.addAsyncCleanup(self.api.stop)

    async def call(self, method, path, body=None, key=KEY):
        r, w = await asyncio.open_connection("127.0.0.1", self.api.port)
        data = b"" if body is None else json.dumps(body).encode()
        head = [f"{method} /api/v1{path} HTTP/1.1", "Host: x", f"Content-Length: {len(data)}"]
        if key:
            head.append(f"Authorization: Bearer {key}")
        w.write(("\r\n".join(head) + "\r\n\r\n").encode() + data)
        await w.drain()
        raw = await r.read()
        w.close()
        head, _, body = raw.partition(b"\r\n\r\n")
        status = int(head.split(b" ")[1])
        return status, json.loads(body) if body else None

    def last_info(self):
        from aprs_kiss_core.ax25 import Frame
        return Frame.decode(self.sent[-1]).info.decode()

    async def test_key_needed(self):
        status, body = await self.call("GET", "/objects", key="wrong")
        self.assertEqual(status, 401)
        status, spec = await self.call("GET", "/openapi.json", key=None)  # the description is open
        self.assertEqual((status, spec["openapi"]), (200, "3.1.0"))

    async def test_life_of_an_object(self):
        status, body = await self.call("PUT", "/objects/OK0XYZ", {
            "lat": 49.75, "lon": 13.37, "comment": "Plzen", "frequency_mhz": 145.6, "tone_hz": 88.5,
            "offset_khz": -600, "via": "radio"})
        self.assertEqual(status, 201)
        self.assertEqual(body["state"], "on")
        self.assertTrue(self.last_info().startswith(";OK0XYZ   *"))
        self.assertIn("145.600MHz T088 -060 Plzen", self.last_info())
        status, body = await self.call("PATCH", "/objects/OK0XYZ", {"comment": "Krkavec"})
        self.assertEqual((status, body["comment"], body["frequency_mhz"]), (200, "Krkavec", 145.6))
        status, body = await self.call("PATCH", "/objects/OK0XYZ", {"enabled": False})
        self.assertEqual((body["enabled"], body["state"]), (False, "off"))
        self.assertTrue(self.last_info().startswith(";OK0XYZ   _"))
        status, body = await self.call("GET", "/objects")
        self.assertEqual([o["name"] for o in body], ["OK0XYZ"])
        status, _ = await self.call("DELETE", "/objects/OK0XYZ")
        self.assertEqual(status, 204)
        status, _ = await self.call("GET", "/objects/OK0XYZ")
        self.assertEqual(status, 404)

    async def test_dates_and_rename(self):
        status, body = await self.call("PUT", "/objects/FIELD%20DAY", {
            "lat": 49.7, "lon": 13.4, "symbol": "/E", "via": "radio", "start": "2099-05-10", "until": "2099-05-12"})
        self.assertEqual((status, body["state"]), (201, "waiting"))
        self.assertEqual(self.sent, [])  # nothing on the air before its start
        self.assertTrue(body["start"].startswith("2099-05-10T00:00:00"))
        self.assertTrue(body["until"].startswith("2099-05-13T00:00:00"))  # to the end of the 12th
        status, body = await self.call("PATCH", "/objects/FIELD%20DAY", {"name": "FD2099"})
        self.assertEqual((status, body["name"]), (200, "FD2099"))
        status, body = await self.call("GET", "/objects")
        self.assertEqual([o["name"] for o in body], ["FD2099"])

    async def test_errors(self):
        status, body = await self.call("PUT", "/objects/X", {"lat": 49.7})
        self.assertEqual(status, 400)
        status, body = await self.call("PUT", "/objects/X", {"lat": 49.7, "lon": 13.4, "colour": "red"})
        self.assertIn("colour", body["error"])
        status, body = await self.call("PUT", "/objects/X", {"lat": 49.7, "lon": 13.4, "every_minutes": 5})
        self.assertEqual(status, 400)  # 5 minutes only over the internet
        status, _ = await self.call("PATCH", "/objects/NONE", {"comment": "x"})
        self.assertEqual(status, 404)
        self.engine.station.tx_enabled = False
        status, body = await self.call("PUT", "/objects/X", {"lat": 49.7, "lon": 13.4, "via": "radio"})
        self.assertEqual(status, 503)
        self.assertEqual(self.engine.objects.items, [])

    def test_times(self):
        import datetime as dt
        self.assertEqual(parse_time("2027-05-10T18:00:00Z"),
                         dt.datetime(2027, 5, 10, 18, tzinfo=dt.timezone.utc).timestamp())
        self.assertIsNone(parse_time(None))
        self.assertEqual(parse_time(1800000000), 1800000000.0)
        from aprs_kiss_core.objects_api import ApiError
        with self.assertRaises(ApiError):
            parse_time(float("nan"))
        with self.assertRaises(ApiError):
            parse_time("9999-12-31", end=True)

    async def test_bad_content_length_and_non_finite_json(self):
        for hdr in ("abc", "-5"):
            r, w = await asyncio.open_connection("127.0.0.1", self.api.port)
            w.write(f"PUT /api/v1/objects/X HTTP/1.1\r\nHost: x\r\nContent-Length: {hdr}\r\n"
                    f"Authorization: Bearer {KEY}\r\n\r\n".encode())
            await w.drain()
            raw = await r.read()
            w.close()
            self.assertEqual(int(raw.split(b" ")[1]), 400)
        status, _ = await self.call("PUT", "/objects/X", {"lat": float("nan"), "lon": 13.4})
        self.assertEqual(status, 400)
        status, _ = await self.call("PUT", "/objects/X", {"lat": 49.7, "lon": 13.4, "frequency_mhz": float("inf")})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
