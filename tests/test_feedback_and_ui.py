"""Kiểm thử API phản hồi 👍/👎 lưu JSONL cục bộ và vệ sinh XSS của giao diện web."""

from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from main import STATIC, load_chatbot, make_server


class FeedbackAndUiSecurityTests(unittest.TestCase):
    def test_feedback_endpoint_writes_jsonl_and_validates_input(self):
        with TemporaryDirectory() as tmp:
            fb_file = Path(tmp) / "feedback.jsonl"
            server = make_server(load_chatbot(enable_model=False), 0, feedback_path=fb_file)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(body):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                    try:
                        conn.request(
                            "POST",
                            "/api/feedback",
                            body=json.dumps(body),
                            headers={"Content-Type": "application/json"},
                        )
                        resp = conn.getresponse()
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                    finally:
                        conn.close()

                s_ok, b_ok = post({
                    "rating": "up",
                    "question": "Cơ sở 3 ở đâu?",
                    "answer": "Cơ sở 3 ở phường Phù Vân, tỉnh Ninh Bình. [1]",
                    "mode": "extractive",
                    "llm_fallback": False,
                    "status": "answered",
                    "source_ids": ["campus-3"],
                })
                self.assertEqual(s_ok, 200)
                self.assertEqual(b_ok["status"], "saved")

                s_down, _ = post({
                    "rating": "down",
                    "question": "Điểm chuẩn 2099?",
                    "answer": "Mình chưa có thông tin về việc này.",
                    "mode": "extractive",
                    "status": "no_evidence",
                })
                self.assertEqual(s_down, 200)

                s_bad, b_bad = post({"rating": "maybe", "question": "a", "answer": "b"})
                self.assertEqual(s_bad, 400)
                self.assertTrue(b_bad["error"])

                lines = [json.loads(line) for line in fb_file.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(len(lines), 2)
                self.assertEqual(lines[0]["rating"], "up")
                self.assertEqual(lines[0]["source_ids"], ["campus-3"])
                self.assertIn("timestamp", lines[0])
                self.assertEqual(lines[1]["rating"], "down")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_frontend_js_avoids_unsafe_dom_sinks(self):
        app_js = (STATIC / "app.js").read_text(encoding="utf-8")
        for unsafe_sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(unsafe_sink, app_js, f"Phát hiện sink XSS tiềm ẩn: {unsafe_sink}")
        self.assertIn("aria-pressed", app_js)
        self.assertIn("/api/feedback", app_js)
        self.assertIn("Fallback trích xuất", app_js)


if __name__ == "__main__":
    unittest.main()
