import pytest

from convertr.registry import converter, ext_of, route, targets_for


def test_ext_of_aliases_and_case():
    assert ext_of("A.JPG") == "jpg" and ext_of("b.jpeg") == "jpg"
    assert ext_of("c.TIF") == "tiff" and ext_of("d.htm") == "html"
    assert ext_of("e.tar.gz") == "tar.gz" and ext_of("f.TGZ") == "tar.gz"
    assert ext_of("g.tar.xz") == "tar.xz" and ext_of("noext") == ""
    assert ext_of("notes.markdown") == "md"


def test_register_and_lookup(clean_registry):
    @converter(["aaa", "bbb"], ["aaa", "bbb", "ccc"], lane="cpu")
    def fn(srcs, dst, opts):
        return []

    assert route("aaa", "ccc").fn is fn and route("aaa", "aaa") is None
    assert targets_for("aaa") == ["bbb", "ccc"]


def test_duplicate_pair_rejected(clean_registry):
    converter(["x"], ["y"], lane="cpu")(lambda s, d, o: [])
    with pytest.raises(ValueError):
        converter(["x"], ["y"], lane="cpu")(lambda s, d, o: [])


def test_finalizers_per_lane(clean_registry):
    clean_registry.register_finalizer("office", print)
    assert clean_registry.finalizers("office") == [print] and clean_registry.finalizers("cpu") == []


def test_variant_target_writes_its_real_extension(clean_registry):
    converter(["pdf"], ["docx-clean"], lane="docling", out="docx")(lambda s, d, o: [])
    assert route("pdf", "docx-clean").out == "docx"
