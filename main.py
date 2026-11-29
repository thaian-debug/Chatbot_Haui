"""Run the HaUI Agent local web application."""

import argparse
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path, PurePosixPath
import sys
from urllib.parse import urlsplit

from haui_chatbot.agent import Chatbot, MAX_HISTORY, MAX_HISTORY_CONTENT, MAX_MESSAGE
from haui_chatbot.generation import Model
from haui_chatbot.retrieval import KnowledgeBase


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data" / "knowledge.json"
MAX_REQUEST_BYTES = 200_000
STATIC_EXTENSIONS = {".html", ".css", ".js", ".svg", ".png", ".webp", ".ico", ".woff2"}


def load_chatbot(enable_model=True):
    return Chatbot(KnowledgeBase.load(DATA), Model.from_environment() if enable_model else None)


class Handler(BaseHTTPRequestHandler):
    server_version = "HaUI-Agent/1.0"
    sys_version = ""

    def __init__(self, *args, chatbot, **kwargs):
        self.chatbot = chatbot
        super().__init__(*args, **kwargs)

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, format, *args):
        # Do not persist chats or user-supplied URLs in the access log.
        pass

    def write_response(self, status, payload, media_type):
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
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                return

    def json_response(self, status, result):
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.write_response(status, payload, "application/json; charset=utf-8")

    def error_response(self, status, message):
        self.json_response(status, {"error": message})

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
        if urlsplit(self.path).path != "/api/chat":
            return self.error_response(HTTPStatus.NOT_FOUND, "Không tìm thấy địa chỉ API.")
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
            message, history = validate_chat_payload(payload)
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            return self.error_response(HTTPStatus.BAD_REQUEST, "Nội dung JSON không hợp lệ.")
        except ValueError as error:
            return self.error_response(HTTPStatus.BAD_REQUEST, str(error))
        except TimeoutError:
            return self.error_response(HTTPStatus.REQUEST_TIMEOUT, "Hết thời gian nhận yêu cầu.")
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


def make_server(chatbot, port):
    handler = partial(Handler, chatbot=chatbot)
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Khởi động HaUI Agent trên máy này.")
    parser.add_argument("--port", type=int, default=8000, help="Cổng HTTP cục bộ, mặc định 8000.")
    parser.add_argument("--offline", action="store_true", help="Dùng kho tri thức với chế độ trích xuất.")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Cổng phải nằm trong khoảng 0–65535.")
    try:
        chatbot = load_chatbot(enable_model=not args.offline)
        server = make_server(chatbot, args.port)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Không khởi động được HaUI Agent. {error}\n")
    with server:
        mode = chatbot.model.name if chatbot.model else "trích xuất cục bộ"
        print(f"HaUI Agent · {mode}\nMở http://127.0.0.1:{server.server_port} · Ctrl+C để dừng.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nĐã dừng HaUI Agent.")


if __name__ == "__main__":
    main()
