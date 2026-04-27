from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ASSET_ROOT = Path(__file__).resolve().parent
PAGE_BACKGROUNDS = [
    ASSET_ROOT / "template-page-1.png",
    ASSET_ROOT / "template-page-2.png",
]
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
TEXT_FILL = "black"
LINE_SPACING = int(os.getenv("JKR_DOC8_LINE_SPACING", "12"))
HEADER_FONT_SIZE = int(os.getenv("JKR_DOC8_HEADER_FONT_SIZE", "15"))
FIELD_FONT_SIZE = int(os.getenv("JKR_DOC8_FIELD_FONT_SIZE", "15"))
SMALL_FIELD_FONT_SIZE = int(os.getenv("JKR_DOC8_SMALL_FIELD_FONT_SIZE", "15"))
TABLE_FONT_SIZE = int(os.getenv("JKR_DOC8_TABLE_FONT_SIZE", "15"))


@dataclass(slots=True)
class Issue:
    description: str
    images_description: str = ""
    image_paths: list[Path] = field(default_factory=list)


@dataclass(slots=True)
class ReportData:
    date: str
    release_no: str
    amend_no: str
    project_name: str
    project_desc: str
    ref_no: str
    inspection_title: str
    dwg_no: str
    contr_name: str
    inspection_date: str
    attachment_path: Path | None = None

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> "ReportData":
        return cls(
            date=_required(payload, "date"),
            release_no=_optional(payload, "release_no"),
            amend_no=_optional(payload, "amend_no"),
            project_name=_required(payload, "project_name"),
            project_desc=_required(payload, "project_desc"),
            ref_no=_required(payload, "ref_no"),
            inspection_title=_required(payload, "inspection_title"),
            dwg_no=_optional(payload, "dwg_no"),
            contr_name=_required(payload, "contr_name"),
            inspection_date=_required(payload, "inspection_date"),
            attachment_path=Path(payload["attachment_path"]) if payload.get("attachment_path") else None,
        )


def render_report(
    template_path: str | Path,
    output_path: str | Path,
    report: ReportData,
) -> Path:
    del template_path
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    page_1 = Image.open(PAGE_BACKGROUNDS[0]).convert("RGB")
    page_2 = Image.open(PAGE_BACKGROUNDS[1]).convert("RGB")

    _render_page_1(page_1, report)
    _render_page_2(page_2, report)
    append_images: list[Image.Image] = [page_2]
    attachment_page = _render_attachment_page(report.attachment_path)
    if attachment_page is not None:
        append_images.append(attachment_page)

    page_1.save(
        output,
        "PDF",
        save_all=True,
        append_images=append_images,
        resolution=150.0,
    )
    return output


def load_report_data(payload_path: str | Path) -> ReportData:
    payload = json.loads(Path(payload_path).read_text(encoding="utf-8"))
    return ReportData.from_dict(payload)


def _render_page_1(image: Image.Image, report: ReportData) -> None:
    draw = ImageDraw.Draw(image)

    _draw_header(draw, report)
    _clear(draw, (289, 303, 468, 330))
    _draw_text_on_lines(
        draw,
        report.project_name,
        font_size=FIELD_FONT_SIZE,
        x=318,
        line_ys=[308, 345, 382],
        max_width=548,
        line_xs=[298, 160, 160],
        line_max_widths=[750, 950, 950],
        clear_mode="text",
        clear_pad_x=2,
        clear_pad_y=1,
    )

    _clear(draw, (433, 487, 612, 511))
    _draw_text_on_lines(
        draw,
        report.project_desc,
        font_size=FIELD_FONT_SIZE,
        x=446,
        line_ys=[492, 528],
        max_width=632,
        line_xs=[446, 160],
        line_max_widths=[632, 950],
        clear_mode="text",
        clear_pad_x=1,
        clear_pad_y=0,
    )

    _clear(draw, (275, 591, 392, 618))
    _draw_text_on_lines(
        draw,
        report.ref_no,
        font_size=FIELD_FONT_SIZE,
        x=282,
        line_ys=[603],
        max_width=172,
        clear_mode="text",
        #clear_pad_x=8,
        clear_pad_y=6,
    )

    _clear(draw, (196, 838, 396, 872))
    _draw_text_in_box(
        draw,
        report.inspection_title,
        font_size=TABLE_FONT_SIZE,
        box=(198, 840, 760, 1166),
        line_spacing=LINE_SPACING,
        max_lines=10,
    )

    _clear(draw, (780, 838, 930, 872))
    _draw_text_in_box(
        draw,
        report.dwg_no,
        font_size=TABLE_FONT_SIZE,
        box=(782, 840, 1082, 1166),
        line_spacing=LINE_SPACING,
        max_lines=10,
    )

    _clear(draw, (280, 1442, 520, 1461))
    _draw_text_on_lines(
        draw,
        report.contr_name,
        font_size=SMALL_FIELD_FONT_SIZE,
        x=285,
        line_ys=[1446],
        max_width=190,
        clear_mode="text",
        clear_pad_x=0,
        clear_pad_y=0,
    )

    _clear(draw, (280, 1470, 530, 1484))
    _draw_text_on_lines(
        draw,
        report.inspection_date.replace("/", "."),
        font_size=SMALL_FIELD_FONT_SIZE,
        x=285,
        line_ys=[1472],
        max_width=190,
        clear_mode="text",
        clear_pad_x=0,
        clear_pad_y=0,
    )


def _render_page_2(image: Image.Image, report: ReportData) -> None:
    draw = ImageDraw.Draw(image)
    _draw_header(draw, report)
    _clear(draw, (289, 243, 393, 270))
    _draw_text_on_lines(
        draw,
        report.ref_no,
        font_size=17,
        x=292,
        line_ys=[245],
        max_width=186,
    )


def _render_attachment_page(attachment_path: Path | None) -> Image.Image | None:
    if attachment_path is None or not attachment_path.exists():
        return None

    suffix = attachment_path.suffix.lower()
    if suffix == ".pdf":
        return _render_pdf_attachment_page(attachment_path)
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        image = Image.open(attachment_path).convert("RGB")
        return _render_image_attachment_page(image)
    return None


def _render_pdf_attachment_page(path: Path) -> Image.Image | None:
    with tempfile.TemporaryDirectory() as temp_dir:
        prefix = Path(temp_dir) / "attachment"
        result = subprocess.run(
            ["pdftoppm", "-f", "1", "-singlefile", "-png", str(path), str(prefix)],
            check=False,
            capture_output=True,
            text=True,
        )
        image_path = prefix.with_suffix(".png")
        if result.returncode != 0 or not image_path.exists():
            return None
        return Image.open(image_path).convert("RGB")


def _render_image_attachment_page(image: Image.Image) -> Image.Image:
    page = Image.new("RGB", (1241, 1754), "white")
    fitted = image.copy()
    fitted.thumbnail((1180, 1690))
    x = (page.width - fitted.width) // 2
    y = (page.height - fitted.height) // 2
    page.paste(fitted, (x, y))
    return page


def _draw_header(draw: ImageDraw.ImageDraw, report: ReportData) -> None:
    _clear(draw, (908, 84, 1058, 113))
    _clear(draw, (908, 115, 1058, 138))
    _clear(draw, (908, 145, 1018, 169))

    _draw_text_on_lines(draw, report.release_no, font_size=HEADER_FONT_SIZE, x=912, line_ys=[95], max_width=138)
    _draw_text_on_lines(draw, report.amend_no, font_size=HEADER_FONT_SIZE, x=912, line_ys=[120], max_width=138)
    _draw_text_on_lines(draw, report.date, font_size=HEADER_FONT_SIZE, x=912, line_ys=[146], max_width=114)


def _clear(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    draw.rectangle(box, fill="white")


def _draw_text_on_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    font_size: int,
    x: int,
    line_ys: list[int],
    max_width: int,
    line_xs: list[int] | None = None,
    line_max_widths: list[int] | None = None,
    clear_mode: str = "none",
    clear_pad_x: int = 0,
    clear_pad_y: int = 0,
) -> None:
    if not text:
        return
    font = _font(font_size)
    if line_max_widths:
        lines = _wrap_text_per_line(draw, text, font, line_max_widths)
    else:
        lines = _wrap_text(draw, text, font, max_width)
    for index, (line, y) in enumerate(zip(lines, line_ys, strict=False)):
        line_x = line_xs[index] if line_xs and index < len(line_xs) else x
        if clear_mode == "text":
            left, top, right, bottom = draw.textbbox((line_x, y), line, font=font)
            draw.rectangle(
                (left - clear_pad_x, top - clear_pad_y, right + clear_pad_x, bottom + clear_pad_y),
                fill="white",
            )
        draw.text((line_x, y), line, fill=TEXT_FILL, font=font)


def _wrap_text_per_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    line_widths: list[int],
) -> list[str]:
    words = [word for word in text.replace("\r", " ").replace("\n", " ").split() if word]
    if not words:
        return [""]

    lines: list[str] = []
    current = ""
    line_index = 0

    for word in words:
        width = line_widths[min(line_index, len(line_widths) - 1)]
        candidate = f"{current} {word}".strip()
        if current and _text_width(draw, candidate, font) > width:
            lines.append(current)
            current = word
            line_index += 1
            continue
        if _text_width(draw, candidate, font) > width:
            split_parts = _split_long_word(draw, word, font, width)
            lines.extend(split_parts[:-1])
            current = split_parts[-1]
            line_index += max(len(split_parts) - 1, 0)
            continue
        current = candidate

    if current:
        lines.append(current)
    return lines


def _draw_text_in_box(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    font_size: int,
    box: tuple[int, int, int, int],
    line_spacing: int,
    max_lines: int,
) -> None:
    if not text:
        return
    font = _font(font_size)
    x1, y1, x2, y2 = box
    lines = _wrap_text(draw, text, font, x2 - x1, max_lines=max_lines)
    current_y = y1
    line_height = _text_height(draw, font) + line_spacing
    for line in lines:
        if current_y + line_height > y2:
            break
        draw.text((x1, current_y), line, fill=TEXT_FILL, font=font)
        current_y += line_height


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int | None = None,
) -> list[str]:
    paragraphs = [segment.strip() for segment in text.replace("\r", "\n").split("\n")]
    lines: list[str] = []
    for paragraph in paragraphs:
        if not paragraph:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}".strip()
            if current and _text_width(draw, candidate, font) > max_width:
                lines.append(current)
                current = word
            elif _text_width(draw, candidate, font) > max_width:
                split_word = _split_long_word(draw, word, font, max_width)
                lines.extend(split_word[:-1])
                current = split_word[-1]
            else:
                current = candidate
        if current:
            lines.append(current)
    if not lines:
        return [""]
    if max_lines is not None and len(lines) > max_lines:
        trimmed = lines[:max_lines]
        trimmed[-1] = _ellipsize(draw, trimmed[-1], font, max_width)
        return trimmed
    return lines


def _split_long_word(
    draw: ImageDraw.ImageDraw,
    word: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    chunks: list[str] = []
    current = ""
    for character in word:
        candidate = current + character
        if current and _text_width(draw, candidate, font) > max_width:
            chunks.append(current)
            current = character
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def _ellipsize(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> str:
    ellipsis = "..."
    if _text_width(draw, text, font) <= max_width:
        return text
    trimmed = text
    while trimmed and _text_width(draw, trimmed + ellipsis, font) > max_width:
        trimmed = trimmed[:-1]
    return (trimmed or text[:1]) + ellipsis


def _text_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> int:
    left, _top, right, _bottom = draw.textbbox((0, 0), text, font=font)
    return right - left


def _text_height(
    draw: ImageDraw.ImageDraw,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> int:
    _left, top, _right, bottom = draw.textbbox((0, 0), "Ag", font=font)
    return bottom - top


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        path = Path(candidate)
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def _required(payload: dict[str, object], key: str) -> str:
    value = str(payload.get(key, "")).strip()
    if not value:
        raise KeyError(key)
    return value


def _optional(payload: dict[str, object], key: str) -> str:
    return str(payload.get(key, "")).strip()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Render the JKR Doc 8 PDF from JSON data.")
    parser.add_argument("payload", help="Path to a JSON file that matches ReportData.from_dict().")
    parser.add_argument(
        "--template",
        default="parlimen2c-doc8-template.pdf",
        help="Path to the source PDF template. Kept for CLI compatibility.",
    )
    parser.add_argument(
        "--output",
        default="output/jkr-doc-8.pdf",
        help="Where to save the rendered PDF.",
    )
    args = parser.parse_args()

    report = load_report_data(args.payload)
    output = render_report(args.template, args.output, report)
    print(output)


if __name__ == "__main__":
    main()
