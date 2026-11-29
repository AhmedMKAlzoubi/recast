"""PDF / PPTX / images -> Markdown with Docling, tuned for datasheets fed to AI."""
from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Mapping

from ..registry import Options, converter, ext_of, report_progress

WARNING_LINE = "> ⚠ Recast: this table may be wrong — check page {page}"
IMAGE_SCALE = 2.0  # figure images are rendered at 72 dpi x this
DECORATION_PT2 = 40 * 40  # uncaptioned pictures smaller than this (logos, icons) are page decoration, not content
_SUPERSCRIPT_BUS = re.compile(r"\bI 2 ([CS])")  # "I²C" comes out of PDFs as "I 2 C"


@functools.cache
def _converter(save_images: bool):
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    po = PdfPipelineOptions(do_table_structure=True, do_ocr=True, generate_picture_images=save_images,
                            images_scale=IMAGE_SCALE)  # figures at 144 dpi: readable pin labels in ballouts
    po.table_structure_options.mode = TableFormerMode.ACCURATE
    po.table_structure_options.do_cell_matching = True
    po.accelerator_options = AcceleratorOptions(device=AcceleratorDevice.AUTO)
    return DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=po),
        InputFormat.IMAGE: ImageFormatOption(pipeline_options=po),
    })


def _on_docling_progress(ev) -> None:
    if getattr(ev, "completed_pages", None) is not None:  # PageCompletedProgress
        report_progress(ev.completed_pages, ev.total_pages)


def _page_range(src: Path, pages: tuple[int, int] | None) -> tuple[int, int] | None:
    """Checked against the PDF before Docling starts, so a wrong range fails at once and clearly."""
    if pages is None or ext_of(src) != "pdf":
        return None
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(src)
    try:
        n = len(doc)
    finally:
        doc.close()
    if pages[0] > n:
        raise ValueError(f"pages {pages[0]}-{pages[1]}: this PDF has {n} pages")
    return pages[0], min(pages[1], n)


def convert_document(src: Path, save_images: bool, pages: tuple[int, int] | None = None):
    rng = _page_range(src, pages)
    kw = {"page_range": rng} if rng else {}
    doc = _converter(save_images).convert(src, progress_callback=_on_docling_progress, **kw).document
    tidy(doc)
    return doc


_LEADER = re.compile(r"\s*\.(?:\s*\.){4,}\s*")  # "Contents . . . . . . 21" dot leaders
_SECTION_NO = re.compile(r"(\d+(?:\.\d+)*)\s+\S")  # "3.9.1 LCD parallel interface"
MARK_MAX_CHARS = 4  # page marks Docling keeps as text: hidden "191" markers, the logo OCR'd as "GI"


def tidy(doc) -> None:
    """Datasheet clean-up Docling leaves to us, done in place on the document."""
    from collections import defaultdict

    from docling_core.types.doc import ContentLayer, DocItemLabel, SectionHeaderItem

    # the same short text in the same spot on 3+ pages is page furniture, like a header or footer
    spots = defaultdict(list)
    for t in doc.texts:
        if t.label == DocItemLabel.TEXT and t.prov and len(t.text.strip()) <= MARK_MAX_CHARS:
            b = t.prov[0].bbox
            spots[(t.text.strip(), round(b.l / 10), round(b.t / 10))].append(t)
    for items in spots.values():
        if len({t.prov[0].page_no for t in items}) >= 3:
            for t in items:
                t.content_layer = ContentLayer.FURNITURE

    for t in doc.texts:
        if isinstance(t, SectionHeaderItem) and (m := _SECTION_NO.match(t.text)):
            t.level = min(m.group(1).count(".") + 1, 5)  # 3 -> ##, 3.9 -> ###, 3.9.1 -> ####
        if _LEADER.search(t.text):
            t.text = _LEADER.sub(" ", t.text).strip()
    for table in doc.tables:
        for c in table.data.table_cells:
            if _LEADER.search(c.text):
                c.text = _LEADER.sub(" ", c.text).strip()


def _is_decoration(item, doc) -> bool:
    """Page-corner logos and icons: small pictures with no caption."""
    box = item.prov[0].bbox if item.prov else None
    return not item.caption_text(doc).strip() and box is not None and box.width * box.height < DECORATION_PT2


def _check_tables(doc, src: Path, opts: Options) -> tuple[dict[str, int], list[str]]:
    flagged: dict[str, int] = {}
    warnings: list[str] = []
    if opts.verify_tables and ext_of(src) == "pdf":
        from . import verify

        for c in verify.verify_tables(doc, src):
            if c.status == "suspect":
                flagged[c.ref] = c.page
                warnings.append(f"table on page {c.page} may be wrong")
            elif c.status == "unverified":
                warnings.append(f"table on page {c.page} not verified (no text layer)")
    return flagged, warnings


def render_markdown(doc, opts: Options, flagged: Mapping[str, int], images_dir: Path | None) -> str:
    from docling_core.transforms.serializer.common import create_ser_result
    from docling_core.transforms.serializer.markdown import (
        MarkdownDocSerializer, MarkdownParams, MarkdownPictureSerializer, MarkdownTableSerializer,
    )

    fig_no = 0

    class Tables(MarkdownTableSerializer):
        def serialize(self, *, item, doc_serializer, doc, **kwargs):
            if item.self_ref in doc_serializer.get_excluded_refs(**kwargs):
                return create_ser_result()
            if any(c.row_span > 1 or c.col_span > 1 for c in item.data.table_cells):
                text = item.export_to_html(doc=doc)  # pipe tables cannot express merged cells
            else:  # without the column-aligning padding: a quarter of a datasheet's characters
                text = super().serialize(item=item, doc_serializer=doc_serializer, doc=doc, **kwargs).text
                text = re.sub(r"-{3,}", "---", re.sub(r" {2,}", " ", text))
            if item.self_ref in flagged:
                text = WARNING_LINE.format(page=flagged[item.self_ref]) + "\n\n" + text
            return create_ser_result(text=text, span_source=item)

    class Pictures(MarkdownPictureSerializer):
        def serialize(self, *, item, doc_serializer, doc, **kwargs):
            nonlocal fig_no
            if item.self_ref in doc_serializer.get_excluded_refs(**kwargs):
                return create_ser_result()
            if _is_decoration(item, doc):
                return create_ser_result()
            caption = item.caption_text(doc).strip()
            image = item.get_image(doc) if images_dir is not None else None
            if image is not None:
                fig_no += 1
                images_dir.mkdir(parents=True, exist_ok=True)
                image.save(images_dir / f"fig-{fig_no}.png")
                # <...> keeps the link valid when the file name has spaces
                text = f"![{caption.replace(']', chr(92) + ']')}](<{images_dir.name}/fig-{fig_no}.png>)"
            else:
                text = f"[figure: {caption}]" if caption else "[figure]"
            return create_ser_result(text=text, span_source=item)

    pages = []
    for n in sorted(doc.pages) or [1]:  # the PDF's own page numbers, also when only a range was converted
        ser = MarkdownDocSerializer(doc=doc, table_serializer=Tables(), picture_serializer=Pictures(),
                                    params=MarkdownParams(pages={n} if doc.pages else None,
                                                          escape_html=False, escape_underscores=False))
        body = _SUPERSCRIPT_BUS.sub(r"I2\1", ser.serialize().text.strip())
        pages.append(f"<!-- page {n} -->\n\n{body}" if body else f"<!-- page {n} -->")
    return "\n\n".join(pages) + "\n"


@converter(["pdf", "pptx", "png", "jpg", "tiff", "bmp", "webp"], ["md"], lane="docling")
def to_markdown(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    from ..split import estimate_tokens, split_markdown, write_parts

    src = srcs[0]
    doc = convert_document(src, opts.save_images, opts.pages)
    flagged, warnings = _check_tables(doc, src, opts)
    images_dir = None
    if opts.save_images:  # one folder, <name>/<name>.md + images/, so the links survive renames and moves
        dst = dst.parent / dst.stem / dst.name
        dst.parent.mkdir()
        images_dir = dst.parent / "images"
    md = render_markdown(doc, opts, flagged, images_dir)
    if opts.split_tokens and estimate_tokens(md) > opts.split_tokens:
        write_parts(dst, split_markdown(md, opts.split_tokens))  # the parts replace the single file
    else:
        dst.write_text(md, encoding="utf-8")
    return warnings


def estimate_pdf_tokens(pdf: Path) -> int:
    """Rough Markdown size before converting, from the PDF's own text layer (0 for scans)."""
    import pypdfium2 as pdfium

    from ..split import estimate_tokens

    doc = pdfium.PdfDocument(pdf)
    try:
        return estimate_tokens("".join(doc[i].get_textpage().get_text_range() for i in range(len(doc))))
    finally:
        doc.close()


@converter(["pdf"], ["docx-clean"], lane="docling", needs=("pandoc",), out="docx")
def to_clean_docx(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    """PDF -> Word built from Docling's reading: right reading order, real Word tables, figures inline.

    The original look (fonts, columns, page breaks) is not kept; "Word (DOCX)" via Microsoft Word keeps it.
    """
    import tempfile

    from docling_core.types.doc import DocItemLabel, ImageRefMode

    from .pandoc import _pandoc

    src = srcs[0]
    doc = convert_document(src, True, opts.pages)  # figure images are needed to embed them
    flagged, warnings = _check_tables(doc, src, opts)
    doc.delete_items(node_items=[p for p in doc.pictures if _is_decoration(p, doc)])
    for table in doc.tables:
        if table.self_ref in flagged:
            doc.insert_text(sibling=table, label=DocItemLabel.TEXT, after=False,
                            text=WARNING_LINE.format(page=flagged[table.self_ref]).removeprefix("> "))
    html = _SUPERSCRIPT_BUS.sub(r"I2\1", doc.export_to_html(image_mode=ImageRefMode.EMBEDDED))
    html = re.sub(r"<title>.*?</title>", "", html, count=1, flags=re.S)  # Pandoc would print it as a title
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "doc.html"
        page.write_text(html, encoding="utf-8")
        ref = _bordered_reference_docx(Path(tmp))
        _pandoc([str(page), "-f", "html", "-t", "docx", "-o", str(dst.resolve()), f"--reference-doc={ref}",
                 f"--dpi={int(72 * IMAGE_SCALE)}"], cwd=Path(tmp))
    return warnings


def _bordered_reference_docx(folder: Path) -> Path:
    """Pandoc's default Word template, with grid lines added to its table style."""
    import zipfile

    from .pandoc import _pandoc

    plain, ref = folder / "default.docx", folder / "reference.docx"
    _pandoc(["-o", str(plain), "--print-default-data-file", "reference.docx"], cwd=folder)
    borders = "<w:tblBorders>" + "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/>'
        for side in ("top", "left", "bottom", "right", "insideH", "insideV")) + "</w:tblBorders>"
    with zipfile.ZipFile(plain) as src, zipfile.ZipFile(ref, "w", zipfile.ZIP_DEFLATED) as out:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "word/styles.xml":
                xml = data.decode("utf-8")
                start = xml.index('w:styleId="Table"')
                at = xml.index("<w:tblPr>", start) + len("<w:tblPr>")
                data = (xml[:at] + borders + xml[at:]).encode("utf-8")
            out.writestr(item, data)
    return ref
