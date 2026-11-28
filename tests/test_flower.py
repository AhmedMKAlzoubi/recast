from math import cos, radians, sin

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def flower(keys, chosen, mode="petals"):
    from recast.ui.flower import Flower

    f = Flower()
    f.resize(460, 460)
    f.set_petals([(k, k.upper()) for k in keys], chosen)
    f.set_mode(mode)
    return f


@pytest.mark.parametrize("n", [1, 3, 11])
def test_every_petal_is_hit_at_its_middle(qapp, n):
    from PySide6.QtCore import QPointF

    from recast.ui.flower import petal_angles

    f = flower([f"k{i}" for i in range(n)], "k0")
    for i, a in enumerate(petal_angles(n)):
        p = QPointF(230 + 162 * cos(radians(a)), 230 + 162 * sin(radians(a)))
        assert f.petal_at(p) == f"k{i}"


def test_thirteen_targets_show_twelve_with_more(qapp):
    f = flower([f"k{i}" for i in range(13)], "k0")
    assert len(f.visible_keys()) == 12 and f.visible_keys()[-1] == "more"


def test_more_petal_emits_more_clicked(qapp):
    from PySide6.QtCore import QPointF

    from recast.ui.flower import petal_angles

    f = flower([f"k{i}" for i in range(13)], "k0")
    got, picked = [], []
    f.more_clicked.connect(lambda: got.append(1))
    f.petal_clicked.connect(picked.append)
    a = petal_angles(12)[-1]
    f.click(QPointF(230 + 162 * cos(radians(a)), 230 + 162 * sin(radians(a))))
    assert got == [1] and picked == []


def test_gap_between_petals_is_outside_shape(qapp):
    from PySide6.QtCore import QPointF

    f = flower(["a", "b", "c"], "a")
    assert f.in_shape(QPointF(230, 230)) and not f.in_shape(QPointF(230 + 200, 230 - 30))


def test_arrow_key_moves_choice(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    f = flower(["a", "b"], "a")
    got = []
    f.petal_clicked.connect(got.append)
    QTest.keyClick(f, Qt.Key.Key_Right)
    assert got == ["b"] and "B, 2 of 2" in f.accessibleName()


def test_single_mode_keeps_only_chosen(qapp):
    f = flower(["a", "b", "c"], "b", mode="single")
    assert f.visible_keys() == ["b"]


def test_buds_and_none_show_no_petals(qapp):
    assert flower(["a", "b"], "a", mode="buds").visible_keys() == []
    assert flower(["a", "b"], "a", mode="none").visible_keys() == []
