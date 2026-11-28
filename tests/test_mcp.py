import sys

import pytest
from PIL import Image

from recast import mcp_server


def png(path):
    Image.new("RGB", (4, 4), "red").save(path)
    return path


def test_list_targets_for_a_folder(tmp_path):
    png(tmp_path / "a.png")
    (tmp_path / "b.xyz").write_text("x")
    t = mcp_server.list_targets(str(tmp_path))
    assert "jpg" in t["png"] and "xyz" not in t


def test_convert_mixed_folder_skips_what_cannot(tmp_path):
    png(tmp_path / "a.png")
    (tmp_path / "n.txt").write_text("x")
    r = mcp_server.convert([str(tmp_path)], "jpg")
    assert len(r["converted"]) == 1 and r["converted"][0]["outputs"][0].endswith("a.jpg")
    assert any(s.endswith("n.txt") for s in r["skipped"]) and r["failed"] == []


def test_convert_never_overwrites(tmp_path):
    png(tmp_path / "a.png")
    (tmp_path / "a.jpg").write_text("mine")
    mcp_server.convert([str(tmp_path / "a.png")], "jpg")
    assert (tmp_path / "a.jpg").read_text() == "mine" and (tmp_path / "a (1).jpg").exists()


def test_missing_path_is_reported(tmp_path):
    r = mcp_server.convert([str(tmp_path / "nope.png")], "jpg")
    assert r["failed"][0]["reason"].startswith("not found")


def test_target_aliases(tmp_path):
    png(tmp_path / "a.png")
    r = mcp_server.convert([str(tmp_path / "a.png")], ".JPEG")
    assert r["converted"][0]["outputs"][0].endswith("a.jpg")


def test_bad_pages_fail_cleanly(tmp_path):
    png(tmp_path / "a.png")
    r = mcp_server.convert([str(tmp_path / "a.png")], "jpg", pages="abc")
    assert r["converted"] == [] and "pages" in r["failed"][0]["reason"]


def test_read_markdown_pages(tmp_path):
    md = tmp_path / "d.md"
    md.write_text("<!-- page 1 -->\n\none\n\n<!-- page 2 -->\n\ntwo\n\n<!-- page 3 -->\n\nthree\n", "utf-8")
    assert mcp_server.read_markdown(str(md), "2-3") == "<!-- page 2 -->\n\ntwo\n\n<!-- page 3 -->\n\nthree\n"
    assert mcp_server.read_markdown(str(md)) == md.read_text("utf-8")


def test_read_markdown_refuses_non_markdown(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    with pytest.raises(ValueError, match=".md"):
        mcp_server.read_markdown(str(tmp_path / "a.txt"))


def test_read_markdown_asks_for_pages_when_huge(tmp_path):
    md = tmp_path / "big.md"
    md.write_text("".join(f"<!-- page {n} -->\n\n{'x' * 5000}\n\n" for n in range(1, 101)), "utf-8")
    text = mcp_server.read_markdown(str(md))
    assert len(text) < 2000 and "pages" in text and "1-100" in text


@pytest.mark.slow
def test_stdio_server_lists_and_calls_tools(tmp_path):
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    png(tmp_path / "a.png")

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "recast.mcp_server"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            res = await s.call_tool("convert", {"paths": [str(tmp_path / "a.png")], "target": "jpg"})
            return names, res

    names, res = anyio.run(go)
    assert {"list_targets", "convert", "read_markdown"} <= names and not res.is_error
    assert (tmp_path / "a.jpg").exists()


@pytest.mark.slow
def test_stdio_convert_of_several_files_with_progress(tmp_path):
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    for i in range(3):
        png(tmp_path / f"{i}.png")
    seen = []

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "recast.mcp_server"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()

            async def on_progress(progress, total, message):
                seen.append((progress, total))

            return await s.call_tool("convert", {"paths": [str(tmp_path)], "target": "jpg"},
                                     progress_callback=on_progress)

    res = anyio.run(go)
    assert not res.is_error and all((tmp_path.parent / f"{tmp_path.name}_converted" / f"{i}.jpg").exists() for i in range(3))
    assert seen and seen[-1] == (3, 3)
