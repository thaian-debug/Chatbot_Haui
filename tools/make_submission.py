"""Đóng gói mã nguồn và dữ liệu sạch thành tệp .zip 1 lớp thư mục gốc để nộp bài."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "HaUI-Agent-submission.zip"
DEFAULT_ROOT_NAME = "HaUI-Agent"

REQUIRED_FILES = (
    "main.py",
    "evaluate.py",
    "evaluate_heldout.py",
    "README.md",
    ".gitignore",
    ".env.example",
    "data/knowledge.json",
    "data/eval/heldout_template.json",
)
INCLUDE_DIRS = ("haui_chatbot", "static", "tools", "tests", "docs")
EXCLUDED_DIR_PARTS = frozenset({"__pycache__", ".git", ".venv", ".local-tools"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo", ".pyd", ".zip"})
EXCLUDED_REL_PATHS = frozenset({
    ".env",
    "data/candidates.json",
    "data/embeddings.json",
    "data/feedback.jsonl",
})


def is_excluded(rel_path: Path, output_path: Path, full_path: Path) -> bool:
    """Kiểm tra tệp có thuộc danh sách loại trừ khỏi gói nộp bài hay không."""
    if full_path.resolve() == output_path.resolve():
        return True
    posix_rel = rel_path.as_posix()
    name = rel_path.name
    if (name == ".env" or name.startswith(".env.")) and name != ".env.example":
        return True
    if (
        posix_rel in EXCLUDED_REL_PATHS
        or posix_rel.startswith("data/raw/")
        or posix_rel.startswith("data/raw/html/")
    ):
        return True
    if any(part in EXCLUDED_DIR_PARTS for part in rel_path.parts):
        return True
    if rel_path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def collect_submission_files(output_path: Path, root: Path = ROOT) -> list[Path]:
    """Thu thập danh sách tệp hợp lệ (đường dẫn tương đối so với thư mục gốc dự án)."""
    collected: dict[str, Path] = {}

    for rel_str in REQUIRED_FILES:
        rel_path = Path(rel_str)
        full_path = root / rel_path
        if not full_path.is_file():
            raise FileNotFoundError(f"Thiếu tệp bắt buộc khi đóng gói: {rel_str}")
        if not is_excluded(rel_path, output_path, full_path):
            collected[rel_path.as_posix()] = rel_path

    for dir_name in INCLUDE_DIRS:
        dir_path = root / dir_name
        if not dir_path.is_dir():
            continue
        for item in sorted(dir_path.rglob("*")):
            if not item.is_file():
                continue
            rel_path = item.relative_to(root)
            if not is_excluded(rel_path, output_path, item):
                collected[rel_path.as_posix()] = rel_path

    return [collected[key] for key in sorted(collected)]


def build_zip(output_path: Path, root_name: str, root: Path = ROOT) -> tuple[int, int, list[str], list[str]]:
    """Tạo file zip cấu trúc phẳng đúng 1 thư mục gốc duy nhất."""
    clean_root = root_name.strip().strip("/\\") or DEFAULT_ROOT_NAME
    if "/" in clean_root or "\\" in clean_root:
        raise ValueError("Tên thư mục gốc (--root-name) chỉ được gồm 1 cấp.")

    files = collect_submission_files(output_path, root=root)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for rel_path in files:
            arcname = f"{clean_root}/{rel_path.as_posix()}"
            archive.write(root / rel_path, arcname=arcname)

    with zipfile.ZipFile(output_path, "r") as check_zip:
        names = check_zip.namelist()

    top_roots = sorted({name.split("/", 1)[0] for name in names if "/" in name})
    inner_entries = sorted({
        name.split("/", 2)[1] + ("/" if len(name.split("/", 2)) == 3 else "")
        for name in names
        if len(name.split("/")) >= 2
    })
    return len(files), output_path.stat().st_size, top_roots, inner_entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Đóng gói HaUI Agent thành tệp .zip sạch để nộp bài."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Đường dẫn tệp .zip đầu ra (mặc định HaUI-Agent-submission.zip).",
    )
    parser.add_argument(
        "--root-name",
        default=DEFAULT_ROOT_NAME,
        help="Tên thư mục gốc duy nhất bên trong tệp zip (mặc định HaUI-Agent).",
    )
    args = parser.parse_args()

    file_count, size_bytes, top_roots, inner_entries = build_zip(args.output, args.root_name)
    size_kb = size_bytes / 1024.0
    size_mb = size_bytes / (1024.0 * 1024.0)

    print(f"Đã đóng gói {file_count} tệp vào: {args.output}")
    print(f"Dung lượng tệp zip: {size_bytes:,} bytes ({size_kb:.1f} KB / {size_mb:.2f} MB)")
    print(f"Thư mục gốc trong zip ({len(top_roots)}): {', '.join(top_roots)}")
    print("Cấu trúc cấp 1 bên trong thư mục gốc:")
    for entry in inner_entries:
        print(f"  - {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
