from pathlib import Path

import pytest
from PIL import Image

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from pixel_assert import assert_effect, diff_stats  # noqa: E402


def _img(path: Path, color=(100, 100, 100), size=(64, 64)) -> Path:
    Image.new("RGB", size, color).save(path)
    return path


def test_identical_images_have_zero_diff(tmp_path):
    a = _img(tmp_path / "a.png")
    b = _img(tmp_path / "b.png")
    assert diff_stats(a, b)["max"] == 0
    with pytest.raises(AssertionError, match="NO measurable effect"):
        assert_effect(a, b)


def test_one_pixel_change_is_measurable(tmp_path):
    a = _img(tmp_path / "a.png")
    b = _img(tmp_path / "b.png")
    im = Image.open(b)
    im.putpixel((10, 10), (255, 255, 255))
    im.save(b)
    assert diff_stats(a, b)["max"] == 155
    # mean over 4096 px is tiny, so the default threshold correctly rejects it
    with pytest.raises(AssertionError):
        assert_effect(a, b)
    s = assert_effect(a, b, min_mean=0.001)
    assert s["max"] == 155


def test_solid_recolor_passes(tmp_path):
    a = _img(tmp_path / "a.png", (80, 80, 80))
    b = _img(tmp_path / "b.png", (120, 120, 80))
    s = assert_effect(a, b)
    assert s["mean"] > 30


def test_size_mismatch_is_resized_not_crashed(tmp_path):
    a = _img(tmp_path / "a.png", size=(64, 64))
    b = _img(tmp_path / "b.png", size=(32, 32))
    assert diff_stats(a, b)["size"] == (64, 64)
