from pathlib import Path

import pytest
from PIL import Image

from convertr.converters import images
from convertr.registry import Options, route

O = Options()


def save(img: Image.Image, path: Path, **kw) -> Path:
    img.save(path, **kw)
    return path


def test_routes_registered():
    assert route("png", "jpg").fn is images.convert_image
    assert route("jpg", "pdf").fn is images.images_to_pdf
    assert route("heic", "docx").fn is images.images_to_docx
    assert route("png", "heic") is None


def test_png_alpha_to_jpg_flattened_white(tmp_path):
    src = save(Image.new("RGBA", (20, 10), (255, 0, 0, 0)), tmp_path / "a.png")
    images.convert_image((src,), tmp_path / "a.jpg", O)
    px = Image.open(tmp_path / "a.jpg").getpixel((0, 0))
    assert all(c > 245 for c in px)


def test_exif_rotation_applied(tmp_path):
    img = Image.new("RGB", (40, 20), "blue")
    exif = img.getexif()
    exif[0x0112] = 6  # rotate 90 CW on display
    src = save(img, tmp_path / "r.jpg", exif=exif)
    images.convert_image((src,), tmp_path / "r.png", O)
    assert Image.open(tmp_path / "r.png").size == (20, 40)


def test_png_to_webp_lossless(tmp_path):
    img = Image.effect_noise((32, 32), 50).convert("RGB")
    src = save(img, tmp_path / "n.png")
    images.convert_image((src,), tmp_path / "n.webp", O)
    assert Image.open(tmp_path / "n.webp").convert("RGB").tobytes() == img.tobytes()


def test_gif_animation_kept_to_webp(tmp_path):
    frames = [Image.new("RGB", (16, 16), c) for c in ("red", "green", "blue")]
    src = tmp_path / "anim.gif"
    frames[0].save(src, save_all=True, append_images=frames[1:], duration=100, loop=0)
    images.convert_image((src,), tmp_path / "anim.webp", O)
    assert Image.open(tmp_path / "anim.webp").n_frames == 3


def test_heic_to_png(tmp_path):
    import pillow_heif

    pillow_heif.register_heif_opener()
    src = save(Image.new("RGB", (16, 8), "green"), tmp_path / "s.heic")
    images.convert_image((src,), tmp_path / "s.png", O)
    assert Image.open(tmp_path / "s.png").size == (16, 8)


def test_ico_capped_at_256(tmp_path):
    src = save(Image.new("RGB", (600, 600), "red"), tmp_path / "big.png")
    images.convert_image((src,), tmp_path / "big.ico", O)
    assert max(Image.open(tmp_path / "big.ico").size) <= 256


def test_images_to_pdf_page_per_image(tmp_path):
    import pypdfium2 as pdfium

    srcs = (
        save(Image.new("RGB", (200, 100), "red"), tmp_path / "1.jpg"),
        save(Image.new("RGBA", (100, 200), (0, 0, 255, 128)), tmp_path / "2.png"),
        save(Image.new("RGB", (50, 50), "white"), tmp_path / "3.bmp"),
    )
    images.images_to_pdf(srcs, tmp_path / "out.pdf", O)
    pdf = pdfium.PdfDocument(tmp_path / "out.pdf")
    assert len(pdf) == 3
    w, h = pdf[0].get_size()
    assert abs(w / h - 2.0) < 0.01


def test_image_to_docx_fits_page(tmp_path):
    import docx

    src = save(Image.new("RGB", (3000, 500), "red"), tmp_path / "wide.png")
    images.images_to_docx((src,), tmp_path / "wide.docx", O)
    d = docx.Document(tmp_path / "wide.docx")
    s = d.sections[0]
    assert len(d.inline_shapes) == 1
    assert d.inline_shapes[0].width <= s.page_width - s.left_margin - s.right_margin


def test_tall_image_to_docx_fits_height(tmp_path):
    import docx

    src = save(Image.new("RGB", (100, 3000), "red"), tmp_path / "tall.png")
    images.images_to_docx((src,), tmp_path / "tall.docx", O)
    d = docx.Document(tmp_path / "tall.docx")
    s = d.sections[0]
    assert d.inline_shapes[0].height <= s.page_height - s.top_margin - s.bottom_margin


def multipage_tiff(path):
    frames = [Image.new("RGB", (40, 20), c) for c in ("red", "green", "blue")]
    frames[0].save(path, save_all=True, append_images=frames[1:])
    return path


def test_multipage_tiff_to_pdf_keeps_pages(tmp_path):
    import pypdfium2 as pdfium

    images.images_to_pdf((multipage_tiff(tmp_path / "scan.tiff"),), tmp_path / "scan.pdf", O)
    assert len(pdfium.PdfDocument(tmp_path / "scan.pdf")) == 3


def test_multipage_tiff_to_docx_keeps_pages(tmp_path):
    import docx

    images.images_to_docx((multipage_tiff(tmp_path / "scan.tiff"),), tmp_path / "scan.docx", O)
    assert len(docx.Document(tmp_path / "scan.docx").inline_shapes) == 3
