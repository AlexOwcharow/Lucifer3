"""Build an ad-hoc signed arm64 app and verified DMG. Run from any directory."""
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

from lucifer3 import __version__

ROOT = Path(__file__).resolve().parent.parent


def run(*args, env=None):
    subprocess.run([str(a) for a in args], cwd=ROOT, env=env, check=True)


def icon():
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((20, 20, 1004, 1004), radius=225, fill="#171a24")
    draw.polygon([(230, 700), (250, 450), (420, 270), (440, 100), (640, 340),
                  (720, 220), (820, 480), (790, 750), (640, 900), (390, 900)], fill="#df536b")
    draw.polygon([(365, 770), (415, 550), (530, 440), (665, 650), (670, 830), (500, 920)], fill="#ffac84")
    fontpath = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
    font = ImageFont.truetype(str(fontpath), 330) if fontpath.exists() else ImageFont.load_default(size=330)
    draw.text((515, 715), "3", font=font, fill="#171a24", anchor="mm")
    im.save(ROOT / "build/icon.icns", format="ICNS")


def notices():
    folder = ROOT / "build/licenses"
    folder.mkdir(parents=True, exist_ok=True)
    inventory = []
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name", "unknown")
        # Avoid packaging unrelated installed addons and build-only libraries.
        if name.lower().replace("_", "-") in {"pyside6", "pyside6-addons", "pyside6-webengine", "pyside6-pdf"}:
            continue
        inventory.append({"name": name, "version": dist.version})
        for rel in dist.files or []:
            basename = Path(str(rel)).name.lower()
            if any(word in basename for word in ("license", "copying", "notice")):
                source = Path(dist.locate_file(rel))
                if source.is_file():
                    target = folder / name / str(rel).replace("../", "")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
    # Qt wheels omit their license texts in some versions. Bundle the complete
    # LGPLv3 and referenced GPLv3 terms explicitly, from SPDX's verbatim mirror.
    for name, url in [("LGPL-3.0.txt", "https://raw.githubusercontent.com/spdx/license-list-data/main/text/LGPL-3.0-only.txt"),
                      ("GPL-3.0.txt", "https://raw.githubusercontent.com/spdx/license-list-data/main/text/GPL-3.0-only.txt")]:
        response = httpx.get(url, headers={"User-Agent": "Lucifer3-license-build"}, timeout=30)
        response.raise_for_status()
        text = response.content
        if b"GNU" not in text or len(text) < 5000:
            raise RuntimeError("Invalid license download; cannot distribute without license notices")
        (folder / name).write_bytes(text)
    (folder / "dependencies.json").write_text(json.dumps(sorted(inventory, key=lambda d: d["name"]), indent=2))
    shutil.copy2(ROOT / "THIRD_PARTY.md", folder / "THIRD_PARTY.md")


def main():
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("Build on Apple Silicon macOS with arm64 Python.")
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "dist").mkdir(exist_ok=True)
    icon()
    notices()
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "Lucifer3.spec")
    app = ROOT / "dist/Lucifer3.app"
    executable = app / "Contents/MacOS/Lucifer3"
    run("codesign", "--verify", "--deep", "--strict", app)
    # Isolated from real user projects/config; never uploads anything.
    with tempfile.TemporaryDirectory(prefix="lucifer3-package-check-", dir=ROOT / "build") as folder:
        env = {**os.environ, "LUCIFER3_HOME": folder, "QT_QPA_PLATFORM": "offscreen"}
        run(executable, "--smoke-test", env=env)
        run(executable, "--worker-smoke-test", env=env)
    # Inspect only the artifact we just produced. .env.example is intentionally
    # included; real .env/config databases/source PDFs are never bundled.
    for path in app.rglob("*"):
        if path.name == ".env" or path.suffix in (".sqlite", ".pdf", ".apkg"):
            raise RuntimeError(f"Unexpected user data in bundle: {path}")
    dmg = ROOT / "dist" / f"Lucifer3-{__version__}-arm64.dmg"
    with tempfile.TemporaryDirectory(prefix="dmg-stage-", dir=ROOT / "build") as folder:
        stage = Path(folder)
        shutil.copytree(app, stage / app.name, symlinks=True)
        (stage / "Applications").symlink_to("/Applications", target_is_directory=True)
        shutil.copy2(ROOT / "README.md", stage / "README.md")
        shutil.copy2(ROOT / "THIRD_PARTY.md", stage / "THIRD_PARTY.md")
        run("hdiutil", "create", "-volname", "Lucifer 3", "-srcfolder", stage, "-ov", "-format", "UDZO", dmg)
    run("hdiutil", "verify", dmg)
    checksum = hashlib.sha256(dmg.read_bytes()).hexdigest()
    dmg.with_suffix(".dmg.sha256").write_text(f"{checksum}  {dmg.name}\n")
    print(f"Built and verified: {dmg}")


if __name__ == "__main__":
    main()
