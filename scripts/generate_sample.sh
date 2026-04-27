#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUTPUT_PDF="${1:-/tmp/jkr-sample-${STAMP}.pdf}"
OUTPUT_PREFIX="${OUTPUT_PDF%.pdf}"

cd "$ROOT_DIR"

python3 - <<'PY' "$OUTPUT_PDF"
from pathlib import Path
import sys

from report_generator import ReportData, render_report

output = Path(sys.argv[1])
render_report(
    "parlimen2c-doc8-template.pdf",
    output,
    ReportData(
        date="3 Januari 2025",
        release_no="08",
        amend_no="00",
        project_name="CADANGAN KERJA-KERJA NAIK TARAF DAN BAIK PULIH BANGUNAN PARLIMEN MALAYSIA FASA 2C(II) TERMASUK KERJA PEMBAIKAN STRUKTUR, NAIK TARAF KEMUDAHAN ICT, PENGGANTIAN SISTEM SOKONGAN MEKANIKAL, DAN KERJA-KERJA BERKAITAN DI BLOK MENARA, BLOK PARKIR, DAN KAWASAN SOKONGAN BERHAMPIRAN",
        project_desc="KERJA-KERJA PEMASANGAN KABEL CAT6A, PENYUSUNAN SEMULA LALUAN KABEL, PENYEDIAAN TRAY BAHARU, PENAMATAN DI PATCH PANEL, PELABELAN PORT, DAN UJIAN KETERSAMBUNGAN RANGKAIAN BAGI KESELURUHAN ZON PEJABAT SERTA RUANG SOKONGAN TEKNIKAL DI BLOK MENARA",
        ref_no="E/FHSB/ICT/L8/168",
        inspection_title="KERJA-KERJA PEMASANGAN KABEL CAT6A, PENYEDIAAN DAN PENAMATAN PATCH PANEL, PENGUJIAN KETERSAMBUNGAN RANGKAIAN, PELABELAN SEMULA PORT, DAN PENGESAHAN KEMASAN LALUAN KABEL DI BLOK MENARA ARAS 14 SERTA RUANG KOMUNIKASI BERKAITAN",
        dwg_no="HQL/CKE/UPICT/2020/23",
        contr_name="FARHAN",
        inspection_date="19/6/25",
    ),
)
print(output)
PY

if command -v pdftoppm >/dev/null 2>&1; then
  pdftoppm -png "$OUTPUT_PDF" "$OUTPUT_PREFIX" >/dev/null 2>&1 || true
fi

echo "$OUTPUT_PDF"
