"""Build tests/fixtures/synthetic_datasheet.pdf and its answer key from one set of data.

Run: uv run python scripts/make_synthetic_datasheet.py
"""
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, FrameBreak, Image as RLImage, NextPageTemplate, PageBreak, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
)

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
HEADER = "ACME XC-42 Datasheet"
FOOTER = "DS-0042 Rev C — © 2026 ACME"
CAPTION = "Figure 1. Block diagram"

PINS = [
    ["1", "VDD", "P", "3.3 V supply"], ["2", "GND", "P", "Ground"], ["3", "XTAL1", "I", "Crystal input"],
    ["4", "XTAL2", "O", "Crystal output"], ["5", "NRST", "I", "Active-low reset"], ["6", "SWDIO", "I/O", "Debug data"],
    ["7", "SWCLK", "I", "Debug clock"], ["8", "GPIO0", "I/O", "General-purpose I/O"],
    ["9", "GPIO1", "I/O", "General-purpose I/O"], ["10", "GPIO2", "I/O", "General-purpose I/O"],
    ["11", "GPIO3", "I/O", "General-purpose I/O"], ["12", "GPIO12", "I/O", "General-purpose I/O"],
    ["13", "SDA", "I/O", "I2C data"], ["14", "SCL", "I/O", "I2C clock"], ["15", "TXD", "O", "UART transmit"],
    ["16", "RXD", "I", "UART receive"], ["17", "ADC0", "AI", "Analog input 0"], ["18", "ADC1", "AI", "Analog input 1"],
    ["19", "VREF", "AI", "ADC reference"], ["20", "VBAT", "P", "Backup battery"],
]
PIN_HEADER = ["Pin", "Name", "Type", "Description"]

ELEC_HEADER = ["Parameter", "Symbol", "Conditions", "Min", "Typ", "Max", "Unit"]
ELEC = [
    ["Supply voltage", "VDD", "—", "3.0", "3.3", "3.6", "V"],
    ["Input voltage", "VIN", "VDD = 3.3 V", "−0.3", "—", "3.6", "V"],
    ["Supply current", "IDD", "Active, 16 MHz", "—", "4.2", "6.0", "mA"],
    ["Supply current", "IDD", "Sleep", "—", "1.5", "3.0", "µA"],
    ["Input leakage", "IIL", "—", "—", "±0.1", "±1", "µA"],
    ["Ambient temperature", "TA", "—", "−40", "—", "85", "°C"],
]

REG_HEADER = ["Addr", "Name", "Bit7", "Bit6", "Bit5", "Bit4", "Bit3", "Bit2", "Bit1", "Bit0", "Reset"]
REGS = [
    ["0x00", "CTRL", "EN", "RST", "SLEEP", "-", "-", "MODE2", "MODE1", "MODE0", "0x00"],
    ["0x01", "STATUS", "BUSY", "ERR", "OVF", "-", "-", "-", "RDY", "INT", "0x01"],
    ["0x02", "INTEN", "-", "-", "-", "-", "OVFIE", "ERRIE", "RDYIE", "TXIE", "0x00"],
    ["0x03", "CLKDIV", "DIV7", "DIV6", "DIV5", "DIV4", "DIV3", "DIV2", "DIV1", "DIV0", "0x10"],
    ["0x04", "ADCCFG", "REF1", "REF0", "RES1", "RES0", "CH3", "CH2", "CH1", "CH0", "0x00"],
    ["0x05", "ADCL", "D7", "D6", "D5", "D4", "D3", "D2", "D1", "D0", "0x00"],
    ["0x06", "ADCH", "-", "-", "-", "-", "D11", "D10", "D9", "D8", "0x00"],
    ["0x07", "ID", "ID7", "ID6", "ID5", "ID4", "ID3", "ID2", "ID1", "ID0", "0x42"],
]

FEATURES = [
    "32-bit core running up to 16 MHz", "64 KB flash, 8 KB SRAM", "12-bit ADC with 4 channels",
    "I2C, UART and SWD debug", "1.5 µA sleep current", "Operating range −40 °C to 85 °C",
]


def font():
    for path in [r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont("Body", path))
            return "Body"
    raise SystemExit("needs a TTF with µ, −, ± glyphs")


def block_diagram_png() -> io.BytesIO:
    img = Image.new("RGB", (900, 300), "white")
    d = ImageDraw.Draw(img)
    for i, label in enumerate(["CPU", "FLASH", "ADC", "I2C/UART"]):
        x = 30 + i * 220
        d.rectangle([x, 100, x + 180, 200], outline="black", width=4)
        d.text((x + 60, 140), label, fill="black")
        if i:
            d.line([x - 40, 150, x, 150], fill="black", width=4)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    f = font()
    ss = getSampleStyleSheet()
    for s in ss.byName.values():
        s.fontName = f
    body, h1, h2 = ss["BodyText"], ss["Title"], ss["Heading2"]

    def decorate(canvas, _doc):
        canvas.saveState()
        canvas.setFont(f, 8)
        canvas.drawString(20 * mm, A4[1] - 12 * mm, HEADER)
        canvas.drawString(20 * mm, 10 * mm, FOOTER)
        canvas.restoreState()

    W, H = A4
    m = 20 * mm
    doc = BaseDocTemplate(str(OUT / "synthetic_datasheet.pdf"), pagesize=A4, title="ACME XC-42")
    first = PageTemplate("first", [
        Frame(m, H - 60 * mm, W - 2 * m, 40 * mm, id="title"),
        Frame(m, H - 140 * mm, (W - 2 * m) / 2 - 3 * mm, 80 * mm, id="left"),
        Frame(W / 2 + 3 * mm, H - 140 * mm, (W - 2 * m) / 2 - 3 * mm, 80 * mm, id="right"),
        Frame(m, 25 * mm, W - 2 * m, H - 170 * mm, id="bottom"),
    ], onPage=decorate)
    normal = PageTemplate("normal", [Frame(m, 20 * mm, W - 2 * m, H - 40 * mm)], onPage=decorate)
    doc.addPageTemplates([first, normal])

    grid = [("FONTNAME", (0, 0), (-1, -1), f), ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("FONTSIZE", (0, 0), (-1, -1), 8), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]

    story = [Paragraph("ACME XC-42 Microcontroller", h1), FrameBreak(), Paragraph("Features", h2)]
    story += [Paragraph(f"• {x}", body) for x in FEATURES[:3]] + [FrameBreak()]
    story += [Paragraph("Description", h2)] + [Paragraph(f"• {x}", body) for x in FEATURES[3:]] + [FrameBreak()]
    story += [RLImage(block_diagram_png(), width=150 * mm, height=50 * mm), Paragraph(CAPTION, body)]
    story += [NextPageTemplate("normal"), PageBreak()]

    story += [Paragraph("1 Pin description", h2), Table([PIN_HEADER] + PINS, style=TableStyle(grid)), PageBreak()]

    elec_rows = [["Parameter", "Symbol", "Conditions", "Value", "", "", "Unit"], ["", "", "", "Min", "Typ", "Max", ""]]
    elec_rows += [r if i != 3 else [""] + r[1:] for i, r in enumerate(ELEC)]
    spans = [("SPAN", (3, 0), (5, 0)), ("SPAN", (0, 0), (0, 1)), ("SPAN", (1, 0), (1, 1)), ("SPAN", (2, 0), (2, 1)),
             ("SPAN", (6, 0), (6, 1)), ("SPAN", (0, 4), (0, 5)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    story += [Paragraph("2 Electrical characteristics", h2),
              Table(elec_rows, style=TableStyle(grid + spans), repeatRows=2), PageBreak()]

    story += [Paragraph("3 Register map", h2), Table([REG_HEADER] + REGS, style=TableStyle(grid))]
    doc.build(story)

    answers = {
        "tables": [
            {"id": "pins", "page": 2, "header": PIN_HEADER, "rows": PINS, "merged": False},
            {"id": "electrical", "page": 3, "header": ELEC_HEADER, "rows": ELEC, "merged": True},
            {"id": "registers", "page": 4, "header": REG_HEADER, "rows": REGS, "merged": False},
        ],
        "figure_caption": CAPTION,
        "header": HEADER,
        "footer": FOOTER,
    }
    (OUT / "synthetic_datasheet.answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=1), "utf-8")
    print("wrote", OUT / "synthetic_datasheet.pdf")


if __name__ == "__main__":
    main()
