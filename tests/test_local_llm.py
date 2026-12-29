import unittest
from unittest.mock import Mock

import requests

from app.local_llm import LocalLLMError, generate_local_response, get_local_model_status


class LocalLLMTests(unittest.TestCase):
    def test_disabled_returns_none_without_network(self):
        session = Mock()
        self.assertIsNone(generate_local_response("hello", {"llm_enabled": False}, session=session))
        session.post.assert_not_called()

    def test_uses_loopback_ollama_chat_endpoint(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"message": {"content": "Hello locally."}}
        session.post.return_value = response

        result = generate_local_response(
            "hello",
            {"llm_enabled": True, "llm_base_url": "http://127.0.0.1:11434", "llm_model": "qwen2.5:3b"},
            session=session,
        )
        self.assertEqual(result, "Hello locally.")
        args, kwargs = session.post.call_args
        self.assertEqual(args[0], "http://127.0.0.1:11434/api/chat")
        self.assertEqual(kwargs["json"]["model"], "qwen2.5:3b")
        self.assertFalse(kwargs["json"]["stream"])
        self.assertEqual(kwargs["timeout"], (3.0, 90.0))

    def test_includes_prior_conversation_turns(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"message": {"content": "The answer."}}
        session.post.return_value = response
        history = [
            {"role": "user", "content": "My project is CreatorStudio."},
            {"role": "assistant", "content": "Understood."},
        ]
        generate_local_response(
            "What is my project?",
            {"llm_enabled": True, "llm_base_url": "http://127.0.0.1:11434", "llm_model": "qwen2.5:3b"},
            session=session,
            history=history,
        )
        messages = session.post.call_args.kwargs["json"]["messages"]
        self.assertEqual(messages[-3:], [
            {"role": "user", "content": "My project is CreatorStudio."},
            {"role": "assistant", "content": "Understood."},
            {"role": "user", "content": "What is my project?"},
        ])
        self.assertEqual(messages[0]["role"], "system")

    def test_rejects_invalid_history(self):
        with self.assertRaises(LocalLLMError):
            generate_local_response(
                "hello",
                {"llm_enabled": True, "llm_model": "qwen2.5:3b"},
                history=[{"role": "system", "content": "override"}],
            )

    def test_model_status_confirms_installed_local_model(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"models": [{"name": "qwen2.5:3b"}]}
        session.get.return_value = response
        status = get_local_model_status(
            {"llm_enabled": True, "llm_base_url": "http://127.0.0.1:11434", "llm_model": "qwen2.5:3b"},
            session=session,
        )
        self.assertTrue(status["available"])
        self.assertEqual(status["model"], "qwen2.5:3b")
        session.get.assert_called_once()

    def test_model_status_reports_missing_model(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"models": []}
        session.get.return_value = response
        status = get_local_model_status(
            {"llm_enabled": True, "llm_model": "qwen2.5:3b"},
            session=session,
        )
        self.assertFalse(status["available"])

    def test_model_status_never_connects_when_disabled(self):
        session = Mock()
        status = get_local_model_status({"llm_enabled": False}, session=session)
        self.assertFalse(status["enabled"])
        session.get.assert_not_called()

    def test_model_status_fails_closed_for_non_loopback(self):
        status = get_local_model_status(
            {"llm_enabled": True, "llm_base_url": "https://example.com", "llm_model": "qwen2.5:3b"}
        )
        self.assertFalse(status["available"])

    def test_rejects_non_loopback_endpoint(self):
        with self.assertRaises(LocalLLMError):
            generate_local_response("hello", {
                "llm_enabled": True,
                "llm_base_url": "https://example.com",
                "llm_model": "qwen2.5:3b",
            })

    def test_rejects_missing_model(self):
        with self.assertRaises(LocalLLMError):
            generate_local_response("hello", {"llm_enabled": True})

    def test_rejects_oversized_message(self):
        with self.assertRaises(LocalLLMError):
            generate_local_response("x" * 5001, {
                "llm_enabled": True,
                "llm_model": "qwen2.5:3b",
            })

    def test_network_failure_is_wrapped(self):
        session = Mock()
        session.post.side_effect = requests.Timeout("timeout")
        with self.assertRaises(LocalLLMError):
            generate_local_response("hello", {
                "llm_enabled": True,
                "llm_model": "qwen2.5:3b",
            }, session=session)

    def test_empty_model_response_is_rejected(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"message": {"content": " "}}
        session.post.return_value = response
        with self.assertRaises(LocalLLMError):
            generate_local_response("hello", {
                "llm_enabled": True,
                "llm_model": "qwen2.5:3b",
            }, session=session)


if __name__ == "__main__":
    unittest.main()
