"""Kiểm thử chế độ LLM: phản hồi lỗi giả lập, parity test offline vs LLM, mặc định an toàn và tên mô hình."""

import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from urllib.error import URLError

from haui_chatbot.agent import Chatbot
from haui_chatbot.generation import DEFAULT_GEMINI_MODEL, Model, NUMBERS, validate_blocks
from main import ROOT, load_chatbot


CITATION_RE = re.compile(r"\[\d+\]")


def _extract_numbers(text: str) -> set[str]:
    return set(NUMBERS.findall(CITATION_RE.sub("", text)))


class SimulatedLLMFailureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = load_chatbot(enable_model=False).knowledge

    def _run_with_mock_http(self, side_effect_or_bytes, question="Điểm chuẩn CNTT HaUI năm 2026?"):
        model = Model("mock-gemini", "http://127.0.0.1:11434/v1/chat/completions", "fake-key")
        bot = Chatbot(self.kb, model)
        with patch("haui_chatbot.generation.build_opener") as make_opener:
            if isinstance(side_effect_or_bytes, Exception):
                make_opener.return_value.open.side_effect = side_effect_or_bytes
            else:
                resp = make_opener.return_value.open.return_value.__enter__.return_value
                resp.read.return_value = side_effect_or_bytes
            return bot.answer(question)

    def test_hallucinated_numbers_trigger_fallback(self):
        evidence = [{
            "title": "Điểm chuẩn Công nghệ thông tin năm 2026",
            "content": "Điểm trúng tuyển đại học chính quy 2026 ngành Công nghệ thông tin mã 7480201 là 22,00 điểm.",
            "year": 2026,
        }]
        for bad_text in (
            "Điểm trúng tuyển đại học chính quy 2026 ngành Công nghệ thông tin mã 7480201 là 25,50 điểm.",
            "Điểm trúng tuyển đại học chính quy 2027 ngành Công nghệ thông tin mã 7480201 là 22,00 điểm.",
            "Điểm trúng tuyển đại học chính quy 2026 ngành Công nghệ thông tin mã 7489999 là 22,00 điểm.",
            "Học phí ngành Công nghệ thông tin năm 2026 là 999.000 đồng một tín chỉ.",
        ):
            with self.subTest(bad_text=bad_text):
                self.assertIsNone(validate_blocks({"blocks": [{"source": 1, "text": bad_text}]}, evidence))

        payload = json.dumps({
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps({
                    "blocks": [{"source": 1, "text": "Điểm chuẩn Công nghệ thông tin năm 2026 là 29,50 điểm."}]
                })},
            }]
        }).encode()
        res = self._run_with_mock_http(payload)
        self.assertEqual(res["status"], "answered")
        self.assertEqual(res["mode"], "extractive")
        self.assertTrue(res["llm_fallback"])
        self.assertIn("22,00", res["answer"])
        self.assertTrue(any("Fallback trích xuất" in t["detail"] for t in res["trace"]))

    def test_missing_citations_and_truncated_responses_trigger_fallback(self):
        cases = [
            # Thiếu trích dẫn / blocks rỗng
            json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"blocks": []})}}]}).encode(),
            # Sai mã nguồn
            json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                "blocks": [{"source": 9, "text": "Điểm chuẩn Công nghệ thông tin năm 2026 là 22,00."}]
            })}}]}).encode(),
            # Bị cắt giữa chừng (finish_reason = length)
            json.dumps({"choices": [{"finish_reason": "length", "message": {"content": json.dumps({
                "blocks": [{"source": 1, "text": "Điểm chuẩn Công nghệ thông tin năm 2026 là 22,00."}]
            })}}]}).encode(),
            # Bị cắt giữa chừng (JSON vỡ)
            b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"blocks\\":[{\\"source\\":1,\\"text\\":\\"Dang noi do"}}]}',
            # Dấu câu lửng bị cắt cụt
            json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                "blocks": [{"source": 1, "text": "Điểm chuẩn Công nghệ thông tin năm 2026 là 22,00..."}]
            })}}]}).encode(),
        ]
        for raw in cases:
            res = self._run_with_mock_http(raw)
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["mode"], "extractive")
            self.assertTrue(res["llm_fallback"])
            self.assertIn("22,00", res["answer"])

    def test_network_error_and_timeout_trigger_fallback(self):
        for err in (URLError("network down"), TimeoutError("timed out"), OSError("connection reset")):
            with self.subTest(err=type(err).__name__):
                res = self._run_with_mock_http(err)
                self.assertEqual(res["status"], "answered")
                self.assertEqual(res["mode"], "extractive")
                self.assertTrue(res["llm_fallback"])
                self.assertIn("22,00", res["answer"])


class ParityAndSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.offline_bot = load_chatbot(enable_model=False)

    def test_parity_between_offline_and_simulated_llm(self):
        """Cùng bộ câu hỏi: offline và LLM giả lập cho cùng status, cùng nguồn và cùng dữ kiện số."""
        class FaithfulMockModel(Model):
            def synthesize(self, question, query, evidence, history=()):
                # Mô phỏng LLM tổng hợp trung thực từ đúng evidence được cung cấp
                blocks = [{"source": idx, "text": item["content"]} for idx, item in enumerate(evidence, 1)]
                return validate_blocks({"blocks": blocks}, evidence)

        llm_bot = Chatbot(
            self.offline_bot.knowledge,
            FaithfulMockModel("mock-gemini", "http://127.0.0.1:11434/v1/chat/completions"),
        )

        questions = [
            "Điểm chuẩn CNTT HaUI năm 2026?",
            "Điểm chuẩn Kỹ thuật phần mềm năm 2026?",
            "Học phí đại học chính quy năm học 2026–2027 là bao nhiêu?",
            "Học phí hệ từ xa năm 2026?",
            "Cơ sở 3 của HaUI ở đâu?",
            "Mã ngành Marketing của HaUI là gì?",
            "Điểm chuẩn CNTT năm 2099?",
            "Học phí năm nay bao nhiêu?",
            "Điểm chuẩn Đại học Bách khoa Hà Nội năm 2026?",
        ]
        for q in questions:
            with self.subTest(question=q):
                off = self.offline_bot.answer(q)
                llm = llm_bot.answer(q)
                self.assertEqual(llm["status"], off["status"])
                self.assertEqual(
                    [(s["record_id"], s["url"]) for s in llm["sources"]],
                    [(s["record_id"], s["url"]) for s in off["sources"]],
                )
                if off["status"] == "answered":
                    self.assertEqual(llm["mode"], "llm")
                    self.assertFalse(llm["llm_fallback"])
                    self.assertEqual(_extract_numbers(llm["answer"]), _extract_numbers(off["answer"]))
                    self.assertTrue(any("Chế độ thực tế: LLM" in t["detail"] for t in llm["trace"]))

    def test_missing_key_uses_extractive_and_makes_no_network_calls(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch("haui_chatbot.generation.build_opener") as make_opener:
                bot, notice = load_chatbot(enable_model=True, return_notice=True)
                self.assertIsNone(bot.model)
                self.assertIn("trích xuất", notice)
                res = bot.answer("Điểm chuẩn CNTT HaUI năm 2026?")
                self.assertEqual(res["status"], "answered")
                self.assertEqual(res["mode"], "extractive")
                make_opener.assert_not_called()

    def test_default_model_consistent_across_code_env_and_readme(self):
        env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"HAUI_LLM_MODEL={DEFAULT_GEMINI_MODEL}", env_example)
        self.assertIn(DEFAULT_GEMINI_MODEL, readme)


if __name__ == "__main__":
    unittest.main()
