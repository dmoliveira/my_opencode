"""Offline Sculta-Pipe and Blender exports. No model-provided Python."""

import ast
import fcntl
import io
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile
import zipfile
from contextlib import contextmanager

from asset_png import checked_png
from runtime import AssetError, artifact, project_file, run

COMMON = {".glb", ".obj", ".stl", ".png"}
FORMATS = {"sculta": COMMON | {".step", ".3mf"}, "blender": COMMON | {".blend"}}
VIEWS = ("iso", "front", "back", "left", "right", "top", "quad")
DIMENSIONS = {"box": 3, "cyl": 2, "sphere": 1, "cone": 3, "torus": 2}
# Sculta-Pipe 0.4.7: scene units and their case-insensitive aliases.
METERS = {name: scale for scale, names in (
    (1, "m meter meters metre metres"),
    (0.01, "cm centimeter centimeters centimetre centimetres"),
    (0.001, "mm millimeter millimeters millimetre millimetres"),
    (1e-6, "um micron microns micrometer micrometers micrometre micrometres"),
    (0.0254, "in inch inches"),
    (0.3048, "ft foot feet"),
) for name in names.split()}
MAX_SCENE = 16 * 1024


class Unavailable(Exception):
    """Only infrastructure failures may switch engines."""


@contextmanager
def slot(engine):
    binary = os.environ.get(engine.upper() + "_BIN")
    if not binary or not os.path.isabs(binary) or not os.access(binary, os.X_OK):
        raise Unavailable(f"{engine} missing")
    # Separate processes and sessions share this non-waiting kernel lease.
    # Never unlink a lockfile: a later opener must lock the same inode.
    path = Path(tempfile.gettempdir()) / f"opencode-assets-{os.getuid()}-{engine}.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise AssetError("Invalid 3D engine lock.")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Unavailable(f"{engine} busy")
        yield binary
    finally:
        os.close(fd)


def vector(values, length=3):
    if (not isinstance(values, (tuple, list)) or len(values) != length
            or not all(type(n) in (float, int) and abs(n) <= 1e5 for n in values)):
        raise ValueError
    return values


def portable(scene):
    """Recognize only the intersection of the two engines, never approximate other operations."""
    parts = {}
    try:
        statements = ast.parse(scene).body
        meters = 1
        if statements and isinstance(statements[0], ast.Expr):
            # Match one literal header, not Python string escapes or implicit concatenation.
            header = ast.get_source_segment(scene, statements.pop(0))
            unit = re.fullmatch(r"""units\s*\(\s*(['"])\s*([A-Za-z]+)\s*\1\s*,?\s*\)""", header)
            if not unit:
                return None
            meters = METERS[unit[2].lower()]
        for statement in statements:
            if not isinstance(statement, ast.Assign) or len(statement.targets) != 1 or len(parts) >= 128:
                return None
            name = statement.targets[0].id
            if name in parts or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", name):
                return None
            expr = statement.value
            modifiers = {}
            while isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
                op = expr.right
                key = op.func.id
                if key not in ("color", "move") or key in modifiers or op.keywords:
                    return None
                modifiers[key] = vector([ast.literal_eval(a) for a in op.args])
                expr = expr.left
            shape = expr.func.id
            dims = vector([ast.literal_eval(a) for a in expr.args], DIMENSIONS[shape])
            if any(x <= 1e-6 and not (shape == "cone" and i == 1 and x == 0) for i, x in enumerate(dims)):
                return None
            if shape == "torus" and dims[0] <= dims[1]:
                return None
            kwargs = {k.arg: ast.literal_eval(k.value) for k in expr.keywords}
            if len(kwargs) != len(expr.keywords) or kwargs.keys() - {"at", "rot", "segs"}:
                return None
            segs = kwargs.get("segs", 32)
            if type(segs) is not int or not 3 <= segs <= 96 or (shape == "box" and "segs" in kwargs):
                return None
            color = modifiers.get("color")
            if color and not all(0 <= c <= 1 for c in color):
                return None
            at = vector(kwargs.get("at", (0, 0, 0)))
            move = modifiers.get("move", (0, 0, 0))
            parts[name] = dict(shape=shape, dims=dims, segs=segs, color=color,
                               at=[a + b for a, b in zip(at, move)], rot=vector(kwargs.get("rot", (0, 0, 0))))
        return {"parts": parts, "meters": meters} if parts else None
    except (AttributeError, KeyError, SyntaxError, TypeError, ValueError, RecursionError):
        return None


def valid(data, suffix):
    """Check the actual exported container before publishing a path."""
    if suffix == ".glb":
        if len(data) < 28 or data[:8] != b"glTF\x02\0\0\0" or data[16:20] != b"JSON":
            return False
        total, length = struct.unpack_from("<II", data, 8)
        end = 20 + length
        if total != len(data) or end + 8 >= total or data[end+4:end+8] != b"BIN\0":
            return False
        doc = json.loads(data[20:end])
        size = total - end - 8
        return (struct.unpack_from("<I", data, end)[0] == size
                and len(doc["buffers"]) == 1 and size - 3 <= doc["buffers"][0]["byteLength"] <= size
                and doc["asset"]["version"] == "2.0" and bool(doc["meshes"])
                and all(mesh["primitives"] and all("POSITION" in p["attributes"] for p in mesh["primitives"])
                        for mesh in doc["meshes"])
                and not any("uri" in item for key in ("images", "buffers") for item in doc.get(key, [])))
    if suffix == ".blend":
        return data.startswith(b"BLENDER") and b"ENDB" in data[-40:]
    if suffix == ".stl":
        return len(data) > 84 and len(data) == 84 + 50 * struct.unpack_from("<I", data, 80)[0]
    if suffix == ".obj":
        return b"\nv " in data and b"\nf " in data
    if suffix == ".step":
        return data.startswith(b"ISO-10303-21;") and data.rstrip().endswith(b"END-ISO-10303-21;")
    if suffix == ".3mf":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return any(name.lower().endswith(".model") for name in archive.namelist())
    return False


def export(engine, args, work, target):
    # No project search path, provider credentials, GUI session or user startup files.
    env = {"HOME": str(work), "TMPDIR": str(work), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8",
           "RAYON_NUM_THREADS": "2"}
    timeout = min(120, max(1, int(os.environ.get("ASSET_3D_TIMEOUT", "30"))))
    try:
        code, diagnostic = run(args, work, timeout, model_env=env)
    except subprocess.TimeoutExpired:
        raise Unavailable(f"{engine} timed out after {timeout}s")
    except OSError:
        raise Unavailable(f"{engine} could not start")
    if code:
        if engine == "sculta" and code in (1, 3):
            line = re.search(rb"\bline ([0-9]{1,6}):", diagnostic)
            where = f" at line {int(line[1])}" if line else ""
            if b"filesystem import disabled" in diagnostic:
                raise AssetError(f"Sculta: file imports disabled{where}. Use a self-contained scene.")
            issue = "invalid solid" if code == 3 else "scene or export failed"
            raise AssetError(f"Sculta: {issue}{where}. Check Sculta-Pipe syntax and geometry.")
        raise Unavailable(f"{engine} failed (exit {code})")
    try:
        data = artifact(target)
        if target.suffix == ".png":
            preview = checked_png(data, engine=engine)
            if preview:
                return preview
        elif valid(data, target.suffix):
            return data
    except (OSError, ValueError, TypeError, KeyError, IndexError, zipfile.BadZipFile, AssetError):
        pass
    raise AssetError(f"{engine} returned no valid {target.suffix} file.")


def sculta(scene, work, target, view="iso"):
    with slot("sculta") as binary:
        (work / "scene.sculta").write_text(scene, encoding="utf-8")
        output = (["--render", target.name, "--view", view, "--size", "512"]
                  if target.suffix == ".png" else ["--out", target.name])
        return export("sculta", [binary, "eval", "--strict", "--no-fs", "--scene", *output, "scene.sculta"],
                      work, target)


def blender(scene, work, target, bridge, view, transparent):
    with slot("blender") as binary:
        plan = portable(scene)
        if plan:
            (work / "parts.json").write_text(json.dumps(plan), encoding="utf-8")
        elif bridge:
            sculta(scene, work, work / "source.glb")
        else:
            raise Unavailable("Blender needs portable primitives here; use Sculta for the full language")
        script = Path(__file__).with_name("blender_export.py")
        mode = "RGBA" if transparent else "RGB"
        args = [binary, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode",
                "--threads", "2", "--python-exit-code", "31", "--python", str(script), "--", mode, view, target.name]
        data = export("blender", args, work, target)
        if transparent and data[24:26] != b"\x08\x06":  # PNG IHDR: 8-bit RGBA
            raise AssetError("Blender returned no RGBA preview.")
        return data, "blender" if plan else "sculta+blender"


def scene_text(scene):
    # Only the outer argument can be a file reference. Never resolve references
    # inside a file; the server checked read permission on this exact path.
    if scene.startswith("@"):
        path = scene[1:]
        if not path.endswith(".sculta"):
            raise AssetError("Use @relative/path.sculta.")
        try:
            with project_file(path) as (directory, name):
                scene = artifact(name, directory=directory, limit=MAX_SCENE).decode("utf-8")
        except (OSError, UnicodeError):
            raise AssetError("Cannot read scene. Use an existing UTF-8 project .sculta file.")
        if scene.startswith("@"):
            raise AssetError("Nested scene references are not supported.")
    if not scene.strip() or len(scene.encode()) > MAX_SCENE or "\0" in scene:
        raise AssetError("Use 1–16384 bytes of Sculta-Pipe.")
    return scene


def build(request, work):
    suffix = Path(request["path"]).suffix
    view = request.get("view", "iso")
    choice = request.get("engine", "auto")
    transparent = request.get("transparent", False)
    if "transparent" in request and (suffix != ".png" or type(transparent) is not bool):
        raise AssetError("Use transparent: true or false only with a .png preview.")
    if transparent and choice not in ("auto", "blender"):
        raise AssetError("Transparent PNGs require Blender. Omit engine or use blender.")
    if "view" in request and suffix != ".png":
        raise AssetError("Use view only with a .png preview.")
    if view not in VIEWS:
        raise AssetError("Use a PNG view: " + ", ".join(VIEWS) + ".")
    scene = scene_text(request["scene"])
    if suffix == ".sculta" and choice == "auto":
        # A source written at the size limit must still be readable as input.
        data = scene.rstrip().encode()
        return data + (b"\n" if len(data) < MAX_SCENE else b""), {"engine": "source", "compiled": False}
    # Sculta's preview has an opaque background. Never substitute it for a sprite.
    route = "blender" if transparent else choice
    candidates = [key for key, formats in FORMATS.items() if suffix in formats and route in ("auto", key)]
    if not candidates:
        raise AssetError(f"Engine and {suffix} do not match. Omit engine for automatic routing.")
    failures = []
    for engine in candidates:
        # Never accept partial output from a failed attempt in another engine.
        folder = work / engine
        folder.mkdir(mode=0o700)
        target = folder / ("asset" + suffix)
        try:
            if engine == "sculta":
                data = sculta(scene, folder, target, view)
            else:
                bridge = choice == "auto" and (suffix == ".blend" or transparent)
                data, engine = blender(scene, folder, target, bridge, view, transparent)
            return data, {"engine": engine, "fallback": failures}
        except Unavailable as error:
            failures.append(str(error))
    raise AssetError("; ".join(failures) + ". No model written. Use a new .sculta path for source only.")
