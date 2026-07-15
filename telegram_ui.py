from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from draft_store import DraftSummary, GeneratedFileRecord


REVIEW_CALLBACK_PREFIX = "review"
DRAFT_CALLBACK_PREFIX = "draft"
ARCHIVED_CALLBACK_PREFIX = "archived"
SKIP_COMMAND = "/skip"
BOT_COMMANDS = [
    {"command": "start", "description": "Mula borang JKR Doc 8 baharu"},
    {"command": "reports", "description": "Senarai borang aktif"},
    {"command": "archived", "description": "Senarai borang arkib"},
    {"command": "edit", "description": "Buka semula borang ikut nombor"},
    {"command": "cancel", "description": "Padam borang semasa"},
    {"command": "help", "description": "Tunjuk panduan ringkas"},
]

AUTHOR_OPTIONS: list[tuple[str, str]] = [
    ("MUHAMMAD ADAM BIN JAFFRY", "DEVOPS ENGINEER"),
    ("DZAHIRUDDIN BIN DZULKIFLEE", "ASSOCIATE ENGINEER"),
    ("SYAMSUL RIZAL BIN BAKRI", "SENIOR ENGINEER"),
    ("ZAILAH BINTI BUANG", "PROJECT EXECUTIVE"),
    ("AHMAD FARHAN", "PROJECT ENGINEER"),
    ("KHAIRUL ANUAR JOHARI", "TECHNICAL DIRECTOR"),
]


@dataclass(frozen=True, slots=True)
class FieldSpec:
    key: str
    label: str
    guidance: str
    optional: bool = False
    choices: tuple[tuple[str, str], ...] = ()
    visible_if: Callable[[dict[str, str]], bool] | None = None
    multiline: bool = False


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("date", "Tarikh dokumen", "Format: DD/MM/YYYY. Contoh: 24/04/2026"),
    FieldSpec("release_no", "No. keluaran", f"Isi nombor keluaran atau {SKIP_COMMAND} jika kosong.", optional=True),
    FieldSpec("amend_no", "No. pindaan", f"Isi nombor pindaan atau {SKIP_COMMAND} jika kosong.", optional=True),
    FieldSpec("project_name", "Nama projek", "Masukkan nama projek penuh seperti pada borang.", multiline=True),
    FieldSpec("project_desc", "Keterangan kerja atau uji saksi", "Terangkan kerja yang hendak diperiksa.", multiline=True),
    FieldSpec("ref_no", "No. rujukan", "Masukkan nombor rujukan semasa."),
    FieldSpec("inspection_title", "Tajuk pemeriksaan", "Masukkan tajuk pemeriksaan dan rujukan dokumen.", multiline=True),
    FieldSpec("dwg_no", "No. lukisan", f"Masukkan nombor lukisan atau {SKIP_COMMAND} jika tiada.", optional=True, multiline=True),
    FieldSpec("contr_name", "Nama kontraktor", "Masukkan nama pihak kontraktor."),
    FieldSpec("inspection_date", "Tarikh tandatangan", "Format: DD/MM/YYYY. Contoh: 24/04/2026"),
)

FIELD_BY_KEY = {field.key: field for field in FIELDS}
FIELD_LABELS = {field.key: field.label for field in FIELDS}
FIELD_GUIDANCE = {field.key: field.guidance for field in FIELDS}
def visible_fields(data: dict[str, str]) -> list[FieldSpec]:
    return [field for field in FIELDS if field.visible_if is None or field.visible_if(data)]


def field_choices(field: FieldSpec) -> list[str]:
    return [label for _, label in field.choices]


def choice_value_for_label(field: FieldSpec, text: str) -> str | None:
    normalized = text.strip()
    for key, label in field.choices:
        if normalized == label:
            return key
    return None


def choice_label(value: str) -> str:
    return value


def format_field_value(key: str, value: str) -> str:
    if not value:
        return "-"
    return choice_label(value)


def field_prompt(field: FieldSpec, position: int, total: int) -> str:
    suffix = f" Balas {SKIP_COMMAND} jika kosong." if field.optional and not field.choices else ""
    return f"{position}/{total}. Masukkan {field.label} ({field.key}).\n{field.guidance}{suffix}"


def choice_reply_keyboard(field: FieldSpec) -> dict:
    rows = [[{"text": label}] for _, label in field.choices]
    return {"keyboard": rows, "resize_keyboard": True, "one_time_keyboard": True}


def remove_reply_keyboard() -> dict:
    return {"remove_keyboard": True}


def _button(text: str, callback_data: str) -> dict:
    return {"text": text, "callback_data": callback_data}


def _url_button(text: str, url: str) -> dict:
    return {"text": text, "url": url}


def drafts_text(drafts: list[DraftSummary]) -> str:
    lines = ["Borang aktif:"]
    for draft in drafts:
        project = draft.project_name or "(belum diisi)"
        date = draft.date or "-"
        lines.append(f"R-{draft.draft_id} | {project} | {date}")
    lines.append("")
    lines.append("Tekan butang Buka atau guna /edit <nombor laporan>.")
    return "\n".join(lines)


def drafts_keyboard(drafts: list[DraftSummary]) -> dict:
    rows = [[_button(f"Buka R-{draft.draft_id}", f"{DRAFT_CALLBACK_PREFIX}:edit:{draft.draft_id}")] for draft in drafts]
    rows.append([_button("Muat Semula", f"{DRAFT_CALLBACK_PREFIX}:list")])
    return {"inline_keyboard": rows}


def archived_reports_text(reports: list[DraftSummary]) -> str:
    lines = ["Borang arkib:"]
    for report in reports:
        project = report.project_name or "(belum diisi)"
        date = report.date or "-"
        lines.append(f"R-{report.draft_id} | {project} | {date}")
    lines.append("")
    lines.append("Tekan butang Buka untuk lihat atau pulihkan borang arkib.")
    return "\n".join(lines)


def archived_reports_keyboard(reports: list[DraftSummary]) -> dict:
    rows = [[_button(f"Buka R-{report.draft_id}", f"{ARCHIVED_CALLBACK_PREFIX}:edit:{report.draft_id}")] for report in reports]
    rows.append([_button("Muat Semula", f"{ARCHIVED_CALLBACK_PREFIX}:list")])
    return {"inline_keyboard": rows}


def review_text(session_data: dict[str, str], draft_label: str, status: str) -> str:
    visible = visible_fields(session_data)
    lines = [f"Semakan {draft_label}:", f"Status: {'Diarkibkan' if status == 'archived' else 'Aktif'}", ""]
    for index, field in enumerate(visible, start=1):
        lines.append(f"{index}. {field.label}: {format_field_value(field.key, session_data.get(field.key, ''))}")
    lines.append(f"{len(visible) + 1}. Lampiran muka surat 3: {session_data.get('_attachment_label', '-')}")
    lines.append("")
    lines.append("Gunakan butang di bawah untuk semak, ubah, atau jana PDF.")
    return "\n".join(lines)


def review_keyboard(report_status: str) -> dict:
    if report_status == "archived":
        return {
            "inline_keyboard": [
                [_button("Lihat PDF", f"{REVIEW_CALLBACK_PREFIX}:show_revisions"), _button("Pulih", f"{REVIEW_CALLBACK_PREFIX}:restore")],
                [_button("Padam Borang", f"{REVIEW_CALLBACK_PREFIX}:delete_report")],
                [_button("Muat Semula", f"{REVIEW_CALLBACK_PREFIX}:show")],
            ]
        }
    return {
        "inline_keyboard": [
            [_button("Jana PDF", f"{REVIEW_CALLBACK_PREFIX}:generate"), _button("Edit Butiran", f"{REVIEW_CALLBACK_PREFIX}:menu_fields")],
            [_button("Lampiran", f"{REVIEW_CALLBACK_PREFIX}:attachment")],
            [_button("Lihat PDF", f"{REVIEW_CALLBACK_PREFIX}:show_revisions"), _button("Arkib", f"{REVIEW_CALLBACK_PREFIX}:archive")],
            [_button("Padam Borang", f"{REVIEW_CALLBACK_PREFIX}:delete_report")],
            [_button("Muat Semula", f"{REVIEW_CALLBACK_PREFIX}:show")],
        ]
    }


def field_selection_keyboard(data: dict[str, str]) -> dict:
    rows = [
        [_button(f"{index}. {field.label}", f"{REVIEW_CALLBACK_PREFIX}:field:{field.key}")]
        for index, field in enumerate(visible_fields(data), start=1)
    ]
    rows.append([_button("Kembali", f"{REVIEW_CALLBACK_PREFIX}:back")])
    return {"inline_keyboard": rows}


def back_to_review_keyboard() -> dict:
    return {"inline_keyboard": [[_button("Kembali ke Semakan", f"{REVIEW_CALLBACK_PREFIX}:back")]]}


def delete_report_confirmation_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [_button("Ya, Padam Borang", f"{REVIEW_CALLBACK_PREFIX}:confirm_delete_report")],
            [_button("Batal", f"{REVIEW_CALLBACK_PREFIX}:cancel_delete_report")],
        ]
    }


def revision_keyboard(revisions: list[GeneratedFileRecord]) -> dict:
    rows = []
    for revision in revisions:
        if revision.status == "available":
            rows.append([_url_button(f"Revision {revision.revision_number}", revision.share_url)])
        else:
            rows.append([_button(f"Revision {revision.revision_number} (luput)", f"{REVIEW_CALLBACK_PREFIX}:expired_revision:{revision.revision_number}")])
    rows.append([_button("Kembali", f"{REVIEW_CALLBACK_PREFIX}:back")])
    return {"inline_keyboard": rows}


def revision_status_label(status: str) -> str:
    return {"available": "Tersedia", "expired": "Luput"}.get(status, status)


def expired_revision_prefix(revision_number: int) -> str:
    return (
        f"Revision {revision_number} telah luput dan fail PDF itu sudah dipadam.\n"
        "Pilih revision lain yang masih tersedia, atau tekan Kembali untuk jana PDF baharu.\n\n"
    )


def format_timestamp(value: str) -> str:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%d/%m/%Y %H:%M")


def parse_callback_data(data: str) -> tuple[str, str | int | None]:
    parts = data.split(":")
    if len(parts) < 2:
        return "unknown", None

    prefix, action = parts[0], parts[1]
    if prefix == REVIEW_CALLBACK_PREFIX:
        if action in {
            "generate",
            "back",
            "show",
            "menu_fields",
            "attachment",
            "show_revisions",
            "archive",
            "restore",
            "delete_report",
            "confirm_delete_report",
            "cancel_delete_report",
        }:
            return action, None
        if action == "expired_revision" and len(parts) >= 3 and parts[2].isdigit():
            return "expired_revision", int(parts[2])
        if action == "field" and len(parts) >= 3:
            return "select_field", parts[2]
        return "unknown", None

    if prefix == DRAFT_CALLBACK_PREFIX:
        if action == "list":
            return "draft_list", None
        if action == "edit" and len(parts) >= 3 and parts[2].isdigit():
            return "draft_edit", int(parts[2])

    if prefix == ARCHIVED_CALLBACK_PREFIX:
        if action == "list":
            return "archived_list", None
        if action == "edit" and len(parts) >= 3 and parts[2].isdigit():
            return "archived_edit", int(parts[2])

    return "unknown", None


def help_text(retention_days: int, archived_report_retention_days: int) -> str:
    return (
        "Arahan bot:\n"
        "/start - mula borang JKR Doc 8 baharu\n"
        "/reports - senarai borang aktif\n"
        "/archived - senarai borang arkib\n"
        "/edit <nombor> - buka semula borang aktif\n"
        "/cancel - padam borang semasa\n\n"
        "Format penting:\n"
        "- Tarikh: DD/MM/YYYY\n"
        f"- Medan pilihan kosong gunakan {SKIP_COMMAND} jika dibenarkan\n"
        "- Bot hanya minta medan yang memang ditanda dengan placeholder <> dalam template\n\n"
        "Aliran kerja:\n"
        "- Bot kutip nilai untuk placeholder template satu demi satu\n"
        "- Di semakan akhir, ubah mana-mana butiran dengan butang Edit Butiran\n"
        "- Setiap jana akan menghasilkan revision PDF baharu\n"
        f"- Revision PDF disimpan sekitar {retention_days} hari sebelum luput\n"
        f"- Borang arkib kekal boleh dipulihkan sekitar {archived_report_retention_days} hari\n"
    )
