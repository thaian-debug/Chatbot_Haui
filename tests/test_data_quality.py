"""Kiểm thử chất lượng dữ liệu knowledge.json và hiển thị ngày cập nhật dữ liệu."""

import json
import unittest

from main import DATA, load_chatbot
from tools.validate_knowledge import validate_knowledge


class KnowledgeQualityTests(unittest.TestCase):
    def test_real_knowledge_json_passes_all_quality_checks(self):
        data = json.loads(DATA.read_text(encoding="utf-8-sig"))
        errors = validate_knowledge(data)
        self.assertEqual(errors, [])

    def test_validate_knowledge_catches_all_defect_types(self):
        base = {
            "id": "rec-1",
            "category": "admissions",
            "title": "Điểm chuẩn thử nghiệm",
            "content": "Nội dung đủ dài hơn 40 ký tự để phục vụ kiểm thử chất lượng dữ liệu HaUI.",
            "keywords": ["diem chuan"],
            "source": {"title": "HaUI", "url": "https://haui.edu.vn/vn/tuyen-sinh"},
            "year": 2026,
            "updated_at": "2026-12-14",
        }
        bad_records = [
            dict(base),
            # Trùng id + trùng nội dung
            dict(base),
            # Thiếu title, URL ngoài haui.edu.vn, year sai kiểu (str), nội dung quá ngắn, updated_at sai
            {
                "id": "rec-bad",
                "category": "admissions",
                "title": "",
                "content": "Ngắn quá",
                "keywords": ["test"],
                "source": {"title": "Outside", "url": "http://example.com/page"},
                "year": "2026",
                "updated_at": "14-12-2026",
            },
        ]
        errors = validate_knowledge(bad_records)
        joined = "\n".join(errors)
        self.assertIn("trùng 'id'", joined)
        self.assertIn("thiếu trường 'title'", joined)
        self.assertIn("nội dung quá ngắn", joined)
        self.assertIn("không thuộc tên miền haui.edu.vn", joined)
        self.assertIn("'year' sai kiểu", joined)
        self.assertIn("updated_at", joined)
        self.assertIn("Nội dung trùng lặp", joined)

    def test_updated_at_displayed_for_scores_and_tuition(self):
        bot = load_chatbot(enable_model=False)
        for question in (
            "Điểm chuẩn CNTT HaUI năm 2026?",
            "Học phí đại học chính quy năm học 2026–2027 là bao nhiêu?",
        ):
            with self.subTest(question=question):
                res = bot.answer(question)
                self.assertEqual(res["status"], "answered")
                self.assertIn("Dữ liệu cập nhật ngày 14/12/2026", res["answer"])
                self.assertTrue(all(s.get("updated_at") == "2026-12-14" for s in res["sources"]))


if __name__ == "__main__":
    unittest.main()
