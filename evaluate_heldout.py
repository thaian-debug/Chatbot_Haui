"""Chạy kiểm định độc lập (held-out) cho chế độ offline / llm / both và độc lập với chế độ truy xuất."""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import statistics
import sys
from time import perf_counter

from evaluate import find_hallucinated_numbers, _llm_unavailable_guide, _p95
from haui_chatbot.generation import Model
from main import _load_dotenv, load_chatbot

ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = ROOT / "data" / "eval" / "heldout.json"
DEFAULT_TEMPLATE = ROOT / "data" / "eval" / "heldout_template.json"
DEFAULT_OUTPUT = ROOT / "data" / "eval" / "heldout_results.csv"

GROUP_LABELS = {
    "tuyen_sinh": "Tuyển sinh",
    "hoc_phi": "Học phí",
    "co_so": "Cơ sở",
    "hoc_vu": "Học vụ",
    "ngoai_pham_vi": "Ngoài phạm vi",
    "khac": "Khác",
}
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def normalize_match_text(text: str) -> str:
    """Chuẩn hóa chữ thường và gom khoảng trắng thừa trước khi so khớp dữ kiện."""
    return " ".join(text.lower().split())


def load_heldout_cases(path: Path) -> list[dict]:
    items = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(items, list) or not items:
        raise ValueError("Tệp held-out phải là một danh sách JSON không rỗng.")
    validated: list[dict] = []
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Mục {index} trong held-out phải là đối tượng JSON.")
        question = item.get("question")
        expected_status = item.get("expected_status")
        expected_facts = item.get("expected_facts", [])
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"Mục {index} thiếu trường question hợp lệ.")
        if expected_status not in {"answered", "clarify", "no_evidence", "out_of_scope"}:
            raise ValueError(f"Mục {index} có expected_status không hợp lệ: {expected_status}")
        if not isinstance(expected_facts, list) or any(not isinstance(f, str) for f in expected_facts):
            raise ValueError(f"Mục {index} có expected_facts phải là danh sách chuỗi.")
        validated.append({
            "id": str(item.get("id") or f"ho-{index:02d}"),
            "group": str(item.get("group") or "khac"),
            "style": str(item.get("style") or "tu_nhien"),
            "prior": str(item.get("prior") or "").strip(),
            "question": question.strip(),
            "expected_status": expected_status,
            "expected_facts": [f.strip() for f in expected_facts if f.strip()],
            "source_ids": list(item.get("source_ids") or []),
            "needs_external_review": bool(item.get("needs_external_review", False)),
            "notes": str(item.get("notes") or "").strip(),
        })
    return validated


def classify_failure(
    case: dict,
    result: dict,
    missing_facts: list[str],
    hallucinated: list[str],
    answer_mode: str,
    offline_passed: bool | None = None,
) -> str:
    """Phân loại nguyên nhân lỗi: router_sai | loc_nam_sai | truy_xuat_sai | thieu_du_lieu | llm_dien_giai_sai."""
    exp_status = case["expected_status"]
    act_status = result["status"]
    q_years = set(YEAR_RE.findall(case["question"]))

    if answer_mode == "llm":
        if hallucinated:
            return "llm_dien_giai_sai"
        if offline_passed is True and result.get("mode") == "llm":
            return "llm_dien_giai_sai"

    if act_status != exp_status:
        if q_years and (act_status == "no_evidence" or exp_status == "no_evidence" or act_status == "clarify"):
            return "loc_nam_sai"
        if exp_status == "answered" and act_status == "no_evidence":
            return "thieu_du_lieu"
        return "router_sai"

    # Cùng status (thường là answered) nhưng thiếu dữ kiện kỳ vọng
    if missing_facts:
        if any(YEAR_RE.fullmatch(fact) for fact in missing_facts):
            return "loc_nam_sai"
        if case["source_ids"]:
            actual_ids = {s.get("record_id") for s in result.get("sources", [])}
            if not actual_ids.intersection(case["source_ids"]):
                return "truy_xuat_sai"
        if answer_mode == "llm" and result.get("mode") == "llm":
            return "llm_dien_giai_sai"
        return "truy_xuat_sai"

    return "truy_xuat_sai"


def evaluate_run(
    cases: list[dict],
    answer_mode: str,
    requested_retrieval: str,
    offline_pass_map: dict[str, bool] | None = None,
) -> tuple[list[dict], dict]:
    """Chấm điểm một cặp (answer_mode, requested_retrieval) hoàn toàn độc lập nhau."""
    chatbot = load_chatbot(
        enable_model=(answer_mode == "llm"),
        retrieval_mode=requested_retrieval,
        allow_embeddings=(requested_retrieval != "lexical"),
    )
    init_fallback = bool(chatbot.knowledge.retrieval_fallback)
    init_reason = chatbot.knowledge.retrieval_fallback_reason

    rows: list[dict] = []
    by_status: dict[str, list[bool]] = defaultdict(list)
    by_group: dict[str, list[dict]] = defaultdict(list)
    latencies: list[float] = []
    any_retrieval_fallback = init_fallback
    fallback_reasons: list[str] = [init_reason] if init_reason else []

    for case in cases:
        history = [{"role": "user", "content": case["prior"]}] if case["prior"] else []
        start = perf_counter()
        result = chatbot.answer(case["question"], history)
        elapsed_ms = 1000.0 * (perf_counter() - start)
        latencies.append(elapsed_ms)

        actual_retrieval = result.get("retrieval_mode", requested_retrieval)
        ret_fallback = bool(result.get("retrieval_fallback", False))
        ret_reason = result.get("retrieval_fallback_reason", "")
        if ret_fallback:
            any_retrieval_fallback = True
            if ret_reason and ret_reason not in fallback_reasons:
                fallback_reasons.append(ret_reason)

        actual_ret_label = (
            f"{actual_retrieval} (fallback từ {requested_retrieval}: {ret_reason or 'không khả dụng'})"
            if ret_fallback and requested_retrieval != "lexical"
            else actual_retrieval
        )

        normalized_answer = normalize_match_text(result["answer"])
        matched: list[str] = []
        missing: list[str] = []
        for fact in case["expected_facts"]:
            if normalize_match_text(fact) in normalized_answer:
                matched.append(fact)
            else:
                missing.append(fact)

        has_citation = bool(result["sources"])
        citation_ok = (case["expected_status"] != "answered") or has_citation
        hallucinated = find_hallucinated_numbers(result)

        trace_details = " ".join(item.get("detail", "") for item in result.get("trace", []))
        llm_invoked = (
            answer_mode == "llm"
            and result["status"] == "answered"
            and bool(result["sources"])
            and (result.get("mode") == "llm" or "Chuyển sang chế độ trích xuất" in trace_details)
        )
        validation_passed = "yes" if (llm_invoked and result.get("mode") == "llm") else (
            "no" if llm_invoked else "n/a"
        )
        fallback_to_extractive = "yes" if (llm_invoked and result.get("mode") != "llm") else (
            "no" if llm_invoked else "n/a"
        )

        passed = (
            result["status"] == case["expected_status"]
            and not missing
            and citation_ok
            and (answer_mode != "llm" or not hallucinated)
        )
        failure_reason = ""
        if not passed:
            off_ok = offline_pass_map.get(case["id"]) if offline_pass_map else None
            failure_reason = classify_failure(case, result, missing, hallucinated, answer_mode, off_ok)

        by_status[case["expected_status"]].append(passed)
        row = {
            "id": case["id"],
            "group": case["group"],
            "answer_mode": answer_mode,
            "actual_answer_mode": result.get("mode", "extractive"),
            "requested_retrieval": requested_retrieval,
            "actual_retrieval": actual_ret_label,
            "question": case["question"],
            "actual_status": result["status"],
            "expected_status": case["expected_status"],
            "passed": "PASS" if passed else "FAIL",
            "failure_reason": failure_reason,
            "validation_passed": validation_passed,
            "fallback_to_extractive": fallback_to_extractive,
            "hallucinated_numbers": " | ".join(hallucinated),
            "matched_facts": " | ".join(matched),
            "missing_facts": " | ".join(missing),
            "has_citation": "yes" if has_citation else "no",
            "needs_external_review": "yes" if case["needs_external_review"] else "no",
            "latency_ms": f"{elapsed_ms:.2f}",
            "_latency_float": elapsed_ms,
        }
        rows.append(row)
        by_group[case["group"]].append(row)

    total = len(rows)
    passed_count = sum(1 for r in rows if r["passed"] == "PASS")
    llm_attempted = sum(1 for r in rows if r["validation_passed"] in ("yes", "no"))
    llm_fb = sum(1 for r in rows if r["fallback_to_extractive"] == "yes")
    llm_halluc = sum(1 for r in rows if bool(r["hallucinated_numbers"]))
    llm_interp_err = sum(1 for r in rows if r["failure_reason"] == "llm_dien_giai_sai")

    group_stats = {}
    for grp, grp_rows in by_group.items():
        g_tot = len(grp_rows)
        g_ok = sum(1 for r in grp_rows if r["passed"] == "PASS")
        g_att = sum(1 for r in grp_rows if r["validation_passed"] in ("yes", "no"))
        g_fb = sum(1 for r in grp_rows if r["fallback_to_extractive"] == "yes")
        g_bad = sum(
            1 for r in grp_rows if r["hallucinated_numbers"] or r["failure_reason"] == "llm_dien_giai_sai"
        )
        g_lat = [r["_latency_float"] for r in grp_rows]
        group_stats[grp] = {
            "total": g_tot,
            "passed": g_ok,
            "rate": (100.0 * g_ok / g_tot) if g_tot else 0.0,
            "llm_attempted": g_att,
            "llm_fallbacks": g_fb,
            "fallback_rate": (100.0 * g_fb / g_att) if g_att else 0.0,
            "llm_errors": g_bad,
            "median_ms": statistics.median(g_lat) if g_lat else 0.0,
            "p95_ms": _p95(g_lat),
        }

    summary = {
        "answer_mode": answer_mode,
        "requested_retrieval": requested_retrieval,
        "effective_retrieval": chatbot.knowledge.retrieval_mode,
        "retrieval_fallback": any_retrieval_fallback,
        "retrieval_fallback_reason": "; ".join(fallback_reasons),
        "total": total,
        "passed": passed_count,
        "rate": (100.0 * passed_count / total) if total else 0.0,
        "median_ms": statistics.median(latencies) if latencies else 0.0,
        "p95_ms": _p95(latencies),
        "llm_attempted": llm_attempted,
        "llm_fallbacks": llm_fb,
        "llm_fallback_rate": (100.0 * llm_fb / llm_attempted) if llm_attempted else 0.0,
        "llm_hallucinations": llm_halluc,
        "llm_interp_errors": llm_interp_err,
        "by_status": {status: (sum(vals), len(vals)) for status, vals in sorted(by_status.items())},
        "by_group": group_stats,
    }
    return rows, summary


def evaluate_mode(cases: list[dict], requested_mode: str) -> tuple[list[dict], dict]:
    """Tương thích ngược với lời gọi cũ (chế độ trả lời offline theo chế độ truy xuất)."""
    return evaluate_run(cases, "offline", requested_mode)


def print_group_table(summaries: list[dict]) -> None:
    groups_order = [g for g in ("tuyen_sinh", "hoc_phi", "co_so", "hoc_vu", "ngoai_pham_vi", "khac")
                    if any(g in s["by_group"] for s in summaries)]
    print("\n=== Bảng kết quả theo nhóm ===")
    header = (
        f"{'Chế độ':<10} {'Nhóm':<16} {'Đạt':>9} {'Tỷ lệ':>8} "
        f"{'Fallback':>10} {'LLM sai/bịa':>12} {'Trung vị':>10} {'p95':>10}"
    )
    print(header)
    print("-" * len(header))
    for s in summaries:
        for grp in groups_order:
            g = s["by_group"].get(grp)
            if not g:
                continue
            fb_str = f"{g['fallback_rate']:5.1f}%" if s["answer_mode"] == "llm" else "n/a"
            err_str = str(g["llm_errors"]) if s["answer_mode"] == "llm" else "n/a"
            print(
                f"{s['answer_mode']:<10} {GROUP_LABELS.get(grp, grp):<16} "
                f"{g['passed']:>4}/{g['total']:<4} {g['rate']:>7.1f}% "
                f"{fb_str:>10} {err_str:>12} {g['median_ms']:>8.2f}ms {g['p95_ms']:>8.2f}ms"
            )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    _load_dotenv()

    parser = argparse.ArgumentParser(
        description="Kiểm định bộ câu hỏi độc lập (held-out) cho chế độ offline / llm / both."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Đường dẫn tới data/eval/heldout.json.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Đường dẫn xuất file CSV kết quả.")
    parser.add_argument(
        "--mode",
        choices=("offline", "llm", "both"),
        default="offline",
        help="Chế độ trả lời: offline (mặc định), llm, hoặc both.",
    )
    parser.add_argument(
        "--retrieval",
        choices=("lexical", "embedding", "hybrid", "all"),
        default="lexical",
        help="Chế độ truy xuất (độc lập với --mode).",
    )
    args = parser.parse_args()

    if not args.input.is_file():
        print(
            f"Chưa tìm thấy tệp kiểm định {args.input}.\n"
            f"Hãy sao chép từ mẫu {DEFAULT_TEMPLATE} sang {args.input} rồi chạy lại:\n"
            f"  Copy-Item {DEFAULT_TEMPLATE} {args.input}\n"
            "  python evaluate_heldout.py"
        )
        return 0

    if args.mode in ("llm", "both"):
        model, notice = Model.resolve_from_environment()
        if model is None:
            print(_llm_unavailable_guide(notice))
            return 0

    try:
        cases = load_heldout_cases(args.input)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as err:
        print(f"Không đọc được bộ kiểm định {args.input}: {err}")
        return 1

    answer_modes = ("offline", "llm") if args.mode == "both" else (args.mode,)
    retrieval_modes = ("lexical", "embedding", "hybrid") if args.retrieval == "all" else (args.retrieval,)

    all_rows: list[dict] = []
    summaries: list[dict] = []
    for ret_mode in retrieval_modes:
        offline_pass_map: dict[str, bool] = {}
        for ans_mode in answer_modes:
            rows, summary = evaluate_run(
                cases,
                ans_mode,
                ret_mode,
                offline_pass_map=offline_pass_map if ans_mode == "llm" else None,
            )
            if ans_mode == "offline":
                offline_pass_map = {r["id"]: (r["passed"] == "PASS") for r in rows}
            all_rows.extend(rows)
            summaries.append(summary)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "id",
        "group",
        "answer_mode",
        "actual_answer_mode",
        "requested_retrieval",
        "actual_retrieval",
        "question",
        "actual_status",
        "expected_status",
        "passed",
        "failure_reason",
        "validation_passed",
        "fallback_to_extractive",
        "hallucinated_numbers",
        "matched_facts",
        "missing_facts",
        "has_citation",
        "needs_external_review",
        "latency_ms",
    ]
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_rows)

    for summary in summaries:
        flag = (
            f" [CẢNH BÁO FALLBACK TRUY XUẤT -> {summary['effective_retrieval']}: {summary['retrieval_fallback_reason']}]"
            if summary["retrieval_fallback"]
            else ""
        )
        print(
            f"=== Chế độ trả lời: {summary['answer_mode']} | Truy xuất: {summary['requested_retrieval']}{flag} ===\n"
            f"  Tổng đạt: {summary['passed']}/{summary['total']} ({summary['rate']:.1f}%) | "
            f"Trung vị: {summary['median_ms']:.2f} ms | p95: {summary['p95_ms']:.2f} ms"
        )
        if summary["answer_mode"] == "llm":
            print(
                f"  Fallback về trích xuất: {summary['llm_fallbacks']}/{summary['llm_attempted']} "
                f"({summary['llm_fallback_rate']:.1f}%) | "
                f"Số bịa: {summary['llm_hallucinations']} | LLM diễn giải sai: {summary['llm_interp_errors']}"
            )
        for status, (ok, cnt) in summary["by_status"].items():
            print(f"  - {status}: {ok}/{cnt} ({100.0 * ok / cnt:.1f}%)")

    print_group_table(summaries)

    failures = [r for r in all_rows if r["passed"] == "FAIL"]
    if failures:
        print(f"\n=== Danh sách ca sai ({len(failures)} ca) ===")
        for r in failures:
            print(
                f"  [{r['id']}][{r['answer_mode']}] ({r['failure_reason']}) {r['question']}\n"
                f"    Mong đợi: {r['expected_status']} | Thực tế: {r['actual_status']} | "
                f"Thiếu facts: {r['missing_facts'] or 'không'} | Số bịa: {r['hallucinated_numbers'] or 'không'}"
            )
    else:
        print("\nKhông có ca sai.")

    review_count = sum(1 for c in cases if c["needs_external_review"])
    print(f"\nSố ca đánh dấu cần người ngoài nhóm kiểm tra lại: {review_count}/{len(cases)}")
    print(f"Đã xuất kết quả chi tiết ra: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
