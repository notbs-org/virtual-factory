"""Builds hall.oip: the job shop of workshop.py as a 3D hall for Open Industry Project. See README.md.

    python3 tests/hall.py OIP_FOLDER

The machines are simple models made here. Their signal lights play one simulated day, 6 to 22 o'clock, in 96 seconds:
green makes parts, amber is set up, red has broken down, dark is free.
"""
import concurrent.futures
import datetime
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import workshop

DAY, HOURS, SECONDS = datetime.date(2026, 12, 30), 16, 96
STATES = {"run": 1, "setup": 2, "down": 4}
COLORS = {  # red, green, blue, alpha, metallic, roughness
    "white": (.80, .82, .84, 1, .1, .45), "grey": (.33, .36, .39, 1, .2, .5), "dark": (.05, .06, .07, 1, .2, .5),
    "blue": (.02, .19, .36, 1, .1, .4), "steel": (.55, .57, .6, 1, .85, .3), "glass": (.03, .08, .11, .72, .1, .08),
    "yellow": (.85, .5, .02, 1, 0, .5), "wood": (.48, .29, .13, 1, 0, .8), "screen": (.08, .5, .62, 1, 0, .3),
    "red": (.45, .05, .04, 1, 0, .5), "sign": (.004, .07, .09, 1, 0, .6), "text": (1, 1, 1, 1, 0, .6)}


class Model:
    """Boxes and cylinders in metres, y up, front towards +z, written as one GLB."""

    def __init__(self):
        self.parts = {}

    def add(self, color, points, faces):
        points = np.array(points, float)
        out = self.parts.setdefault(color, [])
        for face in faces:
            for n in range(1, len(face) - 1):
                a, b, c = points[face[0]], points[face[n]], points[face[n + 1]]
                normal = np.cross(b - a, c - a)
                if (length := np.linalg.norm(normal)) > 1e-12:
                    out.append((a, b, c, normal / length))

    def box(self, color, x, y, z, w, h, d, edge=.02):
        """A box with chamfered edges; y is its bottom."""
        half, middle = np.array([w, h, d]) / 2, np.array([x, y + h / 2, z])
        edge = min(edge, *(half * .9))
        signs = [(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
        points = [middle + np.array(s) * (half - edge * (np.arange(3) != axis)) for s in signs for axis in range(3)]
        index = {(s, axis): n * 3 + axis for n, s in enumerate(signs) for axis in range(3)}
        faces = [[index[s, axis] for axis in range(3)] for s in signs]
        for axis in range(3):
            i, j = [k for k in range(3) if k != axis]

            def corner(one, two, three, i=i, j=j, axis=axis):
                s = [0, 0, 0]
                s[axis], s[i], s[j] = one, two, three
                return tuple(s)
            for side in (-1, 1):
                faces.append([index[corner(side, *two), axis] for two in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
                for other in (-1, 1):  # the edge along `axis`
                    faces.append([index[corner(-1, side, other), i], index[corner(1, side, other), i],
                                  index[corner(1, side, other), j], index[corner(-1, side, other), j]])
        for face in faces:  # all outwards
            a, b, c = (points[n] for n in face[:3])
            if np.dot(np.cross(b - a, c - a), (a + b + c) / 3 - middle) < 0:
                face.reverse()
        self.add(color, points, faces)

    def rod(self, color, x, y, z, radius, length, axis="y", sides=24):
        """A cylinder around its middle."""
        turn = {"x": (1, 2, 0), "y": (2, 0, 1), "z": (0, 1, 2)}[axis]
        points = []
        for end in (-length / 2, length / 2):
            for n in range(sides):
                local = (radius * math.cos(2 * math.pi * n / sides), radius * math.sin(2 * math.pi * n / sides), end)
                point = [0, 0, 0]
                for value, where in zip(local, turn):
                    point[where] = value
                points.append(np.array(point) + (x, y, z))
        faces = [[n, (n + 1) % sides, sides + (n + 1) % sides, sides + n] for n in range(sides)]
        self.add(color, points, faces + [list(range(sides))[::-1], list(range(sides, 2 * sides))])

    def glb(self, package, name):
        blob, views, accessors, primitives, materials = b"", [], [], [], []

        def put(array, kind, target=34962):
            nonlocal blob
            views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": array.nbytes, "target": target})
            accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(array), "type": kind}
                             | ({"min": array.min(0).tolist(), "max": array.max(0).tolist()} if kind == "VEC3" else {}))
            blob += array.tobytes()
            return len(accessors) - 1
        for color, triangles in self.parts.items():
            red, green, blue, alpha, metal, rough = COLORS[color]
            materials.append({"name": color, "pbrMetallicRoughness": {
                "baseColorFactor": [red, green, blue, alpha], "metallicFactor": metal, "roughnessFactor": rough}}
                | ({"alphaMode": "BLEND"} if alpha < 1 else {})
                | ({"emissiveFactor": [red, green, blue]} if color == "screen" else {}))
            primitives.append({"material": len(materials) - 1, "attributes": {
                "POSITION": put(np.array([p for t in triangles for p in t[:3]], "<f4"), "VEC3"),
                "NORMAL": put(np.array([t[3] for t in triangles for _ in range(3)], "<f4"), "VEC3")}})
        text = json.dumps({
            "asset": {"version": "2.0"}, "scene": 0, "nodes": [{"name": "model", "mesh": 0}],
            "scenes": [{"nodes": [0], "extras": {"oip": {"v": 1, "id": package, "name": name, "category": "Workshop"}}}],
            "meshes": [{"primitives": primitives}], "materials": materials, "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(blob)}]}).encode()
        text += b" " * (-len(text) % 4)
        return (struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)) + struct.pack("<II", len(text), 0x4E4F534A)
                + text + struct.pack("<II", len(blob), 0x004E4942) + blob)


# ---- the machines ----

def cabin(m, w, h, d, x=0, window=.42, color="white"):
    """The usual enclosed machine: a base, a cabin, a sliding door with a window, a control panel."""
    m.box("grey", x, 0, 0, w, .35, d, .03)
    m.box(color, x, .35, 0, w, h - .35, d, .06)
    m.box("blue", x, h - .3, d / 2, w * .98, .16, .03)
    m.box("dark", x - w * .1, .75, d / 2, w * .56, h - 1.2, .05)
    m.box("glass", x - w * .1, .95, d / 2 + .02, w * window, h - 1.65, .05)
    m.box("steel", x + w * .16, 1, d / 2 + .06, .04, .5, .05)
    m.box("grey", x + w * .36, 1, d / 2 + .08, w * .16, .75, .16)
    m.box("screen", x + w * .36, 1.38, d / 2 + .165, w * .13, .28, .01)


def saw(m):
    m.box("grey", 0, 0, 0, 1.5, .7, 1.1)
    m.box("blue", 0, .95, -.1, 1.9, .75, .4, .1)
    m.box("steel", 0, .93, -.1, 1.2, .03, .1)
    m.box("dark", .75, .7, 0, .25, .5, .7)
    for x in (-1.1, 1.1):
        m.box("grey", x, 0, .1, .1, .7, .8)
    for z in (0, .2, .4):
        m.rod("steel", 0, .78, z, .07, 2.5, "x")


def lathe(m):
    cabin(m, 2.9, 1.9, 1.7)


def bar_lathe(m):
    cabin(m, 2.4, 1.9, 1.6, x=1.3)
    m.box("grey", -1.3, 0, 0, 2.3, .8, .5)
    m.box("white", -1.3, .8, 0, 2.6, .5, .6, .05)
    for z in (-.12, 0, .12):
        m.rod("steel", -1.3, 1.36, z, .04, 2.5, "x")


def turn_mill(m):
    cabin(m, 3.7, 2.3, 2)
    m.box("grey", -.9, 2.3, -.3, 1.3, .3, 1)


def mill(m):
    cabin(m, 2.3, 2.1, 2)
    m.box("grey", 0, 2.1, -.4, .8, .7, .9)
    m.box("white", -1.25, .9, -.4, .35, 1, 1, .08)


def five_axis(m):
    cabin(m, 2.8, 2.5, 2.5, window=.5)
    m.box("grey", -.2, 2.5, -.5, 1.5, .4, 1.2)
    m.rod("white", -1.2, 1.7, -.8, .75, .5, "x")


def boring_mill(m):
    m.box("grey", 0, 0, 0, 5.6, .4, 1.6)
    m.box("steel", -1, .4, .2, 2.2, .35, 1.7)
    m.box("wood", -1, .75, .2, 1.1, .8, .9)
    m.box("white", 1.5, .4, -.3, 1.3, 3, 1.3, .06)
    m.box("blue", .75, 1.3, -.1, .8, .9, .9, .06)
    m.rod("steel", .1, 1.7, -.1, .13, .7, "x")
    m.box("yellow", 0, 0, 1.75, 5.2, .06, .06)
    m.box("grey", 2.4, 0, 1.1, .5, 1.3, .3)
    m.box("screen", 2.4, .95, 1.26, .38, .25, .01)


def round_grinder(m):
    cabin(m, 2.8, 1.75, 1.6, window=.5)
    m.rod("grey", -1.05, 1.9, -.3, .2, .5)


def flat_grinder(m):
    m.box("grey", 0, 0, .1, 2.3, .75, 1)
    m.box("steel", 0, .75, .2, 1.9, .14, .5)
    m.box("white", 0, .5, -.6, .8, 1.6, .7, .06)
    m.box("white", 0, 1.35, 0, .55, .5, .8, .06)
    m.rod("red", 0, 1.2, .25, .19, .1, "z")
    m.box("grey", 1, .75, -.3, .35, .8, .25)
    m.box("screen", 1, 1.25, -.17, .28, .22, .01)


def wire_edm(m):
    cabin(m, 1.8, 2.1, 1.9, window=.5)
    m.box("grey", -1.15, 0, -.3, .45, 1.4, 1.2)
    m.rod("yellow", .3, 2.2, -.2, .16, .2, "z")


def sink_edm(m):
    m.box("grey", 0, 0, 0, 1.4, .8, 1.3)
    m.box("glass", -.1, .8, .15, 1.05, .5, .9)
    m.box("white", 0, .8, -.6, .8, 1.6, .5, .06)
    m.box("blue", 0, 1.6, -.1, .45, .75, .6, .05)
    m.rod("steel", 0, 1.35, 0, .05, .5)
    m.box("grey", .85, 0, .1, .4, 1.7, .5)
    m.box("screen", .85, 1.25, .36, .3, .28, .01)


def laser(m):
    cabin(m, 3.6, 2.1, 2.2, x=1.1, window=.5)
    m.box("grey", -2, 0, 0, 2.6, .75, 2)
    m.box("steel", -2, .78, 0, 2.3, .03, 1.7)
    for x in np.arange(-3, -.9, .2):
        m.box("dark", x, .75, 0, .02, .08, 1.8)


def press_brake(m):
    for x in (-1.5, 1.5):
        m.box("blue", x, 0, -.2, .2, 2.4, 1.2)
    m.box("white", 0, 1.35, 0, 3.1, 1.05, .35, .05)
    m.box("steel", 0, 1.15, 0, 2.7, .2, .06)
    m.box("white", 0, 0, 0, 3.1, .85, .35, .05)
    m.box("steel", 0, .85, 0, 2.7, .08, .1)
    m.box("steel", 0, .93, .35, 1.2, .015, .7)
    m.box("grey", 1.9, 1.1, .5, .4, .5, .12)
    m.box("screen", 1.9, 1.2, .565, .32, .3, .01)


def bench(m, top):
    m.box(top, 0, .82, 0, 1.9, .08, .9)
    for x in (-.85, .85):
        for z in (-.35, .35):
            m.box("grey", x, 0, z, .07, .82, .07)
    m.box("grey", 0, .9, -.42, 1.9, .9, .04)


def welding(m):
    bench(m, "steel")
    for x in (-1.15, 1.15):
        m.box("red", x, .15, 0, .03, 1.9, 1.7)
    m.box("yellow", .85, 0, -.85, .5, .8, .6)
    m.box("grey", -.2, .9, 0, .9, .06, .06)
    m.box("grey", -.2, .9, .3, .9, .06, .06)
    m.rod("grey", 0, 2.1, -.3, .12, .9)


def deburring(m):
    bench(m, "wood")
    m.box("blue", -.6, .9, .25, .25, .22, .25)
    m.box("steel", .45, .9, .1, .5, .1, .35)
    for x in np.arange(-.7, .8, .2):
        m.box("steel", x, 1.3, -.39, .04, .3, .03)


def measuring(m):
    m.box("grey", 0, 0, 0, 1.7, .55, 1.9)
    m.box("dark", 0, .55, 0, 1.8, .25, 2)
    for x in (-.75, .75):
        m.box("white", x, .8, -.1, .2, 1.1, .4)
    m.box("white", 0, 1.9, -.1, 1.8, .25, .4)
    m.box("white", .15, 1.3, -.1, .2, 1.3, .2)
    m.rod("steel", .15, 1.15, -.1, .02, .3)
    m.box("steel", 0, .8, .1, .4, .2, .4)


MACHINES = {  # width in the hall, height of its signal light, model
    "Sägen": (3, 1.7, saw), "Laserschneiden": (6.8, 2.1, laser), "Abkanten": (4.3, 2.4, press_brake),
    "Schweißen": (3, 1.8, welding),
    "CNC-Drehen": (3.6, 1.9, lathe), "Drehen Stangenlader": (5.7, 1.9, bar_lathe),
    "Dreh-Fräszentrum": (4.4, 2.3, turn_mill),
    "Fräsen 3-Achs": (3.3, 2.1, mill), "Fräsen 5-Achs": (3.7, 2.5, five_axis), "Bohrwerk": (6, 3.4, boring_mill),
    "Rundschleifen": (3.4, 1.75, round_grinder), "Flachschleifen": (3, 2.1, flat_grinder),
    "Drahterodieren": (3.1, 2.1, wire_edm), "Senkerodieren": (2.8, 2.4, sink_edm), "Entgraten": (2.6, 1.8, deburring),
    "Messen": (2.7, 2.15, measuring)}
ROWS = [  # from the back to the front
    ["Fräsen 3-Achs", "Fräsen 5-Achs", "Bohrwerk"],
    ["CNC-Drehen", "Drehen Stangenlader", "Dreh-Fräszentrum"],
    ["Rundschleifen", "Flachschleifen", "Drahterodieren", "Senkerodieren", "Entgraten", "Messen"],
    ["Sägen", "Laserschneiden", "Abkanten", "Schweißen"]]
ROW_Z, GROUP_GAP = (-14, -5, 4, 12.5), 1.6


def pallet():
    m = Model()
    for z in (-.35, 0, .35):
        m.box("wood", 0, 0, z, 1.2, .1, .1, .005)
    m.box("wood", 0, .1, 0, 1.2, .04, .8, .005)
    m.box("steel", 0, .14, 0, 1.1, .5, .7, .02)
    m.box("dark", 0, .62, 0, 1, .03, .6, .01)
    return m


def sign(name):
    """The name of a group above its machines. The letters are surfaces, because a texture flickers from afar."""
    m = Model()
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", 40)
    size = .62 / 40
    picture = Image.new("1", (round(font.getlength(name)), 50))
    ImageDraw.Draw(picture).text((0, 25), name, 1, font, "lm")
    width = picture.width * size + .4
    m.box("sign", 0, 3.3, 0, width, .85, .05)
    pixels = np.pad(np.array(picture), 1)
    for row in range(1, len(pixels) - 1):
        edges = np.flatnonzero(np.diff(pixels[row].astype(int)))
        for start, end in zip(edges[::2], edges[1::2]):
            left, right = (n * size - picture.width * size / 2 for n in (start, end))
            top = 3.725 + (26 - row) * size
            m.add("text", [(left, top - size, .03), (right, top - size, .03), (right, top, .03), (left, top, .03)], [[0, 1, 2, 3]])
    for x in (-width / 2 + .1, width / 2 - .1):
        m.rod("grey", x, 1.7, -.05, .035, 3.4)
    return m


LIGHT = """oip SignalLight {
  param segments: number = 3 { min: 3, max: 3, step: 1, label: "Lamps" };
  param value: number = 0 { min: 0, max: 7, step: 1, bits: "segments", label: "Lit lamps" };
  input tag: int = "" { autoWhenDriven: true, setpointFor: "value", label: "Lamp bitmask tag", group: "Comms" };

  component lampBank {
    lamps: ["seg1", "seg2", "seg3"], countParam: "segments", maskParam: "value", tagParam: "tag", testSeconds: 0.4
  };
}
"""


def light():
    """A large signal light with three lamps: bit 0 green, bit 1 amber, bit 2 red."""
    colors = [([.02, .6, .08], [.01, .05, .02]), ([.95, .5, .01], [.1, .06, .01]), ([.9, .02, .01], [.1, .01, .01])]
    links = [{"name": "foot", "shape": {"kind": "cylinder", "radius": .05, "height": .3}, "offset": [0, .15, 0],
              "color": [.02, .02, .02], "collision": "none"}]
    links += [{"name": f"seg{n + 1}", "shape": {"kind": "cylinder", "radius": .22, "height": .36},
               "offset": [0, .48 + n * .37, 0], "lamps": [{"emissive": on, "offColor": off, "opacity": 1}],
               "collision": "none"} for n, (on, off) in enumerate(colors)]
    return {"id": "workshop.light", "name": "Signal light", "category": "Workshop", "materials": [],
            "geometry": {"kind": "rig", "links": links, "joints": []}}


# ---- the day ----

def changes(shop):
    """What each machine does over the day: {machine: [(second, state)]}, and the orders that wait in the morning."""
    opens = datetime.datetime.combine(DAY, datetime.time(workshop.SHIFT_START))
    scale = SECONDS / HOURS / 60
    found = {(name, n): [] for name, facts in workshop.GROUPS.items() for n in range(facts[0])}
    waiting = dict.fromkeys(workshop.GROUPS, 0)
    for order in shop.orders:
        ready = datetime.datetime.combine(order.released, datetime.time(workshop.SHIFT_START))
        for own in order.operations:
            if not own.outside and ready <= opens < own.start:
                waiting[own.where] += 1
            ready, moment = own.end, own.start
            for part in own.slices:
                moment = max(moment, datetime.datetime.combine(part.day, datetime.time(workshop.SHIFT_START)))
                if part.day == DAY:
                    start = (moment - opens).total_seconds() / 60
                    found[own.machine].append((start * scale, (start + part.minutes) * scale, STATES[part.kind]))
                moment += datetime.timedelta(minutes=part.minutes)
    found[shop.broken] = [(0, workshop.GROUPS[shop.broken[0]][1] * 60 * scale, STATES["down"])]
    result = {}
    for machine, spans in found.items():
        steps = {0.0: 0}
        for start, end, state in sorted(spans):
            steps[round(start, 2)], steps[round(end, 2)] = state, 0
        result[machine] = sorted((second, state) for second, state in steps.items() if second < SECONDS)
    return result, waiting


def program(tags):
    lines = ["(* One day of the job shop in tests/workshop.py. Written by tests/hall.py. *)", "VAR_OUTPUT"]
    lines += [f"  {tag} : INT;" for tag in tags] + ["END_VAR", "VAR", "  Day : TON;", "END_VAR", "",
              f"Day(IN := NOT Day.Q, PT := T#{SECONDS}s);"]
    for tag, steps in tags.items():
        for n, (second, state) in enumerate(reversed(steps)):
            lines.append(f"{'ELSIF' if n else 'IF'} Day.ET >= T#{round(second * 1000)}ms THEN {tag} := {state};")
        lines.append("END_IF;")
    return "\n".join(lines) + "\n"


def build(oip):
    here = pathlib.Path(__file__).resolve().parent
    shop = workshop.Workshop(DAY, 1.75, troubles=True)
    steps, waiting = changes(shop)
    with tempfile.TemporaryDirectory() as folder:
        write(oip, here, pathlib.Path(folder), steps, waiting)


def write(oip, here, root, steps, waiting):
    parts, tags = [], {}

    def run(script, *arguments):
        done = subprocess.run(["node", f"scripts/{script}.mjs", *map(str, arguments)], cwd=oip, capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr

    def package(slug, glb):
        model = root / f"{slug}.glb"
        model.write_bytes(glb)
        run("import-model", model, "--out", root / "parts" / f"workshop.{slug}")
        model.unlink()

    def place(slug, name, x, y, z, turn=0, **params):
        parts.append({"id": f"p{len(parts)}", "type": "part", "packageId": f"workshop.{slug}", "name": name,
                      "position": [round(x, 3), y, round(z, 3)], "rotationY": turn, "params": params})

    models = {"pallet": pallet().glb("workshop.pallet", "Waiting parts"), "operator": (here / "operator.glb").read_bytes()}
    for n, (group, (_, _, draw)) in enumerate(MACHINES.items()):
        machine = Model()
        draw(machine)
        models[f"machine{n}"] = machine.glb(f"workshop.machine{n}", group)
        models[f"sign{n}"] = sign(group).glb(f"workshop.sign{n}", f"Sign {group}")
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(package, *zip(*models.items())))
    folder = root / "parts/workshop.light"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps(light(), indent=1))
    (folder / "behavior.oips").write_text(LIGHT)

    slugs = {group: n for n, group in enumerate(MACHINES)}
    for z, groups in zip(ROW_Z, ROWS):
        counts = [workshop.GROUPS[group][0] for group in groups]
        x = -(sum(c * MACHINES[g][0] for c, g in zip(counts, groups)) + GROUP_GAP * (len(groups) - 1)) / 2
        for group, count in zip(groups, counts):
            width, height, _ = MACHINES[group]
            place(f"sign{slugs[group]}", group, x + width * count / 2, 0, z - 1.6)
            for n in range(count):
                middle = x + width * (n + .5)
                place(f"machine{slugs[group]}", f"{group} {n + 1}", middle, 0, z)
                tag = f"Lamp{len(tags) + 1}"
                tags[tag] = steps[group, n]
                place("light", f"{group} {n + 1} light", middle + width * .3, height, z - .2, tag=tag)
                if any(state in (1, 2) for _, state in tags[tag]):
                    place("operator", "Operator", middle + width * .1, 0, z + 1.75, math.pi)
            across = int(width * count / 1.35)
            for n in range(min(math.ceil(waiting[group] / 5), 10)):  # a pallet for every five orders that wait
                place("pallet", "Waiting parts", x + .7 + n % across * 1.35, 0, z + 3.4 + n // across * .95)
            x += width * count + GROUP_GAP
    building = {"lengthSections": 5, "widthSections": 4, "heightSections": 1, "columnSpacing": 0, "rules": [],
                "floorVisible": True, "wallsVisible": True, "roofVisible": False, "floorRoughness": .35, "brightness": 1,
                "backgroundColor": "#9fb1c4"}
    parts.append({"id": "bld_1", "type": "building", "position": [0, 0, 0], "rotationY": 0, "params": building,
                  "name": "Building", "locked": True})
    (root / "plc").mkdir()
    (root / "plc/program.st").write_text(program(tags))
    (root / "scene.json").write_text(json.dumps({"version": 4, "parts": parts}))
    (root / "project.json").write_text(json.dumps({"version": 9, "name": "Job shop", "scene": "scene.json",
                                                   "program": ["plc/program.st"], "tests": [],
                                                   "packages": sorted(f"parts/{one.name}" for one in (root / "parts").iterdir())}))
    target = here / "hall.oip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(root.rglob("*")):
            out.write(path, path.relative_to(root))
    print(f"{target}: {target.stat().st_size // 1024} KB, {len(parts)} parts, {len(tags)} machines and benches")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(pathlib.Path(sys.argv[1]).resolve())
