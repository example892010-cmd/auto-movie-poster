import unittest
from unittest.mock import AsyncMock, MagicMock

from helper.state_store import StateStore


class FsubStatisticsTests(unittest.IsolatedAsyncioTestCase):
    def make_store(self):
        client = MagicMock()
        client.edit_message_text = AsyncMock()
        client.send_message = AsyncMock()
        client.pin_chat_message = AsyncMock()
        return StateStore(client, archive_channel_id=0)

    async def test_request_counts_are_unique_and_channel_specific(self):
        store = self.make_store()
        store.save_state = AsyncMock()

        await store.record_fsub_join_request(-1001, 10)
        await store.record_fsub_join_request(-1001, 10)
        await store.record_fsub_join_request(-1001, 11)
        await store.record_fsub_join_request(-1002, 10)

        self.assertEqual(store.get_fsub_counts(-1001)["requests"], 2)
        self.assertEqual(store.get_fsub_counts(-1002)["requests"], 1)
        self.assertEqual(store.get_fsub_counts(-1001)["pending"], 2)

    async def test_acceptance_requires_a_previously_recorded_request(self):
        store = self.make_store()
        store.save_state = AsyncMock()

        await store.record_fsub_member(-1001, 99, accepted=True)
        self.assertEqual(store.get_fsub_counts(-1001)["accepted"], 0)

        await store.record_fsub_join_request(-1001, 10)
        await store.record_fsub_member(-1001, 10, accepted=True)
        await store.record_fsub_member(-1001, 10, accepted=True)
        counts = store.get_fsub_counts(-1001)
        self.assertEqual(counts["requests"], 1)
        self.assertEqual(counts["accepted"], 1)
        self.assertEqual(counts["pending"], 0)

    async def test_normal_join_counts_are_unique_and_separate(self):
        store = self.make_store()
        store.save_state = AsyncMock()

        await store.record_fsub_member(-1001, 10)
        await store.record_fsub_member(-1001, 10)
        await store.record_fsub_member(-1001, 12)

        self.assertEqual(store.get_fsub_counts(-1001)["joined"], 2)
        self.assertEqual(store.get_fsub_counts(-1002)["joined"], 0)


if __name__ == "__main__":
    unittest.main()
