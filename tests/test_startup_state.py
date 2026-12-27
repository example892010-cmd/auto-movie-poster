import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from helper.state_store import StateStore, STATE_TAG


class TestStartupState(unittest.IsolatedAsyncioTestCase):
    async def test_startup_imports_existing_pinned_state_without_history(self):
        mock_client = MagicMock()
        mock_client.get_chat_history = MagicMock(side_effect=Exception("BOT_METHOD_INVALID"))

        pinned_msg = MagicMock()
        pinned_msg.id = 1234
        pinned_msg.text = f"{STATE_TAG}\n" + json.dumps({"admins": [999], "stats": {"total_users": 10}})

        chat_obj = MagicMock()
        chat_obj.pinned_message = pinned_msg
        mock_client.get_chat = AsyncMock(return_value=chat_obj)
        mock_client.get_messages = AsyncMock(return_value=None)
        mock_client.send_message = AsyncMock()
        mock_client.pin_chat_message = AsyncMock()

        with tempfile.TemporaryDirectory() as workdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(workdir)
                store = StateStore(mock_client, archive_channel_id=-1001234567890)
                await store.load_state()
                self.assertEqual(store.get("admins"), [999])
                self.assertEqual(store.get_stats()["total_users"], 10)
                self.assertEqual(store.state_message_id, 1234)
                self.assertFalse(mock_client.send_message.await_count)
                store.close()
            finally:
                os.chdir(old_cwd)

        mock_client.get_chat_history.assert_not_called()

    async def test_brand_new_deployment_creates_and_pins_initial_state(self):
        mock_client = MagicMock()
        mock_client.get_chat = AsyncMock(return_value=SimpleNamespace(pinned_message=None))
        mock_client.get_messages = AsyncMock(return_value=None)
        mock_client.send_message = AsyncMock(return_value=SimpleNamespace(id=4321))
        mock_client.pin_chat_message = AsyncMock(return_value=True)
        mock_client.get_chat_history = MagicMock(side_effect=AssertionError("history is unsupported"))

        with tempfile.TemporaryDirectory() as workdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(workdir)
                store = StateStore(mock_client, archive_channel_id=-1001234567890)
                self.assertTrue(store.database.is_pristine())

                await store.load_state()

                self.assertEqual(store.get("admins"), [])
                self.assertEqual(store.get_fsub_channels(), [])
                self.assertEqual(store.get("users"), [])
                self.assertEqual(store.get_stats()["total_files"], 0)
                self.assertEqual(store.state_message_id, 4321)
                self.assertEqual(store.revision, 1)
                mock_client.send_message.assert_awaited_once()
                sent_text = mock_client.send_message.await_args.kwargs["text"]
                self.assertIn(STATE_TAG, sent_text)
                mock_client.pin_chat_message.assert_awaited_once_with(
                    chat_id=-1001234567890,
                    message_id=4321,
                    both_sides=True,
                )

                snapshot, revision = store.database.load_state()
                self.assertEqual(revision, 1)
                self.assertEqual(snapshot["_state_message_id"], 4321)
                store.close()
            finally:
                os.chdir(old_cwd)

        mock_client.get_chat_history.assert_not_called()

    async def test_first_run_requires_bot_to_pin_the_recovery_message(self):
        mock_client = MagicMock()
        mock_client.get_chat = AsyncMock(return_value=SimpleNamespace(pinned_message=None))
        mock_client.get_messages = AsyncMock(return_value=None)
        mock_client.send_message = AsyncMock(return_value=SimpleNamespace(id=4322))
        mock_client.pin_chat_message = AsyncMock(side_effect=RuntimeError("PIN_FORBIDDEN"))

        with tempfile.TemporaryDirectory() as workdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(workdir)
                store = StateStore(mock_client, archive_channel_id=-1001234567890)
                with self.assertRaisesRegex(RuntimeError, "Pin Messages permission"):
                    await store.load_state()
                mock_client.send_message.assert_awaited_once()
                mock_client.pin_chat_message.assert_awaited_once()
                store.close()
            finally:
                os.chdir(old_cwd)

    async def test_missing_state_does_not_bootstrap_when_archive_channel_is_unavailable(self):
        mock_client = MagicMock()
        mock_client.get_chat = AsyncMock(side_effect=RuntimeError("CHAT_ADMIN_REQUIRED"))
        mock_client.get_messages = AsyncMock(return_value=None)
        mock_client.send_message = AsyncMock()
        mock_client.pin_chat_message = AsyncMock()
        mock_client.get_chat_history = MagicMock(side_effect=AssertionError("history is unsupported"))

        with tempfile.TemporaryDirectory() as workdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(workdir)
                store = StateStore(mock_client, archive_channel_id=-1001234567890)
                with self.assertRaisesRegex(RuntimeError, "safe first-run initialization"):
                    await store.load_state()
                mock_client.send_message.assert_not_awaited()
                mock_client.pin_chat_message.assert_not_awaited()
                store.close()
            finally:
                os.chdir(old_cwd)

        mock_client.get_chat_history.assert_not_called()

    async def test_missing_snapshot_does_not_bootstrap_over_existing_sqlite_records(self):
        mock_client = MagicMock()
        mock_client.get_chat = AsyncMock(return_value=SimpleNamespace(pinned_message=None))
        mock_client.get_messages = AsyncMock(return_value=None)
        mock_client.send_message = AsyncMock()
        mock_client.pin_chat_message = AsyncMock()

        with tempfile.TemporaryDirectory() as workdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(workdir)
                store = StateStore(mock_client, archive_channel_id=-1001234567890)
                store.database.set_app_setting("url_shortener", "enabled", True)
                self.assertFalse(store.database.is_pristine())
                with self.assertRaisesRegex(RuntimeError, "safe first-run initialization"):
                    await store.load_state()
                mock_client.send_message.assert_not_awaited()
                store.close()
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
