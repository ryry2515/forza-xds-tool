# Changelog

## 0.3.1

- **Mac app** (Apple Silicon, not signed) next to the Windows `.exe`, both built by GitHub Actions with the new logo as the app icon.

## 0.3.0

- New `compare A B [--psnr-min DB]`: are two pictures (`.xds`, `.xdc` or PNG) the same? Prints pixel counts and PSNR; exit code 0 only when they match (or meet `--psnr-min`).
- New `contact FOLDER SHEET.png`: one PNG with a labelled thumbnail of every texture in a folder tree.
- `info` takes several files and `--json`.
- `--version`, and installable commands: `pip install .` gives `forza-xds` and `forza-xds-gui`.
- DXT1 and DXT3 decoding is now covered by tests on hand-built blocks.
- Windows build is reproducible in GitHub Actions (`packaging/build.py`).
- Community and security files: issue forms, PR template, CONTRIBUTING, SECURITY, Dependabot, CodeQL.
- 24 tests (up from 11).

## 0.2.0

Open, convert and edit `.xdc` profile thumbnails; noise warning.

## 0.1.0

First release: view `.xds` textures, save as PNG, load an edited PNG back (DXT5 and 8888).
