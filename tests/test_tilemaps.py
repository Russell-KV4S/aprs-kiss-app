import contextlib
import errno
import importlib.util
import socket
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from aprs_kiss_core import tilemaps
from aprs_kiss_core.tilemaps import MapError, import_file, open_source, remove_map, zxy_to_tileid

PNG = b"\x89PNG\r\n\x1a\n" + b"fake"
JPG = b"\xff\xd8\xff\xe0" + b"fake"


def make_mbtiles(path: Path, fmt: str = "png", data: bytes = PNG) -> None:
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE metadata (name text, value text)")
    db.execute("CREATE TABLE tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob)")
    db.executemany("INSERT INTO metadata VALUES (?, ?)",
                   [("name", "Topo"), ("format", fmt), ("bounds", "12,48.5,19,51"), ("attribution", "<a>© Topo</a>")])
    # zoom 8, x 137, XYZ y 87 -> TMS row 255 - 87 = 168
    db.execute("INSERT INTO tiles VALUES (8, 137, 168, ?)", (data,))
    db.execute("INSERT INTO tiles VALUES (12, 2200, 2700, ?)", (data,))
    db.commit()
    db.close()


class TileIdTest(unittest.TestCase):
    def test_pmtiles_spec_values(self):
        self.assertEqual(zxy_to_tileid(0, 0, 0), 0)
        self.assertEqual(zxy_to_tileid(1, 0, 0), 1)
        self.assertEqual(zxy_to_tileid(1, 0, 1), 2)
        self.assertEqual(zxy_to_tileid(1, 1, 1), 3)
        self.assertEqual(zxy_to_tileid(1, 1, 0), 4)
        self.assertEqual(zxy_to_tileid(2, 0, 0), 5)

    def test_ids_are_unique_per_zoom(self):
        for z in range(4):
            ids = {zxy_to_tileid(z, x, y) for x in range(1 << z) for y in range(1 << z)}
            self.assertEqual(len(ids), 4 ** z)
            self.assertEqual(min(ids), (4 ** z - 1) // 3)


def _varints(values):
    out = bytearray()
    for v in values:
        while True:
            b = v & 0x7F
            v >>= 7
            out.append(b | (0x80 if v else 0))
            if not v:
                break
    return bytes(out)


def make_pmtiles(path: Path, tiles: dict, kind: int = 2) -> None:
    """A minimal PMTiles v3 file: one root directory, uncompressed."""
    import struct
    entries = sorted((zxy_to_tileid(*k), v) for k, v in tiles.items())
    blob, offsets = b"", []
    for _, data in entries:
        offsets.append(len(blob))
        blob += data
    ids = [e[0] for e in entries]
    deltas = [ids[0]] + [b - a for a, b in zip(ids, ids[1:])]
    directory = (_varints([len(entries)]) + _varints(deltas) + _varints([1] * len(entries))
                 + _varints([len(d) for _, d in entries]) + _varints([o + 1 for o in offsets]))
    root_off = 127
    data_off = root_off + len(directory)
    head = bytearray(b"PMTiles" + bytes([3]))
    head += struct.pack("<8Q", root_off, len(directory), data_off, 0, data_off, 0, data_off, len(blob))
    head += struct.pack("<3Q", len(entries), len(entries), len(entries))
    head += bytes([0, 1, 1, kind, 8, 12])
    head += struct.pack("<4i", 120000000, 485000000, 190000000, 510000000)
    head += bytes([10]) + struct.pack("<2i", 0, 0)
    assert len(head) == 127
    path.write_bytes(bytes(head) + directory + blob)


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mbtiles(self):
        make_mbtiles(self.dir / "a.mbtiles")
        src = open_source(self.dir / "a.mbtiles")
        self.assertEqual((src.name, src.fmt, src.min_zoom, src.max_zoom), ("Topo", "png", 8, 12))
        self.assertEqual(src.bounds, (12.0, 48.5, 19.0, 51.0))
        self.assertEqual(src.attribution, "© Topo")
        self.assertEqual(src.tile(8, 137, 87), PNG)
        self.assertIsNone(src.tile(8, 137, 168))
        src.close()

    def test_vector_mbtiles_refused(self):
        make_mbtiles(self.dir / "v.mbtiles", fmt="pbf", data=b"\x1f\x8bxx")
        with self.assertRaises(MapError) as err:
            open_source(self.dir / "v.mbtiles")
        self.assertEqual(err.exception.code, "vector")

    def test_sqlitedb_rmaps(self):
        db = sqlite3.connect(self.dir / "o.sqlitedb")
        db.execute("CREATE TABLE tiles (x int, y int, z int, s int, image blob)")
        db.execute("CREATE TABLE info (maxzoom int, minzoom int)")
        db.execute("INSERT INTO tiles VALUES (137, 87, 9, 0, ?)", (JPG,))  # 17 - 8
        db.commit()
        db.close()
        with contextlib.closing(open_source(self.dir / "o.sqlitedb")) as src:
            self.assertEqual((src.fmt, src.min_zoom, src.max_zoom), ("jpg", 8, 8))
            self.assertEqual(src.tile(8, 137, 87), JPG)

    def test_pmtiles(self):
        tiles = {(8, 137, 87): PNG, (8, 138, 87): PNG + b"2", (12, 2200, 1395): PNG + b"3"}
        make_pmtiles(self.dir / "p.pmtiles", tiles)
        src = open_source(self.dir / "p.pmtiles")
        self.assertEqual((src.fmt, src.min_zoom, src.max_zoom), ("png", 8, 12))
        self.assertEqual(src.bounds, (12.0, 48.5, 19.0, 51.0))
        for key, data in tiles.items():
            self.assertEqual(src.tile(*key), data)
        self.assertIsNone(src.tile(8, 139, 87))
        src.close()

    def test_zip_and_folder_of_tiles(self):
        with zipfile.ZipFile(self.dir / "t.zip", "w") as z:
            z.writestr("Topo/8/137/87.png", PNG)
            z.writestr("Topo/9/274/175.png", PNG)
        with contextlib.closing(open_source(self.dir / "t.zip")) as src:
            self.assertEqual((src.min_zoom, src.max_zoom, src.fmt), (8, 9, "png"))
            self.assertEqual(src.tile(9, 274, 175), PNG)
        folder = self.dir / "f" / "8" / "137"
        folder.mkdir(parents=True)
        (folder / "87.jpg").write_bytes(JPG)
        self.assertEqual(open_source(self.dir / "f").tile(8, 137, 87), JPG)

    def test_unknown_file(self):
        (self.dir / "x.txt").write_text("hello")
        with self.assertRaises(MapError):
            open_source(self.dir / "x.txt")

    def test_uri_special_chars_and_failed_open_closes_handles(self):
        sharp = self.dir / "map #1.mbtiles"
        make_mbtiles(sharp)
        with contextlib.closing(open_source(sharp)) as src:
            self.assertEqual(src.tile(8, 137, 87), PNG)

        null_zoom = self.dir / "nullzoom.mbtiles"
        db = sqlite3.connect(null_zoom)
        db.execute("CREATE TABLE tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob)")
        db.execute("INSERT INTO tiles VALUES (NULL, 0, 0, ?)", (PNG,))
        db.commit()
        db.close()
        with self.assertRaises(MapError):
            open_source(null_zoom)
        null_zoom.unlink()

        bad_pm = self.dir / "bad.pmtiles"
        bad_pm.write_bytes(b"PMTiles\x02" + b"\x00" * 120)
        with self.assertRaises(MapError):
            open_source(bad_pm)
        bad_pm.unlink()

        bad_zip = self.dir / "empty.zip"
        with zipfile.ZipFile(bad_zip, "w") as z:
            z.writestr("readme.txt", "no tiles")
        with self.assertRaises(MapError):
            open_source(bad_zip)
        bad_zip.unlink()


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.maps = self.dir / "maps"

    def tearDown(self):
        self.tmp.cleanup()

    def test_computer_keeps_file_in_place(self):
        make_mbtiles(self.dir / "a.mbtiles")
        self.assertEqual(import_file(self.dir / "a.mbtiles", self.maps, True), [self.dir / "a.mbtiles"])

    def test_phone_moves_the_picked_copy(self):
        make_mbtiles(self.dir / "a.mbtiles")
        [path] = import_file(self.dir / "a.mbtiles", self.maps, False)
        self.assertEqual(path, self.maps / "a.mbtiles")
        self.assertFalse((self.dir / "a.mbtiles").exists())
        remove_map(path, self.maps)
        self.assertFalse(path.exists())

    def test_maps_found_after_the_apps_folder_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp, "OLD-ID", "data", "maps"), Path(tmp, "NEW-ID", "data", "maps")
            (new / "set").mkdir(parents=True)
            for name in ("a (1).mbtiles", "set/b.map"):
                (new / name).write_bytes(b"x")
            elsewhere = Path(tmp, "OLD-ID", "maps", "a (1).mbtiles")  # not the app's own folder
            paths = [str(p) for p in (old / "set/b.map", old / "a (1).mbtiles", old / "gone.mbtiles", elsewhere)]
            self.assertEqual(tilemaps.moved_with_app(paths, new),
                             [str(new / "set/b.map"), str(new / "a (1).mbtiles"), *paths[2:]])
            # imported again meanwhile: once only
            self.assertEqual(tilemaps.moved_with_app([paths[1], str(new / "a (1).mbtiles")], new),
                             [str(new / "a (1).mbtiles")])
            old.mkdir(parents=True)
            (old / "a (1).mbtiles").write_bytes(b"x")
            self.assertEqual(tilemaps.moved_with_app([paths[1]], new), [paths[1]])  # where it was: left alone

    def test_zip_with_map_files_is_unpacked(self):
        make_mbtiles(self.dir / "a.mbtiles")
        make_pmtiles(self.dir / "b.pmtiles", {(8, 137, 87): PNG})
        with zipfile.ZipFile(self.dir / "pack.zip", "w") as z:
            z.write(self.dir / "a.mbtiles", "maps/a.mbtiles")
            z.write(self.dir / "b.pmtiles", "b.pmtiles")
        found = import_file(self.dir / "pack.zip", self.maps, True)
        self.assertEqual(sorted(p.name for p in found), ["a.mbtiles", "b.pmtiles"])
        self.assertTrue(all(p.parent == self.maps for p in found))

    def test_remove_leaves_outside_files(self):
        make_mbtiles(self.dir / "a.mbtiles")
        remove_map(self.dir / "a.mbtiles", self.maps)
        self.assertTrue((self.dir / "a.mbtiles").exists())

    def test_remove_never_deletes_maps_dir_itself(self):
        self.maps.mkdir()
        make_mbtiles(self.maps / "keep.mbtiles")
        remove_map(self.maps, self.maps)
        self.assertTrue((self.maps / "keep.mbtiles").exists())

    @unittest.skipUnless(tilemaps._seven_zip(), "no 7-Zip")
    def test_7z(self):
        import subprocess
        make_mbtiles(self.dir / "a.mbtiles")
        subprocess.run([tilemaps._seven_zip(), "a", str(self.dir / "p.7z"), str(self.dir / "a.mbtiles")],
                       capture_output=True, check=True)
        [path] = import_file(self.dir / "p.7z", self.maps, True)
        with contextlib.closing(open_source(path)) as src:
            self.assertEqual(src.tile(8, 137, 87), PNG)


class ServerTest(unittest.TestCase):
    def test_serves_tiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_mbtiles(Path(tmp) / "a.mbtiles")
            server = tilemaps.TileServer()
            try:
                [(url, src)], failed = server.set_maps([str(Path(tmp) / "a.mbtiles"), str(Path(tmp) / "nope")])
                self.assertEqual(len(failed), 1)
                with urllib.request.urlopen(url.format(s=server.ports[0], z=8, x=137, y=87)) as r:
                    self.assertEqual((r.read(), r.headers["Content-Type"]), (PNG, "image/png"))
                with urllib.request.urlopen(url.format(s=server.ports[0], z=8, x=137, y=87) + "?again") as r:  # the map's second try
                    self.assertEqual(r.read(), PNG)
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(url.format(s=server.ports[0], z=8, x=1, y=1))
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(url.format(s=server.ports[0], z=99, x=0, y=0))
            finally:
                server.close()

    def test_maps_that_stay_in_the_list_stay_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [str(Path(tmp) / f"{name}.mbtiles") for name in "abc"]
            for path in paths:
                make_mbtiles(Path(path))
            server = tilemaps.TileServer()
            try:
                [a, b, c], _failed = server.set_maps(paths)
                with mock.patch.object(tilemaps, "open_source", side_effect=MapError("read", "not now")):
                    # one removed, the others the other way round: nothing is opened, so nothing can fail
                    self.assertEqual(server.set_maps([paths[2], paths[0]]), ([c, a], []))
                self.assertEqual(list(server.sources.values()), [c[1], a[1]])
                with self.assertRaises(sqlite3.ProgrammingError):  # the removed one is closed
                    b[1].tile(8, 137, 87)
                with urllib.request.urlopen(a[0].format(s=server.ports[0], z=8, x=137, y=87)) as r:
                    self.assertEqual(r.read(), PNG)
                [c2, a2, b2], _failed = server.set_maps([paths[2], paths[0], paths[1]])
                self.assertEqual([c2, a2], [c, a])
                self.assertEqual(b2[1].tile(8, 137, 87), PNG)
            finally:
                server.close()

    def test_a_changed_or_deleted_file_is_not_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.zip"
            for data in (PNG, PNG + b"newer"):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("8/137/87.png", data)
                if data == PNG:
                    server = tilemaps.TileServer()
                    self.addCleanup(server.close)
                    [(url, _src)], _failed = server.set_maps([str(path)])
            [(url2, src)], _failed = server.set_maps([str(path)])
            self.assertNotEqual(url2, url)
            self.assertEqual(src.tile(8, 137, 87), PNG + b"newer")
            server.set_maps([])
            path.unlink()
            opened, [(_path, err)] = server.set_maps([str(path)])
            self.assertEqual((opened, err.code, err.temporary), ([], "missing", False))

    def test_a_map_that_fails_for_a_moment_is_tried_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "a.mbtiles")
            make_mbtiles(Path(path))
            reasons = [OSError(errno.EMFILE, "Too many open files"),
                       sqlite3.OperationalError("unable to open database file")]
            real, tries = tilemaps._sqlite_ro, []

            def busy(p):
                tries.append(p)
                if len(tries) <= len(reasons):
                    raise reasons[len(tries) - 1]
                return real(p)

            server = tilemaps.TileServer()
            try:
                with (mock.patch.object(tilemaps, "_sqlite_ro", busy),
                      mock.patch.object(tilemaps.time, "sleep") as sleep):
                    [(_url, src)], failed = server.set_maps([path])
                    self.assertEqual((src.tile(8, 137, 87), failed), (PNG, []))
                    self.assertEqual(sleep.call_count, 2)
                    sleep.reset_mock()  # a file that is no map: no waiting
                    (Path(tmp) / "bad.mbtiles").write_bytes(b"nothing of the kind")
                    self.assertEqual(len(server.set_maps([path, str(Path(tmp) / "bad.mbtiles")])[1]), 1)
                    sleep.assert_not_called()
            finally:
                server.close()

    def test_closing_waits_for_the_tile_being_read(self):
        # an SQLite file closed while another thread reads from it crashes Python
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            make_mbtiles(tmp / "a.mbtiles")
            make_pmtiles(tmp / "b.pmtiles", {(0, 0, 0): PNG})
            with zipfile.ZipFile(tmp / "c.zip", "w") as z:
                z.writestr("0/0/0.png", PNG)
            db = sqlite3.connect(tmp / "d.sqlitedb")
            db.execute("CREATE TABLE tiles (x int, y int, z int, s int, image blob)")
            db.execute("INSERT INTO tiles VALUES (0, 0, 17, 0, ?)", (PNG,))
            db.commit()
            db.close()
            for name in ("a.mbtiles", "b.pmtiles", "c.zip", "d.sqlitedb"):
                with self.subTest(name):
                    source = open_source(tmp / name)
                    closing = threading.Thread(target=source.close)
                    with source._lock:  # as tile() holds it
                        closing.start()
                        closing.join(0.1)
                        self.assertTrue(closing.is_alive())
                    closing.join(5)
                    self.assertFalse(closing.is_alive())

    def test_a_screenful_of_requests_waits_its_turn(self):
        # Accepting is stopped while the connections come in, so all of them have to wait, however fast this computer
        # is: more than the 128 a Mac lets wait at one port.
        with tempfile.TemporaryDirectory() as tmp:
            make_mbtiles(Path(tmp) / "a.mbtiles")
            server = tilemaps.TileServer()
            clients = []
            try:
                [(url, _src)], _failed = server.set_maps([str(Path(tmp) / "a.mbtiles")])
                ports = server.ports
                path = url.format(s=0, z=8, x=137, y=87).split(":0", 1)[1]
                server._pause()
                for i in range(300):
                    client = socket.create_connection(("127.0.0.1", ports[i % len(ports)]), timeout=10)
                    clients.append(client)
                    client.sendall(f"GET {path} HTTP/1.0\r\n\r\n".encode())
                server._listen()
                for client in clients:
                    with client.makefile("rb") as answer:
                        self.assertTrue(answer.read().endswith(PNG))
            finally:
                for client in clients:
                    client.close()
                server.close()

    def test_ports_closed_by_the_system_are_replaced(self):
        # as iOS does to an app it has put to sleep
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a", "b"):
                make_mbtiles(Path(tmp) / f"{name}.mbtiles")
            server = tilemaps.TileServer()
            try:
                before, _failed = server.set_maps([str(Path(tmp) / "a.mbtiles"), str(Path(tmp) / "b.mbtiles")])
                self.assertIsNone(server.revive())  # all is well: nothing changes
                ports = server.ports
                server._pause()
                for one in server._servers:
                    one.socket.close()
                with self.assertRaises(OSError):
                    urllib.request.urlopen(before[0][0].format(s=ports[0], z=8, x=137, y=87), timeout=5)
                after = server.revive()
                self.assertEqual([src for _url, src in after], [src for _url, src in before])
                self.assertFalse({url for url, _src in after} & {url for url, _src in before})
                self.assertEqual(len(server.ports), tilemaps.PORTS)
                for url, _src in after:
                    for port in server.ports:
                        with urllib.request.urlopen(url.format(s=port, z=8, x=137, y=87), timeout=5) as r:
                            self.assertEqual(r.read(), PNG)
                self.assertIsNone(server.revive())
            finally:
                server.close()

    @unittest.skipIf(importlib.util.find_spec("resource") is None, "no such limit on Windows")
    def test_starting_makes_room_for_a_screenful_of_connections(self):
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if hard != resource.RLIM_INFINITY and hard <= 512:
            self.skipTest("this system does not allow more")
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, hard))  # what a Mac gives an app
        server = tilemaps.TileServer()
        self.addCleanup(server.close)
        self.assertEqual(len(set(server.ports)), tilemaps.PORTS)
        wanted = tilemaps.OPEN_FILES if hard == resource.RLIM_INFINITY else min(tilemaps.OPEN_FILES, hard)
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE), (wanted, hard))
        resource.setrlimit(resource.RLIMIT_NOFILE, (wanted - 1, hard))
        tilemaps.allow_more_open_files()
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE)[0], wanted)


if __name__ == "__main__":
    unittest.main()
