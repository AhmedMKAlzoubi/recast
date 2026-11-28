import pytest
from PIL import Image


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_ico_has_all_sizes(tmp_path, qapp):
    from recast.ui.logo import write_ico

    write_ico(tmp_path / "r.ico")
    ico = Image.open(tmp_path / "r.ico")
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= set(ico.info["sizes"])
    ico.size = (256, 256)
    r, g, b, *_ = ico.convert("RGBA").getpixel((128, 128))
    assert abs(r - 0xF3) <= 3 and abs(g - 0xEF) <= 3 and abs(b - 0xE7) <= 3  # paper centre


def test_small_sizes_fill_every_petal():
    from recast.ui.logo import svg

    assert svg(16, filled=True).count('fill="#2D4A77"') == 6 and svg(128).count('fill="#2D4A77"') == 1
