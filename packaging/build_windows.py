"""Build ForzaXdsTool-<version>-windows.zip (ForzaXdsTool.exe, README.txt, LICENSE) with PyInstaller.

    pip install -r packaging/requirements-windows.txt
    python packaging/build_windows.py [--version 0.3.0] [--out build]

The exe needs no Python. Also writes <zip>.sha256 next to the zip.
"""
import argparse
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import xds_tool  # noqa: E402

README = """Forza XDS Tool {version} (Windows)

Double-click ForzaXdsTool.exe. No Python needed.

1. Open .xds...  shows a Forza Horizon 1 texture or a profile thumbnail (.xdc).
2. Save as PNG... writes it out.
3. To put an edit back: edit the PNG (same exact width and height), click Load edited PNG..., then Save as .xds... or Save as .xdc...
4. To only convert: open an .xdc and click Save as .xds... (or the other way round).

Edited files have not been tested inside the game yet. Windows may warn about an unknown publisher because the exe is not code-signed.
Source and notes: https://github.com/ryry2515/forza-xds-tool  (MIT license)
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=xds_tool.__version__)
    ap.add_argument("--out", default=str(ROOT / "build"))
    a = ap.parse_args()
    import PyInstaller.__main__ as pi
    out = Path(a.out)
    work, dist = out / "work", out / "dist"
    if dist.exists():
        raise SystemExit(f"Output already exists: {dist}. Choose a new --out folder.")
    pi.run([str(ROOT / "xds_gui.py"), "--name", "ForzaXdsTool", "--onefile", "--windowed", "--noconfirm", "--clean",
            "--distpath", str(dist), "--workpath", str(work), "--specpath", str(work), "--paths", str(ROOT),
            "--exclude-module", "matplotlib", "--exclude-module", "scipy", "--exclude-module", "pytest"])
    exe = next(dist.glob("ForzaXdsTool*"))
    zp = out / f"ForzaXdsTool-{a.version}-windows.zip"
    zp.unlink(missing_ok=True)
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(exe, exe.name)
        z.writestr("README.txt", README.format(version=a.version))
        z.write(ROOT / "LICENSE", "LICENSE")
    h = hashlib.sha256(zp.read_bytes()).hexdigest()
    (out / (zp.name + ".sha256")).write_text(f"{h}  {zp.name}\n")
    print(f"\n{zp}  {zp.stat().st_size / 2**20:.1f} MB\nSHA-256 {h}")


if __name__ == "__main__":
    main()
