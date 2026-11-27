"""Images: image <-> image, image(s) -> PDF, image(s) -> DOCX."""
from __future__ import annotations

import io
from pathlib import Path

from ..registry import IMAGE_EXTS, Options, converter, ext_of

__all__ = ["IMAGE_EXTS", "convert_image", "images_to_pdf", "images_to_docx"]

TARGETS = [e for e in IMAGE_EXTS if e != "heic"]
_FORMAT = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF", "gif": "GIF", "ico": "ICO", "avif": "AVIF"}
_LOSSLESS_SOURCES = ("png", "bmp", "tiff", "gif")


def _open(path: Path):
    from PIL import Image

    if ext_of(path) == "heic":
        import pillow_heif

        pillow_heif.register_heif_opener()
    return Image.open(path)


def _flatten(img):
    """RGB on a white background (for formats without alpha)."""
    from PIL import Image

    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, "white")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


def _upright(path: Path):
    from PIL import ImageOps

    with _open(path) as im:
        return ImageOps.exif_transpose(im)


def _pages(path: Path) -> list:
    """Every page of a multi-page TIFF; one upright image for everything else."""
    from PIL import ImageOps, ImageSequence

    if ext_of(path) != "tiff":
        return [_upright(path)]
    with _open(path) as im:
        return [ImageOps.exif_transpose(f.copy()) for f in ImageSequence.Iterator(im)]


@converter(IMAGE_EXTS, TARGETS, lane="cpu")
def convert_image(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    from PIL import ImageOps, ImageSequence, features

    src, out = srcs[0], ext_of(dst)
    if out == "avif" and not features.check("avif"):
        raise RuntimeError("AVIF not supported by this Pillow build")
    kw: dict = {}
    if out == "jpg":
        kw["quality"] = 95
    elif out == "webp":
        kw.update(lossless=True) if ext_of(src) in _LOSSLESS_SOURCES else kw.update(quality=95)

    with _open(src) as im:
        icc = im.info.get("icc_profile")
        if icc and out in ("jpg", "png", "webp", "tiff", "avif"):
            kw["icc_profile"] = icc
        if getattr(im, "n_frames", 1) > 1 and out in ("gif", "webp"):
            frames = [f.convert("RGBA") for f in ImageSequence.Iterator(im)]
            frames[0].save(dst, _FORMAT[out], save_all=True, append_images=frames[1:],
                           duration=im.info.get("duration", 100), loop=im.info.get("loop", 0), **kw)
            return []
        img = ImageOps.exif_transpose(im)

    if out in ("jpg", "bmp"):
        img = _flatten(img)
    elif out == "ico":
        img.thumbnail((256, 256))
    elif img.mode == "CMYK" and out != "tiff":
        img = img.convert("RGB")
    img.save(dst, _FORMAT[out], **kw)
    return []


@converter(IMAGE_EXTS, ["pdf"], lane="cpu")
def images_to_pdf(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    import img2pdf

    parts: list = []
    for src in srcs:
        if ext_of(src) == "jpg" and _upright(src).getexif().get(0x0112, 1) == 1:
            parts.append(src.read_bytes())  # lossless embed of the original JPEG
            continue
        for img in _pages(src):
            buf = io.BytesIO()
            (_flatten(img) if img.mode != "RGB" else img).save(buf, "PNG")
            parts.append(buf.getvalue())
    dst.write_bytes(img2pdf.convert(parts))
    return []


@converter(IMAGE_EXTS, ["docx"], lane="cpu")
def images_to_docx(srcs: tuple[Path, ...], dst: Path, opts: Options) -> list[str]:
    import docx
    from docx.shared import Emu

    d = docx.Document()
    s = d.sections[0]
    usable_w = s.page_width - s.left_margin - s.right_margin
    usable_h = int((s.page_height - s.top_margin - s.bottom_margin) * 0.95)  # room for paragraph spacing
    pages = [img for src in srcs for img in _pages(src)]
    for i, img in enumerate(pages):
        buf = io.BytesIO()
        (_flatten(img) if img.mode not in ("RGB", "L") else img).save(buf, "PNG")
        buf.seek(0)
        w, h = img.size
        width, height = usable_w, usable_w * h / w
        if height > usable_h:
            width, height = usable_h * w / h, usable_h
        if i:
            d.add_page_break()
        d.add_picture(buf, width=Emu(int(width)), height=Emu(int(height)))
    d.save(dst)
    return []
