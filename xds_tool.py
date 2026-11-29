"""Decode the base mip level of a .xds texture (raw Xbox 360 texture) to PNG.

Usage: python xds_tool.py in.xds|in.xdc [out.png]
       python xds_tool.py in.xdc out.xds        (unpack a profile thumbnail)
       python xds_tool.py in.xds out.xdc        (pack it back)
       python xds_tool.py encode new.png original.xds out.xds   (8888 and DXT5 textures)
       python xds_tool.py info file.xds|file.xdc ... [--json]   (size, format, tiling; no PNG written)
       python xds_tool.py compare a.xds|png b.xds|png [--psnr-min DB]   (are two pictures the same?)
       python xds_tool.py contact in_folder sheet.png [--cols 6] [--size 128] [--flat]   (thumbnail sheet)
       python xds_tool.py batch in_folder [out_folder]          (every .xds/.xdc in a folder tree to PNG)
Needs numpy. Supported formats: 0x35 (DXT5, also encoded), 0x12 (DXT1), 0x13 (DXT3),
0x06 and 0x32 (8888). Other formats are reported and skipped.

Steps: parse the 52-byte header (see xds_info.py), undo the endian swap
(header field "endianness", d1 bits 6-7), un-tile (Xbox 360 2D tiling, in
units of pixels or 4x4 blocks), then decode the pixels.
"""
import struct
import sys
import zlib

import numpy as np

__version__ = "0.3.0"

FORMATS = {
    0x06: ("8888", 4, 2),
    0x32: ("8888", 4, 2),
    0x12: ("DXT1", 8, 3),
    0x13: ("DXT3", 16, 4),
    0x35: ("DXT5", 16, 4),
}


def parse_header(data):
    w = struct.unpack(">13I", data[:52])
    d0, d1, d2 = w[7], w[8], w[9]
    return {
        "tiled": bool(d0 >> 31),
        "pitch_px": ((d0 >> 22) & 0x1FF) * 32,
        "format": d1 & 0x3F,
        "endian": (d1 >> 6) & 3,
        "width": (d2 & 0x1FFF) + 1,
        "height": ((d2 >> 13) & 0x1FFF) + 1,
    }


def swap(buf, mode):
    a = np.frombuffer(buf, dtype=np.uint8)
    if mode == 1:      # 8 in 16
        n = len(a) // 2 * 2
        a = a[:n].reshape(-1, 2)[:, ::-1]
    elif mode == 2:    # 8 in 32
        n = len(a) // 4 * 4
        a = a[:n].reshape(-1, 4)[:, ::-1]
    elif mode == 3:    # 16 in 32
        n = len(a) // 4 * 4
        a = a[:n].reshape(-1, 2, 2)[:, ::-1, :]
    return np.ascontiguousarray(a).reshape(-1)


def tiled_offsets(w_units, h_units, log_bpp):
    """Byte offset of every (x, y) unit in the Xbox 360 2D tiled layout."""
    aw = (w_units + 31) & ~31
    y = np.arange(h_units, dtype=np.int64)[:, None]
    x = np.arange(w_units, dtype=np.int64)[None, :]
    macro = ((y >> 5) * (aw >> 5)) << (log_bpp + 7)
    micro = ((y & 6) << 2) << log_bpp
    base = (macro + ((micro & ~0xF) << 1) + (micro & 0xF)
            + ((y & 8) << (3 + log_bpp)) + ((y & 1) << 4))
    macro2 = (x >> 5) << (log_bpp + 7)
    micro2 = (x & 7) << log_bpp
    off = base + (macro2 + ((micro2 & ~0xF) << 1) + (micro2 & 0xF))
    return (((off & ~0x1FF) << 3) + ((y & 16) << 7) + ((off & 0x1C0) << 2)
            + (((((y & 8) >> 2) + (x >> 3)) & 3) << 6) + (off & 0x3F))


def untile(buf, w_units, h_units, bytes_per_unit, log_bpp, tiled=True):
    if not tiled:
        return np.frombuffer(buf, np.uint8)[: w_units * h_units * bytes_per_unit].reshape(h_units, w_units, bytes_per_unit)
    off = tiled_offsets(w_units, h_units, log_bpp)
    a = np.frombuffer(buf, np.uint8)
    idx = off[..., None] + np.arange(bytes_per_unit)[None, None, :]
    return a[idx]


def rgb565(v):
    r = ((v >> 11) & 31) * 255 // 31
    g = ((v >> 5) & 63) * 255 // 63
    b = (v & 31) * 255 // 31
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def decode_color(c0, c1, bits, dxt1_alpha=False):
    p0, p1 = rgb565(c0).astype(np.int32), rgb565(c1).astype(np.int32)
    pal = np.zeros(c0.shape + (4, 3), np.int32)
    pal[..., 0, :], pal[..., 1, :] = p0, p1
    four = (c0 > c1) | (not dxt1_alpha)
    pal[..., 2, :] = np.where(four[..., None], (2 * p0 + p1) // 3, (p0 + p1) // 2)
    pal[..., 3, :] = np.where(four[..., None], (p0 + 2 * p1) // 3, 0)
    sel = (bits[..., None] >> (2 * np.arange(16))) & 3
    return np.take_along_axis(pal, sel[..., None].repeat(3, -1), axis=-2)  # (...,16,3)


def decode_blocks(blocks, kind):
    """blocks: (H, W, bytes) little-endian DXT blocks -> (H*4, W*4, 4) RGBA."""
    h, w, _ = blocks.shape
    b = blocks.astype(np.uint32)
    if kind == "DXT1":
        cb = b[..., 0:8]
    else:
        cb = b[..., 8:16]
    c0 = cb[..., 0] | (cb[..., 1] << 8)
    c1 = cb[..., 2] | (cb[..., 3] << 8)
    bits = cb[..., 4] | (cb[..., 5] << 8) | (cb[..., 6] << 16) | (cb[..., 7] << 24)
    rgb = decode_color(c0, c1, bits, dxt1_alpha=(kind == "DXT1"))
    alpha = np.full((h, w, 16), 255, np.int32)
    if kind == "DXT3":
        a = b[..., 0:8]
        for i in range(16):
            nib = (a[..., i // 2] >> (4 * (i % 2))) & 15
            alpha[..., i] = nib * 17
    elif kind == "DXT5":
        a0, a1 = b[..., 0].astype(np.int32), b[..., 1].astype(np.int32)
        abits = np.zeros((h, w), np.uint64)
        for i in range(6):
            abits |= b[..., 2 + i].astype(np.uint64) << np.uint64(8 * i)
        tab = np.zeros((h, w, 8), np.int32)
        tab[..., 0], tab[..., 1] = a0, a1
        big = (a0 > a1)[..., None]
        for k in range(1, 7):
            tab[..., k + 1] = np.where(big[..., 0], ((7 - k) * a0 + k * a1) // 7, 0)
        for k in range(1, 5):
            tab[..., k + 1] = np.where(big[..., 0], tab[..., k + 1], ((5 - k) * a0 + k * a1) // 5)
        tab[..., 6] = np.where(big[..., 0], tab[..., 6], 0)
        tab[..., 7] = np.where(big[..., 0], tab[..., 7], 255)
        for i in range(16):
            sel = ((abits >> np.uint64(3 * i)) & np.uint64(7)).astype(np.int64)
            alpha[..., i] = np.take_along_axis(tab, sel[..., None], -1)[..., 0]
    elif kind == "DXT1":
        c = c0 <= c1
        for i in range(16):
            sel = (bits >> (2 * i)) & 3
            alpha[..., i] = np.where(c & (sel == 3), 0, 255)
    px = np.concatenate([rgb, alpha[..., None]], axis=-1).astype(np.uint8)  # (h,w,16,4)
    px = px.reshape(h, w, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(h * 4, w * 4, 4)
    return px


# ---- .xdc (compressed .xds, used for profile thumbnails) ---------------------
XDC_MAGIC = b"cxds"


def is_xdc(data):
    return data[:4] == XDC_MAGIC


def unpack_xdc(data):
    """.xdc -> the .xds bytes inside.

    Layout: 'cxds', u32 version (2), u32 uncompressed size, then chunks of
    [u32 compressed size][u32 uncompressed size][raw deflate]."""
    import zlib
    if not is_xdc(data) or struct.unpack(">I", data[4:8])[0] != 2:
        raise ValueError("not a version 2 .xdc file")
    total = struct.unpack(">I", data[8:12])[0]
    p, out = 12, bytearray()
    while p < len(data):
        clen, ulen = struct.unpack(">II", data[p:p + 8])
        p += 8
        raw = zlib.decompress(data[p:p + clen], -15)
        if len(raw) != ulen:
            raise ValueError("bad chunk length")
        out += raw
        p += clen
    if len(out) != total:
        raise ValueError("size does not match header")
    return bytes(out)


def pack_xdc(xds):
    """.xds bytes -> .xdc (one chunk, like the game's own thumbnails)."""
    import zlib
    if len(xds) > 0x1000000:
        raise ValueError("too large for an .xdc (16 MB limit in the game)")
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = co.compress(xds) + co.flush()
    return XDC_MAGIC + struct.pack(">IIII", 2, len(xds), len(comp), len(xds)) + comp


def decode(data):
    if is_xdc(data):
        data = unpack_xdc(data)
    hd = parse_header(data)
    fmt = FORMATS.get(hd["format"])
    if not fmt:
        raise ValueError("unsupported format 0x%02x" % hd["format"])
    kind, bpu, log = fmt
    body = swap(data[52:], hd["endian"])
    W, H = hd["width"], hd["height"]
    if kind == "8888":
        u = untile(body, W, H, 4, 2, hd["tiled"])
        bgra = u
        rgba = np.stack([bgra[..., 2], bgra[..., 1], bgra[..., 0], bgra[..., 3]], -1)  # bytes are B,G,R,A after the swap
        return rgba[:H, :W], hd
    bw, bh = (W + 3) // 4, (H + 3) // 4
    blocks = untile(body, bw, bh, bpu, log, hd["tiled"])
    return decode_blocks(blocks, kind)[:H, :W], hd


def noise_score(rgba):
    """Mean difference between neighbouring pixels (RGB). Pictures score low (about 1 to 30);
    random data scores 70 or more. Some profile thumbnails in saves are noise inside the file itself."""
    a = rgba[..., :3].astype(np.float32)
    return float(np.abs(np.diff(a, axis=1)).mean())


def looks_like_noise(rgba):
    return noise_score(rgba) > 45


def write_png(path, rgba):
    h, w, _ = rgba.shape
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    open(path, "wb").write(png)


def encode_8888(rgba, template):
    """RGBA array (H, W, 4) -> .xds bytes for an 8888 texture (format 0x06 or 0x32).

    `template` is the original .xds bytes: its 52-byte header is reused, so the
    new image must have the same width and height. Base level only (no mips)."""
    hd = parse_header(template)
    if FORMATS.get(hd["format"], ("",))[0] != "8888":
        raise ValueError("template is not an 8888 texture")
    H, W = hd["height"], hd["width"]
    if rgba.shape[:2] != (H, W):
        raise ValueError("image must be %d x %d" % (W, H))
    rgba = np.asarray(rgba, np.uint8)
    bgra = np.stack([rgba[..., 2], rgba[..., 1], rgba[..., 0], rgba[..., 3]], -1)
    size = len(template) - 52
    out = np.zeros(size, np.uint8)
    off = tiled_offsets(W, H, 2) if hd["tiled"] else (np.arange(H)[:, None] * W + np.arange(W)[None, :]) * 4
    idx = off[..., None] + np.arange(4)[None, None, :]
    out[idx] = bgra
    out = swap(out.tobytes(), hd["endian"])  # the swaps are their own inverse
    return template[:52] + out.tobytes()


# ---- DXT5 encoding ---------------------------------------------------------
def mip_layout(W, H, block_bytes=16):
    """Levels stored as whole 32x32-block tiles; levels with a side <= 16 px share one tail tile.
    Returns (levels, tail_offset); levels = [(offset, w, h, blocks_w_aligned, blocks_h_aligned)]."""
    levels, off, n = [], 0, 0
    while True:
        w, h = max(1, W >> n), max(1, H >> n)
        if min(w, h) <= 16:
            break
        bw = ((w + 3) // 4 + 31) & ~31
        bh = ((h + 3) // 4 + 31) & ~31
        levels.append((off, w, h, bw, bh))
        off += bw * bh * block_bytes
        n += 1
    return levels, off


def _quantize565(c):
    r = np.clip(np.rint(c[..., 0] * 31 / 255), 0, 31).astype(np.int32)
    g = np.clip(np.rint(c[..., 1] * 63 / 255), 0, 63).astype(np.int32)
    b = np.clip(np.rint(c[..., 2] * 31 / 255), 0, 31).astype(np.int32)
    return (r << 11) | (g << 5) | b


def compress_dxt5(rgba):
    """RGBA (H, W, 4) uint8 -> blocks (H/4, W/4, 16) uint8, little-endian DXT5. Simple min/max range fit."""
    h, w, _ = rgba.shape
    ph, pw = (h + 3) // 4 * 4, (w + 3) // 4 * 4
    if (ph, pw) != (h, w):
        rgba = np.pad(rgba, ((0, ph - h), (0, pw - w), (0, 0)), mode="edge")
    bh, bw = ph // 4, pw // 4
    px = rgba.reshape(bh, 4, bw, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh, bw, 16, 4).astype(np.float32)
    rgb, a = px[..., :3], px[..., 3]
    lo, hi = rgb.min(axis=2), rgb.max(axis=2)
    inset = (hi - lo) / 16.0
    q0 = _quantize565(hi - inset)   # c0 (larger)
    q1 = _quantize565(lo + inset)   # c1
    c0, c1 = np.maximum(q0, q1), np.minimum(q0, q1)
    p0, p1 = rgb565(c0).astype(np.float32), rgb565(c1).astype(np.float32)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], axis=2)         # (bh,bw,4,3)
    dist = ((rgb[:, :, :, None, :] - pal[:, :, None, :, :]) ** 2).sum(-1)           # (bh,bw,16,4)
    idx = dist.argmin(axis=-1).astype(np.uint32)
    cbits = np.zeros((bh, bw), np.uint32)
    for i in range(16):
        cbits |= idx[..., i] << np.uint32(2 * i)
    a0, a1 = a.max(axis=2), a.min(axis=2)       # a0 >= a1: 8-value mode when a0 > a1
    tab = np.stack([a0 + (a1 - a0) * k / 7.0 for k in range(8)], axis=2)           # a0 .. a1 in 7 steps
    ad = np.abs(a[:, :, :, None] - tab[:, :, None, :])
    aidx = ad.argmin(axis=-1).astype(np.uint64)
    abits = np.zeros((bh, bw), np.uint64)
    for i in range(16):
        abits |= aidx[..., i] << np.uint64(3 * i)
    out = np.zeros((bh, bw, 16), np.uint8)
    out[..., 0], out[..., 1] = a0.astype(np.uint8), a1.astype(np.uint8)
    for i in range(6):
        out[..., 2 + i] = ((abits >> np.uint64(8 * i)) & np.uint64(255)).astype(np.uint8)
    out[..., 8], out[..., 9] = (c0 & 255).astype(np.uint8), (c0 >> 8).astype(np.uint8)
    out[..., 10], out[..., 11] = (c1 & 255).astype(np.uint8), (c1 >> 8).astype(np.uint8)
    for i in range(4):
        out[..., 12 + i] = ((cbits >> np.uint32(8 * i)) & 255).astype(np.uint8)
    return out


def _tile_level(blocks, bw_al, bh_al):
    bh, bw, nbytes = blocks.shape
    buf = np.zeros(bw_al * bh_al * nbytes, np.uint8)
    off = tiled_offsets(bw, bh, 4)
    buf[off[..., None] + np.arange(nbytes)[None, None, :]] = blocks
    return buf


def encode_dxt5(rgba, template, mips=True):
    """RGBA (H, W, 4) -> .xds bytes for a DXT5 (0x35) texture, reusing the template's header.
    Base level and every mip down to 32 px are recompressed (box-filtered); the small tail tile
    (levels of 16 px and below) is copied unchanged from the template."""
    hd = parse_header(template)
    if hd["format"] != 0x35:
        raise ValueError("template is not a DXT5 (0x35) texture")
    W, H = hd["width"], hd["height"]
    if rgba.shape[:2] != (H, W):
        raise ValueError("image must be %d x %d" % (W, H))
    levels, tail = mip_layout(W, H)
    body = swap(template[52:], hd["endian"]).copy()   # start from the original, replace levels
    cur = np.asarray(rgba, np.uint8)
    for i, (off, w, h, bw_al, bh_al) in enumerate(levels):
        if i > 0 and not mips:
            break
        if i > 0:
            f = cur.astype(np.float32)
            f = f[: (f.shape[0] // 2) * 2, : (f.shape[1] // 2) * 2]
            f = (f[0::2, 0::2] + f[1::2, 0::2] + f[0::2, 1::2] + f[1::2, 1::2]) / 4.0
            cur = np.rint(f).astype(np.uint8)
        blocks = compress_dxt5(cur)
        body[off: off + bw_al * bh_al * 16] = _tile_level(blocks, bw_al, bh_al)
    out = swap(body.tobytes(), hd["endian"])
    return template[:52] + out.tobytes()


def read_png(path):
    from PIL import Image  # only needed for PNG input
    return np.asarray(Image.open(path).convert("RGBA"))


def describe_dict(data):
    """Facts about a .xds/.xdc as a dict: width, height, format, tiled, xdc."""
    packed = is_xdc(data)
    if packed:
        data = unpack_xdc(data)
    hd = parse_header(data)
    fmt = FORMATS.get(hd["format"])
    return {"width": hd["width"], "height": hd["height"],
            "format": fmt[0] if fmt else "unsupported 0x%02x" % hd["format"],
            "tiled": hd["tiled"], "xdc": packed, "supported": fmt is not None}


def describe(data):
    """One-line description of a .xds/.xdc: size, format, tiling."""
    d = describe_dict(data)
    return "%dx%d %s%s%s" % (d["width"], d["height"], d["format"], " tiled" if d["tiled"] else " linear",
                             " (.xdc thumbnail)" if d["xdc"] else "")


def batch_convert(src, dst=None):
    """Convert every .xds/.xdc under folder `src` to PNG (same relative layout under `dst`,
    default: next to each source file). Returns (converted, skipped) where skipped is [(path, reason)]."""
    import os
    done, skipped = 0, []
    for root, _dirs, files in os.walk(src):
        for fn in sorted(files):
            if not fn.lower().endswith((".xds", ".xdc")):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(root, src)
            outdir = root if dst is None else os.path.normpath(os.path.join(dst, rel))
            os.makedirs(outdir, exist_ok=True)
            try:
                img, _ = decode(open(path, "rb").read())
                write_png(os.path.join(outdir, fn.rsplit(".", 1)[0] + ".png"), img)
                done += 1
            except Exception as exc:  # one damaged or unsupported file must not stop the run
                skipped.append((path, str(exc)))
    return done, skipped


# ---- compare two pictures ------------------------------------------------------
def load_image(path):
    """RGBA array from a .xds/.xdc (decoded) or an ordinary image file such as a PNG (needs Pillow)."""
    if path.lower().endswith((".xds", ".xdc")):
        return decode(open(path, "rb").read())[0]
    return read_png(path)


def compare_images(a, b):
    """How different two RGBA arrays are. Raises ValueError when their sizes differ."""
    if a.shape != b.shape:
        raise ValueError("sizes differ: %dx%d vs %dx%d" % (a.shape[1], a.shape[0], b.shape[1], b.shape[0]))
    d = np.abs(a.astype(np.int16) - b.astype(np.int16))
    mse = float((d.astype(np.float64) ** 2).mean())
    return {"identical": mse == 0, "max_diff": int(d.max()), "mean_diff": float(d.mean()),
            "psnr_db": float("inf") if mse == 0 else float(10 * np.log10(255.0 ** 2 / mse)),
            "pixels_different": int((d.max(axis=-1) > 0).sum()), "pixels": int(a.shape[0] * a.shape[1])}


# ---- contact sheet ---------------------------------------------------------------
def thumbnail(rgba, size):
    """Shrink an RGBA array to fit in size x size (keeps the proportions). Needs Pillow."""
    from PIL import Image
    im = Image.fromarray(np.ascontiguousarray(rgba))
    im.thumbnail((size, size))
    return np.asarray(im.convert("RGBA"))


def contact_sheet(items, cols=6, size=128, label=True):
    """items: [(name, rgba thumbnail)] -> one RGBA array: a grid of the pictures with their file names. Needs Pillow."""
    from PIL import Image, ImageDraw
    if not items:
        raise ValueError("nothing to show")
    cols = max(1, min(cols, len(items)))
    rows = (len(items) + cols - 1) // cols
    pad, lab = 8, (14 if label else 0)
    sheet = Image.new("RGBA", (cols * (size + pad) + pad, rows * (size + pad + lab) + pad), (32, 32, 36, 255))
    draw = ImageDraw.Draw(sheet)
    for i, (name, rgba) in enumerate(items):
        im = Image.fromarray(np.ascontiguousarray(rgba))
        x, y = pad + (i % cols) * (size + pad), pad + (i // cols) * (size + pad + lab)
        sheet.paste(im, (x + (size - im.width) // 2, y + (size - im.height) // 2), im)
        if label:
            draw.text((x, y + size + 1), name[: max(4, size // 6)], fill=(205, 205, 210, 255))
    return np.asarray(sheet)


def build_contact_sheet(folder, cols=6, size=128, recursive=True):
    """Decode every .xds/.xdc in `folder` and build a contact sheet. Returns (rgba array, count, skipped)."""
    import os
    paths = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        paths += [os.path.join(root, f) for f in sorted(files) if f.lower().endswith((".xds", ".xdc"))]
        if not recursive:
            break
    items, skipped = [], []
    for path in paths:
        try:
            img, _ = decode(open(path, "rb").read())
            items.append((os.path.splitext(os.path.basename(path))[0], thumbnail(img, size)))
        except Exception as exc:
            skipped.append((path, str(exc)))
    return (contact_sheet(items, cols, size) if items else None), len(items), skipped


def main(argv=None):
    """Command line. Returns the exit code (0 ok, 1 differences or skipped files, 2 error)."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (['--version'], ['-V']):
        print('forza-xds-tool', __version__)
        return 0
    try:
        if args and args[0] == "info" and len(args) >= 2:
            files, as_json = [a for a in args[1:] if a != "--json"], "--json" in args[1:]
            rows, failed = [], False
            for f in files:
                try:
                    rows.append((f, describe_dict(open(f, "rb").read())))
                except Exception as exc:
                    failed = True
                    rows.append((f, {"error": str(exc)}))
            if as_json:
                import json
                print(json.dumps([{"file": f, **d} for f, d in rows], indent=2))
            else:
                for f, d in rows:
                    print("%s: %s" % (f, d["error"] if "error" in d else describe(open(f, "rb").read())))
            return 1 if failed else 0
        if args and args[0] == "batch" and len(args) in (2, 3):
            n, bad = batch_convert(args[1], args[2] if len(args) == 3 else None)
            print("converted %d file(s)" % n)
            for path, why in bad:
                print("skipped %s: %s" % (path, why))
            return 1 if bad else 0
        if args and args[0] == "compare" and len(args) >= 3:
            rest = args[3:]
            floor = float(rest[rest.index("--psnr-min") + 1]) if "--psnr-min" in rest else None
            r = compare_images(load_image(args[1]), load_image(args[2]))
            print("identical" if r["identical"] else
                  "different: %d of %d pixels, max difference %d, mean %.3f, PSNR %.2f dB"
                  % (r["pixels_different"], r["pixels"], r["max_diff"], r["mean_diff"], r["psnr_db"]))
            return 0 if r["identical"] or (floor is not None and r["psnr_db"] >= floor) else 1
        if args and args[0] == "contact" and len(args) >= 3:
            def opt(name, default):
                return int(args[args.index(name) + 1]) if name in args else default
            sheet, n, bad = build_contact_sheet(args[1], opt("--cols", 6), opt("--size", 128), "--flat" not in args)
            for path, why in bad:
                print("skipped %s: %s" % (path, why), file=sys.stderr)
            if sheet is None:
                print("no readable .xds/.xdc files in %s" % args[1], file=sys.stderr)
                return 2
            write_png(args[2], sheet)
            print("wrote %s: %d texture(s)%s" % (args[2], n, ", %d skipped" % len(bad) if bad else ""))
            return 1 if bad else 0
        if len(args) >= 4 and args[0] == "encode":
            # python xds_tool.py encode new.png original.xds|xdc out.xds|xdc
            raw = open(args[2], "rb").read()
            tpl = unpack_xdc(raw) if is_xdc(raw) else raw
            enc = encode_dxt5 if parse_header(tpl)["format"] == 0x35 else encode_8888
            data = enc(read_png(args[1]), tpl)
            if args[3].lower().endswith(".xdc"):
                data = pack_xdc(data)
            open(args[3], "wb").write(data)
            print("wrote", args[3], len(data), "bytes")
        elif len(args) == 2 and args[0].lower().endswith(".xdc") and args[1].lower().endswith(".xds"):
            data = unpack_xdc(open(args[0], "rb").read())
            open(args[1], "wb").write(data)
            print(args[0], "->", args[1], len(data), "bytes")
        elif len(args) == 2 and args[0].lower().endswith(".xds") and args[1].lower().endswith(".xdc"):
            data = pack_xdc(open(args[0], "rb").read())
            open(args[1], "wb").write(data)
            print(args[0], "->", args[1], len(data), "bytes")
        elif args:
            src = args[0]
            dst = args[1] if len(args) > 1 else src.rsplit(".", 1)[0] + ".png"
            img, hd = decode(open(src, "rb").read())
            write_png(dst, img)
            print(src, "->", dst, img.shape, "format 0x%02x" % hd["format"])
        else:
            print(__doc__)
        return 0
    except (OSError, ValueError, KeyError, struct.error, zlib.error, ImportError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
