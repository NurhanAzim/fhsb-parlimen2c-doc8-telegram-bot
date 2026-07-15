from __future__ import annotations

import json
import logging
import os
import signal
import time
import traceback
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from bot_state import Session
from control_interface import ControlInterface
from draft_store import DraftStore
from nextcloud_client import NextcloudClient, sanitize_filename_part
from report_generator import ReportData, render_report
from telegram_flow import (
    ConversationHooks,
    _ensure_persisted_session,
    _handle_edit_command,
    _handle_edit_field,
    _handle_field_input,
    _prompt_current_field,
    _prompt_edit_field,
    _resume_draft,
)
from telegram_ui import (
    ARCHIVED_CALLBACK_PREFIX,
    AUTHOR_OPTIONS,
    BOT_COMMANDS,
    DRAFT_CALLBACK_PREFIX,
    FIELD_LABELS,
    REVIEW_CALLBACK_PREFIX,
    archived_reports_keyboard,
    archived_reports_text,
    back_to_review_keyboard,
    delete_report_confirmation_keyboard,
    drafts_keyboard,
    drafts_text,
    expired_revision_prefix,
    field_selection_keyboard,
    format_timestamp,
    help_text,
    parse_callback_data,
    remove_reply_keyboard,
    review_keyboard,
    review_text,
    revision_keyboard,
    revision_status_label,
)


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger(__name__)

POLL_TIMEOUT_SECONDS = 30
HOUSEKEEPING_INTERVAL_SECONDS = 3600
ENV_PATH = Path(".env")
TEMPLATE_PATH = Path("parlimen2c-doc8-template.pdf")
ARCHIVED_REPORT_RETENTION_DAYS_DEFAULT = 30
AUTO_ARCHIVE_ACTIVE_REPORT_DAYS_DEFAULT = 0

SEED_PEOPLE: list[tuple[str, str]] = list(AUTHOR_OPTIONS)

__all__ = [
    "ARCHIVED_CALLBACK_PREFIX",
    "DRAFT_CALLBACK_PREFIX",
    "REVIEW_CALLBACK_PREFIX",
    "TelegramBotClient",
    "_archived_visible_cutoff_iso",
    "_build_output_path",
    "_draft_display_number",
    "_ensure_persisted_session",
    "_handle_callback_query",
    "_review_text",
    "_show_report_revisions",
]


class TelegramBotClient:
    def __init__(self, token: str) -> None:
        self.token = token
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.file_url = f"https://api.telegram.org/file/bot{token}"

    def request(self, method: str, **kwargs) -> dict:
        response = requests.post(f"{self.base_url}/{method}", timeout=60, **kwargs)
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            raise RuntimeError(payload.get("description", f"Telegram API error on {method}"))
        return payload["result"]

    def get_updates(self, offset: int | None) -> list[dict]:
        payload = {"timeout": POLL_TIMEOUT_SECONDS, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            payload["offset"] = offset
        return self.request("getUpdates", json=payload)

    def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> dict:
        payload = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.request("sendMessage", json=payload)

    def edit_message_text(self, chat_id: int, message_id: int, text: str, reply_markup: dict | None = None) -> dict:
        payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.request("editMessageText", json=payload)

    def delete_message(self, chat_id: int, message_id: int) -> dict:
        return self.request("deleteMessage", json={"chat_id": chat_id, "message_id": message_id})

    def download_file(self, file_id: str, destination: Path) -> Path:
        file_info = self.request("getFile", json={"file_id": file_id})
        file_path = file_info["file_path"]
        response = requests.get(f"{self.file_url}/{file_path}", timeout=60)
        response.raise_for_status()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(response.content)
        return destination

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> dict:
        payload = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        return self.request("answerCallbackQuery", json=payload)

    def set_my_commands(self) -> None:
        self.request("setMyCommands", json={"commands": BOT_COMMANDS})


def main() -> None:
    _load_dotenv(ENV_PATH)

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is required.")
    if not TEMPLATE_PATH.exists():
        raise SystemExit(f"Template not found: {TEMPLATE_PATH}")

    data_dir = Path(os.getenv("DATA_DIR", "data")).resolve()
    runtime_dir = Path(os.getenv("RUNTIME_DIR", "runtime")).resolve()
    db_path = Path(os.getenv("DATABASE_PATH", str(data_dir / "bot.db"))).resolve()
    drafts_dir = Path(os.getenv("DRAFTS_DIR", str(data_dir / "drafts"))).resolve()
    backup_dir = Path(os.getenv("BACKUP_DIR", str(data_dir / "backups"))).resolve()
    retention_days = int(os.getenv("RETENTION_PERIOD_DAYS", "14"))
    archived_report_retention_days = int(os.getenv("ARCHIVED_REPORT_RETENTION_DAYS", str(ARCHIVED_REPORT_RETENTION_DAYS_DEFAULT)))
    auto_archive_active_report_days = int(
        os.getenv("AUTO_ARCHIVE_ACTIVE_REPORT_DAYS", str(AUTO_ARCHIVE_ACTIVE_REPORT_DAYS_DEFAULT))
    )

    data_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    drafts_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    store = DraftStore(db_path=db_path, drafts_dir=drafts_dir, backup_dir=backup_dir)
    nextcloud = _load_nextcloud_client()
    client = TelegramBotClient(token)
    client.set_my_commands()

    interface = ControlInterface(
        db_path=db_path,
        drafts_dir=drafts_dir,
        token=os.getenv("MANAGEMENT_TOKEN", "").strip(),
        seed_people=SEED_PEOPLE,
        port=int(os.getenv("MGMT_PORT", "8080")),
        quota_fn=lambda: nextcloud.get_quota(),
    )
    interface.start()

    def _handle_sigterm(*_args: object) -> None:
        interface.stop()
        raise SystemExit("Received SIGTERM")

    signal.signal(signal.SIGTERM, _handle_sigterm)

    _run_housekeeping(store, nextcloud, retention_days, archived_report_retention_days, auto_archive_active_report_days)
    next_housekeeping_at = time.monotonic() + HOUSEKEEPING_INTERVAL_SECONDS
    sessions: dict[int, Session] = {}
    next_offset: int | None = None

    while True:
        try:
            if time.monotonic() >= next_housekeeping_at:
                _run_housekeeping(store, nextcloud, retention_days, archived_report_retention_days, auto_archive_active_report_days)
                next_housekeeping_at = time.monotonic() + HOUSEKEEPING_INTERVAL_SECONDS

            updates = client.get_updates(next_offset)
            for update in updates:
                next_offset = update["update_id"] + 1
                _handle_update(
                    client,
                    nextcloud,
                    store,
                    update,
                    sessions,
                    retention_days,
                    archived_report_retention_days,
                )
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            interface.record_error(exc, traceback.format_exc())
            LOGGER.exception("Polling loop failed; retrying shortly.")
            time.sleep(3)


def _handle_update(
    client: TelegramBotClient,
    nextcloud: NextcloudClient,
    store: DraftStore,
    update: dict,
    sessions: dict[int, Session],
    retention_days: int,
    archived_report_retention_days: int,
) -> None:
    callback_query = update.get("callback_query")
    if callback_query:
        _handle_callback_query(client, nextcloud, store, callback_query, sessions, archived_report_retention_days)
        return

    message = update.get("message")
    if not message:
        return

    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()

    if text == "/start":
        session = Session(chat_id=chat_id, stage="field", field_index=0, data={})
        sessions[chat_id] = session
        _prompt_current_field(client, session, prefix="Borang JKR Doc 8 baharu dimulakan.\n\n")
        return

    if text in {"/drafts", "/reports"}:
        _show_drafts(client, store, chat_id)
        return

    if text == "/archived":
        _show_archived_reports(client, store, chat_id, archived_report_retention_days)
        return

    if text.startswith("/edit"):
        _handle_edit_command(client, store, sessions, chat_id, text, CONVERSATION_HOOKS)
        return

    if text == "/help":
        client.send_message(chat_id, help_text(retention_days, archived_report_retention_days))
        return

    session = sessions.get(chat_id)
    if session is None:
        client.send_message(chat_id, "Tiada borang aktif. Hantar /start atau /reports.")
        return

    if text == "/cancel":
        _cancel_session(client, store, sessions, session)
        return

    if session.stage == "field":
        _handle_field_input(client, store, session, text, CONVERSATION_HOOKS)
        return

    if session.stage == "attachment":
        _handle_attachment_input(client, store, session, message, text, CONVERSATION_HOOKS)
        return

    if session.stage == "edit_field":
        _handle_edit_field(client, store, session, text, CONVERSATION_HOOKS)
        return

    if session.stage == "review":
        client.send_message(chat_id, "Semakan menggunakan butang. Gunakan panel semakan yang dihantar bot.")
        return

    client.send_message(chat_id, "Keadaan sesi tidak dikenali. Hantar /cancel dan mula semula.")


def _handle_callback_query(
    client: TelegramBotClient,
    nextcloud: NextcloudClient,
    store: DraftStore,
    callback_query: dict,
    sessions: dict[int, Session],
    archived_report_retention_days: int,
) -> None:
    message = callback_query.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    callback_id = callback_query["id"]
    data = callback_query.get("data", "")

    if not chat_id:
        client.answer_callback_query(callback_id)
        return

    action, value = parse_callback_data(data)

    if action == "draft_edit" and isinstance(value, int):
        draft_number = _draft_display_number(store, chat_id, value)
        if draft_number is None:
            client.answer_callback_query(callback_id, "Borang tidak dijumpai.")
            client.send_message(chat_id, "Borang itu tidak lagi wujud dalam senarai semasa.")
            return
        session = store.load_report(chat_id, value)
        if session is None:
            client.answer_callback_query(callback_id, "Borang tidak dijumpai.")
            client.send_message(chat_id, f"Borang #{draft_number} tidak dijumpai.")
            return
        client.answer_callback_query(callback_id, f"Membuka borang #{draft_number}...")
        _delete_message_if_possible(client, chat_id, message.get("message_id"))
        sessions[chat_id] = session
        _resume_draft(client, store, session, CONVERSATION_HOOKS, prefix=f"Borang #{draft_number} dibuka.\n\n")
        return

    if action == "archived_edit" and isinstance(value, int):
        session = store.load_report_with_status(
            chat_id,
            value,
            statuses=("archived",),
            archived_visible_cutoff_iso=_archived_visible_cutoff_iso(archived_report_retention_days),
        )
        if session is None:
            client.answer_callback_query(callback_id, "Borang arkib tidak dijumpai.")
            client.send_message(chat_id, "Borang arkib itu tidak lagi wujud.")
            return
        client.answer_callback_query(callback_id, f"Membuka R-{value}...")
        _delete_message_if_possible(client, chat_id, message.get("message_id"))
        sessions[chat_id] = session
        _resume_draft(client, store, session, CONVERSATION_HOOKS, prefix=f"Borang arkib R-{value} dibuka.\n\n")
        return

    if action == "draft_list":
        client.answer_callback_query(callback_id)
        _show_drafts(client, store, chat_id)
        return

    if action == "archived_list":
        client.answer_callback_query(callback_id)
        _show_archived_reports(client, store, chat_id, archived_report_retention_days)
        return

    if not data.startswith(f"{REVIEW_CALLBACK_PREFIX}:"):
        client.answer_callback_query(callback_id)
        return

    session = sessions.get(chat_id)
    if session is None:
        client.answer_callback_query(callback_id, "Sesi sudah tamat.")
        return

    session.review_message_id = message.get("message_id") or session.review_message_id
    store.save_session(session)

    if action == "generate":
        client.answer_callback_query(callback_id, "Menjana PDF...")
        _set_review_message(client, store, session, "Menjana PDF...", None)
        revision_number = _finish_report(nextcloud, store, session)
        _show_report_revisions(client, store, session, prefix=f"PDF revision {revision_number} telah dijana.\n\n")
        return

    if action == "back":
        client.answer_callback_query(callback_id)
        session.stage = "review"
        session.edit_field_key = None
        store.save_session(session)
        _show_review(client, store, session)
        return

    if action == "show":
        client.answer_callback_query(callback_id)
        _show_review(client, store, session)
        return

    if action == "show_revisions":
        client.answer_callback_query(callback_id)
        _show_report_revisions(client, store, session)
        return

    if action == "expired_revision" and isinstance(value, int):
        client.answer_callback_query(callback_id, "Revision itu sudah luput.")
        _show_report_revisions(client, store, session, prefix=expired_revision_prefix(value))
        return

    if action == "archive":
        client.answer_callback_query(callback_id, "Mengarkib borang...")
        if session.draft_id is not None:
            store.archive_report(session.chat_id, session.draft_id)
        _delete_message_if_possible(client, session.chat_id, session.review_message_id)
        sessions.pop(chat_id, None)
        client.send_message(chat_id, "Borang telah diarkibkan.")
        return

    if action == "restore":
        client.answer_callback_query(callback_id, "Memulihkan borang...")
        if session.draft_id is not None:
            store.restore_report(session.chat_id, session.draft_id)
            session.report_status = "active"
            store.save_session(session, status="active")
        _show_review(client, store, session, prefix="Borang telah dipulihkan ke senarai aktif.\n\n")
        return

    if action == "delete_report":
        client.answer_callback_query(callback_id)
        session.stage = "confirm_delete_report"
        store.save_session(session)
        _set_review_message(
            client,
            store,
            session,
            "Anda pasti mahu padam borang ini?\nTindakan ini tidak boleh dibatalkan.",
            delete_report_confirmation_keyboard(),
        )
        return

    if action == "confirm_delete_report":
        client.answer_callback_query(callback_id, "Memadam borang...")
        _cancel_session(client, store, sessions, session)
        return

    if action == "cancel_delete_report":
        client.answer_callback_query(callback_id)
        session.stage = "review"
        store.save_session(session)
        _show_review(client, store, session, prefix="Padam borang dibatalkan.\n\n")
        return

    if action == "select_field" and isinstance(value, str):
        if value not in session.data and value not in FIELD_LABELS:
            client.answer_callback_query(callback_id, "Medan tidak sah.")
            return
        client.answer_callback_query(callback_id)
        session.stage = "edit_field"
        session.edit_field_key = value
        store.save_session(session)
        _set_review_message(client, store, session, "Butiran sedang dikemas kini. Jawab pada mesej baharu di chat.", back_to_review_keyboard())
        _prompt_edit_field(client, session, value)
        return

    if action == "menu_fields":
        client.answer_callback_query(callback_id)
        _set_review_message(client, store, session, "Pilih butiran borang yang mahu diubah:", field_selection_keyboard(session.data))
        return

    if action == "attachment":
        client.answer_callback_query(callback_id)
        session.stage = "attachment"
        store.save_session(session)
        _set_review_message(client, store, session, "Hantar lampiran pilihan untuk muka surat 3 sebagai imej atau PDF. Balas /skip untuk buang atau tiada lampiran.", back_to_review_keyboard())
        client.send_message(session.chat_id, "Hantar lampiran pilihan untuk muka surat 3 sebagai imej atau PDF. Balas /skip untuk buang atau tiada lampiran.")
        return

    client.answer_callback_query(callback_id)
    _show_review(client, store, session)


def _finish_report(nextcloud: NextcloudClient, store: DraftStore, session: Session) -> int:
    payload = dict(session.data)
    if session.attachment_path is not None:
        payload["attachment_path"] = str(session.attachment_path)
    report = ReportData.from_dict(payload)
    pdf_path = _build_output_path(session.workspace, report)
    render_report(TEMPLATE_PATH, pdf_path, report)
    share = nextcloud.upload_and_share(pdf_path, pdf_path.name)
    revision_number = store.record_revision(
        draft_id=session.draft_id or 0,
        payload_json=_report_payload_json(report),
        remote_path=share.remote_path,
        share_id=share.share_id,
        share_url=share.share_url,
    )
    _delete_transient_outputs(pdf_path)
    return revision_number


def _cancel_session(client: TelegramBotClient, store: DraftStore, sessions: dict[int, Session], session: Session) -> None:
    if session.draft_id is not None:
        store.delete_report(session.chat_id, session.draft_id)
    _delete_message_if_possible(client, session.chat_id, session.review_message_id)
    sessions.pop(session.chat_id, None)
    client.send_message(session.chat_id, "Borang dipadam. Hantar /start untuk mula semula.")


def _show_drafts(client: TelegramBotClient, store: DraftStore, chat_id: int) -> None:
    drafts = store.list_reports(chat_id)
    if not drafts:
        client.send_message(chat_id, "Tiada borang aktif. Hantar /start untuk mula baharu.")
        return
    client.send_message(chat_id, drafts_text(drafts), reply_markup=drafts_keyboard(drafts))


def _show_archived_reports(
    client: TelegramBotClient,
    store: DraftStore,
    chat_id: int,
    archived_report_retention_days: int,
) -> None:
    reports = store.list_archived_reports(chat_id, visible_cutoff_iso=_archived_visible_cutoff_iso(archived_report_retention_days))
    if not reports:
        client.send_message(chat_id, "Tiada borang arkib.")
        return
    client.send_message(chat_id, archived_reports_text(reports), reply_markup=archived_reports_keyboard(reports))


def _show_report_revisions(
    client: TelegramBotClient,
    store: DraftStore,
    session: Session,
    prefix: str = "",
) -> None:
    if session.draft_id is None:
        _show_review(client, store, session)
        return

    revisions = store.list_report_revisions(session.draft_id)
    if not revisions:
        _set_review_message(client, store, session, "Belum ada PDF revision untuk borang ini.", back_to_review_keyboard())
        return

    lines = [f"PDF revision untuk {_draft_label_for_session(session)}:"]
    for revision in revisions:
        lines.append(f"Revision {revision.revision_number} | {revision_status_label(revision.status)} | {format_timestamp(revision.created_at)}")
    _set_review_message(client, store, session, f"{prefix}" + "\n".join(lines), revision_keyboard(revisions))


def _review_text(session: Session) -> str:
    review_data = dict(session.data)
    review_data["_attachment_label"] = session.attachment_path.name if session.attachment_path else "-"
    return review_text(review_data, _draft_label_for_session(session), session.report_status)


def _show_review(client: TelegramBotClient, store: DraftStore, session: Session, prefix: str = "") -> None:
    session.display_number = _draft_display_number(store, session.chat_id, session.draft_id)
    old_message_id = session.review_message_id
    result = client.send_message(session.chat_id, f"{prefix}{_review_text(session)}", reply_markup=review_keyboard(session.report_status))
    session.review_message_id = result["message_id"]
    store.save_session(session)

    if old_message_id and old_message_id != session.review_message_id:
        try:
            client.delete_message(session.chat_id, old_message_id)
        except Exception:
            LOGGER.debug("Failed to delete previous review message %s", old_message_id, exc_info=True)


def _set_review_message(
    client: TelegramBotClient,
    store: DraftStore,
    session: Session,
    text: str,
    reply_markup: dict | None,
) -> None:
    if session.review_message_id is None:
        result = client.send_message(session.chat_id, text, reply_markup=reply_markup)
        session.review_message_id = result["message_id"]
        store.save_session(session)
        return
    try:
        client.edit_message_text(session.chat_id, session.review_message_id, text, reply_markup=reply_markup)
    except Exception as exc:
        if "message is not modified" in str(exc).lower():
            return
        result = client.send_message(session.chat_id, text, reply_markup=reply_markup)
        session.review_message_id = result["message_id"]
        store.save_session(session)


def _dismiss_reply_keyboard(client: TelegramBotClient, chat_id: int) -> None:
    try:
        result = client.send_message(chat_id, "\u2060", reply_markup=remove_reply_keyboard())
        client.delete_message(chat_id, result["message_id"])
    except Exception:
        LOGGER.debug("Failed to dismiss reply keyboard for chat %s", chat_id, exc_info=True)


CONVERSATION_HOOKS = ConversationHooks(show_review=_show_review, dismiss_reply_keyboard=_dismiss_reply_keyboard)


def _delete_message_if_possible(client: TelegramBotClient, chat_id: int, message_id: int | None) -> None:
    if not message_id:
        return
    try:
        client.delete_message(chat_id, message_id)
    except Exception:
        LOGGER.debug("Failed to delete message %s in chat %s", message_id, chat_id, exc_info=True)


def _archived_visible_cutoff_iso(archived_report_retention_days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=archived_report_retention_days)).isoformat()


def _draft_display_number(store: DraftStore, chat_id: int, draft_id: int | None) -> int | None:
    if draft_id is None:
        return None
    drafts = store.list_drafts(chat_id)
    for number, draft in enumerate(drafts, start=1):
        if draft.draft_id == draft_id:
            return number
    return None


def _draft_label_for_session(session: Session) -> str:
    return f"borang R-{session.draft_id}" if session.draft_id is not None else "borang"


def _build_output_name(report: ReportData) -> str:
    date = _truncate_filename_part(sanitize_filename_part(report.date.replace("/", "-")), 24)
    project = _truncate_filename_part(sanitize_filename_part(report.project_name), 80)
    reference = _truncate_filename_part(sanitize_filename_part(report.ref_no), 32)
    return f"jkr-doc-8-{date}-{project}-{reference}.pdf"


def _build_output_path(workspace: Path, report: ReportData) -> Path:
    return workspace / _build_output_name(report)


def _truncate_filename_part(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    truncated = value[:max_length].rstrip("-._")
    return truncated or value[:max_length]


def _report_payload_json(report: ReportData) -> str:
    payload = asdict(report)
    if report.attachment_path is not None:
        payload["attachment_path"] = str(report.attachment_path)
    return json.dumps(payload)


def _delete_transient_outputs(*paths: Path) -> None:
    for path in paths:
        try:
            if path.exists():
                path.unlink()
        except Exception:
            LOGGER.debug("Failed to delete transient output %s", path, exc_info=True)


def _run_housekeeping(
    store: DraftStore,
    nextcloud: NextcloudClient,
    retention_days: int,
    archived_report_retention_days: int,
    auto_archive_active_report_days: int,
) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
    expired = store.list_expired_generated_files(cutoff)
    for record in expired:
        try:
            if record.share_id:
                nextcloud.delete_share(record.share_id)
            nextcloud.delete_file(record.remote_path)
            store.mark_generated_file_deleted(record.record_id)
        except Exception:
            LOGGER.exception("Failed housekeeping for generated file record %s", record.record_id)

    if auto_archive_active_report_days > 0:
        archive_active_cutoff = (datetime.now(timezone.utc) - timedelta(days=auto_archive_active_report_days)).isoformat()
        archived_ids = store.auto_archive_stale_reports(archive_active_cutoff)
        if archived_ids:
            LOGGER.info("Auto-archived %s stale active report(s)", len(archived_ids))

    archive_cutoff = (datetime.now(timezone.utc) - timedelta(days=archived_report_retention_days)).isoformat()
    cleanup_targets = store.list_reports_for_asset_cleanup(archive_cutoff)
    for target in cleanup_targets:
        try:
            store.cleanup_report_assets(target.draft_id, target.workspace)
        except Exception:
            LOGGER.exception("Failed local asset cleanup for report %s", target.draft_id)


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _load_nextcloud_client() -> NextcloudClient:
    base_url = os.getenv("NEXTCLOUD_BASE_URL", "").strip()
    username = os.getenv("NEXTCLOUD_USERNAME", "").strip()
    password = os.getenv("NEXTCLOUD_APP_PASSWORD", "").strip()
    upload_dir = os.getenv("NEXTCLOUD_UPLOAD_DIR", "JkrDoc8").strip()
    missing = [
        name
        for name, value in {
            "NEXTCLOUD_BASE_URL": base_url,
            "NEXTCLOUD_USERNAME": username,
            "NEXTCLOUD_APP_PASSWORD": password,
        }.items()
        if not value
    ]
    if missing:
        raise SystemExit(f"Missing Nextcloud config: {', '.join(missing)}")
    return NextcloudClient(base_url=base_url, username=username, password=password, upload_dir=upload_dir)


def _handle_attachment_input(
    client: TelegramBotClient,
    store: DraftStore,
    session: Session,
    message: dict,
    text: str,
    hooks: ConversationHooks,
) -> None:
    normalized = text.strip()
    if normalized == "/skip":
        if session.attachment_path and session.attachment_path.exists():
            try:
                session.attachment_path.unlink()
            except Exception:
                LOGGER.debug("Failed to remove attachment %s", session.attachment_path, exc_info=True)
        session.attachment_path = None
        session.stage = "review"
        store.save_session(session)
        hooks.dismiss_reply_keyboard(client, session.chat_id)
        hooks.show_review(client, store, session, prefix="Lampiran dibuang atau tiada lampiran.\n\n")
        return

    file_id, suffix = _extract_attachment_file(message)
    if file_id is None:
        client.send_message(session.chat_id, "Hantar imej atau PDF sebagai lampiran, atau balas /skip.")
        return

    _ensure_persisted_session(store, session)
    attachment_path = session.workspace / f"attachment-page-3{suffix}"
    client.download_file(file_id, attachment_path)
    session.attachment_path = attachment_path
    store.save_session(session)
    session.stage = "review"
    store.save_session(session)
    hooks.dismiss_reply_keyboard(client, session.chat_id)
    hooks.show_review(client, store, session, prefix=f"Lampiran disimpan: {attachment_path.name}\n\n")


def _extract_attachment_file(message: dict) -> tuple[str | None, str]:
    photos = message.get("photo") or []
    if photos:
        return photos[-1]["file_id"], ".jpg"

    document = message.get("document")
    if not document:
        return None, ""

    mime_type = (document.get("mime_type") or "").lower()
    extension = Path(document.get("file_name") or "attachment.bin").suffix.lower()
    if mime_type.startswith("image/"):
        return document["file_id"], extension or ".jpg"
    if mime_type == "application/pdf" or extension == ".pdf":
        return document["file_id"], ".pdf"
    return None, ""


if __name__ == "__main__":
    main()
