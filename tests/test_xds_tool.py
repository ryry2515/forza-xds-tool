"""Round-trip tests that need no game files: textures are built in memory."""
import json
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


# ---- DXT1 / DXT3: hand-built blocks (the README used to call these untested) ------------------
def dxt1_block(c0, c1, bits):
    return struct.pack("<HHI", c0, c1, bits)


def test_dxt1_four_colour_blocks_decode_to_the_expected_pixels():
    w = h = 8                                                   # 2 x 2 blocks, linear, no byte swap
    blocks = [dxt1_block(0xF800, 0x001F, 0),                    # red / blue, every pixel index 0 -> red
              dxt1_block(0xF800, 0x001F, 0x55555555),           # every pixel index 1 -> blue
              dxt1_block(0x07E0, 0x0000, 0),                    # green
              dxt1_block(0xF800, 0x001F, 0xAAAAAAAA)]           # every pixel index 2 -> (2*red+blue)/3
    data = make_header(w, h, 0x12, tiled=False, endian=0) + b"".join(blocks)
    img, hd = x.decode(data)
    assert img.shape == (8, 8, 4) and hd["format"] == 0x12
    assert tuple(img[0, 0]) == (255, 0, 0, 255)
    assert tuple(img[0, 7]) == (0, 0, 255, 255)
    assert tuple(img[7, 0]) == (0, 255, 0, 255)
    assert tuple(img[7, 7]) == (170, 0, 85, 255)                # (2*255 + 0) // 3, 0, (0 + 255) // 3


def test_dxt1_three_colour_mode_has_transparent_pixels():
    # c0 <= c1 selects the 3-colour mode: index 2 is the midpoint, index 3 is transparent black
    mid = dxt1_block(0x0000, 0xF800, 0xAAAAAAAA)               # index 2 everywhere -> (0 + 255) // 2
    clear = dxt1_block(0x0000, 0xF800, 0xFFFFFFFF)             # index 3 everywhere -> transparent
    data = make_header(8, 4, 0x12, tiled=False, endian=0) + mid + clear
    img, _ = x.decode(data)
    assert tuple(img[0, 0]) == (127, 0, 0, 255)
    assert img[0, 4, 3] == 0 and tuple(img[0, 4, :3]) == (0, 0, 0)


def test_dxt3_explicit_alpha_nibbles():
    alpha = bytes([0xF0, 0x84]) + bytes([0xFF] * 6)             # pixels 0..3: 0, 255, 68, 136; rest 255
    colour = dxt1_block(0xF800, 0x001F, 0)                      # solid red
    data = make_header(4, 4, 0x13, tiled=False, endian=0) + alpha + colour
    img, hd = x.decode(data)
    assert hd["format"] == 0x13
    assert list(img[0, :, 3]) == [0, 255, 68, 136]
    assert (img[1:, :, 3] == 255).all()
    assert (img[..., :3] == (255, 0, 0)).all()


# ---- compare ------------------------------------------------------------------------------------
def test_compare_identical_and_uniform_difference():
    a = np.full((8, 8, 4), 100, np.uint8)
    assert x.compare_images(a, a.copy())["identical"] is True
    r = x.compare_images(a, a + 1)
    assert not r["identical"] and r["max_diff"] == 1 and r["pixels_different"] == 64
    assert r["psnr_db"] == pytest.approx(48.13, abs=0.01)         # 10 * log10(255^2 / 1)


def test_compare_rejects_different_sizes():
    with pytest.raises(ValueError):
        x.compare_images(np.zeros((8, 8, 4), np.uint8), np.zeros((8, 4, 4), np.uint8))


def write_8888(path, w, h, value):
    template = make_header(w, h, 0x06) + bytes(w * h * 4)
    path.write_bytes(x.encode_8888(np.full((h, w, 4), value, np.uint8), template))
    return str(path)


def test_cli_compare_exit_codes(tmp_path, capsys):
    a, b = write_8888(tmp_path / "a.xds", 32, 32, 100), write_8888(tmp_path / "b.xds", 32, 32, 101)
    assert x.main(["compare", a, a]) == 0 and "identical" in capsys.readouterr().out
    assert x.main(["compare", a, b]) == 1 and "PSNR" in capsys.readouterr().out
    assert x.main(["compare", a, b, "--psnr-min", "40"]) == 0        # about 48 dB: good enough
    assert x.main(["compare", a, b, "--psnr-min", "60"]) == 1
    assert x.main(["compare", a, write_8888(tmp_path / "c.xds", 64, 32, 100)]) == 2   # sizes differ


# ---- info --json ----------------------------------------------------------------------------------
def test_cli_info_multiple_files_and_json(tmp_path, capsys):
    a = write_8888(tmp_path / "a.xds", 32, 32, 1)
    bad = tmp_path / "bad.xds"
    bad.write_bytes(b"\x00" * 4)
    assert x.main(["info", a]) == 0
    assert "32x32 8888 tiled" in capsys.readouterr().out
    assert x.main(["info", a, str(bad), "--json"]) == 1                # one unreadable file: exit 1
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["width"] == 32 and rows[0]["format"] == "8888" and rows[0]["xdc"] is False
    assert "error" in rows[1]


# ---- contact sheet (needs Pillow) -----------------------------------------------------------------
def test_thumbnail_and_contact_sheet_shapes():
    pytest.importorskip("PIL")
    big = np.full((32, 64, 4), 200, np.uint8)
    t = x.thumbnail(big, 16)
    assert t.shape == (8, 16, 4)                                       # proportions kept
    sheet = x.contact_sheet([("a", t), ("b", t), ("c", t)], cols=2, size=16)
    assert sheet.shape == (2 * (16 + 8 + 14) + 8, 2 * (16 + 8) + 8, 4)
    assert (sheet[..., :3] != 32).any()                                # something was drawn on the background
    with pytest.raises(ValueError):
        x.contact_sheet([])


def test_cli_contact_builds_a_png_and_reports_skipped(tmp_path, capsys):
    pytest.importorskip("PIL")
    (tmp_path / "tex" / "sub").mkdir(parents=True)
    write_8888(tmp_path / "tex" / "one.xds", 32, 32, 90)
    write_8888(tmp_path / "tex" / "sub" / "two.xds", 64, 32, 160)
    (tmp_path / "tex" / "broken.xds").write_bytes(b"\x00" * 8)
    out = tmp_path / "sheet.png"
    assert x.main(["contact", str(tmp_path / "tex"), str(out), "--cols", "2", "--size", "32"]) == 1   # 1 = something skipped
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    cap = capsys.readouterr()
    assert "2 texture(s), 1 skipped" in cap.out and "broken.xds" in cap.err
    empty = tmp_path / "empty"
    empty.mkdir()
    assert x.main(["contact", str(empty), str(tmp_path / "none.png")]) == 2


def test_main_with_no_arguments_prints_usage_and_bad_file_is_an_error(tmp_path, capsys):
    assert x.main([]) == 0 and "Usage" in capsys.readouterr().out
    assert x.main([str(tmp_path / "missing.xds")]) == 2
