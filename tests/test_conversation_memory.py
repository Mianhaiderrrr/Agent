import tempfile
import unittest
from pathlib import Path

from app.conversation_memory import ConversationMemoryError, ConversationStore


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = ConversationStore(Path(self.temp.name) / "memory.sqlite3")

    def test_persists_and_returns_ordered_history(self):
        self.store.append_exchange("desktop", "Hello", "Hi there")
        self.store.append_exchange("desktop", "Remember my project?", "CreatorStudio.")
        self.assertEqual(self.store.history("desktop"), [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
            {"role": "user", "content": "Remember my project?"},
            {"role": "assistant", "content": "CreatorStudio."},
        ])

    def test_conversations_are_isolated(self):
        self.store.append_exchange("one", "private one", "answer one")
        self.store.append_exchange("two", "private two", "answer two")
        self.assertEqual(len(self.store.history("one")), 2)
        self.assertNotIn("private two", str(self.store.history("one")))

    def test_history_is_bounded_to_last_twelve_messages(self):
        for number in range(8):
            self.store.append_exchange("desktop", f"question {number}", f"answer {number}")
        history = self.store.history("desktop")
        self.assertEqual(len(history), 12)
        self.assertEqual(history[0]["content"], "question 2")
        self.assertEqual(history[-1]["content"], "answer 7")

    def test_invalid_conversation_id_is_rejected(self):
        with self.assertRaises(ConversationMemoryError):
            self.store.history("../outside")

    def test_clear_removes_only_selected_conversation(self):
        self.store.append_exchange("one", "hello", "hi")
        self.store.append_exchange("two", "hello", "hi")
        self.assertEqual(self.store.clear("one"), 2)
        self.assertEqual(self.store.history("one"), [])
        self.assertEqual(len(self.store.history("two")), 2)

    def test_oversized_message_is_rejected(self):
        with self.assertRaises(ConversationMemoryError):
            self.store.append_exchange("desktop", "x" * 12001, "answer")


if __name__ == "__main__":
    unittest.main()
