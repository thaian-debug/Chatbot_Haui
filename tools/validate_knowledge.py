"""Kiểm tra chất lượng kho tri thức data/knowledge.json."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from haui_chatbot.retrieval import CATEGORIES, normalize

DEFAULT_DATA = ROOT / "data" / "knowledge.json"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_CONTENT_LENGTH = 40


def validate_knowledge(data: object, min_content_len: int = MIN_CONTENT_LENGTH) -> list[str]:
    """Trả về danh sách lỗi phát hiện trong dữ liệu kho tri thức."""
    errors: list[str] = []
    if not isinstance(data, list) or not data:
        return ["Kho tri thức phải là một danh sách JSON không rỗng."]

    seen_ids: dict[str, int] = {}
    seen_contents: dict[str, list[str]] = defaultdict(list)

    for idx, item in enumerate(data, 1):
        prefix = f"Mục #{idx}"
        if not isinstance(item, dict):
            errors.append(f"{prefix}: không phải đối tượng JSON.")
            continue

        rec_id = item.get("id")
        if not isinstance(rec_id, str) or not rec_id.strip():
            errors.append(f"{prefix}: thiếu hoặc sai trường 'id'.")
            rec_id = f"<missing-{idx}>"
        else:
            rec_id = rec_id.strip()
            prefix = f"Mục #{idx} ({rec_id})"
            if rec_id in seen_ids:
                errors.append(f"{prefix}: trùng 'id' với mục #{seen_ids[rec_id]}.")
            else:
                seen_ids[rec_id] = idx

        category = item.get("category")
        if not isinstance(category, str) or category not in CATEGORIES:
            errors.append(f"{prefix}: trường 'category' thiếu hoặc không hợp lệ ({category!r}).")

        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            errors.append(f"{prefix}: thiếu trường 'title'.")

        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            errors.append(f"{prefix}: thiếu trường 'content'.")
        else:
            stripped = content.strip()
            if len(stripped) < min_content_len:
                errors.append(f"{prefix}: nội dung quá ngắn ({len(stripped)} < {min_content_len} ký tự).")
            norm_content = normalize(stripped)
            if norm_content:
                seen_contents[norm_content].append(rec_id)

        keywords = item.get("keywords")
        if (
            not isinstance(keywords, list)
            or not keywords
            or any(not isinstance(k, str) or not k.strip() for k in keywords)
        ):
            errors.append(f"{prefix}: thiếu hoặc sai trường 'keywords'.")

        source = item.get("source")
        if not isinstance(source, dict):
            errors.append(f"{prefix}: thiếu trường 'source'.")
        else:
            if not isinstance(source.get("title"), str) or not source["title"].strip():
                errors.append(f"{prefix}: thiếu 'source.title'.")
            url_str = source.get("url")
            if not isinstance(url_str, str) or not url_str.strip():
                errors.append(f"{prefix}: thiếu 'source.url'.")
            else:
                parsed = urlsplit(url_str.strip())
                host = (parsed.hostname or "").lower()
                if parsed.scheme != "https":
                    errors.append(f"{prefix}: URL nguồn phải dùng https ({url_str}).")
                if not (host == "haui.edu.vn" or host.endswith(".haui.edu.vn")):
                    errors.append(f"{prefix}: URL nguồn không thuộc tên miền haui.edu.vn ({url_str}).")

        if "year" not in item:
            errors.append(f"{prefix}: thiếu trường 'year'.")
        else:
            year = item["year"]
            if year is not None and (type(year) is not int or not 1900 <= year <= 2099):
                errors.append(f"{prefix}: 'year' sai kiểu hoặc ngoài khoảng hợp lệ ({year!r}).")

        updated_at = item.get("updated_at")
        if not isinstance(updated_at, str) or not DATE_RE.fullmatch(updated_at.strip()):
            errors.append(f"{prefix}: thiếu hoặc sai định dạng 'updated_at' YYYY-MM-DD ({updated_at!r}).")

    for norm_text, ids in seen_contents.items():
        if len(ids) > 1:
            errors.append(f"Nội dung trùng lặp giữa các bản ghi: {', '.join(ids)}.")

    return errors


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Kiểm tra tính hợp lệ và chất lượng của data/knowledge.json.")
    parser.add_argument("--input", type=Path, default=DEFAULT_DATA, help="Đường dẫn tới knowledge.json.")
    parser.add_argument("--min-length", type=int, default=MIN_CONTENT_LENGTH, help="Độ dài nội dung tối thiểu.")
    args = parser.parse_args()

    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as err:
        print(f"Lỗi đọc tệp {args.input}: {err}")
        return 1

    errors = validate_knowledge(data, min_content_len=args.min_length)
    if errors:
        print(f"Phát hiện {len(errors)} lỗi trong {args.input}:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"Hợp lệ: {len(data)} bản ghi trong {args.input} đạt đủ tiêu chuẩn chất lượng.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
