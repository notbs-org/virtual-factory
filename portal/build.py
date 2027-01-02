"""Build a static visitor site, with no server configuration or credentials."""
from pathlib import Path
import re
import shutil
import sys
import zipfile


def build(out):
    here = Path(__file__).resolve().parent
    root = here.parent
    out.mkdir(parents=True, exist_ok=False)
    for name in ("index.html", "portal.css", "portal.js", "guide.js", "monitor.mjs"):
        shutil.copyfile(here / name, out / name)
    for section, module in (("shop", "hall.js"), ("live", "cell.js")):
        shutil.copyfile(root / section / "web" / module, out / module)
    (out / "models").mkdir()
    with zipfile.ZipFile(root / "tests/hall.oip") as hall:
        (out / "hall.json").write_bytes(hall.read("scene.json"))
        for path in hall.namelist():
            match = re.fullmatch(r"parts/workshop\.(\w+)/assets/\w+\.glb", path)
            if match:
                (out / "models" / (match[1] + ".glb")).write_bytes(hall.read(path))
    shutil.copyfile(root / "shop/NOTICES.txt", out / "notices.txt")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
