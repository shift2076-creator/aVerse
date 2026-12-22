import base64
import contextlib
import io
import json
import os
import re
import struct
import tarfile
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

from averse.sim import desktop, oar
from averse.sim.__main__ import main, page
from averse.sim.report import analyze, needed_pixels, quick

PICTURE, SMALL, TWIN, TREE, SCRIPT, GONE = (
    str(uuid.UUID(int=n << 96 | n)) for n in range(1, 7))


def jp2(side, extra=b""):
    head = b"\xff\x4f\xff\x51" + struct.pack(">HH", 47, 0)
    return head + struct.pack(">4I", side, side, 0, 0) + bytes(8) + extra


def llsd(value):
    if isinstance(value, dict):
        body = b"".join(b"k" + struct.pack(">I", len(k)) + k.encode() + llsd(v)
                        for k, v in value.items())
        return b"{" + struct.pack(">I", len(value)) + body + b"}"
    if isinstance(value, list):
        return (b"[" + struct.pack(">I", len(value))
                + b"".join(map(llsd, value)) + b"]")
    if isinstance(value, bytes):
        return b"b" + struct.pack(">I", len(value)) + value
    return b"i" + struct.pack(">i", value)


def mesh(*levels):
    header, blocks = {}, b""
    for name, count in zip(oar.LEVELS, levels):
        block = zlib.compress(llsd([{"TriangleList": bytes(count * 6)}]))
        header[name] = {"offset": len(blocks), "size": len(block)}
        blocks += block
    return b"<? LLSD/Binary ?>\n" + llsd(header) + blocks


def entry(texture, repeat=1.0, overrides=()):
    data = uuid.UUID(texture).bytes
    for mask, other in overrides:
        data += bytes([mask]) + uuid.UUID(other).bytes
    data += b"\0" + bytes(5)
    data += struct.pack("<fxfx", repeat, repeat)
    data += bytes(3 + 3 + 3 + 2 + 2 + 2) + bytes(16)
    return base64.b64encode(data).decode()


def part(name, faces, at=(10, 10, 20), scale=1, shape=None, scripts=0):
    items = "".join(
        f"<TaskInventoryItem><AssetID><UUID>{SCRIPT}</UUID></AssetID>"
        "<Name>blink</Name><Type>10</Type></TaskInventoryItem>"
        for _ in range(scripts))
    x, y, z = at
    return (
        f"<SceneObjectPart><TaskInventory>{items}</TaskInventory>"
        f"<Name>{name}</Name><GroupPosition><X>{x}</X><Y>{y}</Y><Z>{z}</Z>"
        "</GroupPosition><Shape><ProfileCurve>1</ProfileCurve>"
        f"<TextureEntry>{faces}</TextureEntry><ExtraParams>AA==</ExtraParams>"
        "<PathCurve>16</PathCurve><PCode>9</PCode>"
        f"<SculptTexture><UUID>{shape or uuid.UUID(int=0)}</UUID>"
        f"</SculptTexture><SculptType>{5 if shape else 0}</SculptType>"
        f"</Shape><Scale><X>{scale}</X><Y>{scale}</Y><Z>{scale}</Z></Scale>"
        "</SceneObjectPart>")


def thing(*parts):
    root, *others = parts
    linked = "".join(f"<Part>{p}</Part>" for p in others)
    return (f"<SceneObjectGroup>{root}<OtherParts>{linked}</OtherParts>"
            "</SceneObjectGroup>").encode()


def parcel(name, west):
    """A parcel covering the west or the east half of a 256 m region."""
    row = b"\xff" * 4 + bytes(4) if west else bytes(4) + b"\xff" * 4
    bitmap = base64.b64encode(row * 64).decode()
    return (f"<LandData><Name>{name}</Name><Bitmap>{bitmap}</Bitmap>"
            "</LandData>").encode()


def files(things, parcels=(), **assets):
    head = ('<?xml version="1.0" encoding="utf-16"?><archive><creation_info>'
            "<datetime>1531264992</datetime></creation_info><assets_included>"
            "True</assets_included><region_info><size_in_meters>256,256"
            "</size_in_meters></region_info></archive>")
    kept = {"archive.xml": head.encode(), "settings/Test Sim.xml": b"<x/>"}
    for i, data in enumerate(things):
        kept[f"objects/{i}.xml"] = data
    for i, data in enumerate(parcels):
        kept[f"landdata/{i}.xml"] = data
    kept.update({
        f"assets/{PICTURE}_texture.jp2": jp2(1024),
        f"assets/{SMALL}_texture.jp2": jp2(64),
        f"assets/{TWIN}_texture.jp2": jp2(1024),
        f"assets/{TREE}_mesh.llmesh": mesh(9000, 4000, 900, 100),
        f"assets/{SCRIPT}_script.lsl": b"default { llSetTimerEvent(0.5); }"})
    kept.update(assets)
    return kept


class Sim(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def save(self, kept):
        path = self.folder / "test.oar"
        with tarfile.open(path, "w:gz") as archive:
            for name, data in kept.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        return path

    def report(self, *args, by=None, **assets):
        return analyze(oar.read(self.save(files(*args, **assets))), by)

    def advice(self, report):
        return " / ".join(item["title"] for item in report["advice"])


class Reading(Sim):
    def test_a_backup_becomes_totals(self):
        report = self.report([
            thing(part("Oak", entry(PICTURE), scale=5, shape=TREE),
                  part("Pot", entry(SMALL)))])
        self.assertEqual(report["region"], "Test Sim")
        self.assertEqual(report["made"], 1531264992)
        self.assertEqual(report["unreadable"], 0)
        totals = report["totals"]
        self.assertEqual((totals["objects"], totals["prims"]), (1, 2))
        self.assertEqual(totals["triangles"], 9000 + 18)  # a box is about 18
        self.assertEqual(totals["textures"], (1024 ** 2 + 64 ** 2) * 4)

    def test_mesh_levels_are_counted_apart(self):
        found = oar.read_mesh(mesh(9000, 4000, 900, 100))
        self.assertEqual(found.triangles, (9000, 4000, 900, 100))

    def test_faces_can_differ_from_the_default(self):
        data = base64.b64decode(entry(PICTURE, 2.0, [(0b101, SMALL)]))
        faces = oar.read_faces(data, 3)
        self.assertEqual([f.texture for f in faces], [SMALL, PICTURE, SMALL])
        self.assertEqual({f.repeat for f in faces}, {2.0})

    def test_a_broken_file_is_counted_and_the_rest_still_read(self):
        report = self.report([thing(part("Box", entry(SMALL))), b"<broken"])
        self.assertEqual(report["unreadable"], 1)
        self.assertEqual(report["totals"]["objects"], 1)

    def test_several_regions_are_refused(self):
        path = self.save({"regions/a/objects/1.xml": b"", "regions/b/x": b""})
        with self.assertRaisesRegex(ValueError, "several regions"):
            oar.read(path)


class Zones(Sim):
    def test_parcels_are_the_zones_when_there_are_several(self):
        report = self.report(
            [thing(part("A", entry(SMALL), at=(10, 200, 20))),
             thing(part("B", entry(SMALL), at=(200, 10, 20))),
             thing(part("C", entry(SMALL), at=(-5, 10, 20)))],
            [parcel("West", True), parcel("East", False)])
        self.assertEqual([(z["name"], z["objects"]) for z in report["zones"]],
                         [("West", 1), ("East", 1)])
        self.assertEqual(report["outside"], 1)

    def test_one_parcel_is_split_into_squares_named_from_the_north_west(self):
        report = self.report([
            thing(part("South", entry(SMALL), at=(10, 10, 20))),
            thing(part("North", entry(SMALL), at=(250, 250, 20)))])
        zones = {z["name"]: z["objects"] for z in report["zones"]}
        self.assertEqual(len(zones), 16)
        self.assertEqual((zones["A4"], zones["D1"]), (1, 1))

    def test_a_shared_texture_counts_once_in_the_total(self):
        report = self.report([
            thing(part("A", entry(PICTURE), at=(10, 10, 20))),
            thing(part("B", entry(PICTURE), at=(250, 250, 20)))])
        self.assertEqual(report["totals"]["textures"], 1024 ** 2 * 4)


class Advice(Sim):
    def test_missing_and_empty_textures_are_named(self):
        report = self.report(
            [thing(part("Rug", entry(GONE))), thing(part("Lamp", entry(TWIN)))],
            **{f"assets/{TWIN}_texture.jp2": b""})
        faults = [f for zone in report["zones"] for f in zone["faults"]]
        self.assertEqual(faults, ["Rug: 1 texture missing",
                                  "Lamp: 1 texture missing"])
        self.assertIn("Replace what is missing", self.advice(report))

    def test_built_in_textures_are_never_missing(self):
        blank = "5748decc-f629-461c-9a36-a35a221fe21f"
        report = self.report([thing(part("Box", entry(blank)))])
        self.assertEqual(report["totals"]["missing"], 0)

    def test_heavy_objects_are_grouped_by_shape(self):
        report = self.report([
            thing(part("Oak", entry(SMALL), at=(x, 10, 20), shape=TREE))
            for x in (10, 20, 30)])
        first = report["advice"][0]
        self.assertIn("“Oak”", first["title"])
        self.assertIn("3 copies", first["text"])
        self.assertEqual(first["gain"], "27,000")

    def test_a_big_picture_on_a_small_surface(self):
        small = self.report([thing(part("Sign", entry(PICTURE), scale=0.1))])
        self.assertIn("shrink pictures", self.advice(small))
        large = self.report([thing(part("Wall", entry(PICTURE), scale=4))])
        self.assertNotIn("shrink pictures", self.advice(large))
        # a sheet of small pictures shows only a tenth of itself on each sign
        sheet = self.report([thing(part("Sign", entry(PICTURE, 0.1), scale=0.1))])
        self.assertNotIn("shrink pictures", self.advice(sheet))

    def test_the_same_picture_uploaded_twice(self):
        report = self.report([thing(part("A", entry(PICTURE), scale=4),
                                    part("B", entry(TWIN), scale=4))])
        self.assertIn("one copy of each", self.advice(report))

    def test_many_copies_of_a_quick_script(self):
        report = self.report([thing(part("Floor", entry(SMALL), scripts=12))])
        self.assertIn("12 copies of “blink”", self.advice(report))

    def test_quick_ignores_comments_and_slow_timers(self):
        self.assertEqual(quick('llSensorRepeat("", "", 1, 9.0, PI, 0.2);'), 0.2)
        self.assertIsNone(quick("// llSetTimerEvent(0.1);"))
        self.assertIsNone(quick("llSetTimerEvent(30.0); llSetTimerEvent(0.0);"))

    def test_needed_pixels_round_up(self):
        self.assertEqual(needed_pixels(0.5, 1), 512)
        self.assertEqual(needed_pixels(0.3, 1), 512)


class Page(Sim):
    def test_names_cannot_break_out_of_the_page(self):
        report = self.report([thing(part("&lt;/script&gt;", entry(GONE)))])
        html = page(report)
        self.assertEqual(html.count("</script>"), 2)
        data = re.search(r'type="application/json">(.*?)</script>', html, re.S)
        self.assertEqual(json.loads(data[1])["region"], "Test Sim")

    def test_the_command_saves_a_report(self):
        path = self.save(files([thing(part("Box", entry(SMALL)))]))
        with contextlib.chdir(self.folder) if hasattr(contextlib, "chdir") \
                else contextlib.nullcontext(), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            saved = main([str(path)])
            self.assertTrue(saved.exists())
            os.unlink(saved)
        self.assertIn("1 objects", said.getvalue())

    def test_a_file_that_is_no_backup_is_refused(self):
        path = self.folder / "no.oar"
        path.write_bytes(b"not a backup")
        with self.assertRaises(SystemExit), \
                contextlib.redirect_stdout(io.StringIO()):
            main([str(path)])


class Shortcut(Sim):
    def test_the_menu_entry_starts_the_file_window(self):
        entry = desktop.add_shortcut(self.folder / "menu").read_text()
        self.assertIn("Name=Sim report\n", entry)
        self.assertIn("-m averse.sim --choose\n", entry)
        self.assertIn(f"Path={desktop.HOME}\n", entry)
        self.assertTrue((desktop.HOME / "averse/sim/desktop.py").exists())

    def test_choosing_a_bad_file_says_so_in_a_window(self):
        path = self.folder / "no.oar"
        path.write_bytes(b"not a backup")
        with mock.patch.object(desktop, "choose_file", return_value=path), \
                mock.patch.object(desktop, "show_problem") as shown, \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit):
            main(["--choose"])
        self.assertIn("Could not read the backup", shown.call_args[0][0])

    def test_cancelling_does_nothing(self):
        with mock.patch.object(desktop, "choose_file", return_value=None):
            self.assertIsNone(main(["--choose"]))
