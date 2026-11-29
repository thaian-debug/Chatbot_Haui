"""Run a small reproducible acceptance benchmark for the submitted demo."""

from dataclasses import dataclass
import statistics
import sys
from time import perf_counter

from main import load_chatbot


@dataclass(frozen=True)
class Case:
    question: str
    status: str
    records: tuple[str, ...] = ()
    prior: str = ""
    required_text: str = ""

    def run(self, chatbot):
        history = [{"role": "user", "content": self.prior}] if self.prior else []
        return chatbot.answer(self.question, history)

    def matches(self, result):
        return (
            result["status"] == self.status
            and tuple(source["record_id"] for source in result["sources"]) == self.records
            and self.required_text in result["answer"]
        )


CASES = (
    Case("HaUI có những phương thức xét tuyển nào năm 2026?", "answered", ("admissions-methods-2026",)),
    Case("HSA HaUI năm 2026 cần điều kiện gì?", "answered", ("admissions-hsa-2026",)),
    Case("Mã trường tuyển sinh của HaUI?", "answered", ("admissions-school-code",), required_text="DCN"),
    Case("Điểm chuẩn CNTT HaUI năm 2026?", "answered", ("admissions-score-it-2026",), required_text="22,00"),
    Case("diem chuan cntt haui 2025", "answered", ("admissions-score-it-2025",), required_text="23,09"),
    Case("Điểm chuẩn AI năm 2026?", "answered", ("admissions-score-ai-2026",)),
    Case("Điểm chuẩn 7480201TA năm 2026?", "answered", ("admissions-score-it-english-2026",), required_text="17,35"),
    Case("Điểm chuẩn CNTT đợt 1 năm 2026?", "answered", ("admissions-score-it-2026",)),
    Case("Điểm chuẩn CNTT hệ chuẩn đợt 2 năm 2026?", "no_evidence"),
    Case("Điểm chuẩn CNTT tiếng Anh đợt 1 năm 2026?", "no_evidence"),
    Case("Điểm chuẩn năm 2026?", "answered", ("admissions-score-overview-2026",)),
    Case("Điểm sàn CNTT năm 2026?", "answered", ("admissions-floor-it-2026",)),
    Case("Chỉ tiêu CNTT năm 2026?", "answered", ("program-it-admission-2026",)),
    Case("Mã ngành Công nghệ thông tin của HaUI là gì?", "answered", ("program-it-admission-2026",), required_text="7480201"),
    Case("Chương trình Kỹ thuật phần mềm có bao nhiêu tín chỉ?", "answered", ("program-se",)),
    Case("CNTT học gì?", "answered", ("program-it",)),
    Case("Học phí đại học chính quy năm học 2026–2027 là bao nhiêu?", "answered", ("tuition-regular-2026",), required_text="770.000"),
    Case("Học phí năm học 2026-27?", "answered", ("tuition-regular-2026",)),
    Case("Học phí hệ từ xa năm 2026?", "answered", ("tuition-distance-2026",), required_text="540.000"),
    Case("Học bổng đầu vào 2026 gồm những loại nào?", "answered", ("tuition-scholarship-2026",)),
    Case("CS3 ở đâu?", "answered", ("campus-3",), required_text="Phù Vân"),
    Case("HaUI có những cơ sở đào tạo nào?", "answered", ("campus-overview",)),
    Case("HaUI là trường công hay tư?", "answered", ("campus-public",)),
    Case("Liên hệ tư vấn tuyển sinh HaUI qua số nào?", "answered", ("contact-admissions",)),
    Case("Địa chỉ email SICT?", "answered", ("contact-sict",), required_text="sict@haui.edu.vn"),
    Case("Tân sinh viên đăng ký ký túc xá như thế nào?", "answered", ("student-dorm-registration-2026",)),
    Case("Giá ký túc xá?", "answered", ("student-dorm-prices-2026",)),
    Case("Lịch học xem ở đâu?", "answered", ("student-timetable",)),
    Case("Thư viện mượn sách như thế nào?", "answered", ("student-library-digital",)),
    Case("Xin giấy xác nhận sinh viên ở đâu?", "answered", ("student-certificate",)),
    Case("Làm sao xin bảng điểm?", "answered", ("student-transcript",)),
    Case("Cách tính GPA HaUI?", "answered", ("student-gpa-2026",)),
    Case("Học lại môn tự chọn như thế nào?", "answered", ("student-retake-2026",)),
    Case("Còn Kỹ thuật phần mềm?", "answered", ("admissions-score-se-2026",), "Điểm chuẩn CNTT HaUI năm 2026?", "20,85"),
    Case("Còn năm 2025?", "answered", ("admissions-score-it-2025",), "Điểm chuẩn CNTT HaUI năm 2026?"),
    Case("Chính quy", "answered", ("tuition-regular-2026",), "Học phí HaUI ngành CNTT năm 2026?"),
    Case("Học phí chính quy năm 2026 và cơ sở 3 ở đâu?", "answered", ("tuition-regular-2026", "campus-3")),
    Case("Mã ngành CNTT và học phí chính quy năm 2026?", "answered", ("program-it-admission-2026", "tuition-regular-2026")),
    Case("Mã ngành?", "clarify"),
    Case("Học phí HaUI ngành CNTT năm 2026?", "clarify"),
    Case("Điểm chuẩn CNTT năm 2026 và 2025?", "clarify"),
    Case("Điểm chuẩn năm nay?", "clarify"),
    Case("Điểm chuẩn CNTT năm 2099?", "no_evidence"),
    Case("Điểm chuẩn ngành mỹ thuật 2026?", "no_evidence"),
    Case("Wi-Fi ký túc xá có không?", "no_evidence"),
    Case("Có ký túc xá ở Đà Nẵng không?", "no_evidence"),
    Case("Điểm rèn luyện học kỳ này xem ở đâu?", "no_evidence"),
    Case("Số điện thoại khoa SICT?", "no_evidence"),
    Case("Thạc sĩ CNTT?", "no_evidence"),
    Case("Lịch học của em là gì?", "no_evidence"),
    Case("Học phí trường FPT?", "out_of_scope"),
    Case("Học phí trường Đại học X năm 2026?", "out_of_scope"),
    Case("Tỷ số bóng đá tối nay?", "out_of_scope"),
)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    chatbot = load_chatbot(enable_model=False)
    timings = []
    failures = []
    for case in CASES:
        start = perf_counter()
        result = case.run(chatbot)
        timings.append(1000 * (perf_counter() - start))
        if not case.matches(result):
            actual = tuple(source["record_id"] for source in result["sources"])
            failures.append((case, result["status"], actual))
    count = len(CASES)
    correct = count - len(failures)
    p95 = sorted(timings)[(95 * count + 99) // 100 - 1]
    print(f"Đạt {correct}/{count} truy vấn ({100 * correct / count:.1f}%).")
    print(f"Thời gian xử lý cục bộ trung vị {statistics.median(timings):.2f} ms, p95 {p95:.2f} ms.")
    for case, status, sources in failures:
        print(f"CHƯA ĐẠT · {case.question}")
        print(f"  Mong đợi {case.status} {case.records}. Thực tế {status} {sources}.")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
