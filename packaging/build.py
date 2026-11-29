"""Build the downloadable program with PyInstaller. Build on the system you want the program for.

    pip install -r packaging/requirements-build.txt
    python packaging/build.py [--version X] [--out build] [--smoke]

Windows: <NAME>-<version>-windows.zip (the .exe, README.txt, LICENSE).
macOS:   <NAME>-<version>-macos-<arch>.zip (the .app, README.txt, LICENSE). Not code-signed.
Also writes <zip>.sha256. --smoke runs the built program in self-check mode and fails if it errors.
"""
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import xds_tool  # noqa: E402

NAME = "ForzaXdsTool"
ENTRY = "xds_gui.py"
README_WIN = """Forza XDS Tool {version} (Windows)

Double-click ForzaXdsTool.exe. No Python needed.

1. Open .xds...  shows a Forza Horizon 1 texture or a profile thumbnail (.xdc).
2. Save as PNG... writes it out.
3. To put an edit back: edit the PNG (same exact width and height), click Load edited PNG..., then Save as .xds... or Save as .xdc...
4. To only convert: open an .xdc and click Save as .xds... (or the other way round).

Edited files have not been tested inside the game yet. Windows may warn about an unknown publisher because the exe is not code-signed.
Source and notes: https://github.com/ryry2515/forza-xds-tool  (MIT license)
"""
README_MAC = """Forza XDS Tool {version} (macOS)

Open ForzaXdsTool.app.

This app is not signed by Apple, so macOS blocks it the first time:
right-click (or Control-click) the app, choose Open, then click Open again. After that it opens normally.
Apple Silicon Macs only (M1 and newer). On an Intel Mac, run it from source with Python instead (see the project page).

1. Open .xds...  shows a Forza Horizon 1 texture or a profile thumbnail (.xdc).
2. Save as PNG... writes it out.
3. To put an edit back: edit the PNG (same exact width and height), click Load edited PNG..., then Save as .xds... or Save as .xdc...

Edited files have not been tested inside the game yet.
Source and notes: https://github.com/ryry2515/forza-xds-tool  (MIT license)
"""


def smoke_args(out):
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=xds_tool.__version__)
    ap.add_argument("--out", default=str(ROOT / "build"))
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    win, mac = sys.platform == "win32", sys.platform == "darwin"
    if not (win or mac):
        raise SystemExit("Build on Windows or macOS.")
    import PyInstaller.__main__ as pi
    out = Path(a.out)
    work, dist = out / "work", out / "dist"
    if dist.exists():
        raise SystemExit(f"Output already exists: {dist}. Choose a new --out folder.")
    icon = ROOT / "packaging" / ("icon.ico" if win else "icon.icns")
    args = [str(ROOT / ENTRY), "--name", NAME, "--windowed", "--noconfirm", "--clean", "--distpath", str(dist),
            "--workpath", str(work), "--specpath", str(work), "--paths", str(ROOT), "--onefile" if win else "--onedir",
            "--exclude-module", "matplotlib", "--exclude-module", "scipy", "--exclude-module", "pytest"]
    if icon.is_file():
        args += ["--icon", str(icon)]
    pi.run(args)
    program = dist / (f"{NAME}.exe" if win else f"{NAME}.app")
    if a.smoke:
        # Self-check: the window opens, draws itself, closes itself and exits 0 (1 if anything raised inside it).
        exe = program if win else program / "Contents" / "MacOS" / NAME
        env = dict(os.environ, FORZA_GUI_SELFTEST="1")
        proc = subprocess.Popen([str(exe), *smoke_args(out)], env=env)
        try:
            code = proc.wait(timeout=90)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise SystemExit("The program did not close itself within 90 seconds in self-check mode.")
        if code != 0:
            raise SystemExit(f"Self-check failed (exit code {code}).")
        print("smoke test: the window opened, drew itself and closed without errors")
    stage = out / "stage" / NAME
    stage.mkdir(parents=True)
    (stage / "README.txt").write_text((README_WIN if win else README_MAC).format(version=a.version), encoding="utf-8")
    shutil.copy(ROOT / "LICENSE", stage / "LICENSE")
    if win:
        zp = out / f"{NAME}-{a.version}-windows.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.write(program, program.name)
            z.write(stage / "README.txt", "README.txt")
            z.write(stage / "LICENSE", "LICENSE")
    else:
        shutil.copytree(program, stage / program.name, symlinks=True)
        zp = out / f"{NAME}-{a.version}-macos-{platform.machine()}.zip"
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(stage), str(zp)], check=True)
    h = hashlib.sha256(zp.read_bytes()).hexdigest()
    (out / (zp.name + ".sha256")).write_text(f"{h}  {zp.name}\n")
    print(f"\n{zp}  {zp.stat().st_size / 2**20:.1f} MB\nSHA-256 {h}")


if __name__ == "__main__":
    main()
