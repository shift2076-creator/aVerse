"""Read an OpenSim region backup (OAR) into plain facts. Nothing is unpacked.

The formats follow OpenSim's own archiver and the viewer's mesh format. Parts of
a backup that cannot be read are counted in Backup.unreadable, never guessed.
"""

import base64
import hashlib
import math
import re
import struct
import tarfile
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field

CELL = 4  # metres on each side of a parcel map cell
UUID = re.compile(rb"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
MESH = 5  # the sculpt type that means mesh
SCRIPT = "10"
LEVELS = ("high_lod", "medium_lod", "low_lod", "lowest_lod")
MAX_LEVEL = 64 * 1024 * 1024  # bytes one level of a mesh may unpack to

# Pictures every viewer has, or fills in itself. They are never missing.
BUILT_IN = {
    "00000000-0000-0000-0000-000000000000",
    "5748decc-f629-461c-9a36-a35a221fe21f",  # blank
    "89556747-24cb-43ed-920b-47caed15465f",  # plywood
    "8dcd4a48-2d37-4909-9f78-f7a9eb4ef903",  # transparent
    "8b5fec65-8d8d-9dc5-cda8-8fdf2716e361",  # media
    # worn textures
    "5a9f4a74-30f2-821c-b88d-70499d3e7183",
    "ae2de45c-d252-50b8-5c6e-19f39ce79317",
    "24daea5f-0539-cfcf-047f-fbc40b2786ba",
    "52cc6bb6-2ee5-e632-d3ad-50197b1dcb8a",
    "43529ce8-7faa-ad92-165a-bc4078371687",
    "09aac1fb-6bce-0bee-7d44-caac6dbb6c63",
    "ff62763f-d60a-9855-890b-0c96f8f8cd98",
    "8e915e25-31d1-cc95-ae08-d58a47488251",
    "9742065b-19b5-297c-858a-29711d539043",
    "03642e83-2bd1-4eb9-34b4-4c47ed586d2d",
    "edd51b77-fc10-ce7a-4b3d-011dfc349e4f",
}


@dataclass
class Texture:
    width: int
    height: int
    size: int  # bytes in the backup
    digest: str

    @property
    def memory(self):
        """Bytes on the graphics card, uncompressed and at full size."""
        return self.width * self.height * 4


@dataclass
class Mesh:
    size: int
    triangles: tuple  # one count for each of LEVELS
    faces: int


@dataclass
class Face:
    texture: str
    repeat: float  # the smaller of the two, or 0 if it cannot be compared
    material: str


@dataclass
class Part:
    name: str
    scale: tuple
    faces: list
    materials: list
    mesh: str = None
    sculpt: str = None
    triangles: int = 0  # for plain prims only
    plant: bool = False
    scripts: list = field(default_factory=list)  # (name, asset id)


@dataclass
class Thing:
    """One object: a root part and everything linked to it."""
    name: str
    at: tuple
    parts: list


@dataclass
class Backup:
    region: str = "Region"
    size: tuple = (256, 256)
    made: int = 0
    has_assets: bool = True
    things: list = field(default_factory=list)
    parcels: list = field(default_factory=list)  # (name, bitmap bytes)
    textures: dict = field(default_factory=dict)
    meshes: dict = field(default_factory=dict)
    scripts: dict = field(default_factory=dict)  # asset id -> source
    materials: dict = field(default_factory=dict)  # asset id -> texture ids
    present: set = field(default_factory=set)
    unreadable: int = 0


def picture_size(data):
    """The width and height in a JPEG 2000 file, from its SIZ marker."""
    at = data.find(b"\xff\x4f\xff\x51")
    if at < 0 or len(data) < at + 24:
        raise ValueError("not a JPEG 2000 picture")
    right, bottom, left, top = struct.unpack_from(">4I", data, at + 8)
    return right - left, bottom - top


def llsd(data, at=0):
    """One value of binary LLSD, and where it ends."""
    kind = data[at:at + 1]
    at += 1
    if kind in b"!10" and kind:
        return {b"!": None, b"1": True, b"0": False}[kind], at
    if kind == b"i":
        return struct.unpack_from(">i", data, at)[0], at + 4
    if kind in (b"r", b"d"):
        return struct.unpack_from(">d", data, at)[0], at + 8
    if kind == b"u":
        return data[at:at + 16], at + 16
    if kind and kind in b"bsl":
        length = struct.unpack_from(">I", data, at)[0]
        end = at + 4 + length
        if end > len(data):
            raise ValueError("LLSD ends early")
        return data[at + 4:end], end
    if kind == b"[":
        count, at = struct.unpack_from(">I", data, at)[0], at + 4
        items = []
        for _ in range(count):
            item, at = llsd(data, at)
            items.append(item)
        return items, at + 1
    if kind == b"{":
        count, at = struct.unpack_from(">I", data, at)[0], at + 4
        pairs = {}
        for _ in range(count):
            length = struct.unpack_from(">I", data, at + 1)[0]
            key = data[at + 5:at + 5 + length].decode()
            pairs[key], at = llsd(data, at + 5 + length)
        return pairs, at + 1
    raise ValueError(f"unknown LLSD mark {kind!r}")


def read_mesh(data):
    """Triangles at each level of detail, and the number of faces."""
    start = data.index(b"\n") + 1 if data.startswith(b"<?") else 0
    header, start = llsd(data, start)
    counts, faces = [], 0
    for level in LEVELS:
        block = header.get(level)
        if not block or not block.get("size"):
            counts.append(0)
            continue
        at = start + block["offset"]
        unpacked = zlib.decompressobj().decompress(
            data[at:at + block["size"]], MAX_LEVEL)
        pieces, _ = llsd(unpacked)
        counts.append(sum(len(p.get("TriangleList", b"")) // 6 for p in pieces))
        faces = max(faces, len(pieces))
    return Mesh(len(data), tuple(counts), faces)


def as_uuid(raw):
    text = raw.hex()
    return "-".join((text[:8], text[8:12], text[12:16], text[16:20], text[20:]))


def read_faces(data, count):
    """What each of a part's faces shows, from its packed texture entry."""
    at = 0
    fields = []
    # texture, color, repeats, offsets, rotation, bump, media, glow, material
    for width in (16, 4, 4, 4, 2, 2, 2, 1, 1, 1, 16):
        if at + width > len(data):
            fields.append({})
            continue
        default = data[at:at + width]
        at += width
        values = dict.fromkeys(range(count), default)
        while at < len(data):
            mask = 0
            while True:
                byte = data[at]
                at += 1
                mask = mask << 7 | byte & 0x7F
                if not byte & 0x80 or at >= len(data):
                    break
            if not mask or at + width > len(data):
                break
            for face in range(count):
                if mask >> face & 1:
                    values[face] = data[at:at + width]
            at += width
        fields.append(values)

    def number(values, face):
        return abs(struct.unpack("<f", values.get(face, b"\0\0\x80\x3f"))[0])

    faces = []
    for face in range(count if fields[0] else 0):
        planar = fields[8].get(face, b"\0")[0] & 0x06
        repeat = min(number(fields[2], face), number(fields[3], face))
        faces.append(Face(
            as_uuid(fields[0][face]),
            0 if planar or not math.isfinite(repeat) else repeat,
            as_uuid(fields[10].get(face, bytes(16)))))
    return faces


def extra_materials(data):
    """The PBR materials in a part's extra parameters."""
    found, at = [], 1
    for _ in range(data[0] if data else 0):
        if at + 6 > len(data):
            break
        kind, size = struct.unpack_from("<HI", data, at)
        at += 6
        if kind == 0x80 and size:
            for i in range(data[at]):
                found.append(as_uuid(data[at + 2 + i * 17:at + 18 + i * 17]))
        at += size
    return found


def corners(sides, begin, end):
    """Points round a shape with this many sides, cut from begin to end."""
    first = math.floor(begin * sides + 1e-6)
    last = math.ceil(end * sides - 1e-6)
    return max(2, last - first + 1)


def prim_shape(number):
    """Roughly the triangles and faces of a plain prim at full detail.

    The viewer estimates triangles this way: points round the outline, times
    points along the path, plus the two ends.
    """
    outline = number("ProfileCurve") & 0x0F
    path = number("PathCurve") & 0xF0
    begin, end = number("ProfileBegin") / 5e4, 1 - number("ProfileEnd") / 5e4
    path_begin, path_end = number("PathBegin") / 5e4, 1 - number("PathEnd") / 5e4
    twist = abs(number("PathTwistBegin") - number("PathTwist")) / 100
    hollow = number("ProfileHollow") > 0
    sides = {0: 24, 1: 4, 2: 3, 3: 3, 4: 3, 5: 12}.get(outline, 24)
    points = corners(sides, begin, end) * (2 if hollow else 1)
    if path == 0x20:
        turns = 1 + number("PathRevolutions") * 0.015
        steps = max(2, int((24 + twist * 12.25) * turns))
    elif path == 0x30:
        steps = corners(24, path_begin, path_end)
    else:
        steps = int(twist * 12.25) + 2
    if path == 0x10:
        faces = {0: 3, 1: 6}.get(outline, 5)
    else:
        faces = {0: 1, 1: 4, 5: 1}.get(outline, 3)
    cut = begin > 0 or end < 1 or path_begin > 0 or path_end < 1
    faces = min(9, faces + (2 if cut else 0) + (1 if hollow else 0))
    return (points - 1) * 2 * (steps - 1) + points * 2, faces


def read_xml(data):
    """OpenSim writes UTF-8 but often says UTF-16, so drop what it says."""
    text = data.decode("utf-8-sig", "replace")
    return ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text))


def text(node, path, default=""):
    return (node.findtext(path) or default).strip()


def vector(node, name):
    return tuple(float(text(node, f"{name}/{axis}", "0")) for axis in "XYZ")


def uuid_in(node, name):
    return (text(node, f"{name}/UUID") or text(node, f"{name}/Guid")).lower()


def packed(node, name):
    return base64.b64decode(text(node, name))


def read_part(node, meshes):
    shape = node.find("Shape")

    def number(name):
        return int(text(shape, name, "0"))

    geometry = uuid_in(shape, "SculptTexture")
    if text(shape, "SculptEntry").lower() == "false" or geometry in BUILT_IN:
        geometry = None
    is_mesh = geometry and number("SculptType") & 0x07 == MESH
    plant = number("PCode") != 9
    triangles = 0
    if is_mesh:
        faces = meshes[geometry].faces if geometry in meshes else 8
    elif geometry:
        faces = 1
    else:
        triangles, faces = prim_shape(number)
    part = Part(
        text(node, "Name"), vector(node, "Scale"),
        [] if plant else read_faces(packed(shape, "TextureEntry"), faces),
        extra_materials(packed(shape, "ExtraParams")),
        geometry if is_mesh else None, None if is_mesh else geometry,
        0 if plant else triangles, plant)
    for item in node.iterfind("TaskInventory/TaskInventoryItem"):
        if text(item, "Type") == SCRIPT:
            part.scripts.append((text(item, "Name"), uuid_in(item, "AssetID")))
    return part


def read_thing(data, meshes):
    parts = list(read_xml(data).iter("SceneObjectPart"))
    if not parts:
        raise ValueError("no parts")
    return Thing(text(parts[0], "Name"), vector(parts[0], "GroupPosition"),
                 [read_part(node, meshes) for node in parts])


def add_asset(backup, name, data):
    key, _, kind = name.partition("_")
    key = key.lower()
    if not data:
        return  # an empty file is as good as missing
    backup.present.add(key)
    if kind == "texture.jp2":
        backup.textures[key] = Texture(
            *picture_size(data), len(data), hashlib.sha256(data).hexdigest())
    elif kind == "mesh.llmesh":
        backup.meshes[key] = read_mesh(data)
    elif kind == "script.lsl":
        backup.scripts[key] = data.decode("utf-8", "replace")
    elif kind in ("material.xml", "prmat.dat"):
        backup.materials[key] = {
            found.decode().lower() for found in UUID.findall(data)} - {key}


BROKEN = (ValueError, KeyError, IndexError, TypeError, AttributeError,
          struct.error, zlib.error, ET.ParseError, RecursionError)


def read(path, progress=lambda count: None):
    """Everything this program needs from a backup, in one pass."""
    backup = Backup()
    waiting = []  # objects need the meshes, which may come after them
    regions = set()
    with tarfile.open(path, "r|*") as archive:
        for count, member in enumerate(archive, 1):
            progress(count)
            if not member.isfile():
                continue
            name = member.name.removeprefix("./")
            if name.startswith("regions/"):
                _, region, name = name.split("/", 2)
                regions.add(region)
                if len(regions) > 1:
                    raise ValueError("This backup holds several regions. "
                                     "Make one backup for each region.")
            folder, _, rest = name.partition("/")
            data = archive.extractfile(member).read()
            try:
                if name == "archive.xml":
                    top = read_xml(data)
                    size = next(top.iter("size_in_meters"), None)
                    if size is not None:
                        x, y = size.text.split(",")
                        backup.size = int(float(x)), int(float(y))
                    made = next(top.iter("datetime"), None)
                    backup.made = int(made.text) if made is not None else 0
                    kept = text(top, "assets_included", "True")
                    backup.has_assets = kept.lower() == "true"
                elif folder == "assets":
                    add_asset(backup, rest, data)
                elif folder == "objects":
                    waiting.append(data)
                elif folder == "landdata":
                    land = read_xml(data)
                    backup.parcels.append(
                        (text(land, "Name", "Unnamed"), packed(land, "Bitmap")))
                elif folder == "settings":
                    backup.region = rest.removesuffix(".xml")
            except BROKEN:
                backup.unreadable += 1
    for data in waiting:
        try:
            backup.things.append(read_thing(data, backup.meshes))
        except BROKEN:
            backup.unreadable += 1
    return backup
