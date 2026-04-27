# JKR Doc 8 Automation

Telegram bot untuk menjana borang `JKR.PK(O).04-8` terus ke PDF menggunakan template `parlimen2c-doc8-template.pdf`.

Reka bentuk utama dikekalkan daripada `initial-doc-automation`:

- long-polling Telegram bot
- draft/session dalam SQLite
- semakan akhir dengan butang inline
- setiap jana menghasilkan revision PDF baharu
- upload revision ke Nextcloud dan pulangkan share URL
- arkib dan pemulihan laporan

Perbezaan utama:

- tiada DOCX
- tiada aliran isu/gambar berulang
- borang diisi sebagai satu set medan tetap yang dipadankan terus ke template JKR Doc 8

## Struktur utama

- `telegram_bot.py` mengurus polling Telegram, review flow, revisions, dan housekeeping
- `telegram_flow.py` mengurus langkah pengisian medan borang
- `telegram_ui.py` mentakrifkan medan, keyboard, dan teks UI
- `report_generator.py` menjana PDF berlapis di atas imej halaman template
- `draft_store.py` menyimpan draft, revisions, dan housekeeping SQLite
- `nextcloud_client.py` upload fail PDF dan cipta public share link

## Setup

1. Pastikan Python 3.13+ tersedia.
2. Pasang dependencies:

```bash
python3 -m pip install -r requirements.txt
```

3. Sediakan `.env`:

- `TELEGRAM_BOT_TOKEN`
- `NEXTCLOUD_BASE_URL`
- `NEXTCLOUD_USERNAME`
- `NEXTCLOUD_APP_PASSWORD`
- Optional: `NEXTCLOUD_UPLOAD_DIR`
- Optional: `DATA_DIR`
- Optional: `RUNTIME_DIR`
- Optional: `DATABASE_PATH`
- Optional: `DRAFTS_DIR`
- Optional: `BACKUP_DIR`
- Optional: `RETENTION_PERIOD_DAYS`
- Optional: `ARCHIVED_REPORT_RETENTION_DAYS`
- Optional: `AUTO_ARCHIVE_ACTIVE_REPORT_DAYS`
- Optional: `JKR_DOC8_HEADER_FONT_SIZE`
- Optional: `JKR_DOC8_FIELD_FONT_SIZE`
- Optional: `JKR_DOC8_SMALL_FIELD_FONT_SIZE`
- Optional: `JKR_DOC8_TABLE_FONT_SIZE`
- Optional: `JKR_DOC8_LINE_SPACING`

4. Jalankan bot:

```bash
python3 telegram_bot.py
```

## Telegram flow

1. Hantar `/start`
2. Isi semua medan yang diminta satu demi satu
3. Untuk medan pilihan, balas `/skip`
4. Untuk medan pilihan tetap seperti `Bidang kerja`, `Jenis rujukan`, dan `Keputusan pemeriksaan`, pilih melalui papan kekunci
5. Di skrin semakan:
   - `Jana PDF`
   - `Edit Butiran`
   - `Lihat PDF`
   - `Arkib`
   - `Padam Borang`

## Medan yang diisi

- Tarikh dokumen
- No. keluaran
- No. pindaan
- Nama projek
- Bidang kerja
- Butiran lain-lain jika dipilih
- Keterangan kerja / uji saksi
- Tarikh dan masa sedia diperiksa
- No. rujukan
- Baru / Ulangan
- No. rujukan lama jika ulangan
- Tajuk pemeriksaan
- No. lukisan
- Nama kontraktor
- Tarikh perakuan kontraktor
- Tarikh dan masa diperiksa
- Keputusan pemeriksaan
- Ulasan JKR / Perunding

## Docker

```bash
docker compose up -d --build
```

Selepas perubahan kod atau `.env`, restart servis supaya proses bot memuat semula tetapan:

```bash
docker compose up -d
```

Jika perubahan font tidak berkesan dalam container tetapi berkesan bila menjalankan `python3 telegram_bot.py` secara terus, rebuild image dan recreate container supaya pakej font dalam `Dockerfile` dipasang:

```bash
docker compose build --no-cache
docker compose up -d --force-recreate
```

Staging:

```bash
docker compose -f docker-compose.staging.yml up -d --build
```

## Backup

Manual SQLite backup:

```bash
./scripts/backup_db.sh
```

## Local tests

```bash
python3 -m unittest tests/test_report_generator.py tests/test_telegram_bot.py tests/test_draft_store.py
```

## CLI render example

Payload JSON:

```json
{
  "date": "24/04/2026",
  "release_no": "3",
  "amend_no": "1",
  "project_name": "Projek Demo",
  "work_category": "SIVIL",
  "other_work_category": "",
  "project_description": "Pemeriksaan kerja awalan.",
  "ready_date": "24/04/2026",
  "ready_time": "10:30",
  "reference_number": "PKP-24-04-001",
  "inspection_round": "BARU",
  "previous_reference_number": "",
  "inspection_title": "Pemeriksaan struktur asas.",
  "drawing_number": "DWG-S-01",
  "contractor_name": "ABC Infra Sdn Bhd",
  "contractor_date": "24/04/2026",
  "inspected_date": "24/04/2026",
  "inspected_time": "15:00",
  "compliance_status": "MEMATUHI",
  "reviewer_comment": "Kerja mematuhi spesifikasi."
}
```

Render:

```bash
python3 report_generator.py payload.json --output output/jkr-doc-8.pdf
```
