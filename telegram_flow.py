from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from bot_state import Session
from draft_store import DraftStore, DraftSummary
from telegram_ui import (
    FIELD_BY_KEY,
    FIELD_LABELS,
    FIELDS,
    SKIP_COMMAND,
    FieldSpec,
    back_to_review_keyboard,
    choice_reply_keyboard,
    choice_value_for_label,
    field_prompt,
    remove_reply_keyboard,
    visible_fields,
)


DATE_PATTERN = re.compile(r"(0[1-9]|[12][0-9]|3[01])/(0[1-9]|1[0-2])/\d{4}")


@dataclass(frozen=True, slots=True)
class ConversationHooks:
    show_review: Callable[..., None]
    dismiss_reply_keyboard: Callable[..., None]


def _handle_edit_command(
    client: Any,
    store: DraftStore,
    sessions: dict[int, Session],
    chat_id: int,
    text: str,
    hooks: ConversationHooks,
) -> None:
    match = re.fullmatch(r"/edit\s+(\d+)", text)
    if not match:
        client.send_message(chat_id, "Format: /edit <nombor laporan>. Contoh: /edit 1")
        return

    report_number = int(match.group(1))
    resolved = _resolve_draft_by_number(store, chat_id, report_number)
    if resolved is None:
        client.send_message(chat_id, f"Borang #{report_number} tidak dijumpai.")
        return

    report_id, _summary = resolved
    session = store.load_report(chat_id, report_id)
    if session is None:
        client.send_message(chat_id, f"Borang #{report_number} tidak dijumpai.")
        return

    sessions[chat_id] = session
    _resume_draft(client, store, session, hooks, prefix=f"Borang #{report_number} dibuka.\n\n")


def _handle_field_input(client: Any, store: DraftStore, session: Session, text: str, hooks: ConversationHooks) -> None:
    field = _field_for_session(session)
    if field is None:
        _enter_review(client, store, session, hooks)
        return

    value = _parse_field_input(client, session, field, text)
    if value is None:
        return

    _ensure_persisted_session(store, session)
    _apply_field_value(session, field.key, value)

    if session.stage == "edit_field":
        session.edit_field_key = None
        session.stage = "review"
        store.save_session(session)
        hooks.show_review(client, store, session, prefix=f"{FIELD_LABELS[field.key]} telah dikemas kini.\n\n")
        return

    next_index = _next_visible_field_index(field.key, session.data)
    if next_index is None:
        store.save_session(session)
        session.stage = "attachment"
        store.save_session(session)
        hooks.dismiss_reply_keyboard(client, session.chat_id)
        client.send_message(session.chat_id, "Hantar lampiran pilihan untuk muka surat 3 dalam bentuk imej atau PDF. Balas /skip jika tiada.")
        return

    session.field_index = next_index
    session.stage = "field"
    store.save_session(session)
    _prompt_current_field(client, session)


def _handle_edit_field(client: Any, store: DraftStore, session: Session, text: str, hooks: ConversationHooks) -> None:
    _handle_field_input(client, store, session, text, hooks)


def _resume_draft(
    client: Any,
    store: DraftStore,
    session: Session,
    hooks: ConversationHooks,
    prefix: str = "",
) -> None:
    session.stage = "review"
    session.edit_field_key = None
    store.save_session(session)
    hooks.show_review(client, store, session, prefix=prefix)


def _enter_review(client: Any, store: DraftStore, session: Session, hooks: ConversationHooks) -> None:
    session.stage = "review"
    session.edit_field_key = None
    store.save_session(session)
    hooks.dismiss_reply_keyboard(client, session.chat_id)
    hooks.show_review(client, store, session)


def _ensure_persisted_session(store: DraftStore, session: Session) -> None:
    if session.draft_id is not None:
        return

    persisted = store.create_report(session.chat_id)
    session.draft_id = persisted.draft_id
    session.workspace = persisted.workspace
    store.save_session(session)


def _resolve_draft_by_number(store: DraftStore, chat_id: int, display_number: int) -> tuple[int, DraftSummary] | None:
    drafts = store.list_drafts(chat_id)
    if display_number < 1 or display_number > len(drafts):
        return None
    summary = drafts[display_number - 1]
    return summary.draft_id, summary


def _prompt_current_field(client: Any, session: Session, prefix: str = "") -> None:
    field = _field_for_session(session)
    if field is None:
        client.send_message(session.chat_id, "Semua butiran telah lengkap.")
        return

    visible = visible_fields(session.data)
    position = next(index for index, item in enumerate(visible, start=1) if item.key == field.key)
    prompt = prefix + field_prompt(field, position, len(visible))
    if field.choices:
        client.send_message(session.chat_id, prompt, reply_markup=choice_reply_keyboard(field))
        return
    client.send_message(session.chat_id, prompt, reply_markup=remove_reply_keyboard())


def _prompt_edit_field(client: Any, session: Session, field_key: str) -> None:
    field = FIELD_BY_KEY[field_key]
    prompt = f"Masukkan nilai baharu untuk {field.label}.\n{field.guidance}"
    if field.optional and not field.choices:
        prompt += f"\nBalas {SKIP_COMMAND} jika mahu kosongkan."
    if field.choices:
        client.send_message(session.chat_id, prompt, reply_markup=choice_reply_keyboard(field))
        return
    client.send_message(session.chat_id, prompt, reply_markup=remove_reply_keyboard())


def _field_for_session(session: Session) -> FieldSpec | None:
    if session.stage == "edit_field" and session.edit_field_key:
        return FIELD_BY_KEY.get(session.edit_field_key)
    if session.field_index >= len(FIELDS):
        return None
    field = FIELDS[session.field_index]
    if field.visible_if is None or field.visible_if(session.data):
        return field
    next_index = _next_visible_index(session.field_index + 1, session.data)
    if next_index is None:
        return None
    session.field_index = next_index
    return FIELDS[next_index]


def _next_visible_index(start: int, data: dict[str, str]) -> int | None:
    for index in range(start, len(FIELDS)):
        field = FIELDS[index]
        if field.visible_if is None or field.visible_if(data):
            return index
    return None


def _next_visible_field_index(field_key: str, data: dict[str, str]) -> int | None:
    current_index = next(index for index, field in enumerate(FIELDS) if field.key == field_key)
    return _next_visible_index(current_index + 1, data)


def _parse_field_input(client: Any, session: Session, field: FieldSpec, text: str) -> str | None:
    normalized = text.strip()
    if field.choices:
        value = choice_value_for_label(field, normalized)
        if value is None:
            client.send_message(
                session.chat_id,
                "Pilih nilai menggunakan papan kekunci yang disediakan.",
                reply_markup=choice_reply_keyboard(field),
            )
            return None
        return value

    if normalized == SKIP_COMMAND and field.optional:
        return ""

    if not normalized:
        client.send_message(session.chat_id, "Medan ini perlu diisi.")
        return None

    if field.key.endswith("_date") or field.key == "date":
        if not DATE_PATTERN.fullmatch(normalized):
            client.send_message(session.chat_id, f"Tarikh tidak sah. {field.guidance}")
            return None

    return normalized


def _apply_field_value(session: Session, key: str, value: str) -> None:
    session.data[key] = value


__all__ = [
    "ConversationHooks",
    "_ensure_persisted_session",
    "_handle_edit_command",
    "_handle_edit_field",
    "_handle_field_input",
    "_prompt_current_field",
    "_prompt_edit_field",
    "_resume_draft",
]
