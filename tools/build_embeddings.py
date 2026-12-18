"""Tạo chỉ mục vector ngữ nghĩa cho kho tri thức bằng Gemini Embeddings REST API."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from haui_chatbot.retrieval import DEFAULT_EMBED_DIM, DEFAULT_EMBED_MODEL, KnowledgeBase, embed_text

# Tài liệu chính thức: https://aistudio.google.com/docs/embeddings
DEFAULT_INPUT = ROOT / "data" / "knowledge.json"
DEFAULT_OUTPUT = ROOT / "data" / "embeddings.json"


def build_document_text(record) -> str:
    """Ghép tiêu đề, từ khóa và nội dung để tạo vector tài liệu (RETRIEVAL_DOCUMENT)."""
    return f"{record.title}\nTừ khóa: {', '.join(record.keywords)}\n{record.content}"


def embed_with_retry(
    text: str,
    *,
    api_key: str,
    model: str,
    dimensions: int,
    retries: int = 2,
) -> list[float]:
    """Gọi embedContent và thử lại tối đa 2 lần nếu gặp lỗi tạm thời (429/5xx)."""
    for attempt in range(retries + 1):
        try:
            return embed_text(
                text,
                api_key=api_key,
                model=model,
                task_type="RETRIEVAL_DOCUMENT",
                output_dimensionality=dimensions,
                timeout=20,
            )
        except HTTPError as err:
            if err.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
        except (OSError, HTTPException, URLError):
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise RuntimeError("Không thể tạo vector sau số lần thử cho phép.")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Tạo tệp data/embeddings.json cho kho tri thức HaUI bằng Gemini Embeddings API."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Đường dẫn tới knowledge.json.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Đường dẫn lưu embeddings.json.")
    parser.add_argument(
        "--model",
        default=os.getenv("HAUI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip() or DEFAULT_EMBED_MODEL,
        help="Tên model embedding (mặc định từ HAUI_EMBED_MODEL hoặc gemini-embedding-001).",
    )
    parser.add_argument(
        "--dimensions",
        type=int,
        default=DEFAULT_EMBED_DIM,
        help="Số chiều vector đầu ra (outputDimensionality, mặc định 768).",
    )
    parser.add_argument("--delay", type=float, default=0.05, help="Thời gian nghỉ giữa mỗi yêu cầu (giây).")
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print(
            "Chưa đặt GEMINI_API_KEY. Hãy đặt biến môi trường GEMINI_API_KEY trước khi chạy:\n"
            "  PowerShell: $env:GEMINI_API_KEY=\"<api-key>\"\n"
            "  python tools/build_embeddings.py"
        )
        return 1

    if args.dimensions <= 0:
        print("Tham số --dimensions phải là số nguyên dương.")
        return 1

    kb = KnowledgeBase.load(args.input)
    model_name = args.model.removeprefix("models/").strip() or DEFAULT_EMBED_MODEL
    indexed: list[dict[str, object]] = []
    total = len(kb.records)

    print(f"Bắt đầu lập chỉ mục {total} bản ghi (model={model_name}, dimensions={args.dimensions})...")
    for idx, record in enumerate(kb.records, 1):
        vector = embed_with_retry(
            build_document_text(record),
            api_key=api_key,
            model=model_name,
            dimensions=args.dimensions,
        )
        indexed.append({"id": record.id, "vector": vector})
        if idx % 25 == 0 or idx == total:
            print(f"Đã xử lý {idx}/{total} bản ghi.", flush=True)
        if args.delay > 0 and idx < total:
            time.sleep(args.delay)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model": model_name,
        "dimensions": args.dimensions,
        "task_type": "RETRIEVAL_DOCUMENT",
        "records": indexed,
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"Đã lưu {len(indexed)} vector vào {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
