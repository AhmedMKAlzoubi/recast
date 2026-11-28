"""PDF / PPTX / images -> Markdown with Docling, tuned for datasheets fed to AI."""
from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Mapping

from ..registry import Options, converter, ext_of, report_progress

WARNING_LINE = "> ⚠ convertr: this table may be wrong — check page {page}"
DECORATION_PT2 = 40 * 40  # uncaptioned pictures smaller than this (logos, icons) are page decoration, not content
_SUPERSCRIPT_BUS = re.compile(r"\bI 2 ([CS])")  # "I²C" comes out of PDFs as "I 2 C"


@functools.cache
def _converter(save_images: bool):
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    po = PdfPipelineOptions(do_table_structure=True, do_ocr=True, generate_picture_images=save_images)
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


def convert_document(src: Path, save_images: bool):
    return _converter(save_images).convert(src, progress_callback=_on_docling_progress).document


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
            else:
                text = super().serialize(item=item, doc_serializer=doc_serializer, doc=doc, **kwargs).text
            if item.self_ref in flagged:
                text = WARNING_LINE.format(page=flagged[item.self_ref]) + "\n\n" + text
            return create_ser_result(text=text, span_source=item)

    class Pictures(MarkdownPictureSerializer):
        def serialize(self, *, item, doc_serializer, doc, **kwargs):
            nonlocal fig_no
            if item.self_ref in doc_serializer.get_excluded_refs(**kwargs):
                return create_ser_result()
            caption = item.caption_text(doc).strip()
            box = item.prov[0].bbox if item.prov else None
            if not caption and box is not None and box.width * box.height < DECORATION_PT2:
                return create_ser_result()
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
    for n in range(1, max(doc.num_pages(), 1) + 1):
        ser = MarkdownDocSerializer(doc=doc, table_serializer=Tables(), picture_serializer=Pictures(),
                                    params=MarkdownParams(pages={n} if doc.num_pages() else None,
                                                          escape_html=False, escape_underscores=False))
        body = _SUPERSCRIPT_BUS.sub(r"I2\1", ser.serialize().text.strip())
        pages.append(f"<!-- page {n} -->\n\n{body}" if body else f"<!-- page {n} -->")
    return "\n\n".join(pages) + "\n"


@converter(["pdf", "pptx", "png", "jpg", "tiff", "bmp", "webp"], ["md"], lane="docling")
def to_markdown(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    src = srcs[0]
    doc = convert_document(src, opts.save_images)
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
    images_dir = dst.parent / f"{dst.stem}_images" if opts.save_images else None
    dst.write_text(render_markdown(doc, opts, flagged, images_dir), encoding="utf-8")
    return warnings
