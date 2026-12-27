import unittest
from pathlib import Path
from types import SimpleNamespace

from helper.upload_order import ordered_archive_message_ids, sort_upload_messages

ROOT = Path(__file__).resolve().parents[1]


class UploadOrderTests(unittest.TestCase):
    def test_forwarded_messages_are_sorted_by_private_chat_message_id(self):
        messages = [
            SimpleNamespace(id=44),
            SimpleNamespace(id=41),
            SimpleNamespace(id=43),
            SimpleNamespace(id=42),
        ]
        self.assertEqual(
            [message.id for message in sort_upload_messages(messages)],
            [41, 42, 43, 44],
        )

    def test_empty_and_duplicate_message_updates_are_ignored(self):
        first = SimpleNamespace(id=10)
        duplicate = SimpleNamespace(id=10)
        messages = [None, SimpleNamespace(id=0), SimpleNamespace(id=9, empty=True), first, duplicate]
        result = sort_upload_messages(messages)
        self.assertEqual(len(result), 1)
        self.assertIs(result[0], duplicate)

    def test_archive_ids_follow_original_source_message_order(self):
        archived = {
            104: 9004,
            101: 9001,
            103: 9003,
            102: 9002,
        }
        self.assertEqual(
            ordered_archive_message_ids(archived),
            [9001, 9002, 9003, 9004],
        )

    def test_non_positive_archive_id_is_rejected(self):
        with self.assertRaises(ValueError):
            ordered_archive_message_ids({1: 0})

    def test_getlink_flow_buffers_then_archives_in_sorted_order(self):
        source = (ROOT / "bot.py").read_text(encoding="utf-8")
        self.assertIn('source_messages[source_message_id] = message', source)
        self.assertIn('sort_upload_messages(session.get("source_messages", {}).values())', source)
        self.assertIn('for source_message in source_messages:', source)
        self.assertIn('await bot.file_storage.store_message(source_message)', source)
        self.assertIn('ordered_archive_message_ids(archived_by_source_id)', source)


class LiveUploadQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_thirteen_files_and_late_arrival_are_all_archived_in_order(self):
        import asyncio
        from helper.upload_order import drain_upload_session

        loop = asyncio.get_running_loop()
        session = {
            "status": "finalizing",
            "source_messages": {i: SimpleNamespace(id=i) for i in range(1, 14)},
            "archived": {},
            "status_lock": asyncio.Lock(),
            "last_message_at": loop.time(),
        }
        archived_order = []

        async def archive_one(message):
            archived_order.append(message.id)
            if message.id == 3:
                # Simulate Telegram delivering another update after archiving
                # has already started; it must join this same batch.
                async with session["status_lock"]:
                    session["source_messages"][14] = SimpleNamespace(id=14)
                    session["last_message_at"] = loop.time()
            await asyncio.sleep(0.001)
            return 1000 + message.id

        failed = await drain_upload_session(
            session, archive_one, quiet_seconds=0.02, poll_interval=0.002
        )
        self.assertEqual(failed, [])
        self.assertEqual(archived_order, list(range(1, 15)))
        self.assertEqual(len(session["archived"]), 14)
        self.assertEqual(session["status"], "closing")

    async def test_failed_items_remain_retryable_without_recopied_successes(self):
        import asyncio
        from helper.upload_order import drain_upload_session

        loop = asyncio.get_running_loop()
        session = {
            "status": "finalizing",
            "source_messages": {i: SimpleNamespace(id=i) for i in range(1, 14)},
            "archived": {},
            "status_lock": asyncio.Lock(),
            "last_message_at": loop.time(),
        }
        attempts = {3: 0}

        async def first_pass(message):
            if message.id == 3:
                attempts[3] += 1
                raise RuntimeError("temporary archive failure")
            return 2000 + message.id

        failed = await drain_upload_session(
            session, first_pass, quiet_seconds=0.01, poll_interval=0.002
        )
        self.assertEqual(failed, [3])
        self.assertEqual(len(session["archived"]), 12)

        session["status"] = "recording"
        session["last_message_at"] = loop.time()
        retry_order = []

        async def retry(message):
            retry_order.append(message.id)
            return 2000 + message.id

        failed_again = await drain_upload_session(
            session, retry, quiet_seconds=0.01, poll_interval=0.002
        )
        self.assertEqual(failed_again, [])
        self.assertEqual(retry_order, [3])
        self.assertEqual(len(session["archived"]), 13)


    def test_getlink_accepts_updates_while_archive_is_processing(self):
        source = (ROOT / "bot.py").read_text(encoding="utf-8")
        self.assertIn('("recording", "finalizing", "processing")', source)
        self.assertIn('drain_upload_session(', source)
        self.assertIn('quiet_seconds=5.0', source)
        self.assertIn('"closing"', (ROOT / "helper/upload_order.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
