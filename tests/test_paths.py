import pytest

from recast.registry import Options, converter


@pytest.fixture
def routes(clean_registry):
    noop = lambda s, d, o: []  # noqa: E731
    converter(["txt", "log"], ["out"], lane="cpu")(noop)
    converter(["png"], ["pdf"], lane="cpu")(noop)
    return clean_registry


def plan(inputs, targets, **opts):
    from recast.paths import plan_jobs

    return plan_jobs(inputs, targets, Options(**opts))


def test_single_file_output_next_to_original(tmp_path, routes):
    (tmp_path / "a.txt").write_text("x")
    p = plan([tmp_path / "a.txt"], {"txt": "out"})
    assert [j.dst for j in p.jobs] == [tmp_path / "a.out"]
    assert p.jobs[0].out_root == tmp_path and p.jobs[0].sources == (tmp_path / "a.txt",)


def test_folder_mirrors_into_converted(tmp_path, routes):
    (tmp_path / "proj" / "sub").mkdir(parents=True)
    (tmp_path / "proj" / "sub" / "b.txt").write_text("x")
    p = plan([tmp_path / "proj"], {"txt": "out"})
    assert [j.dst for j in p.jobs] == [tmp_path / "proj_converted" / "sub" / "b.out"]
    assert p.jobs[0].out_root == tmp_path / "proj_converted"


def test_skips_lock_files_dotfiles_temp_and_previous_output(tmp_path, routes):
    from recast.paths import scan

    proj = tmp_path / "proj"
    (proj / "proj_converted").mkdir(parents=True)
    for name in ["~$a.txt", ".hidden.txt", "~recast-1234abcd-c.txt", "proj_converted/x.txt", "real.txt"]:
        (proj / name).write_text("x")
    assert scan([proj]) == {"txt": [proj / "real.txt"]}
    assert [j.sources[0].name for j in plan([proj], {"txt": "out"}).jobs] == ["real.txt"]


def test_collisions_within_batch_and_on_disk(tmp_path, routes):
    for name in ["report.out", "report.txt", "report.log"]:
        (tmp_path / name).write_text("x")
    p = plan([tmp_path / "report.txt", tmp_path / "report.log"], {"txt": "out", "log": "out"})
    assert sorted(j.dst.name for j in p.jobs) == ["report (1).out", "report (2).out"]


def test_unroutable_files_are_skipped(tmp_path, routes):
    (tmp_path / "z.xyz").write_text("x")
    (tmp_path / "a.txt").write_text("x")
    p = plan([tmp_path / "z.xyz", tmp_path / "a.txt"], {"xyz": "out"})
    assert p.jobs == [] and sorted(f.name for f in p.skipped) == ["a.txt", "z.xyz"]


def test_same_extension_target_is_skipped(tmp_path, routes):
    (tmp_path / "a.txt").write_text("x")
    p = plan([tmp_path / "a.txt"], {"txt": "txt"})
    assert p.jobs == [] and p.skipped == [tmp_path / "a.txt"]


def test_combine_images_one_pdf_natural_order(tmp_path, routes):
    scans = tmp_path / "scans"
    scans.mkdir()
    for name in ["img10.png", "img2.png"]:
        (scans / name).write_bytes(b"x")
    p = plan([scans], {"png": "pdf"}, combine_images=True)
    assert len(p.jobs) == 1
    assert [s.name for s in p.jobs[0].sources] == ["img2.png", "img10.png"]
    assert p.jobs[0].dst == tmp_path / "scans_converted" / "scans.pdf"


def test_unicode_and_spaces_preserved(tmp_path, routes):
    src = tmp_path / "تقرير المشروع 1.txt"
    src.write_text("x", encoding="utf-8")
    assert plan([src], {"txt": "out"}).jobs[0].dst.name == "تقرير المشروع 1.out"


def test_unique_path_reserves(tmp_path):
    from recast.paths import unique_path

    taken: set = set()
    a = unique_path(tmp_path / "x.pdf", taken)
    b = unique_path(tmp_path / "x.pdf", taken)
    assert (a.name, b.name) == ("x.pdf", "x (1).pdf")


def test_tgz_and_upper_tar_gz_output_names(tmp_path, clean_registry):
    converter(["tar.gz"], ["zip"], lane="cpu")(lambda s, d, o: [])
    for name in ["backup.tgz", "a.tgz", "Logs.TAR.GZ"]:
        (tmp_path / name).write_bytes(b"x")
    p = plan([tmp_path], {"tar.gz": "zip"})
    assert sorted(j.dst.name for j in p.jobs) == ["Logs.zip", "a.zip", "backup.zip"]


def test_variant_target_file_gets_real_extension(tmp_path, clean_registry):
    converter(["pdf"], ["docx-clean"], lane="docling", out="docx")(lambda s, d, o: [])
    (tmp_path / "ds.pdf").write_bytes(b"x")
    assert [j.dst.name for j in plan([tmp_path / "ds.pdf"], {"pdf": "docx-clean"}).jobs] == ["ds.docx"]


def test_save_to_a_chosen_folder(tmp_path, routes):
    from recast.paths import plan_jobs

    (tmp_path / "in" / "proj" / "sub").mkdir(parents=True)
    (tmp_path / "in" / "a.txt").write_text("x")
    (tmp_path / "in" / "proj" / "sub" / "b.txt").write_text("x")
    dest = tmp_path / "dest"
    p = plan_jobs([tmp_path / "in" / "a.txt", tmp_path / "in" / "proj"], {"txt": "out"}, Options(), dest)
    assert sorted((j.dst, j.out_root) for j in p.jobs) == [
        (dest / "a.out", dest), (dest / "proj_converted" / "sub" / "b.out", dest / "proj_converted")]
