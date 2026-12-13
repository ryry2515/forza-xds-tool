<p align="center"><img src="docs/banner.svg" alt="forza-xds-tool: view, convert and edit Forza Horizon 1 .xds textures" width="100%"></p>

<p align="center"><a href="https://github.com/ryry2515/forza-xds-tool/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/ryry2515/forza-xds-tool/actions/workflows/tests.yml/badge.svg"></a> <img alt="License" src="https://img.shields.io/badge/license-MIT-green"> <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776ab"></p>

A small Windows window for **Forza Horizon 1 `.xds` textures and `.xdc` profile thumbnails** (Xbox 360 formats): open one, see it as a picture, save it as a PNG, convert `.xdc` to `.xds` and back, and put an edited PNG back into an `.xds` or `.xdc`.

## Download (no Python)

Get `ForzaXdsTool-0.3.1-windows.zip` from the [Releases page](https://github.com/ryry2515/forza-xds-tool/releases/latest), extract it and run `ForzaXdsTool.exe`. Windows may warn about an unknown publisher because the exe is not code-signed.

## Windows, macOS and Linux

- **Windows:** download the `.exe` above. Nothing else to install.

Windows may show **"Windows protected your PC"** because the program is not code-signed (a signing certificate costs money). Click **More info**, then **Run anyway**. To be sure the file is the real one, compare its SHA-256 with the `.sha256` file on the Releases page.

- **Mac (Apple Silicon):** download `ForzaXdsTool-<version>-macos-arm64.zip` from Releases, unzip it and open the app. The first time, right-click it and choose Open (the app is not signed by Apple).
- **Intel Macs and Linux:** the tool is plain Python, so it works there too (the tests run on both in GitHub Actions). Install Python 3.10 or newer, then:

```
pip install "forza-xds-tool[images] @ git+https://github.com/ryry2515/forza-xds-tool"
forza-xds info texture.xds          # the command line
forza-xds-gui                       # the window
```

The window needs Tk. The python.org installers include it; with Homebrew run `brew install python-tk`, on Debian or Ubuntu `sudo apt install python3-tk`. Without Tk the command line still works.

## Use it from source

1. Install [Python 3](https://www.python.org/downloads/) and then, once: `pip install numpy pillow`
2. Run `python xds_gui.py` (or `python xds_gui.py some.xds`).
3. **Open .xds...** shows a texture or a profile thumbnail (`.xdc`). **Save as PNG...** writes it out.
4. To put an edit back: edit the PNG (keep the exact same width and height), click **Load edited PNG...**, then **Save as .xds...** or **Save as .xdc...**.
5. To just convert, open an `.xdc` and click **Save as .xds...** (or the other way round).

Command line, no window:

```
python xds_tool.py in.xds out.png          # also works for .xdc
python xds_tool.py in.xdc out.xds          # unpack a profile thumbnail
python xds_tool.py in.xds out.xdc          # pack it back
python xds_tool.py encode edited.png original.xds|xdc new.xds|xdc
python xds_tool.py info file.xds|xdc ... [--json]  # size, format, tiling (no PNG written)
python xds_tool.py compare a.xds|png b.xds|png [--psnr-min 40]   # are two pictures the same? (PSNR in dB)
python xds_tool.py contact textures/ sheet.png [--cols 6] [--size 128]   # one PNG with a thumbnail of every texture
python xds_tool.py batch textures/ [png_folder]   # every .xds/.xdc in a folder tree to PNG
```

## What works

- Reads DXT5 (car bodies, interiors, wheels), 8888 (UI, thumbnails) and `.xdc` (compressed thumbnails). DXT1 and DXT3 decode correctly on hand-built test blocks, but have not been checked against real game files yet.
- Saving to `.xds` works for DXT5 and 8888. It reuses the original file's header, so the size must match. DXT5 saving recompresses the base level and all mips down to 32 px; the tiny tail mips are copied from the original.
- Recompressing an already compressed DXT5 texture loses a little quality (about 31-33 dB PSNR). Edit once, from the original, and avoid saving the same texture many times over.
- **Edited `.xds` files have not been tested inside the game yet.** The file sizes, header and layout match the originals.
- Mips below the base level are not shown (only the full-size picture).

## About `.xdc`

`.xdc` is a compressed `.xds` (the Profile thumbnails the game keeps in `Thumbnails/Thumbnail_<n>.xdc`): a `cxds` header, then raw-deflate chunks that unpack to a normal `.xds` file. In one set of 202 sample saves, 130 thumbnails were real pictures and 72 held noise inside the file itself; the window warns when a file looks like that.

## Notes

- This tool contains no game files. You need your own copy of the game.
- Not affiliated with or endorsed by the game's makers.
- The `.xds` file format notes behind this tool are written up in the project's research notes.

MIT license.

## Related

- [ForzaPartTool](https://github.com/ryry2515/ForzaPartTool): desktop editor for FH1 cars
- [forza-str-tool](https://github.com/ryry2515/forza-str-tool): read, search and edit FH1 `.str` string tables
