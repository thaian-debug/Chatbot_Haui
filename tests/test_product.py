from collections import Counter
from http.client import HTTPConnection
import json
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from evaluate import CASES
from haui_chatbot.agent import Chatbot, SAMPLE_QUESTIONS
from haui_chatbot.generation import Model, validate_blocks
from haui_chatbot.retrieval import normalize
from main import load_chatbot, make_server


class ChatbotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chatbot = load_chatbot(enable_model=False)

    def test_acceptance_cases(self):
        for case in CASES:
            with self.subTest(question=case.question):
                result = case.run(self.chatbot)
                self.assertTrue(case.matches(result), (result["status"], result["sources"]))
                self.assertEqual(result["trace"][0]["step"], "receive")
                self.assertEqual(result["trace"][-1]["step"], "respond")
                for source in result["sources"]:
                    self.assertIn(f"[{source['id']}]", result["answer"])

    def test_suggestions_retrieve_evidence(self):
        for category, query in SAMPLE_QUESTIONS:
            with self.subTest(category=category):
                result = self.chatbot.answer(query)
                self.assertEqual(result["status"], "answered")
                self.assertTrue(result["sources"])

    def test_source_catalog_reconciles_with_corpus(self):
        counts = Counter(record.source["url"] for record in self.chatbot.knowledge.records)
        catalog = self.chatbot.source_catalog()
        self.assertEqual({row["url"]: row["record_count"] for row in catalog}, counts)
        for link in counts:
            url = urlsplit(link)
            self.assertEqual(url.scheme, "https")
            self.assertTrue(url.hostname == "haui.edu.vn" or url.hostname.endswith(".haui.edu.vn"))
        metadata = self.chatbot.metadata()
        self.assertEqual(metadata["record_count"], sum(counts.values()))
        self.assertEqual(metadata["source_count"], len(counts))
        self.assertEqual(sum(category["count"] for category in metadata["categories"]), metadata["record_count"])

    def test_mode_reports_when_model_is_used_or_falls_back(self):
        model = Mock(spec=Model)
        model.name = "mock-model"
        model.synthesize.side_effect = ["Đã tìm thấy thông tin có căn cứ. [1]", None]
        bot = Chatbot(self.chatbot.knowledge, model)
        question = "Điểm chuẩn CNTT năm 2026?"
        self.assertEqual(bot.metadata()["mode"], "llm")
        self.assertEqual(bot.answer(question)["mode"], "llm")
        result = bot.answer(question)
        self.assertEqual(result["mode"], "extractive")
        self.assertIn("22,00", result["answer"])
        self.assertTrue(any("Chuyển sang" in entry["detail"] for entry in result["trace"]))

    def test_partial_question_preserves_supported_part(self):
        result = self.chatbot.answer("Điểm chuẩn CNTT năm 2026 và học phí năm 2030?")
        self.assertEqual([source["record_id"] for source in result["sources"]], ["admissions-score-it-2026"])
        self.assertIn("Học phí (2030)", result["answer"])

    def test_chained_followup_preserves_the_timing_intent(self):
        history = [
            {"role": "user", "content": "Điểm chuẩn CNTT năm 2026?"},
            {"role": "assistant", "content": "Câu trả lời đầu tiên."},
            {"role": "user", "content": "Còn Kỹ thuật phần mềm?"},
        ]
        result = self.chatbot.answer("Còn năm 2025?", history)
        self.assertEqual(result["status"], "no_evidence")
        query = normalize(result["normalized_query"])
        self.assertIn("ky thuat phan mem", query)
        self.assertIn("diem trung tuyen", query)


class GenerationTests(unittest.TestCase):
    def test_citations_numbers_and_structure(self):
        evidence = [{"title": "Điểm chuẩn CNTT", "content": "Điểm chuẩn CNTT năm 2026 là 22,00.", "year": 2026}]
        valid = {"blocks": [{"source": 1, "text": "Điểm chuẩn CNTT năm 2026 là 22,00."}]}
        self.assertEqual(validate_blocks(valid, evidence), "Điểm chuẩn CNTT năm 2026 là 22,00. [1]")
        for bad in (
            {"blocks": [{"source": 4, "text": valid["blocks"][0]["text"]}]},
            {"blocks": [{"source": 1, "text": "Điểm chuẩn CNTT năm 2026 là 29,00."}]},
            {"blocks": [{"source": 1, "text": "Nội dung này không có căn cứ trong văn bản nguồn."}]},
            {"blocks": []},
        ):
            with self.subTest(result=bad):
                self.assertIsNone(validate_blocks(bad, evidence))

    @patch("haui_chatbot.generation.build_opener")
    def test_model_http_contract(self, make_opener):
        content = "Điểm chuẩn CNTT năm 2026 là 22,00."
        response = make_opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value = json.dumps({"choices": [{"message": {"content": json.dumps({
            "blocks": [{"source": 1, "text": content}]
        })}}]}).encode()
        model = Model("demo-model", "http://127.0.0.1:11434/v1/chat/completions")
        evidence = [{"title": "Điểm chuẩn CNTT", "content": content, "year": 2026}]
        self.assertEqual(model.synthesize("Điểm chuẩn?", "điểm chuẩn CNTT 2026", evidence), content + " [1]")
        request = make_opener.return_value.open.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "demo-model")
        self.assertEqual(json.loads(payload["messages"][1]["content"])["evidence"], evidence)
        make_opener.return_value.open.side_effect = TimeoutError
        self.assertIsNone(model.synthesize("Điểm chuẩn?", "điểm chuẩn CNTT 2026", evidence))


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(load_chatbot(enable_model=False), 0)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request(self, method, path, body=None, media_type=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            headers = {"Content-Type": media_type} if media_type else {}
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode("utf-8")
        finally:
            connection.close()

    def test_home_and_assets(self):
        for path in ("/", "/static/styles.css", "/static/app.js", "/api/meta", "/api/sources", "/api/health"):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_chat_api(self):
        payload = json.dumps({"message": "Cơ sở 3 ở đâu?"})
        status, headers, body = self.request("POST", "/api/chat", payload, "application/json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertIn("Phù Vân", json.loads(body)["answer"])

    def test_reject_invalid_input(self):
        for body, media_type, expected in (
            ("{}", "text/plain", 415),
            ("{", "application/json", 400),
            (json.dumps({"message": " "}), "application/json", 400),
            (json.dumps({"message": "a" * 1001}), "application/json", 400),
            (json.dumps({"message": "abc", "history": [{"role": "system", "content": "abc"}]}), "application/json", 400),
        ):
            with self.subTest(code=expected):
                status, _, response = self.request("POST", "/api/chat", body, media_type)
                self.assertEqual(status, expected)
                self.assertTrue(json.loads(response)["error"])


if __name__ == "__main__":
    unittest.main()
