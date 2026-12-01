"""Weather radar: which service for a place, and its latest picture read from the service's answer."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import radar  # noqa: E402

IEM = {"meta": {"vcp": None, "product": "N0Q", "site": "USCOMP", "valid": "2026-12-01T12:10:00Z",
                "processing_time_secs": 102, "radar_quorum": "143/147"}}
RAINVIEWER = {"version": "2.0", "generated": 1796126419, "host": "https://tilecache.rainviewer.com",
              "radar": {"past": [{"time": 1796119800, "path": "/v2/radar/ceb11bc6ef32"},
                                 {"time": 1796120400, "path": "/v2/radar/33df31589fe7"},
                                 {"time": 1796119200, "path": "/v2/radar/d7691929da2f"}]}}


class RadarTest(unittest.TestCase):
    def test_source_for_place(self):
        self.assertEqual(radar.source_for(35.96, -83.92), "iem")  # Knoxville
        self.assertEqual(radar.source_for(47.6, -122.3), "iem")  # Seattle
        self.assertEqual(radar.source_for(25.8, -80.2), "iem")  # Miami
        self.assertEqual(radar.source_for(61.2, -149.9), "rainviewer")  # Anchorage: outside the mosaic
        self.assertEqual(radar.source_for(21.3, -157.8), "rainviewer")  # Honolulu
        self.assertEqual(radar.source_for(49.8, 15.5), "rainviewer")  # Czechia

    def test_iem_frame(self):
        frame = radar.iem_frame(IEM)
        self.assertEqual(frame.source, "iem")
        self.assertEqual(frame.time, 1796127000)  # 2026-12-01 12:10:00 UTC
        self.assertTrue(frame.url.startswith(radar.IEM_TILES))
        self.assertTrue(frame.url.endswith("?v=1796127000"))  # each picture its own address
        self.assertEqual(frame.bounds, radar.US_BOUNDS)
        self.assertIn("{z}/{x}/{y}", frame.url)

    def test_iem_frame_bad(self):
        with self.assertRaises((KeyError, TypeError)):
            radar.iem_frame({})
        with self.assertRaises(ValueError):
            radar.iem_frame({"meta": {"valid": "yesterday"}})

    def test_rainviewer_newest_frame(self):
        frame = radar.rainviewer_frame(RAINVIEWER)
        self.assertEqual(frame.source, "rainviewer")
        self.assertEqual(frame.time, 1796120400)
        self.assertEqual(frame.url, "https://tilecache.rainviewer.com/v2/radar/33df31589fe7/256/{z}/{x}/{y}/2/1_1.png")
        self.assertEqual(frame.max_native_zoom, radar.RAINVIEWER_MAX_ZOOM)
        self.assertIsNone(frame.bounds)

    def test_rainviewer_empty(self):
        for meta in ({}, {"host": "https://x"}, {"host": "https://x", "radar": {"past": []}},
                     {"radar": {"past": RAINVIEWER["radar"]["past"]}}):
            with self.subTest(meta=meta), self.assertRaises(ValueError):
                radar.rainviewer_frame(meta)

    def test_stale(self):
        frame = radar.iem_frame(IEM)
        self.assertFalse(frame.stale(frame.time + 600))
        self.assertTrue(frame.stale(frame.time + radar.STALE_SECONDS + 1))

    def test_frames_compare(self):
        """The map swaps the layer only for a different picture."""
        self.assertEqual(radar.iem_frame(IEM), radar.iem_frame(IEM))
        later = {"meta": {"valid": "2026-12-01T12:15:00Z"}}
        self.assertNotEqual(radar.iem_frame(IEM), radar.iem_frame(later))


try:
    import flet_map as fm  # noqa: E402

    from aprs_kiss_app import offline_map  # noqa: E402 - needs flet
except ImportError:
    offline_map = None


@unittest.skipIf(offline_map is None, "needs flet")
class RadarLayerTest(unittest.TestCase):
    def test_radar_over_the_online_map_only(self):
        base = offline_map.BaseMap(fm.MarkerLayer(markers=[]), (35.96, -83.92), 8)
        base.radar = offline_map.radar_layer(radar.iem_frame(IEM))
        base.radar_credit = "Radar: IEM NEXRAD 07:10"
        layers = base.layers(offline=False)
        self.assertIn(base.radar, layers)
        self.assertLess(layers.index(base.tiles), layers.index(base.radar))  # over the map…
        self.assertLess(layers.index(base.radar), layers.index(base.markers))  # …under the stations
        self.assertTrue(base.credit_text.value.endswith(" · Radar: IEM NEXRAD 07:10"))
        offline = base.layers(offline=True)
        self.assertNotIn(base.radar, offline)
        self.assertNotIn("Radar", base.credit_text.value)

    def test_layer_follows_the_frame(self):
        layer = offline_map.radar_layer(radar.rainviewer_frame(RAINVIEWER))
        self.assertEqual(layer.max_native_zoom, radar.RAINVIEWER_MAX_ZOOM)
        self.assertIsNone(layer.tile_bounds)
        self.assertEqual(layer.opacity, offline_map.RADAR_OPACITY)


if __name__ == "__main__":
    unittest.main()
