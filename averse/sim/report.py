"""Turn a backup into readings for each zone, and advice."""

import math
import re
from collections import Counter, defaultdict

from averse.sim.oar import BUILT_IN, CELL

SQUARE = 64  # metres on each side of a zone, when there is one parcel
PIXELS_PER_METRE = 1024  # sharper than this is wasted on a surface
SMALL_SHARE = 0.01  # savings under this part of the sim are left out
MB = 1024 * 1024
TIMER = re.compile(r"\bllSetTimerEvent\s*\(\s*([0-9.]+)\s*\)")
SENSOR = re.compile(r"\bllSensorRepeat\s*\(.*?,\s*([0-9.]+)\s*\)\s*;", re.S)
COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def amount(count, one, many=None):
    return f"{count:,} {one if count == 1 else many or one + 's'}"


def spot(thing):
    """Where an object is, as the viewer writes it."""
    return ", ".join(str(round(side)) for side in thing.at)


def split(backup, by=None):
    """Zone names, and the zone of every map cell, row by row from the south.

    By parcel if there are several, otherwise in squares.
    """
    wide, high = (max(1, side // CELL) for side in backup.size)
    if by is None:
        by = "parcels" if len(backup.parcels) > 1 else "squares"
    if by == "parcels":
        cells = [-1] * (wide * high)
        seen = Counter()
        names = []
        for zone, (name, bitmap) in enumerate(backup.parcels):
            seen[name] += 1
            names.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
            row = 64 if len(bitmap) == 512 else wide
            for cell in range(min(len(bitmap) * 8, row * high)):
                if bitmap[cell >> 3] >> (cell & 7) & 1 and cell % row < wide:
                    cells[cell // row * wide + cell % row] = zone
        return names, cells, wide
    step = SQUARE // CELL
    across = math.ceil(wide / step)
    down = math.ceil(high / step)
    names = [f"{letters(x)}{down - y}"
             for y in range(down) for x in range(across)]
    cells = [y // step * across + x // step
             for y in range(high) for x in range(wide)]
    return names, cells, wide


def letters(number):
    name = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, 26)
        name = chr(65 + rest) + name
    return name


def triangles(part, backup):
    """Triangles in one part at full detail."""
    if part.mesh:
        mesh = backup.meshes.get(part.mesh)
        return mesh.triangles[0] if mesh else 0
    if part.sculpt:
        shape = backup.textures.get(part.sculpt)
        points = min(1024, shape.width * shape.height // 4) if shape else 0
        return points * 2
    return part.triangles


def pictures(part, backup):
    """Every texture a part shows, with its repeats, or 0 if unknown."""
    for face in part.faces:
        yield face.texture, face.repeat
        for found in backup.materials.get(face.material, ()):
            yield found, 0
    for material in part.materials:
        for found in backup.materials.get(material, ()):
            yield found, 0


def missing(thing, backup):
    """What an object needs that the backup does not hold."""
    lost = defaultdict(set)
    for part in thing.parts:
        for texture, _ in pictures(part, backup):
            lost["texture"].add(texture)
        lost["mesh"].add(part.mesh)
        lost["sculpt shape"].add(part.sculpt)
        lost["material"].update(part.materials)
        lost["material"].update(face.material for face in part.faces)
    found = []
    for kind, needed in lost.items():
        count = len(needed - backup.present - BUILT_IN - {None})
        if count:
            found.append(f"{amount(count, kind, kind + 'es' if kind == 'mesh' else None)} missing")
    return found


def needed_pixels(metres, repeat):
    """Pixels worth having along a surface, as a power of two."""
    pixels = metres / max(repeat, 0.01) * PIXELS_PER_METRE
    return 2 ** max(6, math.ceil(math.log2(max(1, pixels))))


def quick(source):
    """The shortest wait a script asks for, if it is a second or less."""
    source = COMMENT.sub("", source)
    waits = [float(wait) for pattern in (TIMER, SENSOR)
             for wait in pattern.findall(source)
             if re.fullmatch(r"\d*\.?\d+|\d+\.", wait)]
    return min((wait for wait in waits if 0 < wait <= 1), default=None)


def analyze(backup, by=None):
    """The whole report as plain data, ready for the page."""
    names, cells, wide = split(backup, by)
    zones = [{"name": name, "objects": 0, "scripts": 0, "prims": 0,
              "triangles": 0, "heavy": [], "faults": []} for name in names]
    used = [set() for _ in zones]  # textures, and files to download, by zone
    files = [set() for _ in zones]
    outside = plants = 0
    placed = []  # (thing, zone, triangles)
    for thing in backup.things:
        x, y = int(thing.at[0] // CELL), int(thing.at[1] // CELL)
        cell = y * wide + x
        zone = cells[cell] if 0 <= x < wide and 0 <= cell < len(cells) else -1
        if zone < 0:
            outside += 1
            continue
        total = sum(triangles(part, backup) for part in thing.parts)
        placed.append((thing, zone, total))
        plants += sum(part.plant for part in thing.parts)
        into = zones[zone]
        into["objects"] += 1
        into["prims"] += len(thing.parts)
        into["triangles"] += total
        into["scripts"] += sum(len(part.scripts) for part in thing.parts)
        into["heavy"].append(
            [thing.name, len(thing.parts), total, spot(thing)])
        into["faults"] += [f"{thing.name}: {fault}"
                           for fault in missing(thing, backup)]
        for part in thing.parts:
            shown = {t for t, _ in pictures(part, backup)
                     if t in backup.textures}
            used[zone] |= shown
            files[zone] |= shown | {part.mesh, part.sculpt} - {None}

    def weight(keys):
        return sum(backup.textures[key].memory for key in keys)

    def download(keys):
        return sum((backup.textures.get(key) or backup.meshes[key]).size
                   for key in keys
                   if key in backup.textures or key in backup.meshes)

    for zone, shown, wanted in zip(zones, used, files):
        zone["textures"] = weight(shown)
        zone["download"] = download(wanted)
        zone["heavy"] = sorted(zone["heavy"], key=lambda h: -h[2])[:5]
        zone["faults"] = [name if count == 1 else f"{name} ({count} copies)"
                          for name, count in Counter(zone["faults"]).items()]
        zone["missing"] = len(zone["faults"])
    everything = set().union(*used)
    totals = {key: sum(zone[key] for zone in zones)
              for key in ("objects", "scripts", "prims", "triangles", "missing")}
    totals["textures"] = weight(everything)
    totals["download"] = download(set().union(*files))
    return {
        "region": backup.region, "made": backup.made, "size": backup.size,
        "zones": zones, "cells": cells, "wide": wide, "totals": totals,
        "advice": advise(backup, placed, zones, totals, everything),
        "outside": outside, "plants": plants, "unreadable": backup.unreadable,
        "has_assets": backup.has_assets,
    }


def advise(backup, placed, zones, totals, everything):
    """Advice, with the largest part of the sim first and faults last."""
    found = (heavy_objects(placed, zones, totals)
             + far_versions(backup, placed, totals)
             + big_pictures(backup, placed, zones, totals)
             + copies(backup, everything, totals)
             + busy_scripts(backup, placed, totals))
    found.sort(key=lambda item: -item["share"])
    found = found[:12]
    lost = [zone for zone in zones if zone["missing"]]
    if lost and backup.has_assets:
        found.append({
            "title": "Replace what is missing",
            "text": "These objects point to files the backup does not hold. "
                    "Look at each in world first, since a file can also be "
                    "skipped while the backup is made. Zones: "
                    + ", ".join(zone["name"] for zone in lost[:8]) + ".",
            "gain": amount(totals["missing"], "object") + " to check",
            "note": "listed under each zone", "share": 0})
    return found


def heavy_objects(placed, zones, totals):
    alike = defaultdict(list)
    for thing, zone, total in placed:
        shape = tuple(sorted(part.mesh or part.sculpt or str(part.triangles)
                             for part in thing.parts))
        alike[shape].append((thing, zone, total))
    found = []
    for same in alike.values():
        each = same[0][2]
        total = each * len(same)
        share = total / max(1, totals["triangles"])
        prims = len(same[0][0].parts)
        if each < 5000 or share < 0.03 or each / prims < 800:
            continue
        name = Counter(thing.name for thing, _, _ in same).most_common(1)[0][0]
        where = [zones[z]["name"]
                 for z, _ in Counter(z for _, z, _ in same).most_common(3)]
        copies = len(same)
        found.append({
            "title": f"{where[0]}: use a lighter version of “{name}”",
            "text": (f"There are {copies} copies, each with {each:,} triangles "
                     if copies > 1 else f"It has {each:,} triangles ")
                    + f"in {amount(prims, 'prim')}, so land impact "
                    f"does not show the weight. Zones: {', '.join(where)}. "
                    f"{'One' if copies > 1 else 'It'} is at {spot(same[0][0])}.",
            "gain": f"{total:,}",
            "note": f"triangles today, {share:.0%} of the sim. "
                    "A lighter version saves part of this.",
            "share": share})
    return found


def far_versions(backup, placed, totals):
    """Meshes that stay heavy however far away they are."""
    stuck, stays = Counter(), 0
    for thing, _, _ in placed:
        for part in thing.parts:
            mesh = backup.meshes.get(part.mesh)
            if mesh and mesh.triangles[0] >= 2000 and (
                    mesh.triangles[3] >= mesh.triangles[0] / 2):
                stuck[thing.name] += 1
                stays += mesh.triangles[3]
    share = stays / max(1, totals["triangles"])
    if share < SMALL_SHARE:
        return []
    top = ", ".join(f"“{name}”" for name, _ in stuck.most_common(4))
    return [{
        "title": "Give heavy models a simple far version",
        "text": f"{amount(sum(stuck.values()), 'mesh part')} keep at least "
                "half their triangles at the lowest level of detail, so "
                f"standing far away does not help. Most often: {top}.",
        "gain": f"{stays:,}",
        "note": "triangles still drawn at the lowest detail level",
        "share": share}]


def big_pictures(backup, placed, zones, totals):
    """Pictures with far more pixels than their surface can show."""
    biggest = {}  # texture -> (pixels needed, zone, object name)
    for thing, zone, _ in placed:
        reach = Counter()  # mesh parts may each show a piece of one picture
        repeats = {}
        for part in thing.parts:
            shown = {}
            for texture, repeat in pictures(part, backup):
                shown[texture] = min(repeat, shown.get(texture, repeat))
            for texture, repeat in shown.items():
                side = max(part.scale)
                if part.mesh:
                    reach[texture] += side
                else:
                    reach[texture] = max(reach[texture], side)
                repeats[texture] = min(repeat, repeats.get(texture, repeat))
        for texture, side in reach.items():
            pixels = (needed_pixels(side, repeats[texture])
                      if repeats[texture] else math.inf)
            if pixels > biggest.get(texture, (0,))[0]:
                biggest[texture] = pixels, zone, thing.name
    by_zone = defaultdict(list)
    for texture, (pixels, zone, name) in biggest.items():
        picture = backup.textures.get(texture)
        if picture is None or max(picture.width, picture.height) <= pixels:
            continue
        shrink = pixels / max(picture.width, picture.height)
        by_zone[zone].append((picture.memory * (1 - shrink ** 2), name))
    found = []
    for zone, items in by_zone.items():
        saved = sum(item[0] for item in items)
        share = saved / max(1, totals["textures"])
        if share < SMALL_SHARE:
            continue
        top = list(dict.fromkeys(n for _, n in sorted(items, reverse=True)))
        found.append({
            "title": f"{zones[zone]['name']}: shrink pictures on small surfaces",
            "text": f"{amount(len(items), 'texture')} have more pixels than "
                    "the surface can show, even from very close. Largest "
                    "savings: " + ", ".join(f"“{n}”" for n in top[:4]) + ".",
            "gain": f"About {saved / MB:,.0f} MB",
            "note": f"less texture memory, {share:.0%} of the sim",
            "share": share})
    return found


def copies(backup, everything, totals):
    """The same picture uploaded more than once."""
    same = defaultdict(list)
    for key in everything:
        same[backup.textures[key].digest].append(key)
    extra = [keys for keys in same.values() if len(keys) > 1]
    saved = sum(backup.textures[keys[0]].memory * (len(keys) - 1)
                for keys in extra)
    share = saved / max(1, totals["textures"])
    if share < SMALL_SHARE:
        return []
    return [{
        "title": "Use one copy of each repeated picture",
        "text": f"{amount(len(extra), 'picture')} were uploaded more than "
                "once, so each copy is downloaded and stored separately.",
        "gain": f"About {saved / MB:,.0f} MB",
        "note": f"less texture memory, {share:.0%} of the sim",
        "share": share}]


def busy_scripts(backup, placed, totals):
    """One script in many places that keeps waking up."""
    where = defaultdict(Counter)
    names = {}
    for thing, _, _ in placed:
        for part in thing.parts:
            for name, asset in part.scripts:
                where[asset][thing.name] += 1
                names[asset] = name
    found = []
    for asset, objects in where.items():
        count = objects.total()
        wait = quick(backup.scripts.get(asset, ""))
        if count < 10 or wait is None:
            continue
        found.append({
            "title": f"Check the {count} copies of “{names[asset]}”",
            "text": f"This script can wake up every {wait:g} seconds in each "
                    "copy. If they do the same job, one script could do it "
                    f"for all. Most are in “{objects.most_common(1)[0][0]}”.",
            "gain": amount(count, "script"),
            "note": "the backup can't show which run, or for how long",
            "share": count / max(1, totals["scripts"]) / 4})
    return found
