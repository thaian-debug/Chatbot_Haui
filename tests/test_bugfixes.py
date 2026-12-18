"""Kiểm thử hồi quy cho 2 lỗi sau phản hồi người dùng:
- Lỗi 1: Kiểm tra thuộc tính câu hỏi không có trong kho tri thức (không đổ cả bản ghi).
- Lỗi 2: Phân tích linh hoạt và kiểm tra số thừa trong công cụ tính GPA.
"""

import unittest

from main import load_chatbot


class MissingAttributeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = load_chatbot(enable_model=False)

    def test_missing_attributes_return_no_evidence_with_concise_reply_and_trace(self):
        # Câu gốc + 7 biến thể hỏi thuộc tính không có trong kho (tổng 8 ca)
        missing_cases = (
            ("Ngành ngôn ngữ Nhật có bao nhiêu lớp", "số lớp", "70", "Trường Ngoại ngữ - Du lịch"),
            ("CNTT HaUI mỗi lớp bao nhiêu sinh viên", "sĩ số", "", "SICT"),
            ("sĩ số lớp ngành kế toán", "sĩ số", "460", "Trường Kinh tế"),
            ("ngành cơ khí học buổi sáng hay chiều", "buổi học", "", ""),
            ("giảng viên ngành Ngôn ngữ Anh là ai", "giảng viên", "", "Trường Ngoại ngữ - Du lịch"),
            ("lịch học ngành logistics thế nào", "lịch học", "120", "Trường Kinh tế"),
            ("phòng học ngành điện tử ở đâu", "phòng học", "", ""),
            ("ktpm bao nhieu lop", "số lớp", "240", ""),
        )
        for question, expected_attr, expected_related, expected_unit in missing_cases:
            with self.subTest(question=question):
                res = self.bot.answer(question)
                self.assertIn(res["status"], ("no_evidence", "clarify"))
                self.assertEqual(res["sources"], [])
                self.assertIn("chưa có thông tin", res["answer"].lower())
                self.assertIn(expected_attr, res["answer"].lower())
                if expected_related:
                    self.assertIn(expected_related, res["answer"])
                if expected_unit:
                    self.assertIn(expected_unit, res["answer"])
                # Không đổ cả tờ thông tin (phải ngắn gọn)
                self.assertNotIn("Phương thức xét tuyển:", res["answer"])
                self.assertNotIn("Học phí tham khảo:", res["answer"])
                # Trace ghi rõ bước kiểm tra thuộc tính
                self.assertTrue(
                    any(step.get("label") == "Kiểm tra thuộc tính" for step in res["trace"]),
                    res["trace"],
                )

    def test_valid_program_and_tuition_questions_still_answered(self):
        # 7 ca vốn trả lời được không bị chặn nhầm
        answered_cases = (
            ("Điểm chuẩn ngôn ngữ Nhật 2026", "18,25"),
            ("Chỉ tiêu ngành CNTT 2026", "300"),
            ("Ngôn ngữ Nhật xét tổ hợp nào", "D01"),
            ("Mã ngành Ngôn ngữ Nhật", "7220209"),
            ("Học phí HaUI 2026-2027", "770.000"),
            ("Ngôn ngữ Nhật thuộc trường nào", "Trường Ngoại ngữ - Du lịch"),
            ("Thông tin ngành Ngôn ngữ Nhật", "7220209"),
        )
        for question, expected_fact in answered_cases:
            with self.subTest(question=question):
                res = self.bot.answer(question)
                self.assertEqual(res["status"], "answered")
                self.assertTrue(res["sources"])
                self.assertIn(expected_fact, res["answer"])


class GpaCalculatorRobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = load_chatbot(enable_model=False)

    def test_gpa_typo_and_filler_variants(self):
        cases = (
            # Câu gốc: (3.05 * 63 + 4.0 * 3) / (63 + 3) = 204.15 / 66 = 3.09318... -> 3,09
            ("63 tins GPA à 3.05 cộng thêm 3 tín A thì GPA mới là bao nhiêu", "3,09"),
            # Biến thể tinchi + la: (3.05 * 63 + 4.0 * 3) / 66 = 3.09318... -> 3,09
            ("63 tinchi gpa la 3.05 hoc them 3 tin A", "3,09"),
            # Biến thể khoảng + tcs + tc: (3.05 * 63 + 4.0 * 3) / 66 = 3.09318... -> 3,09
            ("GPA khoảng 3,05 với 63 tcs, thêm 3 tc điểm A thì sao", "3,09"),
            # Biến thể tầm + 6 tín B+: (3.05 * 63 + 3.5 * 6) / 69 = 213.15 / 69 = 3.08913... -> 3,09
            ("mình 63 tín gpa tầm 3.05, học thêm 6 tín B+ thì gpa mới", "3,09"),
            # Biến thể đang ở + nhiều môn: (2.80 * 50 + 4.0 * 4 + 3.0 * 3) / 57 = 165 / 57 = 2.89473... -> 2,89
            ("GPA đang ở 2.80, 50 tins cộng thêm 4 tinchi A và 3 tcs B thì GPA mới bao nhiêu", "2,89"),
            # Có năm 2026 & kỳ 2 (không chặn nhầm số ngữ cảnh): 204.15 / 66 -> 3,09
            ("Kỳ 2 năm 2026 mình có 63 tín GPA 3.05 cộng thêm 3 tín A thì GPA mới là bao nhiêu?", "3,09"),
            # Các câu chuẩn cũ:
            # (3.07 * 63 + 4.0 * 3) / 66 = 205.41 / 66 = 3.11227... -> 3,11
            ("GPA 3.07 63 tín cộng thêm 3 tín A thì GPA mới là bao nhiêu", "3,11"),
            # (3.20 * 100 - 3.15 * 80) / 20 = 68 / 20 = 3.40 -> 3,40
            ("GPA 3.15 80 tín, còn 20 tín muốn lên Giỏi cần trung bình mấy?", "3,40"),
            # (3.07 * 63 + (4.0 - 1.0) * 3) / 63 = 202.41 / 63 = 3.21285... -> 3,21
            ("GPA 3.07 63 tín cải thiện 3 tín từ D lên A thì GPA mới bao nhiêu?", "3,21"),
        )
        for question, expected_gpa in cases:
            with self.subTest(question=question):
                res = self.bot.answer(question)
                self.assertEqual(res["status"], "answered")
                self.assertIn(expected_gpa, res["answer"])
                self.assertTrue(res["sources"])

    def test_gpa_missing_inputs_and_unassigned_numbers_clarify(self):
        # Thiếu số tín chỉ hiện tại -> clarify
        missing_credits = self.bot.answer("GPA 3.05, học thêm 3 tín A thì sao")
        self.assertEqual(missing_credits["status"], "clarify")
        self.assertIn("tín chỉ", missing_credits["answer"].lower())

        # Thiếu GPA hiện tại -> clarify
        missing_gpa = self.bot.answer("63 tín chỉ, thêm 3 tín A")
        self.assertEqual(missing_gpa["status"], "clarify")
        self.assertIn("GPA", missing_gpa["answer"])

        # Có số thừa không giải thích được (12) -> clarify, không tự tính
        extra_one = self.bot.answer("63 tín chỉ GPA 3.05, số 12 và thêm 3 tín A thì GPA mới bao nhiêu?")
        self.assertEqual(extra_one["status"], "clarify")
        self.assertIn("12", extra_one["answer"])
        self.assertNotIn("3,09", extra_one["answer"])

        # Có 2 số thừa không gán vai trò (63 và 3,05) -> clarify, không tính riêng 4,00
        extra_two = self.bot.answer("63, 3.05 thêm 3 tín A thì GPA mới là bao nhiêu?")
        self.assertEqual(extra_two["status"], "clarify")
        self.assertIn("63", extra_two["answer"])
        self.assertIn("3,05", extra_two["answer"])
        self.assertNotIn("4,00", extra_two["answer"])


class TrainingProgramOverviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = load_chatbot(enable_model=False)

    def test_training_program_overview_and_modes_answered(self):
        cases = (
            ("HaUI có những chương trình đào tạo nào?", ("72", "15", "14", "12")),
            ("Các hệ đào tạo của Đại học Công nghiệp Hà Nội?", ("bậc 7", "từ xa")),
            ("15 chương trình đào tạo bằng tiếng Anh của HaUI gồm những ngành nào?", ("Quản trị kinh doanh", "Khoa học máy tính")),
            ("Đào tạo kỹ sư chuyên sâu đặc thù bậc 7 của HaUI?", ("bậc 7",)),
            ("Các ngành mới tuyển sinh năm 2026 của HaUI?", ("Công nghệ sinh học", "Vi mạch bán dẫn")),
            ("HaUI có bao nhiêu ngành thạc sĩ và tiến sĩ?", ("14 ngành thạc sĩ", "12 ngành tiến sĩ")),
        )
        for question, expected_facts in cases:
            with self.subTest(question=question):
                res = self.bot.answer(question)
                self.assertEqual(res["status"], "answered")
                self.assertTrue(res["sources"])
                for fact in expected_facts:
                    self.assertIn(fact, res["answer"])

    def test_academic_regulations_and_graduation_downgrade_answered(self):
        cases = (
            ("Quy chế học vụ và đào tạo đại học của HaUI năm 2026?", ("2345/QĐ-ĐHCN", "744/QĐ-ĐHCN")),
            ("Học lại quá 10% tín chỉ có bị hạ bậc xếp loại tốt nghiệp không?", ("10%", "hạ một bậc", "56/2026")),
            ("Quy định đánh giá kết quả học tập và thi cử HaUI theo quyết định nào?", ("254/QĐ-ĐHCN",)),
            ("Quyết định 744 của HaUI còn áp dụng không?", ("2345/QĐ-ĐHCN", "744/QĐ-ĐHCN")),
        )
        for question, expected_facts in cases:
            with self.subTest(question=question):
                res = self.bot.answer(question)
                self.assertEqual(res["status"], "answered")
                self.assertTrue(res["sources"])
                for fact in expected_facts:
                    self.assertIn(fact, res["answer"])

    def test_student_activities_overview_answered(self):
        cases = (
            ("Sinh viên HaUI có những hoạt động nào nổi bật?", ("Olympic Cơ học", "Tiếp sức mùa thi", "Ngày hội Sinh viên")),
            ("Các hoạt động tình nguyện và giao lưu quốc tế của sinh viên HaUI?", ("Thanh niên tình nguyện Hè", "Tết té nước")),
            ("Tuần sinh hoạt công dân sinh viên đầu khóa HaUI là gì?", ("Tuần sinh hoạt công dân",)),
            ("Ngày hội định hướng thực tập và tuyển dụng HaUI có không?", ("Ngày hội định hướng thực tập và tuyển dụng",)),
        )
        for question, expected_facts in cases:
            with self.subTest(question=question):
                res = self.bot.answer(question)
                self.assertEqual(res["status"], "answered")
                self.assertTrue(res["sources"])
                for fact in expected_facts:
                    self.assertIn(fact, res["answer"])


if __name__ == "__main__":
    unittest.main()
