"""Polite public crawler for haui.edu.vn and its subdomains using Python stdlib only."""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict, deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
HTML_DIR = RAW_DIR / "html"
PAGES_PATH = RAW_DIR / "pages.jsonl"
LOG_PATH = RAW_DIR / "crawl_log.json"

USER_AGENT = "HaUIAgentResearchBot/1.0 (nghien cuu sinh vien)"
HOST_DELAY_SECONDS = 1.25
REQUEST_TIMEOUT = 15
MAX_HTML_BYTES = 2_000_000
MAX_NEWS_FROM_SITEMAP = 25
MAX_SUBDOMAIN_PAGES_PER_HOST = 8
MAX_SUBDOMAIN_TOTAL = 70
MAX_SUBDOMAIN_DEPTH = 2

EXCLUDED_HOSTS = {
    "cdn.haui.edu.vn",
    "mail.haui.edu.vn",
    "matomo.haui.edu.vn",
    "chatwoot.haui.edu.vn",
    "egov.haui.edu.vn",
    "one.haui.edu.vn",
    "xettuyen.haui.edu.vn",
    "sso.haui.edu.vn",
    "id.haui.edu.vn",
    "auth.haui.edu.vn",
    "en.haui.edu.vn",
    "myhaui.haui.edu.vn",
    "dkhp.haui.edu.vn",
    "eop.haui.edu.vn",
}

EXCLUDED_PATH_RE = re.compile(
    r"(?:/en(?:/|$)|/api/|/xem-truoc/|/tim-kiem(?:/|$)|/search(?:/|$)"
    r"|/login(?:/|$)|/dang-nhap(?:/|$)|/signin(?:/|$)|/auth(?:/|$)"
    r"|/account(?:/|$)|/tai-khoan(?:/|$)|/tuyendung-cv(?:/|$)"
    r"|/chinh-sach-du-lieu(?:/|$)|/so-do-trang(?:/|$)|/bao-chi(?:/|$)|/can-bo(?:/|$))",
    re.IGNORECASE,
)

EXCLUDED_EXT_RE = re.compile(
    r"\.(?:jpg|jpeg|png|gif|webp|svg|ico|mp4|mp3|avi|mov|wmv|zip|rar|7z|tar|gz|exe|css|js|woff|woff2|ttf|eot|doc|docx|xls|xlsx|ppt|pptx)$",
    re.IGNORECASE,
)

NEWS_SLUG_KEYWORDS = (
    "tuyen-sinh",
    "hoc-phi",
    "hoc-bong",
    "diem-chuan",
    "quy-che",
    "nhap-hoc",
    "ky-tuc-xa",
    "thac-si",
    "tien-si",
    "tot-nghiep",
    "lich-thi",
    "sinh-vien",
    "thu-vien",
    "cau-lac-bo",
    "ho-tro",
    "chuong-trinh",
    "dao-tao",
)

SUBDOMAIN_PRIORITY_KEYWORDS = (
    "gioi-thieu",
    "dao-tao",
    "tuyen-sinh",
    "hoc-bong",
    "bieu-mau",
    "quy-che",
    "quy-dinh",
    "lien-he",
    "hoat-dong",
    "cau-lac-bo",
    "thu-vien",
    "dich-vu",
    "sinh-vien",
    "thong-bao",
    "noi-quy",
    "hoc-vu",
)

SEED_SUBDOMAINS = [
    "https://dsa.haui.edu.vn/",
    "https://lic.haui.edu.vn/",
    "https://smae.haui.edu.vn/",
    "https://dea.haui.edu.vn/vn",
    "https://khcn.haui.edu.vn/vn",
    "https://sv.haui.edu.vn/vn",
    "https://qldt.haui.edu.vn/vn",
    "https://ktx.haui.edu.vn/vn",
    "https://ssc.haui.edu.vn/vn",
    "https://sict.haui.edu.vn/vn",
    "https://tuyensinh.haui.edu.vn/",
    "https://alumni.haui.edu.vn/",
]

SKIP_CONTAINER_TOKENS = (
    "navbar",
    "nav-menu",
    "menu-main",
    "main-menu",
    "top-menu",
    "megamenu",
    "sidebar",
    "breadcrumb",
    "footer",
    "header",
    "social-share",
    "related-news",
    "related-post",
    "cookie",
    "pagination",
)


class PageExtractor(HTMLParser):
    """Extract clean page metadata, structured text blocks, internal links, and PDF links."""

    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = ""
        self.meta_description = ""
        self.h1 = ""
        self.has_password_input = False

        self._in_title = False
        self._in_h1 = False
        self._skip_depth = 0
        self._skip_stack: list[bool] = []
        self._main_depth = 0
        self._in_heading_tag: str | None = None
        self._heading_buf: list[str] = []

        self._in_tr = False
        self._in_cell = False
        self._cell_buf: list[str] = []
        self._row_cells: list[str] = []

        self.all_chunks: list[str] = []
        self.main_chunks: list[str] = []
        self.headings: list[tuple[str, str]] = []
        self.links: list[tuple[str, str]] = []
        self.pdf_links: list[tuple[str, str]] = []

        self._in_a = False
        self._a_href: str | None = None
        self._a_text: list[str] = []

    def _is_skip_tag(self, tag: str, attr_map: dict[str, str]) -> bool:
        if tag in ("script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "iframe"):
            return True
        cls_id = f"{attr_map.get('class', '')} {attr_map.get('id', '')}".lower()
        role = attr_map.get("role", "").lower()
        if role in ("navigation", "banner", "contentinfo", "search"):
            return True
        return any(tok in cls_id for tok in SKIP_CONTAINER_TOKENS)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            name = attr_map.get("name", "").lower()
            if name == "description" and attr_map.get("content"):
                self.meta_description = attr_map["content"].strip()
        if tag == "input" and attr_map.get("type", "").lower() == "password":
            self.has_password_input = True

        if tag == "a" and attr_map.get("href"):
            self._in_a = True
            self._a_href = attr_map["href"].strip()
            self._a_text = []

        is_skip = self._is_skip_tag(tag, attr_map)
        self._skip_stack.append(is_skip)
        if is_skip:
            self._skip_depth += 1

        if tag == "main":
            self._main_depth += 1
        if tag == "title":
            self._in_title = True

        if self._skip_depth == 0:
            if tag == "h1":
                self._in_h1 = True
            if tag in ("h1", "h2", "h3", "h4"):
                self._in_heading_tag = tag
                self._heading_buf = []
            if tag == "tr":
                self._in_tr = True
                self._row_cells = []
            if tag in ("td", "th") and self._in_tr:
                self._in_cell = True
                self._cell_buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_a:
            href = self._a_href or ""
            anchor = " ".join("".join(self._a_text).split())
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                abs_url = urljoin(self.base_url, href)
                if re.search(r"\.pdf(?:[?#]|$)", abs_url, re.IGNORECASE):
                    self.pdf_links.append((anchor, abs_url))
                else:
                    self.links.append((anchor, abs_url))
            self._in_a = False
            self._a_href = None
            self._a_text = []

        if self._skip_depth == 0:
            if tag in ("td", "th") and self._in_cell:
                cell = " ".join("".join(self._cell_buf).split())
                if cell:
                    self._row_cells.append(cell)
                self._in_cell = False
                self._cell_buf = []
            if tag == "tr" and self._in_tr:
                if self._row_cells:
                    row_line = " | ".join(self._row_cells)
                    self._append_text(f"\n{row_line}\n")
                self._in_tr = False
                self._row_cells = []
            if tag in ("h1", "h2", "h3", "h4") and self._in_heading_tag == tag:
                htext = " ".join("".join(self._heading_buf).split())
                if htext:
                    self.headings.append((tag, htext))
                    self._append_text(f"\n## {htext}\n")
                self._in_heading_tag = None
                self._heading_buf = []
            if tag == "h1":
                self._in_h1 = False
            if tag in ("p", "div", "li", "section", "article", "br", "dd", "dt"):
                self._append_text("\n")

        if tag == "title":
            self._in_title = False
        if tag == "main" and self._main_depth > 0:
            self._main_depth -= 1
        if self._skip_stack:
            was_skip = self._skip_stack.pop()
            if was_skip and self._skip_depth > 0:
                self._skip_depth -= 1

    def _append_text(self, text: str) -> None:
        self.all_chunks.append(text)
        if self._main_depth > 0:
            self.main_chunks.append(text)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._in_a:
            self._a_text.append(data)
        if self._skip_depth > 0:
            return
        cleaned = " ".join(data.split())
        if not cleaned:
            return
        if self._in_h1 and not self.h1:
            self.h1 += cleaned + " "
        if self._in_heading_tag:
            self._heading_buf.append(cleaned + " ")
            return
        if self._in_cell:
            self._cell_buf.append(cleaned + " ")
            return
        self._append_text(cleaned + " ")

    def extracted_text(self) -> tuple[str, bool]:
        raw = "".join(self.main_chunks if self.main_chunks else self.all_chunks)
        lines = []
        for line in raw.splitlines():
            s = " ".join(line.split())
            if s:
                lines.append(s)
        return "\n".join(lines), bool(self.main_chunks)


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if host == "www.haui.edu.vn":
        host = "haui.edu.vn"
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit((scheme, f"{host}{port}", path, parts.query, ""))


def is_allowed_host(host: str | None) -> bool:
    if not host:
        return False
    h = host.lower()
    if h in EXCLUDED_HOSTS:
        return False
    return h == "haui.edu.vn" or h.endswith(".haui.edu.vn")


def should_skip_url(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return "unsupported_scheme"
    if not is_allowed_host(parts.hostname):
        return "excluded_or_external_host"
    if parts.query and any(k in parts.query.lower() for k in ("page=", "sort=", "filter=", "search=", "token=")):
        return "query_param"
    if EXCLUDED_PATH_RE.search(parts.path or "/"):
        return "excluded_path"
    if EXCLUDED_EXT_RE.search(parts.path or ""):
        return "excluded_extension"
    return None


class PoliteFetcher:
    def __init__(self) -> None:
        self.last_request_by_host: dict[str, float] = {}
        self.robots_cache: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.robots_notes: dict[str, str] = {}

    def _wait_host(self, host: str) -> None:
        last = self.last_request_by_host.get(host)
        if last is not None:
            elapsed = time.monotonic() - last
            if elapsed < HOST_DELAY_SECONDS:
                time.sleep(HOST_DELAY_SECONDS - elapsed)
        self.last_request_by_host[host] = time.monotonic()

    def _get_robots(self, scheme: str, host: str) -> urllib.robotparser.RobotFileParser | None:
        if host in self.robots_cache:
            return self.robots_cache[host]
        robots_url = f"{scheme}://{host}/robots.txt"
        self._wait_host(host)
        req = urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT})
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(robots_url)
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                body = resp.read(200_000).decode("utf-8", "replace")
            rp.parse(body.splitlines())
            self.robots_cache[host] = rp
            self.robots_notes[host] = "200 OK"
            return rp
        except urllib.error.HTTPError as err:
            self.robots_cache[host] = None
            self.robots_notes[host] = f"HTTP {err.code}"
            return None
        except Exception as err:
            self.robots_cache[host] = None
            self.robots_notes[host] = f"{type(err).__name__}: {err}"
            return None

    def is_allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        rp = self._get_robots(parts.scheme or "https", host)
        if rp is None:
            return True
        return rp.can_fetch(USER_AGENT, url)

    def fetch(self, url: str) -> tuple[int, str, str, bytes]:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        self._wait_host(host)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "vi,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read(MAX_HTML_BYTES + 1)
            return resp.status, canonicalize_url(resp.geturl()), ctype, raw


def fetch_sitemap_urls(fetcher: PoliteFetcher, sitemap_url: str) -> list[str]:
    _, _, _, raw = fetcher.fetch(sitemap_url)
    root = ET.fromstring(raw.decode("utf-8", "replace"))
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    return [el.text.strip() for el in root.findall(".//s:loc", ns) if el.text]


def is_login_page(url: str, title: str, h1: str, text: str, has_password: bool) -> bool:
    low_title = f"{title} {h1}".lower()
    if any(k in low_title for k in ("đăng nhập", "login", "sign in", "sso", "xác thực")):
        return True
    if has_password and len(text) < 600:
        return True
    if "/login" in url.lower() or "/dang-nhap" in url.lower():
        return True
    return False


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    HTML_DIR.mkdir(parents=True, exist_ok=True)

    fetcher = PoliteFetcher()
    visited: set[str] = set()
    success_pages: list[dict] = []
    errors: list[dict] = []
    skipped_robots: list[str] = []
    skipped_login: list[str] = []
    skipped_other: dict[str, int] = Counter()
    discovered_subdomains: set[str] = set()
    pdfs_found: dict[str, dict] = {}
    by_host_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"visited": 0, "success": 0, "error": 0})

    # 1. Seed primary haui.edu.vn URLs from sitemaps
    primary_queue: deque[tuple[str, str]] = deque()
    for sm_name, tag in (
        ("https://haui.edu.vn/sitemap/trang.xml", "core"),
        ("https://haui.edu.vn/sitemap/don-vi.xml", "unit"),
        ("https://haui.edu.vn/sitemap/nganh.xml", "major"),
    ):
        try:
            for u in fetch_sitemap_urls(fetcher, sm_name):
                cu = canonicalize_url(u)
                if not should_skip_url(cu):
                    primary_queue.append((cu, tag))
        except Exception as err:
            errors.append({"url": sm_name, "host": "haui.edu.vn", "reason": f"sitemap_error: {type(err).__name__}: {err}"})

    try:
        news_urls = fetch_sitemap_urls(fetcher, "https://haui.edu.vn/sitemap/tin-tuc.xml")
        selected_news = []
        for u in news_urls:
            cu = canonicalize_url(u)
            if should_skip_url(cu):
                continue
            slug = urlsplit(cu).path.lower()
            if any(kw in slug for kw in NEWS_SLUG_KEYWORDS):
                selected_news.append(cu)
            if len(selected_news) >= MAX_NEWS_FROM_SITEMAP:
                break
        for cu in selected_news:
            primary_queue.append((cu, "news"))
    except Exception as err:
        errors.append({"url": "https://haui.edu.vn/sitemap/tin-tuc.xml", "host": "haui.edu.vn", "reason": f"sitemap_error: {type(err).__name__}: {err}"})

    # 2. Subdomain BFS queue: (url, host, depth)
    sub_queue: deque[tuple[str, str, int]] = deque()
    seen_sub_queued: set[str] = set()
    subdomain_counts: Counter[str] = Counter()

    def enqueue_subdomain_root(raw_url: str) -> None:
        cu = canonicalize_url(raw_url)
        if should_skip_url(cu):
            return
        host = (urlsplit(cu).hostname or "").lower()
        if host == "haui.edu.vn":
            return
        discovered_subdomains.add(host)
        if cu not in seen_sub_queued:
            seen_sub_queued.add(cu)
            sub_queue.append((cu, host, 0))

    for seed in SEED_SUBDOMAINS:
        enqueue_subdomain_root(seed)

    def process_page(url: str, source_tag: str, depth: int = 0) -> list[tuple[str, str]]:
        cu = canonicalize_url(url)
        if cu in visited:
            return []
        skip_reason = should_skip_url(cu)
        if skip_reason:
            skipped_other[skip_reason] += 1
            return []
        if not fetcher.is_allowed_by_robots(cu):
            visited.add(cu)
            skipped_robots.append(cu)
            return []

        visited.add(cu)
        host = (urlsplit(cu).hostname or "").lower()
        by_host_stats[host]["visited"] += 1

        try:
            status, final_url, ctype, raw = fetcher.fetch(cu)
        except urllib.error.HTTPError as err:
            by_host_stats[host]["error"] += 1
            errors.append({"url": cu, "host": host, "reason": f"HTTP {err.code}: {err.reason}"})
            return []
        except Exception as err:
            by_host_stats[host]["error"] += 1
            errors.append({"url": cu, "host": host, "reason": f"{type(err).__name__}: {err}"})
            return []

        if final_url != cu:
            if should_skip_url(final_url):
                skipped_other["redirect_excluded"] += 1
                return []
            if final_url in visited:
                skipped_other["redirect_duplicate"] += 1
                return []
            visited.add(final_url)

        if len(raw) > MAX_HTML_BYTES:
            skipped_other["too_large"] += 1
            return []
        if "text/html" not in ctype.lower() and "application/xhtml" not in ctype.lower():
            skipped_other["non_html"] += 1
            return []

        html_text = raw.decode("utf-8", "replace")
        extractor = PageExtractor(final_url)
        extractor.feed(html_text)
        extractor.close()

        text, has_main = extractor.extracted_text()
        title = " ".join(extractor.title.split())
        h1 = " ".join(extractor.h1.split())

        if is_login_page(final_url, title, h1, text, extractor.has_password_input):
            skipped_login.append(final_url)
            return []

        url_hash = hashlib.sha1(final_url.encode("utf-8")).hexdigest()[:16]
        (HTML_DIR / f"{url_hash}.html").write_text(html_text, encoding="utf-8")

        for anchor, pdf_url in extractor.pdf_links:
            pdf_clean = canonicalize_url(pdf_url)
            if is_allowed_host(urlsplit(pdf_clean).hostname) and pdf_clean not in pdfs_found:
                pdfs_found[pdf_clean] = {"title": anchor or Path(urlsplit(pdf_clean).path).name, "url": pdf_clean, "found_on": final_url}

        for _, link_url in extractor.links:
            lhost = (urlsplit(link_url).hostname or "").lower()
            if lhost and lhost != "haui.edu.vn" and is_allowed_host(lhost):
                enqueue_subdomain_root(f"https://{lhost}/")

        by_host_stats[host]["success"] += 1
        success_pages.append({
            "url": final_url,
            "host": (urlsplit(final_url).hostname or "").lower(),
            "source_tag": source_tag,
            "depth": depth,
            "status": status,
            "title": title,
            "h1": h1,
            "meta_description": extractor.meta_description,
            "has_main": has_main,
            "headings": extractor.headings[:40],
            "text": text,
            "html_file": f"html/{url_hash}.html",
        })
        return extractor.links

    print(f"Starting crawl: {len(primary_queue)} primary URLs queued...", flush=True)
    while primary_queue:
        u, tag = primary_queue.popleft()
        process_page(u, tag, depth=0)

    print(f"Primary done ({len(success_pages)} ok). Crawling subdomains ({len(sub_queue)} queued)...", flush=True)
    total_sub_success = 0
    while sub_queue and total_sub_success < MAX_SUBDOMAIN_TOTAL:
        u, host, depth = sub_queue.popleft()
        if subdomain_counts[host] >= MAX_SUBDOMAIN_PAGES_PER_HOST:
            continue
        before = len(success_pages)
        links = process_page(u, f"subdomain:{host}", depth=depth)
        if len(success_pages) > before:
            subdomain_counts[host] += 1
            total_sub_success += 1
        if depth < MAX_SUBDOMAIN_DEPTH and subdomain_counts[host] < MAX_SUBDOMAIN_PAGES_PER_HOST:
            prioritized = []
            normal = []
            for anchor, lu in links:
                cu = canonicalize_url(lu)
                if cu in visited or cu in seen_sub_queued or should_skip_url(cu):
                    continue
                if (urlsplit(cu).hostname or "").lower() != host:
                    continue
                low = (urlsplit(cu).path + " " + anchor).lower()
                if any(kw in low for kw in SUBDOMAIN_PRIORITY_KEYWORDS):
                    prioritized.append(cu)
                else:
                    normal.append(cu)
            for cu in (prioritized + normal)[:12]:
                seen_sub_queued.add(cu)
                sub_queue.append((cu, host, depth + 1))

    with PAGES_PATH.open("w", encoding="utf-8") as f:
        for page in success_pages:
            f.write(json.dumps(page, ensure_ascii=False) + "\n")

    log_data = {
        "user_agent": USER_AGENT,
        "total_visited": len(visited),
        "total_success": len(success_pages),
        "total_errors": len(errors),
        "robots_notes": fetcher.robots_notes,
        "by_host": dict(sorted(by_host_stats.items())),
        "discovered_subdomains": sorted(discovered_subdomains),
        "skipped_robots": skipped_robots,
        "skipped_login": skipped_login,
        "skipped_other": dict(skipped_other),
        "pdfs_found_count": len(pdfs_found),
        "pdfs_found": list(pdfs_found.values())[:80],
        "errors": errors,
    }
    LOG_PATH.write_text(json.dumps(log_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Crawl finished: visited={len(visited)}, success={len(success_pages)}, "
        f"errors={len(errors)}, robots_skipped={len(skipped_robots)}, login_skipped={len(skipped_login)}",
        flush=True,
    )


if __name__ == "__main__":
    main()
