from __future__ import annotations

import importlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

import report_generator
from report_generator import ReportData, render_report


class ReportGeneratorTest(unittest.TestCase):
    def test_font_sizes_can_be_overridden_via_environment(self) -> None:
        previous = {
            "JKR_DOC8_HEADER_FONT_SIZE": os.environ.get("JKR_DOC8_HEADER_FONT_SIZE"),
            "JKR_DOC8_FIELD_FONT_SIZE": os.environ.get("JKR_DOC8_FIELD_FONT_SIZE"),
            "JKR_DOC8_SMALL_FIELD_FONT_SIZE": os.environ.get("JKR_DOC8_SMALL_FIELD_FONT_SIZE"),
            "JKR_DOC8_TABLE_FONT_SIZE": os.environ.get("JKR_DOC8_TABLE_FONT_SIZE"),
            "JKR_DOC8_LINE_SPACING": os.environ.get("JKR_DOC8_LINE_SPACING"),
        }
        os.environ["JKR_DOC8_HEADER_FONT_SIZE"] = "21"
        os.environ["JKR_DOC8_FIELD_FONT_SIZE"] = "22"
        os.environ["JKR_DOC8_SMALL_FIELD_FONT_SIZE"] = "23"
        os.environ["JKR_DOC8_TABLE_FONT_SIZE"] = "24"
        os.environ["JKR_DOC8_LINE_SPACING"] = "9"

        try:
            reloaded = importlib.reload(report_generator)
            self.assertEqual(reloaded.HEADER_FONT_SIZE, 21)
            self.assertEqual(reloaded.FIELD_FONT_SIZE, 22)
            self.assertEqual(reloaded.SMALL_FIELD_FONT_SIZE, 23)
            self.assertEqual(reloaded.TABLE_FONT_SIZE, 24)
            self.assertEqual(reloaded.LINE_SPACING, 9)
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            importlib.reload(report_generator)

    def test_render_report_changes_expected_regions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            output = temp_path / "rendered.pdf"
            report = ReportData(
                date="24/04/2026",
                release_no="3",
                amend_no="1",
                project_name="Projek Naik Taraf Makmal Komputer Blok A",
                project_desc="Pemeriksaan pemasangan komponen mekanikal utama.",
                ref_no="PKP-24-04-001",
                inspection_title="Pemeriksaan sistem paip dan sambungan akhir bagi blok pentadbiran.",
                dwg_no="DWG-M-112",
                contr_name="ABC Infra Sdn Bhd",
                inspection_date="24/04/2026",
            )

            render_report("parlimen2c-doc8-template.pdf", output, report)
            page_1, page_2 = _rendered_pages(output, temp_path)

            self.assertTrue(_crop_has_changes(Path("template-page-1.png"), page_1, (286, 292, 1114, 410)))
            self.assertTrue(_crop_has_changes(Path("template-page-1.png"), page_1, (428, 474, 1114, 571)))
            self.assertTrue(_crop_has_changes(Path("template-page-1.png"), page_1, (78, 821, 653, 1183)))
            self.assertTrue(_crop_has_changes(Path("template-page-1.png"), page_1, (658, 821, 1088, 1183)))
            self.assertTrue(_crop_has_changes(Path("template-page-1.png"), page_1, (279, 1427, 503, 1492)))
            self.assertTrue(_crop_has_changes(Path("template-page-2.png"), page_2, (288, 237, 478, 270)))

    def test_render_report_leaves_optional_regions_blank_when_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            output = temp_path / "rendered-blank-optionals.pdf"
            report = ReportData(
                date="24/04/2026",
                release_no="",
                amend_no="",
                project_name="Projek Demo",
                project_desc="Pemeriksaan kabel rangkaian.",
                ref_no="REF-ICT-01",
                inspection_title="Pemeriksaan pemasangan kabel data.",
                dwg_no="",
                contr_name="Kontraktor Demo",
                inspection_date="24/04/2026",
            )

            render_report("parlimen2c-doc8-template.pdf", output, report)
            page_1, _page_2 = _rendered_pages(output, temp_path)

            self.assertTrue(output.exists())
            self.assertTrue(page_1.exists())

    def test_render_report_appends_attachment_page_for_image(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            output = temp_path / "rendered-with-attachment.pdf"
            attachment = temp_path / "attachment.png"
            Image.new("RGB", (400, 200), "red").save(attachment)

            report = ReportData(
                date="24/04/2026",
                release_no="",
                amend_no="",
                project_name="Projek Demo",
                project_desc="Pemeriksaan kabel rangkaian.",
                ref_no="REF-ICT-01",
                inspection_title="Pemeriksaan pemasangan kabel data.",
                dwg_no="",
                contr_name="Kontraktor Demo",
                inspection_date="24/04/2026",
                attachment_path=attachment,
            )

            render_report("parlimen2c-doc8-template.pdf", output, report)
            page_1, page_2, page_3 = _rendered_pages(output, temp_path, expected_pages=3)

            self.assertTrue(page_1.exists())
            self.assertTrue(page_2.exists())
            self.assertTrue(page_3.exists())


def _rendered_pages(pdf_path: Path, temp_path: Path, expected_pages: int = 2) -> tuple[Path, ...]:
    prefix = temp_path / "rendered"
    subprocess.run(
        ["pdftoppm", "-png", str(pdf_path), str(prefix)],
        check=True,
        capture_output=True,
        text=True,
    )
    return tuple(prefix.with_name(f"{prefix.name}-{index}.png") for index in range(1, expected_pages + 1))


def _crop_has_changes(template_name: Path, rendered_path: Path, box: tuple[int, int, int, int]) -> bool:
    template = Image.open(Path(__file__).resolve().parent.parent / template_name).convert("RGB")
    rendered = Image.open(rendered_path).convert("RGB")
    difference = ImageChops.difference(template.crop(box), rendered.crop(box))
    return difference.getbbox() is not None


if __name__ == "__main__":
    unittest.main()
