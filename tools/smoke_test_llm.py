"""Kiểm tra thực tế quá trình tổng hợp câu trả lời với Gemini API qua chế độ LLM."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import statistics
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from haui_chatbot.agent import Chatbot
from haui_chatbot.generation import DEFAULT_GEMINI_MODEL, Model
from haui_chatbot.retrieval import KnowledgeBase

DATA_PATH = ROOT / "data" / "knowledge.json"
EMBEDDINGS_PATH = ROOT / "data" / "embeddings.json"
GEMINI_OPENAI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


@dataclass(frozen=True)
class SmokeCase:
    question: str
    follow_prev: bool = False


SMOKE_CASES = (
    SmokeCase("Điểm chuẩn CNTT HaUI năm 2026 là bao nhiêu?"),
    SmokeCase("Còn Kỹ thuật phần mềm?", follow_prev=True),
    SmokeCase("Điểm chuẩn CNTT HaUI năm 2025 là bao nhiêu?"),
    SmokeCase("Điểm chuẩn TSA ngành Vi mạch bán dẫn năm 2026?"),
    SmokeCase("HaUI có những phương thức xét tuyển nào năm 2026?"),
    SmokeCase("Học phí đại học chính quy năm học 2026–2027 là bao nhiêu?"),
    SmokeCase("Học bổng đầu vào 2026 gồm những loại nào?"),
    SmokeCase("Mã ngành Marketing của HaUI là gì?"),
    SmokeCase("Tổ hợp xét tuyển Ngôn ngữ Anh là gì?"),
    SmokeCase("Mã ngành CNTT và học phí chính quy năm 2026?"),
    SmokeCase("Cơ sở 3 của HaUI ở đâu?"),
    SmokeCase("Thông tin ký túc xá cơ sở 1 và giá phòng năm 2026?"),
    SmokeCase("Liên hệ tư vấn tuyển sinh HaUI qua số nào?"),
    SmokeCase("Điểm chuẩn CNTT HaUI năm 2099?"),
    SmokeCase("Học phí trường FPT năm 2026 là bao nhiêu?"),
)


def shorten(text: str, width: int = 44) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Kiểm tra thực tế 15 câu hỏi đa dạng chủ đề với Gemini API (chế độ LLM)."
    )
    parser.add_argument(
        "--model",
        default=os.getenv("HAUI_LLM_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL,
        help=f"Tên mô hình Gemini (mặc định từ HAUI_LLM_MODEL hoặc {DEFAULT_GEMINI_MODEL}).",
    )
    parser.add_argument(
        "--retrieval",
        choices=("lexical", "embedding", "hybrid"),
        default=None,
        help="Chế độ truy xuất dùng khi thử (mặc định theo biến HAUI_RETRIEVAL hoặc lexical).",
    )
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print(
            "Chưa đặt GEMINI_API_KEY. Hãy đặt biến môi trường rồi chạy lại:\n"
            "  PowerShell:\n"
            "    $env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new(\"\", (Read-Host \"Gemini API key\" -AsSecureString)).Password\n"
            f"    $env:HAUI_LLM_MODEL = \"{DEFAULT_GEMINI_MODEL}\"   # tùy chọn\n"
            "    python tools/smoke_test_llm.py"
        )
        return 0

    requested_mode = (
        args.retrieval or os.getenv("HAUI_RETRIEVAL", "lexical").strip().lower() or "lexical"
    )
    knowledge = KnowledgeBase.load(
        DATA_PATH,
        retrieval_mode=requested_mode,
        embeddings_path=EMBEDDINGS_PATH,
        offline=(requested_mode == "lexical"),
    )
    model = Model(args.model, GEMINI_OPENAI_ENDPOINT, api_key)
    chatbot = Chatbot(knowledge, model)

    print(
        f"HaUI Agent · Smoke Test LLM (model={model.name}, "
        f"retrieval={knowledge.retrieval_mode}"
        f"{' [fallback]' if knowledge.retrieval_fallback else ''})\n"
    )
    header = f"{'STT':>3}  {'Câu hỏi':<45} {'Trạng thái':<13} {'Chế độ tổng hợp':<21} {'Nguồn':>5} {'ms':>8}"
    print(header)
    print("-" * len(header))

    history: list[dict[str, str]] = []
    timings: list[float] = []
    llm_timings: list[float] = []
    llm_attempts = 0
    llm_success = 0
    fallback_count = 0

    for index, case in enumerate(SMOKE_CASES, 1):
        prior = history if case.follow_prev else []
        start = perf_counter()
        result = chatbot.answer(case.question, prior)
        elapsed_ms = 1000.0 * (perf_counter() - start)
        timings.append(elapsed_ms)

        status = result["status"]
        source_count = len(result["sources"])
        if status == "answered":
            llm_attempts += 1
            llm_timings.append(elapsed_ms)
            if result["mode"] == "llm":
                llm_success += 1
                mode_label = "LLM"
            else:
                fallback_count += 1
                mode_label = "Fallback (trích xuất)"
        else:
            mode_label = "Không gọi LLM"

        print(
            f"{index:>3}  {shorten(case.question):<45} {status:<13} {mode_label:<21} "
            f"{source_count:>5} {elapsed_ms:>8.1f}"
        )
        history = [
            {"role": "user", "content": case.question},
            {"role": "assistant", "content": result["answer"]},
        ]

    fallback_rate = (100.0 * fallback_count / llm_attempts) if llm_attempts else 0.0
    avg_all = statistics.mean(timings) if timings else 0.0
    avg_llm = statistics.mean(llm_timings) if llm_timings else 0.0
    print("-" * len(header))
    print(
        f"Tổng kết: {len(SMOKE_CASES)} câu | Gọi LLM: {llm_attempts} câu "
        f"(thành công {llm_success}, fallback {fallback_count} = {fallback_rate:.1f}%)\n"
        f"Thời gian trung bình: {avg_all:.1f} ms/câu toàn bộ | {avg_llm:.1f} ms/câu nhóm gọi LLM."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
