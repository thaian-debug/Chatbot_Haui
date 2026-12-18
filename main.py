"""Run the HaUI Agent local web application."""

import argparse
from collections import deque
from datetime import datetime, timezone
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import sys
import threading
import time
from urllib.parse import urlsplit

from haui_chatbot.agent import Chatbot, MAX_HISTORY, MAX_HISTORY_CONTENT, MAX_MESSAGE
from haui_chatbot.generation import Model
from haui_chatbot.retrieval import KnowledgeBase


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data" / "knowledge.json"
EMBEDDINGS = ROOT / "data" / "embeddings.json"
FEEDBACK_LOG = ROOT / "data" / "feedback.jsonl"
_FEEDBACK_LOCK = threading.Lock()
MAX_REQUEST_BYTES = 200_000
DEFAULT_RATE_LIMIT_MAX = 30
DEFAULT_RATE_LIMIT_WINDOW = 60
STATIC_EXTENSIONS = {".html", ".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff2"}


class RateLimiter:
    """Giới hạn tần suất theo IP trong bộ nhớ bằng cửa sổ trượt."""

    def __init__(self, max_requests=DEFAULT_RATE_LIMIT_MAX, window_seconds=DEFAULT_RATE_LIMIT_WINDOW):
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - bucket[0])) + 1)
                return False, retry_after
            bucket.append(ts)
            return True, 0


def load_chatbot(enable_model=True, retrieval_mode=None, allow_embeddings=None, return_notice=False):
    offline = (not enable_model) if allow_embeddings is None else (not allow_embeddings)
    knowledge = KnowledgeBase.load(
        DATA,
        retrieval_mode=retrieval_mode,
        embeddings_path=EMBEDDINGS,
        offline=offline,
    )
    if enable_model:
        model, notice = Model.resolve_from_environment()
    else:
        model, notice = None, ""
    bot = Chatbot(knowledge, model)
    return (bot, notice) if return_notice else bot


class Handler(BaseHTTPRequestHandler):
    server_version = "HaUI-Agent/1.0"
    sys_version = ""

    def __init__(self, *args, chatbot, rate_limiter=None, feedback_path=None, **kwargs):
        self.chatbot = chatbot
        self.rate_limiter = rate_limiter
        self.feedback_path = Path(feedback_path) if feedback_path is not None else FEEDBACK_LOG
        super().__init__(*args, **kwargs)

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, format, *args):
        # Do not persist chats or user-supplied URLs in the access log.
        pass

    def write_response(self, status, payload, media_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if extra_headers:
            for header_name, header_val in extra_headers.items():
                self.send_header(header_name, str(header_val))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                return

    def json_response(self, status, result, extra_headers=None):
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.write_response(status, payload, "application/json; charset=utf-8", extra_headers=extra_headers)

    def error_response(self, status, message, extra_headers=None):
        self.json_response(status, {"error": message}, extra_headers=extra_headers)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/meta":
            return self.json_response(HTTPStatus.OK, self.chatbot.metadata())
        if path == "/api/sources":
            return self.json_response(HTTPStatus.OK, {"sources": self.chatbot.source_catalog()})
        if path == "/api/health":
            return self.json_response(HTTPStatus.OK, {"status": "ok"})
        if path == "/":
            path = "/static/index.html"
        if path.startswith("/static/"):
            relative = PurePosixPath(path.removeprefix("/static/"))
            if not relative.is_absolute() and ".." not in relative.parts and relative.suffix in STATIC_EXTENSIONS:
                candidate = (STATIC / relative).resolve()
                if candidate.is_relative_to(STATIC) and candidate.is_file():
                    media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                    if candidate.suffix in {".html", ".css", ".js", ".svg"}:
                        media_type += "; charset=utf-8"
                    return self.write_response(HTTPStatus.OK, candidate.read_bytes(), media_type)
        return self.error_response(HTTPStatus.NOT_FOUND, "Không tìm thấy nội dung yêu cầu.")

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/api/chat", "/api/feedback"):
            return self.error_response(HTTPStatus.NOT_FOUND, "Không tìm thấy địa chỉ API.")
        if path == "/api/chat" and self.rate_limiter is not None:
            client_ip = self.client_address[0] if self.client_address else "unknown"
            allowed, retry_after = self.rate_limiter.allow(client_ip)
            if not allowed:
                return self.error_response(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    "Bạn gửi yêu cầu quá nhanh. Vui lòng thử lại sau giây lát.",
                    extra_headers={"Retry-After": retry_after},
                )
        if self.headers.get_content_type() != "application/json":
            return self.error_response(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "API yêu cầu dữ liệu JSON.")
        raw_length = self.headers.get("Content-Length", "")
        if not raw_length.isascii() or not raw_length.isdecimal() or len(raw_length) > 9:
            return self.error_response(HTTPStatus.BAD_REQUEST, "Kích thước yêu cầu không hợp lệ.")
        length = int(raw_length)
        if length > MAX_REQUEST_BYTES:
            return self.error_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Yêu cầu quá lớn.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            return self.error_response(HTTPStatus.BAD_REQUEST, "Nội dung JSON không hợp lệ.")
        except TimeoutError:
            return self.error_response(HTTPStatus.REQUEST_TIMEOUT, "Hết thời gian nhận yêu cầu.")

        if path == "/api/feedback":
            try:
                entry = validate_feedback_payload(payload)
            except ValueError as error:
                return self.error_response(HTTPStatus.BAD_REQUEST, str(error))
            try:
                append_feedback(entry, self.feedback_path)
            except OSError:
                return self.error_response(HTTPStatus.INTERNAL_SERVER_ERROR, "Chưa lưu được phản hồi.")
            return self.json_response(HTTPStatus.OK, {"status": "saved"})

        try:
            message, history = validate_chat_payload(payload)
        except ValueError as error:
            return self.error_response(HTTPStatus.BAD_REQUEST, str(error))
        try:
            result = self.chatbot.answer(message, history)
        except Exception as error:
            print(f"Xử lý câu hỏi gặp lỗi ({type(error).__name__}).", flush=True)
            return self.error_response(HTTPStatus.INTERNAL_SERVER_ERROR, "Chưa xử lý được câu hỏi. Bạn hãy thử lại.")
        return self.json_response(HTTPStatus.OK, result)


def validate_chat_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("Yêu cầu phải là đối tượng JSON.")
    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Bạn hãy nhập câu hỏi trước khi gửi.")
    if len(message) > MAX_MESSAGE:
        raise ValueError(f"Câu hỏi tối đa {MAX_MESSAGE} ký tự.")
    history = payload.get("history", [])
    if not isinstance(history, list):
        raise ValueError("Lịch sử hội thoại phải là danh sách.")
    recent = []
    for item in history[-MAX_HISTORY:]:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            raise ValueError("Lượt hội thoại không hợp lệ.")
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Nội dung lượt hội thoại không hợp lệ.")
        recent.append({"role": item["role"], "content": content[:MAX_HISTORY_CONTENT]})
    try:
        message.encode("utf-8")
        for item in recent:
            item["content"].encode("utf-8")
    except UnicodeError as error:
        raise ValueError("Nội dung chứa ký tự Unicode không hợp lệ.") from error
    return message.strip(), recent


def validate_feedback_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("Phản hồi phải là đối tượng JSON.")
    rating = payload.get("rating")
    if rating not in ("up", "down"):
        raise ValueError("Đánh giá phải là 'up' hoặc 'down'.")
    question = payload.get("question")
    answer = payload.get("answer")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Thiếu câu hỏi của phản hồi.")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Thiếu câu trả lời của phản hồi.")
    mode = payload.get("mode")
    status = payload.get("status")
    source_ids = payload.get("source_ids", [])
    if not isinstance(source_ids, list):
        source_ids = []
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rating": rating,
        "question": question.strip()[:MAX_MESSAGE],
        "answer": answer.strip()[:4000],
        "mode": mode if isinstance(mode, str) else "extractive",
        "llm_fallback": bool(payload.get("llm_fallback", False)),
        "status": status if isinstance(status, str) else "",
        "source_ids": [str(s)[:120] for s in source_ids[:10]],
    }


def append_feedback(entry, path=FEEDBACK_LOG):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with _FEEDBACK_LOCK:
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line)


class LocalHTTPServer(ThreadingHTTPServer):
    # Tắt reuse address để không bị hai tiến trình cùng chiếm một cổng trên Windows.
    allow_reuse_address = False


def make_server(chatbot, port, rate_limiter=None, feedback_path=None):
    limiter = rate_limiter if rate_limiter is not None else RateLimiter()
    handler = partial(Handler, chatbot=chatbot, rate_limiter=limiter, feedback_path=feedback_path)
    return LocalHTTPServer(("127.0.0.1", port), handler)


def _parse_dotenv_value(raw_value: str) -> str:
    """Phân tích giá trị trong .env: xử lý dấu nháy đơn/kép và comment nội dòng an toàn."""
    value = raw_value.strip()
    if not value:
        return ""
    quote = value[0]
    if quote in ("'", '"'):
        chars = []
        i = 1
        while i < len(value):
            ch = value[i]
            if quote == '"' and ch == "\\" and i + 1 < len(value):
                nxt = value[i + 1]
                escapes = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
                chars.append(escapes.get(nxt, nxt))
                i += 2
                continue
            if ch == quote:
                return "".join(chars)
            chars.append(ch)
            i += 1
        return "".join(chars)
    # Không có dấu nháy: cắt phần comment bắt đầu bởi '#' (khi đứng đầu hoặc sau khoảng trắng)
    for idx, ch in enumerate(value):
        if ch == "#" and (idx == 0 or value[idx - 1].isspace()):
            return value[:idx].rstrip()
    return value


def _load_dotenv(path=ROOT / ".env"):
    """Nạp biến môi trường từ tệp .env cục bộ nếu có (không ghi đè biến đã đặt sẵn, không ghi log giá trị)."""
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export ") and len(line) > 7:
            line = line[7:].strip()
            if "=" not in line:
                continue
        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not key or not all(c.isalnum() or c == "_" for c in key):
            continue
        value = _parse_dotenv_value(raw_value)
        if key not in os.environ:
            os.environ[key] = value


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Khởi động HaUI Agent trên máy này.")
    parser.add_argument("--port", type=int, default=8000, help="Cổng HTTP cục bộ, mặc định 8000.")
    parser.add_argument("--offline", action="store_true", help="Dùng kho tri thức với chế độ trích xuất.")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Cổng phải nằm trong khoảng 0–65535.")
    try:
        chatbot, llm_notice = load_chatbot(enable_model=not args.offline, return_notice=True)
        server = make_server(chatbot, args.port)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Không khởi động được HaUI Agent. {error}\n")
    with server:
        if not args.offline and llm_notice:
            print(f"[Thông báo] {llm_notice}", flush=True)
        mode = chatbot.model.name if chatbot.model else "trích xuất cục bộ"
        print(f"HaUI Agent · {mode}\nMở http://127.0.0.1:{server.server_port} · Ctrl+C để dừng.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nĐã dừng HaUI Agent.")


if __name__ == "__main__":
    main()
