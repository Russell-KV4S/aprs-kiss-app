"""The reader for Navit's map files, on small files written here from the documented format."""

import contextlib
import random
import struct
import tempfile
import tracemalloc
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

from aprs_kiss_core import navitmap
from aprs_kiss_core.navitmap import A_ENTRY, A_LABEL, A_ORDER, A_STREET, SUBMAP, NavitError, NavitFile, is_navit

STREET, LAKE, TOWN = 0x80000008, 0xC0000003, 0x00010010
ALL = frozenset([STREET, LAKE, TOWN])
EVERYWHERE = (-1e9, -1e9, 1e9, 1e9)


def attr(kind: int, value: bytes) -> bytes:
    value += bytes(-len(value) % 4)
    return struct.pack("<iI", len(value) // 4 + 1, kind) + value


def name(kind: int, text: str) -> bytes:
    return attr(kind, text.encode() + b"\0")


def item(kind: int, points: list, attrs: bytes = b"") -> bytes:
    coords = b"".join(struct.pack("<ii", *p) for p in points)
    body = struct.pack("<Ii", kind, len(coords) // 4) + coords + attrs
    return struct.pack("<i", len(body) // 4) + body


def submap(number: int, box: tuple, order: tuple = (0, 18)) -> bytes:
    x0, y0, x1, y1 = box
    return item(SUBMAP, [(x0, y0), (x1, y1)],
                attr(A_ORDER, struct.pack("<HH", *order)) + attr(A_ENTRY, struct.pack("<i", number)))


def make_navit(path: Path, entries: list, *, packed: bool = True, zip64: bool = False, last: str = "index",
               sizes: dict | None = None) -> None:
    """entries: the data of each; the last one is the index. sizes: another unpacked size for an entry, a lie."""
    body, directory, shared = bytearray(), bytearray(), {}
    for n, data in enumerate(entries):
        entry_name = last.encode() if n == len(entries) - 1 else b"%08d" % n
        if data not in shared:  # the same data is written once: a file of 70,000 entries stays small
            stored = data
            if packed:
                tool = zlib.compressobj(9, zlib.DEFLATED, -15)
                stored = tool.compress(data) + tool.flush()
            shared[data] = len(body), len(stored)
            body += struct.pack("<4s5H3I2H", b"PK\x03\x04", 45, 0, 8 if packed else 0, 0, 0, zlib.crc32(data),
                                len(stored), len(data), len(entry_name), 0) + entry_name + stored
        offset, length = shared[data]
        size = (sizes or {}).get(n, len(data))
        extra = struct.pack("<HHQQQ", 1, 24, size, length, offset) if zip64 else b""
        shown = [0xFFFFFFFF] * 3 if zip64 else [length, size, offset]
        directory += struct.pack("<4s6H3I5H2I", b"PK\x01\x02", 45, 45, 0, 8 if packed else 0, 0, 0, zlib.crc32(data),
                                 *shown[:2],
                                 len(entry_name), len(extra), 0, 0, 0, 0, shown[2]) + entry_name + extra
    at, count = len(body), len(entries)
    end = b""
    if zip64:
        end += struct.pack("<4sQ2H2I4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, count, count, len(directory), at)
        end += struct.pack("<4sIQI", b"PK\x06\x07", 0, at + len(directory), 1)
    end += struct.pack("<4s4H2IH", b"PK\x05\x06", 0, 0, count & 0xFFFF, count & 0xFFFF,
                       0xFFFFFFFF if zip64 else len(directory), 0xFFFFFFFF if zip64 else at, 0)
    path.write_bytes(bytes(body + directory) + end)


HERE = (0, 0, 10_000, 10_000)
THERE = (50_000, 50_000, 60_000, 60_000)


def town_map() -> list:
    near = (item(STREET, [(100, 200), (300, 50)], name(A_STREET, "Žižkova třída"))
            + item(LAKE, [(1000, 1000), (3000, 1200), (2000, 4000)])
            + item(TOWN, [(500, 600)], name(A_LABEL, "Kōbe")))
    return [near, item(STREET, [(51_000, 51_000), (52_000, 52_000)], name(A_STREET, "Улица")),
            item(STREET, [(400, 400), (500, 500)], name(A_STREET, "Alley")),
            submap(0, HERE) + submap(1, THERE) + submap(2, HERE, (14, 18))]


class NavitCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "map.bin"

    def open(self, entries: list | None = None, **how) -> NavitFile:
        make_navit(self.path, entries or town_map(), **how)
        file = NavitFile(self.path)
        self.addCleanup(file.close)
        return file


class ReadTest(NavitCase):
    def test_every_way_of_packing(self):
        for packed in (False, True):
            for zip64 in (False, True):
                with self.subTest(packed=packed, zip64=zip64):
                    file = self.open(packed=packed, zip64=zip64)
                    self.assertTrue(is_navit(self.path))
                    self.assertEqual(len(file.items(EVERYWHERE, 18, ALL)), 5)

    def test_python_can_read_the_test_file(self):
        make_navit(self.path, town_map(), zip64=True)
        with zipfile.ZipFile(self.path) as z:  # or these tests would test nothing but themselves
            self.assertIsNone(z.testzip())
            self.assertEqual([i.filename for i in z.infolist()], ["00000000", "00000001", "00000002", "index"])

    def test_points_and_names(self):
        by_type = {i[navitmap.TYPE]: i for i in self.open().items((0, 0, 3500, 4500), 10, ALL)}
        street, lake, town = by_type[STREET], by_type[LAKE], by_type[TOWN]
        self.assertEqual(navitmap.points(street), (100, 200, 300, 50))
        self.assertEqual(street[1:5], (100, 50, 300, 200))
        self.assertEqual(navitmap.text(street, A_STREET), "Žižkova třída")
        self.assertEqual(navitmap.points(lake), (1000, 1000, 3000, 1200, 2000, 4000))
        self.assertEqual(lake[1:5], (1000, 1000, 3000, 4000))
        self.assertEqual(navitmap.text(lake, A_LABEL), "")
        self.assertIsNone(navitmap.attribute(lake, A_LABEL))
        self.assertEqual(town[1:5], (500, 600, 500, 600))
        self.assertEqual(navitmap.text(town, A_STREET, A_LABEL), "Kōbe")

    def test_the_first_attribute_asked_for_wins(self):
        both = item(TOWN, [(1, 1)], name(A_LABEL, "second") + name(A_STREET, "first"))
        found, = self.open([both, submap(0, HERE)]).items(EVERYWHERE, 1, ALL)
        self.assertEqual(navitmap.text(found, A_STREET, A_LABEL), "first")
        self.assertEqual(navitmap.text(found, A_LABEL, A_STREET), "second")

    def test_box_level_and_types(self):
        file = self.open()

        def names(box, order, types=ALL):
            return sorted(navitmap.text(i, A_STREET, A_LABEL) for i in file.items(box, order, types))
        self.assertEqual(names(HERE, 10), ["", "Kōbe", "Žižkova třída"])
        self.assertEqual(names(HERE, 14), ["", "Alley", "Kōbe", "Žižkova třída"])
        self.assertEqual(names(THERE, 14), ["Улица"])
        self.assertEqual(names((20_000, 20_000, 30_000, 30_000), 18), [])
        self.assertEqual(names(HERE, 10, [STREET]), ["Žižkova třída"])
        self.assertEqual(names(HERE, 10), ["", "Kōbe", "Žižkova třída"])  # not the streets alone from the cache

    def test_squares_in_squares(self):
        inner = item(STREET, [(1, 1), (2, 2)], name(A_STREET, "Deep"))
        file = self.open([inner, submap(0, HERE), submap(1, HERE) + submap(0, HERE)])
        found = file.items(HERE, 5, ALL)
        self.assertEqual([navitmap.text(i, A_STREET) for i in found], ["Deep"])  # reached twice, given once

    def test_more_entries_than_the_old_zip_can_count(self):
        # 70,001: the count in the file's end is 16 bits long, and says 4,465
        file = self.open([b""] * 69_999 + [item(STREET, [(1, 1), (2, 2)]), submap(69_999, HERE)])
        self.assertEqual(file.root, 70_000)
        self.assertEqual(len(file.items(HERE, 5, ALL)), 1)

    def test_little_is_kept(self):
        entries = [item(STREET, [(n, n), (n + 1, n + 1)], name(A_STREET, "x" * 4000)) for n in range(50)]
        make_navit(self.path, [*entries, b"".join(submap(n, HERE) for n in range(50))])
        with contextlib.closing(NavitFile(self.path, cache_bytes=30_000)) as file:
            for _ in range(2):
                self.assertEqual(len(file.items(HERE, 5, ALL)), 50)
                self.assertLessEqual(file._cached, 30_000)
                self.assertEqual(file._cached, sum(size for _items, size in file._cache.values()))

    def test_a_few_items_of_large_entries_count_with_all_of_their_entry(self):
        # an item keeps its whole entry's data alive: one street in 200 kB of other things
        other = item(LAKE, [(1, 1), (2, 2), (3, 1)], attr(A_LABEL, bytes(200_000)))
        entries = [item(STREET, [(n, n), (n + 1, n + 1)]) + other for n in range(20)]
        make_navit(self.path, [*entries, b"".join(submap(n, HERE) for n in range(20))])
        with contextlib.closing(NavitFile(self.path, cache_bytes=1_000_000)) as file:
            tracemalloc.start()
            try:
                self.assertEqual(len(file.items(HERE, 5, frozenset([STREET]))), 20)
                self.assertLess(tracemalloc.get_traced_memory()[0], 1_300_000)
            finally:
                tracemalloc.stop()


class PlaceTest(NavitCase):
    def test_there_and_back(self):
        for lat, lon in ((0, 0), (50.08, 14.42), (-33.86, 151.2), (64.1, -21.9)):
            back = navitmap.to_degrees(*navitmap.to_metres(lat, lon))
            self.assertAlmostEqual(back[0], lat, 9)
            self.assertAlmostEqual(back[1], lon, 9)
        self.assertAlmostEqual(navitmap.to_metres(0, 180)[0], navitmap.WORLD, 3)
        navitmap.to_metres(-90, 0)
        navitmap.to_metres(90, 0)  # no error

    def test_bounds_are_those_of_the_small_squares(self):
        # the square around them is much larger than what is in it
        big = (-3_000_000, -3_000_000, 3_000_000, 3_000_000)
        near, far = item(STREET, [(1, 1), (2, 2)]), item(STREET, [(51_000, 51_000), (52_000, 52_000)])
        file = self.open([near, far, submap(0, HERE) + submap(1, THERE), submap(2, big)])
        west, south, east, north = file.bounds
        self.assertAlmostEqual(west, 0, 6)
        self.assertAlmostEqual(south, 0, 6)
        self.assertAlmostEqual(east, navitmap.to_degrees(60_000, 60_000)[1], 6)
        self.assertAlmostEqual(north, navitmap.to_degrees(60_000, 60_000)[0], 6)

    def test_bounds_of_a_map_with_large_squares_only(self):
        big = (-1_000_000, -500_000, 1_000_000, 500_000)
        west, south, east, north = self.open([item(LAKE, [(0, 0), (9, 0), (9, 9)]), submap(0, big)]).bounds
        self.assertAlmostEqual(east, navitmap.to_degrees(1_000_000, 0)[1], 6)
        self.assertAlmostEqual(west, -east, 6)
        self.assertAlmostEqual(south, -north, 6)


class DamagedTest(NavitCase):
    def test_other_files_are_not_navit_maps(self):
        self.assertFalse(is_navit(self.path))  # not there
        for content in (b"", b"PK", b"PK\x05\x06" + bytes(18), b"SQLite format 3\0" + bytes(100)):
            self.path.write_bytes(content)
            self.assertFalse(is_navit(self.path))
            self.assertRaises(NavitError, NavitFile, self.path)
        for last in ("10/550/347.png", "index.html", "index2", "a/index"):  # tiles in a ZIP, some with a web page
            with zipfile.ZipFile(self.path, "w") as z:
                z.writestr("10/550/346.png", b"x")
                z.writestr(last, b"x")
            self.assertFalse(is_navit(self.path), last)

    def test_an_empty_map(self):
        self.assertRaises(NavitError, self.open, [b"", b""])

    def broken(self, first: bytes, **how) -> None:
        file = self.open([first, submap(0, HERE)], **how)
        self.assertRaises(NavitError, file.items, HERE, 5, ALL)

    def test_damaged_items(self):
        good = item(STREET, [(1, 1), (2, 2)])
        self.broken(struct.pack("<iIi", 0, STREET, 0))  # no length: would go on for ever
        self.broken(struct.pack("<iIi", -3, STREET, 0))
        self.broken(good[:-4])
        self.broken(struct.pack("<iIi", 1000, STREET, 0))
        self.broken(struct.pack("<iIi4i", 6, STREET, 40, 1, 1, 2, 2))  # more points than fit
        self.broken(struct.pack("<iIi4i", 6, STREET, 3, 1, 1, 2, 2))  # half a point
        self.broken(struct.pack("<iIi4i", 6, STREET, -4, 1, 1, 2, 2))

    def test_damaged_submaps(self):
        self.broken(submap(77, HERE))  # no such entry
        self.broken(submap(-1, HERE))
        self.broken(item(SUBMAP, [(0, 0), (10_000, 10_000)]))

    def test_a_damaged_name_is_no_name(self):
        for attrs in (*(struct.pack("<iI", length, A_STREET) for length in (0, 50, -1)), b"\1\0\0\0"):
            found, = self.open([item(STREET, [(1, 1), (2, 2)], attrs), submap(0, HERE)]).items(HERE, 5, ALL)
            self.assertEqual(navitmap.text(found, A_STREET), "")
        found, = self.open([item(STREET, [(1, 1), (2, 2)], attr(A_STREET, b"Caf\xe9")), submap(0, HERE)]
                           ).items(HERE, 5, ALL)
        self.assertEqual(navitmap.text(found, A_STREET), "Caf�")

    def test_squares_that_lead_to_themselves(self):
        far = (0, 0, 900_000, 900_000)  # large enough to be followed for the bounds
        file = self.open([submap(1, far) + submap(0, far), submap(0, far), submap(0, far) + submap(2, far)])
        self.assertEqual(file.items(HERE, 5, ALL), [])

    def test_an_entry_that_unpacks_to_much_more(self):
        flood = bytes(20 << 20)
        with mock.patch.object(navitmap, "ENTRY_MAX", 1 << 20):
            for says in (len(flood), 100):  # the truth, and a lie
                file = self.open([flood, submap(0, HERE)], sizes={0: says})
                tracemalloc.start()
                try:
                    self.assertRaises(NavitError, file.items, HERE, 5, ALL)
                    self.assertLess(tracemalloc.get_traced_memory()[1], 5 << 20)
                finally:
                    tracemalloc.stop()
        self.broken(item(STREET, [(1, 1), (2, 2)]), sizes={0: 9999})

    def test_cut_short_or_changed_anywhere(self):
        """An error of our own or a map, never another error or an endless run."""
        make_navit(self.path, town_map(), zip64=True)
        whole = self.path.read_bytes()
        pick = random.Random(1)
        cuts = [whole[:n] for n in range(0, len(whole), 7)]
        for _ in range(1500):
            changed = bytearray(whole)
            for _ in range(pick.randrange(1, 4)):
                changed[pick.randrange(len(changed))] = pick.choice((0, 1, 0x7F, 0x80, 0xFF, pick.randrange(256)))
            cuts.append(bytes(changed))
        opened = 0
        for content in cuts:
            self.path.write_bytes(content)
            is_navit(self.path)
            try:
                file = NavitFile(self.path)
            except NavitError:
                continue
            opened += 1
            try:
                for found in file.items(EVERYWHERE, 18, ALL):
                    navitmap.points(found)
                    navitmap.text(found, A_STREET, A_LABEL)
            except NavitError:
                pass
            finally:
                file.close()
        self.assertGreater(opened, 100)

    def test_after_closing(self):
        file = self.open()
        file.close()
        self.assertRaises(NavitError, file.items, HERE, 5, ALL)


if __name__ == "__main__":
    unittest.main()
