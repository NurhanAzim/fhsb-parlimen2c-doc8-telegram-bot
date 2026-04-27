from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bot_state import Session
from draft_store import DraftStore
from report_generator import ReportData
from telegram_bot import _build_output_path, _handle_callback_query, _show_report_revisions
from telegram_flow import ConversationHooks, _ensure_persisted_session, _handle_field_input


class TelegramFlowTest(unittest.TestCase):
    def test_field_flow_enters_review_after_all_required_fields(self) -> None:
        class FakeClient:
            def __init__(self) -> None:
                self.messages: list[tuple[int, str, dict | None]] = []

            def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> dict:
                self.messages.append((chat_id, text, reply_markup))
                return {"message_id": len(self.messages)}

            def delete_message(self, chat_id: int, message_id: int) -> dict:
                return {}

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = DraftStore(db_path=root / "bot.db", drafts_dir=root / "drafts")
            client = FakeClient()
            review_calls: list[str] = []

            def show_review(_client: object, _store: DraftStore, session: Session, prefix: str = "") -> None:
                review_calls.append(prefix)
                session.stage = "review"

            hooks = ConversationHooks(show_review=show_review, dismiss_reply_keyboard=lambda _c, _i: None)
            session = Session(chat_id=99, stage="field", field_index=0, data={})

            inputs = [
                "24/04/2026",
                "/skip",
                "/skip",
                "Projek Demo",
                "Pemeriksaan paip utama",
                "REF-001",
                "Tajuk pemeriksaan demo",
                "/skip",
                "Kontraktor Demo",
                "24/04/2026",
            ]

            for value in inputs:
                _handle_field_input(client, store, session, value, hooks)

            self.assertEqual(session.stage, "attachment")
            self.assertEqual(session.data["ref_no"], "REF-001")
            self.assertEqual(session.data["dwg_no"], "")
            self.assertEqual(session.data["inspection_date"], "24/04/2026")
            self.assertEqual(review_calls, [])

    def test_ensure_persisted_session_creates_draft_once(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = DraftStore(db_path=root / "bot.db", drafts_dir=root / "drafts")
            session = Session(chat_id=1, workspace=root / "runtime")

            _ensure_persisted_session(store, session)
            first_id = session.draft_id
            _ensure_persisted_session(store, session)

            self.assertIsNotNone(first_id)
            self.assertEqual(session.draft_id, first_id)
            self.assertEqual(len(store.list_reports(chat_id=1)), 1)


class TelegramBotCallbackTest(unittest.TestCase):
    class FakeClient:
        def __init__(self) -> None:
            self.messages: list[tuple[int, str, dict | None]] = []
            self.callback_answers: list[tuple[str, str | None]] = []
            self.deleted_messages: list[tuple[int, int]] = []

        def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> dict:
            self.messages.append((chat_id, text, reply_markup))
            return {"message_id": len(self.messages)}

        def edit_message_text(self, chat_id: int, message_id: int, text: str, reply_markup: dict | None = None) -> dict:
            self.messages.append((chat_id, text, reply_markup))
            return {"message_id": message_id}

        def delete_message(self, chat_id: int, message_id: int) -> dict:
            self.deleted_messages.append((chat_id, message_id))
            return {}

        def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> dict:
            self.callback_answers.append((callback_query_id, text))
            return {}

    class FakeNextcloud:
        pass

    def test_build_output_path_uses_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            payload = ReportData(
                date="24/04/2026",
                release_no="",
                amend_no="",
                project_name="Projek Demo",
                project_desc="Desc",
                ref_no="REF-123",
                inspection_title="Title",
                dwg_no="",
                contr_name="Kontraktor",
                inspection_date="24/04/2026",
            )
            path = _build_output_path(workspace, payload)
            self.assertEqual(path.suffix, ".pdf")

    def test_build_output_path_truncates_long_filename_parts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            payload = ReportData(
                date="24/04/2026",
                release_no="",
                amend_no="",
                project_name="LOREM IPSUM DOLOR SIT AMET CONSECTETUR ADIPISCING ELIT MAURIS NEC ACCUMSAN TURPIS IN TEMPOR SEM PROIN QUIS SAGITTIS ANTE NULLA PORTTITOR PLACERAT ELIT",
                project_desc="DESC",
                ref_no="12-1R3EF-1231D",
                inspection_title="TITLE",
                dwg_no="",
                contr_name="KONTRAKTOR",
                inspection_date="24/04/2026",
            )
            path = _build_output_path(workspace, payload)
            self.assertEqual(path.suffix, ".pdf")
            self.assertLess(len(path.name), 140)

    def test_delete_report_requires_confirmation_before_removal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = DraftStore(db_path=root / "bot.db", drafts_dir=root / "drafts")
            session = store.create_report(chat_id=1)
            session.review_message_id = 44
            session.data["project_name"] = "Demo"
            store.save_session(session)
            sessions = {1: session}
            client = self.FakeClient()

            _handle_callback_query(
                client,
                self.FakeNextcloud(),
                store,
                {"id": "cb-1", "data": "review:delete_report", "message": {"message_id": 44, "chat": {"id": 1}}},
                sessions,
                archived_report_retention_days=30,
            )

            self.assertIn(1, sessions)
            self.assertEqual(session.stage, "confirm_delete_report")
            self.assertIn("Anda pasti mahu padam borang ini?", client.messages[-1][1])

            _handle_callback_query(
                client,
                self.FakeNextcloud(),
                store,
                {"id": "cb-2", "data": "review:confirm_delete_report", "message": {"message_id": 44, "chat": {"id": 1}}},
                sessions,
                archived_report_retention_days=30,
            )

            self.assertNotIn(1, sessions)
            self.assertEqual(len(store.list_reports(chat_id=1)), 0)
            self.assertEqual(client.messages[-1][1], "Borang dipadam. Hantar /start untuk mula semula.")

    def test_show_report_revisions_formats_revision_list(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = DraftStore(db_path=root / "bot.db", drafts_dir=root / "drafts")
            session = store.create_report(chat_id=1)
            session.data["project_name"] = "Demo"
            store.save_session(session)
            store.record_revision(
                draft_id=session.draft_id or 0,
                payload_json="{}",
                remote_path="JkrDoc8/report-1.pdf",
                share_id="share-1",
                share_url="https://cloud.example.com/s/rev1",
            )
            client = self.FakeClient()

            _show_report_revisions(client, store, session)

            self.assertEqual(len(client.messages), 1)
            self.assertIn("PDF revision untuk borang R-", client.messages[0][1])
            self.assertIn("Revision 1 | Tersedia |", client.messages[0][1])


if __name__ == "__main__":
    unittest.main()
