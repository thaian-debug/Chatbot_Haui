"""Run a reproducible acceptance benchmark for offline and optional LLM modes."""

import argparse
from dataclasses import dataclass
import re
import statistics
import sys
from time import perf_counter

from haui_chatbot.generation import Model, NUMBERS
from main import _load_dotenv, load_chatbot


CITATION_RE = re.compile(r"\[\d+\]")


def find_hallucinated_numbers(result: dict) -> list[str]:
    """Tìm các con số xuất hiện trong câu trả lời LLM nhưng không có trong nguồn trích dẫn."""
    sources = result.get("sources") or []
    if result.get("status") != "answered" or not sources or result.get("mode") != "llm":
        return []
    ref_parts = []
    for src in sources:
        ref_parts.append(str(src.get("document_title", "")))
        ref_parts.append(str(src.get("excerpt", "")))
        if src.get("year") is not None:
            ref_parts.append(str(src["year"]))
        updated = str(src.get("updated_at") or "").strip()
        if updated:
            ref_parts.append(updated)
            parts = updated.split("-")
            if len(parts) == 3:
                ref_parts.append(f"{parts[2]}/{parts[1]}/{parts[0]}")
    ref_nums = set(NUMBERS.findall(" ".join(ref_parts)))
    ans_clean = CITATION_RE.sub("", result.get("answer", ""))
    ans_nums = set(NUMBERS.findall(ans_clean))
    return sorted(ans_nums - ref_nums)


def _llm_unavailable_guide(notice: str) -> str:
    return (
        f"[Thông báo] Không thể chạy chế độ LLM: {notice}\n"
        "Hướng dẫn cấu hình để chạy --mode llm hoặc --mode both:\n"
        "  - Gemini: đặt HAUI_LLM_PROVIDER=gemini và GEMINI_API_KEY=<khóa của bạn>\n"
        "  - Ollama: khởi động Ollama tại 127.0.0.1:11434, đặt HAUI_LLM_PROVIDER=ollama và HAUI_LLM_MODEL=<tên-mô-hình>\n"
        "Thoát an toàn mà không gọi mạng."
    )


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
    Case("Wi-Fi ký túc xá có không?", "answered", ("student-dorm-prices-2026",), required_text="Wifi miễn phí"),
    Case("Có ký túc xá ở Đà Nẵng không?", "no_evidence"),
    Case("Điểm rèn luyện học kỳ này xem ở đâu?", "no_evidence"),
    Case("Số điện thoại khoa SICT?", "no_evidence"),
    Case("Thạc sĩ CNTT?", "no_evidence"),
    Case("Lịch học của em là gì?", "no_evidence"),
    Case("Học phí trường FPT?", "out_of_scope"),
    Case("Học phí trường Đại học X năm 2026?", "out_of_scope"),
    Case("Tỷ số bóng đá tối nay?", "out_of_scope"),
    Case("Điểm chuẩn Ngôn ngữ Anh năm 2026?", "answered", ("tuyensinh-2026-ngon-ngu-anh",), required_text="20,50"),
    Case("Tuyển sinh thạc sĩ HaUI năm 2026 có bao nhiêu chỉ tiêu?", "answered", ("admissions-master-2026",), required_text="475"),
    Case("Chương trình Kỹ sư tài năng của HaUI đào tạo mấy năm?", "answered", ("programs-talent-engineer-2026",), required_text="5 năm"),
    Case("Học bổng Chính phủ Nghị định 179 cho ngành Vi mạch bán dẫn là bao nhiêu?", "answered", ("tuition-gov-scholarship-nd179-2026",), required_text="4,2"),
    Case("Trạm Y tế HaUI ở đâu?", "answered", ("campus-1-buildings-directory",), required_text="A8"),
    Case("Điểm chuẩn Vi mạch bán dẫn năm 2026?", "answered", ("tuyensinh-2026-vi-mach-ban-dan",), required_text="24,68"),
    Case("Điểm chuẩn Tài chính - Ngân hàng tiếng Anh năm 2026?", "answered", ("tuyensinh-2026-tai-chinh-ngan-hang-tieng-anh",), required_text="17,75"),
    Case("Điểm chuẩn Marketing năm 2026?", "answered", ("tuyensinh-2026-marketing",), required_text="21,00"),
    Case("Bảng điểm chuẩn toàn bộ các ngành HaUI năm 2026?", "answered", ("admissions-scores-all-2026",), required_text="27,39"),
    Case("Mã ngành Marketing là gì?", "answered", ("nganh-marketing-2026",), required_text="7340115"),
    Case("Tổ hợp xét tuyển Ngôn ngữ Anh?", "answered", ("nganh-ngon-ngu-anh-2026",), required_text="D01"),
    Case("vi mach ban dan", "answered", ("nganh-vi-mach-ban-dan-2026",), required_text="74801081"),
    Case("diem chuan mkt 2026", "answered", ("tuyensinh-2026-marketing",), required_text="21,00"),
    Case("Thông tin kí túc xá cơ sở 1?", "answered", ("student-dorm-cs1-2026",), required_text="930.000"),
    Case("Giá phòng ký túc xá cơ sở 2 năm học 2026–2027?", "answered", ("student-dorm-cs2-2026",), required_text="490.000"),
    Case("Ký túc xá cơ sở 3 có bao nhiêu phòng và giá bao nhiêu?", "answered", ("student-dorm-cs3-2026",), required_text="330"),
    Case("Ký túc xá cơ sở 1, cơ sở 2 và cơ sở 3 giá bao nhiêu?", "answered", ("student-dorm-prices-2026",), required_text="900.000"),
    Case("Bảng điểm chuẩn ĐGNL HSA năm 2026?", "answered", ("admissions-scores-hsa-2026",), required_text="94"),
    Case("Bảng điểm chuẩn ĐGTD TSA năm 2026?", "answered", ("admissions-scores-tsa-2026",), required_text="66,58"),
    Case("Điểm chuẩn HSA ngành Marketing năm 2026?", "answered", ("tuyensinh-2026-marketing",), required_text="79"),
    Case("Điểm chuẩn TSA ngành Vi mạch bán dẫn năm 2026?", "answered", ("tuyensinh-2026-vi-mach-ban-dan",), required_text="57,16"),
    Case("Tổ hợp xét tuyển Khoa học máy tính?", "answered", ("nganh-khoa-hoc-may-tinh-2026",), required_text="X07"),
    Case("Quy đổi điểm HSA TSA sang thang 30 năm 2026?", "answered", ("admissions-score-conversion-2026",), required_text="20,48"),
    Case("Ngành nào điểm chuẩn cao nhất năm 2026?", "answered", ("admissions-scores-extremes-2026",), required_text="27,39"),
    Case("Ngành nào điểm chuẩn thấp nhất năm 2026?", "answered", ("admissions-scores-extremes-2026",), required_text="17,00"),
    Case("Ngành học điểm cao nhất và điểm thấp nhất HaUI năm 2026?", "answered", ("admissions-scores-extremes-2026",), required_text="26,50"),
    Case("Ngành nào điểm chuẩn cao nhất và thấp nhất năm 2025?", "answered", ("admissions-scores-extremes-2025",), required_text="26,27"),
    Case("ptxt 2026", "answered", ("admissions-methods-2026",)),
    Case("hp tu xa 2026", "answered", ("tuition-distance-2026",), required_text="540.000"),
    Case("sdt tuyen sinh", "answered", ("contact-admissions",), required_text="0834 560 255"),
    Case("tram y te", "answered", ("campus-1-buildings-directory",), required_text="A8"),
    Case("diem chuan cao nhat", "answered", ("admissions-scores-extremes-2026",), required_text="27,39"),
    Case("Full điểm chuẩn và chỉ tiêu các ngành HaUI 2026", "answered", ("admissions-scores-all-2026",), required_text="8.300"),
    Case("Chỉ tiêu các ngành HaUI năm 2026?", "answered", ("admissions-quotas-all-2026",), required_text="480"),
    Case("Tổng chỉ tiêu tuyển sinh đại học chính quy năm 2026 là bao nhiêu?", "answered", ("admissions-quota-2026",), required_text="8.300"),
    Case("Điểm chuẩn và chỉ tiêu ngành Công nghệ thông tin năm 2026?", "answered", ("admissions-score-it-2026",), required_text="300"),
    Case("Điểm chuẩn và chỉ tiêu ngành Robot và trí tuệ nhân tạo năm 2026?", "answered", ("admissions-score-robot-2026",), required_text="75102032"),
    Case("Lấy ảnh 3 cơ sở của trường", "answered", ("campus-overview",), required_text="298"),
    Case("Ảnh cơ sở 2 của HaUI", "answered", ("campus-2",), required_text="Tây Tựu"),
    Case("Thang điểm đổi từ số sang chữ và cách tính điểm GPA HaUI?", "answered", ("student-gpa-2026",), required_text="7,70"),
    Case("Thang điểm 4 HaUI và xếp loại học lực?", "answered", ("student-gpa-2026",), required_text="3,60"),
    Case("Quy đổi điểm thang 10 sang điểm chữ HaUI?", "answered", ("student-gpa-2026",), required_text="8,50"),
    Case("C là mức điểm bao nhiêu", "answered", ("student-gpa-2026",), required_text="5,50 – 6,19"),
    Case("GPA 3.07 63 tín cộng thêm 3 tín A thì GPA mới là bao nhiêu", "answered", ("student-gpa-2026",), required_text="3,11"),
    Case("7.8 điểm là điểm chữ gì?", "answered", ("student-gpa-2026",), required_text="B+"),
    Case("Tính GPA: 3 tín A, 3 tín B+, 2 tín B, 3 tín C+", "answered", ("student-gpa-2026",), required_text="3,27"),
    Case("GPA 3.15 80 tín, còn 20 tín muốn lên Giỏi cần trung bình mấy?", "answered", ("student-gpa-2026",), required_text="3,40"),
    Case("GPA 3.07 63 tín cải thiện 3 tín từ D lên A thì GPA mới bao nhiêu?", "answered", ("student-gpa-2026",), required_text="3,21"),
)


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (95 * len(ordered) + 99) // 100 - 1
    return ordered[min(idx, len(ordered) - 1)]


def run_benchmark(mode: str, retrieval_mode: str | None = None) -> dict:
    chatbot = load_chatbot(
        enable_model=(mode == "llm"),
        retrieval_mode=retrieval_mode,
        allow_embeddings=(retrieval_mode not in (None, "lexical")),
    )
    timings = []
    failures = []
    llm_attempted = 0
    llm_passed_validation = 0
    llm_fallbacks = 0
    hallucination_cases = 0

    for case in CASES:
        start = perf_counter()
        result = case.run(chatbot)
        elapsed_ms = 1000 * (perf_counter() - start)
        timings.append(elapsed_ms)

        hallucinated = find_hallucinated_numbers(result)
        if hallucinated:
            hallucination_cases += 1

        if mode == "llm" and result["status"] == "answered" and result["sources"]:
            trace_details = " ".join(item.get("detail", "") for item in result.get("trace", []))
            if result.get("mode") == "llm":
                llm_attempted += 1
                llm_passed_validation += 1
            elif "Chuyển sang chế độ trích xuất" in trace_details:
                llm_attempted += 1
                llm_fallbacks += 1

        if not case.matches(result) or (mode == "llm" and hallucinated):
            actual = tuple(source["record_id"] for source in result["sources"])
            failures.append((case, result["status"], actual, hallucinated))

    count = len(CASES)
    correct = count - len(failures)
    return {
        "mode": mode,
        "count": count,
        "correct": correct,
        "median_ms": statistics.median(timings) if timings else 0.0,
        "p95_ms": _p95(timings),
        "llm_attempted": llm_attempted,
        "llm_passed_validation": llm_passed_validation,
        "llm_fallbacks": llm_fallbacks,
        "hallucination_cases": hallucination_cases,
        "failures": failures,
    }


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Chạy bộ 101 ca kiểm định HaUI Agent (offline / llm / both).")
    parser.add_argument(
        "--mode",
        choices=("offline", "llm", "both"),
        default="offline",
        help="Chế độ trả lời cần đo: offline (mặc định), llm, hoặc both.",
    )
    parser.add_argument(
        "--retrieval",
        choices=("lexical", "embedding", "hybrid"),
        default=None,
        help="Tùy chọn ghi đè chế độ truy xuất (độc lập với --mode).",
    )
    args = parser.parse_args()

    if args.mode in ("llm", "both"):
        model, notice = Model.resolve_from_environment()
        if model is None:
            print(_llm_unavailable_guide(notice))
            return 0

    modes = ("offline", "llm") if args.mode == "both" else (args.mode,)
    any_failure = False
    for mode in modes:
        stats = run_benchmark(mode, retrieval_mode=args.retrieval)
        prefix = f"[{mode.upper()}] " if len(modes) > 1 else ""
        print(f"{prefix}Đạt {stats['correct']}/{stats['count']} truy vấn ({100 * stats['correct'] / stats['count']:.1f}%).")
        print(
            f"{prefix}Thời gian xử lý cục bộ trung vị {stats['median_ms']:.2f} ms, "
            f"p95 {stats['p95_ms']:.2f} ms."
        )
        if mode == "llm":
            fb_rate = (100.0 * stats["llm_fallbacks"] / stats["llm_attempted"]) if stats["llm_attempted"] else 0.0
            print(
                f"{prefix}LLM qua kiểm tra: {stats['llm_passed_validation']}/{stats['llm_attempted']} | "
                f"Fallback trích xuất: {stats['llm_fallbacks']} ({fb_rate:.1f}%) | "
                f"Ca có số ngoài nguồn: {stats['hallucination_cases']}."
            )
        for case, status, sources, hallucinated in stats["failures"]:
            any_failure = True
            print(f"CHƯA ĐẠT · {case.question}")
            print(f"  Mong đợi {case.status} {case.records}. Thực tế {status} {sources}.")
            if hallucinated:
                print(f"  Số ngoài nguồn: {', '.join(hallucinated)}")
    return int(any_failure)


if __name__ == "__main__":
    raise SystemExit(main())
