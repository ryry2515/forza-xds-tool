"""Round-trip tests that need no game files: textures are built in memory."""
import os
import struct
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import xds_tool as x  # noqa: E402


def make_header(width, height, fmt, tiled=True, endian=2):
    """A 52-byte .xds header: 13 big-endian words, the texture fields live in words 7, 8 and 9."""
    w = [0] * 13
    w[7] = (int(tiled) << 31) | (((width + 31) // 32) << 22)
    w[8] = (endian << 6) | fmt
    w[9] = (width - 1) | ((height - 1) << 13)
    return struct.pack(">13I", *w)


def test_parse_header_reads_size_and_format():
    hd = x.parse_header(make_header(64, 32, 0x35))
    assert (hd["width"], hd["height"], hd["format"]) == (64, 32, 0x35)
    assert hd["tiled"] is True


def test_swap_is_its_own_inverse():
    raw = bytes(range(64))
    for mode in (1, 2, 3):
        assert x.swap(x.swap(raw, mode).tobytes(), mode).tobytes() == raw


@pytest.mark.parametrize("tiled", [True, False])
def test_8888_round_trip_is_lossless(tiled):
    w, h = 64, 32
    template = make_header(w, h, 0x06, tiled=tiled) + bytes(w * h * 4)
    rng = np.random.default_rng(1)
    img = rng.integers(0, 256, (h, w, 4), dtype=np.uint8)
    encoded = x.encode_8888(img, template)
    assert len(encoded) == len(template)
    decoded, hd = x.decode(encoded)
    assert np.array_equal(decoded, img)
    assert (hd["width"], hd["height"]) == (w, h)


def test_8888_rejects_wrong_size():
    template = make_header(64, 32, 0x06) + bytes(64 * 32 * 4)
    with pytest.raises(ValueError):
        x.encode_8888(np.zeros((16, 16, 4), np.uint8), template)


def test_dxt5_round_trip_is_close():
    w = h = 128
    levels, tail = x.mip_layout(w, h)
    size = max(off + bw * bh * 16 for off, _, _, bw, bh in levels)
    template = make_header(w, h, 0x35) + bytes(size + 4096)
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.stack([xx * 2, yy * 2, (xx + yy), np.full_like(xx, 255)], -1).astype(np.uint8)
    encoded = x.encode_dxt5(img, template)
    decoded, _ = x.decode(encoded)
    err = np.abs(decoded.astype(int) - img.astype(int)).mean()
    assert err < 6          # smooth gradient: block compression should stay close


def test_dxt5_rejects_other_templates():
    template = make_header(32, 32, 0x06) + bytes(32 * 32 * 4)
    with pytest.raises(ValueError):
        x.encode_dxt5(np.zeros((32, 32, 4), np.uint8), template)


def test_xdc_pack_unpack_round_trip():
    xds = make_header(32, 32, 0x06) + os.urandom(32 * 32 * 4)
    packed = x.pack_xdc(xds)
    assert x.is_xdc(packed)
    assert x.unpack_xdc(packed) == xds


def test_unpack_xdc_rejects_garbage():
    with pytest.raises(ValueError):
        x.unpack_xdc(b"not an xdc file")


def test_decode_reads_xdc_directly():
    w = h = 32
    template = make_header(w, h, 0x06) + bytes(w * h * 4)
    img = np.full((h, w, 4), 200, np.uint8)
    xdc = x.pack_xdc(x.encode_8888(img, template))
    decoded, _ = x.decode(xdc)
    assert np.array_equal(decoded, img)


def test_noise_detection():
    flat = np.full((32, 32, 4), 100, np.uint8)
    noise = np.random.default_rng(2).integers(0, 256, (32, 32, 4), dtype=np.uint8)
    assert not x.looks_like_noise(flat)
    assert x.looks_like_noise(noise)


def test_describe():
    xds = make_header(64, 32, 0x35) + bytes(100)
    assert x.describe(xds) == "64x32 DXT5 tiled"
    assert x.describe(x.pack_xdc(make_header(32, 32, 0x06) + bytes(32 * 32 * 4))) == "32x32 8888 tiled (.xdc thumbnail)"


def test_batch_convert_walks_folders_and_skips_bad_files(tmp_path):
    src, dst = tmp_path / "in", tmp_path / "out"
    (src / "sub").mkdir(parents=True)
    good = make_header(32, 32, 0x06) + bytes(32 * 32 * 4)
    (src / "a.xds").write_bytes(good)
    (src / "sub" / "b.xdc").write_bytes(x.pack_xdc(good))
    (src / "broken.xds").write_bytes(b"\x00" * 10)
    (src / "notes.txt").write_text("ignore me")
    done, skipped = x.batch_convert(str(src), str(dst))
    assert done == 2
    assert [os.path.basename(p) for p, _ in skipped] == ["broken.xds"]
    assert (dst / "a.png").exists() and (dst / "sub" / "b.png").exists()
    assert (dst / "a.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_batch_convert_in_place(tmp_path):
    (tmp_path / "t.xds").write_bytes(make_header(32, 32, 0x06) + bytes(32 * 32 * 4))
    assert x.batch_convert(str(tmp_path))[0] == 1
    assert (tmp_path / "t.png").exists()
