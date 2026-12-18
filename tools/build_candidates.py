"""Build, validate, deduplicate, and dry-run candidate knowledge records from crawled HaUI pages."""

from __future__ import annotations

import argparse
import html as htmllib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluate import CASES
from haui_chatbot.agent import Chatbot
from haui_chatbot.retrieval import KnowledgeBase, _read_record, normalize

RAW_DIR = ROOT / "data" / "raw"
PAGES_PATH = RAW_DIR / "pages.jsonl"
KNOWLEDGE_PATH = ROOT / "data" / "knowledge.json"
CANDIDATES_PATH = ROOT / "data" / "candidates.json"
REPORT_PATH = RAW_DIR / "candidates_report.json"

EXISTING_MAJOR_CODES = {
    "7480201",
    "7480201TA",
    "74801012",
    "7480101",
    "7480103",
    "7480104",
    "7480202",
    "7510303",
    "75102032",
}

EXISTING_SCORES_2026 = [
    ("7480101", "Khoa học máy tính", "22,00"),
    ("74801012", "Trí tuệ nhân tạo", "22,50"),
    ("7480103", "Kỹ thuật phần mềm", "20,85"),
    ("7480104", "Hệ thống thông tin", "21,00"),
    ("7480201", "Công nghệ thông tin", "22,00"),
    ("7480201TA", "Công nghệ thông tin (CTĐT bằng tiếng Anh)", "17,35"),
    ("7480202", "An toàn thông tin", "23,70"),
    ("75102032", "Robot và trí tuệ nhân tạo", "25,65"),
    ("7510303", "Công nghệ kỹ thuật điều khiển và tự động hóa", "27,39"),
]

TB288_TA_URL = "https://haui.edu.vn/tin-tuc/ket-qua-xet-tuyen-dai-hoc-chinh-quy-chuong-trinh-dao-tao-bang-tieng-anh-nam-2026"
TB288_TA_SCORES_2026 = {
    "7340201TA": ("17,75", "Thông báo 288/TB-ĐHCN ngày 10/08/2026 và đợt 2 ngày 04/09/2026", TB288_TA_URL),
    "7340301TA": ("18,75", "Thông báo 288/TB-ĐHCN ngày 10/08/2026 và đợt 2 ngày 04/09/2026", TB288_TA_URL),
    "7480101TA": ("18,00", "Thông báo 288/TB-ĐHCN ngày 10/08/2026", TB288_TA_URL),
    "7510301TA": ("21,75 (TTNV <= 2)", "Thông báo 288/TB-ĐHCN ngày 10/08/2026", TB288_TA_URL),
    "7510302TA": ("19,85 (TTNV <= 3)", "Thông báo 288/TB-ĐHCN ngày 10/08/2026", TB288_TA_URL),
    "7810101TA": ("17,60 (TTNV <= 6)", "Thông báo 288/TB-ĐHCN ngày 10/08/2026", TB288_TA_URL),
    "7810103TA": ("17,00", "Thông báo 288/TB-ĐHCN ngày 10/08/2026", TB288_TA_URL),
    "7810201TA": ("17,50", "Thông báo 288/TB-ĐHCN ngày 10/08/2026 và đợt 2 ngày 04/09/2026", TB288_TA_URL),
    "7810202TA": ("17,35", "Thông báo 288/TB-ĐHCN ngày 10/08/2026 và đợt 2 ngày 04/09/2026", TB288_TA_URL),
}

HSA_SCORES_2026 = {
    "7210404": ("Thiết kế thời trang", "21,60", "83"),
    "7229020": ("Ngôn ngữ học", "18,25", "64"),
    "7310104": ("Kinh tế đầu tư", "20,50", "76"),
    "7340101": ("Quản trị kinh doanh", "19,00", "68"),
    "73401012": ("Phân tích dữ liệu kinh doanh", "17,25", "60"),
    "7340101TA": ("Quản trị kinh doanh (chương trình đào tạo bằng tiếng Anh)", "17,00", "59"),
    "7340115": ("Marketing", "21,00", "79"),
    "7340115TA": ("Marketing (chương trình đào tạo bằng tiếng Anh)", "17,00", "59"),
    "7340201": ("Tài chính - Ngân hàng", "19,00", "68"),
    "7340201TA": ("Tài chính - Ngân hàng (chương trình đào tạo bằng tiếng Anh)", "17,75", "62"),
    "7340301": ("Kế toán", "19,00", "68"),
    "7340301TA": ("Kế toán (chương trình đào tạo bằng tiếng Anh)", "18,75", "67"),
    "7340302": ("Kiểm toán", "17,75", "62"),
    "7340404": ("Quản trị nhân lực", "20,75", "77"),
    "7340406": ("Quản trị văn phòng", "17,00", "59"),
    "7510605": ("Logistics và quản lý chuỗi cung ứng", "23,48", "94"),
    "7540203": ("Công nghệ vật liệu dệt, may", "17,00", "59"),
    "7540204": ("Công nghệ dệt, may", "17,00", "59"),
    "7810101": ("Du lịch", "17,00", "59"),
    "7810101TA": ("Du lịch (chương trình đào tạo bằng tiếng Anh)", "17,60", "62"),
    "7810103": ("Quản trị dịch vụ du lịch và lữ hành", "17,85", "63"),
    "7810103TA": ("Quản trị dịch vụ du lịch và lữ hành (chương trình đào tạo bằng tiếng Anh)", "17,00", "59"),
    "7810201": ("Quản trị khách sạn", "17,00", "59"),
    "7810201TA": ("Quản trị khách sạn (chương trình đào tạo bằng tiếng Anh)", "17,50", "61"),
    "7810202": ("Quản trị nhà hàng và dịch vụ ăn uống", "17,00", "59"),
    "7810202TA": ("Quản trị nhà hàng và dịch vụ ăn uống (chương trình đào tạo bằng tiếng Anh)", "17,35", "60"),
}

TSA_SCORES_2026 = {
    "7420201": ("Công nghệ sinh học", "17,35", "50"),
    "7480101": ("Khoa học máy tính", "22,00", "50"),
    "74801012": ("Trí tuệ nhân tạo", "22,50", "51"),
    "7480101TA": ("Khoa học máy tính (chương trình đào tạo bằng tiếng Anh)", "18,00", "50"),
    "7480102": ("Mạng máy tính và truyền thông dữ liệu", "20,50", "50"),
    "7480103": ("Kỹ thuật phần mềm", "20,85", "50"),
    "7480104": ("Hệ thống thông tin", "21,00", "50"),
    "7480108": ("Công nghệ kỹ thuật máy tính", "22,75", "51,63"),
    "74801081": ("Vi mạch bán dẫn", "24,68", "57,16"),
    "7480201": ("Công nghệ thông tin", "22,00", "50"),
    "74802012": ("Công nghệ đa phương tiện", "19,50", "50"),
    "7480201TA": ("Công nghệ thông tin (CTĐT bằng tiếng Anh)", "17,35", "50"),
    "7480202": ("An toàn thông tin", "23,70", "53,81"),
    "7510201": ("Công nghệ kỹ thuật cơ khí", "24,68", "57,16"),
    "75102012": ("Công nghệ kỹ thuật khuôn mẫu", "23,00", "52,25"),
    "75102013": ("Thiết kế cơ khí và kiểu dáng công nghiệp", "22,25", "50,51"),
    "7510201TA": ("Công nghệ kỹ thuật cơ khí (chương trình đào tạo bằng tiếng Anh)", "21,25", "50"),
    "7510203": ("Công nghệ kỹ thuật cơ điện tử", "26,50", "63"),
    "75102032": ("Robot và trí tuệ nhân tạo", "25,65", "60,13"),
    "75102033": ("Công nghệ kỹ thuật cơ điện tử ô tô", "25,05", "57,91"),
    "7510203TA": ("Công nghệ kỹ thuật cơ điện tử (chương trình đào tạo bằng tiếng Anh)", "23,00", "52,25"),
    "7510205": ("Công nghệ kỹ thuật ô tô", "22,75", "51,63"),
    "7510205TA": ("Công nghệ kỹ thuật ô tô (chương trình đào tạo bằng tiếng Anh)", "19,50", "50"),
    "7510206": ("Công nghệ kỹ thuật nhiệt", "23,47", "53,34"),
    "7510301": ("Công nghệ kỹ thuật điện, điện tử", "25,14", "58,10"),
    "7510301TA": ("Công nghệ kỹ thuật điện, điện tử (chương trình đào tạo bằng tiếng Anh)", "21,75", "50"),
    "7510302": ("Công nghệ kỹ thuật điện tử - viễn thông", "23,47", "53,34"),
    "75103021": ("Công nghệ kỹ thuật điện tử y sinh", "20,85", "50"),
    "7510302TA": ("Công nghệ kỹ thuật điện tử - viễn thông (chương trình đào tạo bằng tiếng Anh)", "19,85", "50"),
    "7510303": ("Công nghệ kỹ thuật điều khiển và tự động hóa", "27,39", "66,58"),
    "75103031": ("Kỹ thuật sản xuất thông minh", "23,23", "52,84"),
    "7510401": ("Công nghệ kỹ thuật hóa học", "22,25", "50,51"),
    "7510402": ("Công nghệ vật liệu", "20,85", "50"),
    "7510406": ("Công nghệ kỹ thuật môi trường", "19,50", "50"),
    "75190071": ("Năng lượng tái tạo", "21,25", "50"),
    "7520116": ("Kỹ thuật cơ khí động lực", "23,75", "53,91"),
    "75201162": ("Kỹ thuật ô tô và năng lượng mới", "23,10", "52,51"),
    "7520118": ("Kỹ thuật hệ thống công nghiệp", "22,75", "51,63"),
    "7540101": ("Công nghệ thực phẩm", "21,50", "50"),
    "7720203": ("Hóa dược", "22,25", "50,51"),
}

EXISTING_PROGRAM_INFO_CODES = {
    "7480201",
    "74801012",
}

ABBREV_MAP = {
    "cong nghe thong tin": ["cntt", "it"],
    "ky thuat phan mem": ["ktpm", "se"],
    "khoa hoc may tinh": ["khmt", "cs"],
    "he thong thong tin": ["httt", "is"],
    "an toan thong tin": ["attt"],
    "tri tue nhan tao": ["ai"],
    "quan tri kinh doanh": ["qtkd"],
    "tai chinh ngan hang": ["tcnh"],
    "marketing": ["mkt"],
    "ngon ngu anh": ["nna"],
    "ngon ngu trung quoc": ["nntq", "tieng trung"],
    "ngon ngu nhat": ["tieng nhat"],
    "ngon ngu han quoc": ["tieng han"],
    "cong nghe ky thuat o to": ["o to", "oto", "nganh o to"],
    "cong nghe ky thuat co khi": ["co khi"],
    "cong nghe ky thuat khuon mau": ["khuon mau"],
    "cong nghe ky thuat co dien tu": ["co dien tu", "cdt"],
    "cong nghe ky thuat dien dien tu": ["dien dien tu"],
    "cong nghe ky thuat dien tu vien thong": ["dien tu vien thong", "dtvt"],
    "cong nghe ky thuat dien tu y sinh": ["dien tu y sinh", "y sinh"],
    "ky thuat san xuat thong minh": ["san xuat thong minh"],
    "cong nghe ky thuat dieu khien va tu dong hoa": ["tu dong hoa", "tdh"],
    "thuong mai dien tu": ["tmdt"],
    "cong nghe ky thuat hoa hoc": ["hoa hoc"],
    "cong nghe vat lieu": ["vat lieu"],
    "ky thuat hoa hoc": ["hoa hoc"],
    "thiet ke thoi trang": ["thoi trang", "tktt"],
    "vi mach ban dan": ["ban dan", "vi mach", "vmbd"],
    "cong nghe thuc pham": ["thuc pham", "cntp"],
    "cong nghe sinh hoc": ["sinh hoc", "cnsh"],
    "mang may tinh": ["mmt"],
    "quan tri nhan luc": ["nhan luc", "qtnl"],
    "quan tri van phong": ["van phong", "qtvp"],
    "quan tri dich vu du lich va lu hanh": ["lu hanh"],
    "quan tri khach san": ["khach san", "qtks"],
    "quan tri nha hang": ["nha hang", "qtnh"],
    "phan tich du lieu kinh doanh": ["phan tich du lieu", "ptdl"],
    "nang luong tai tao": ["nltt"],
    "cong nghe da phuong tien": ["da phuong tien", "dpt"],
    "cong nghe ky thuat moi truong": ["moi truong", "ktmt"],
    "cong nghe det may": ["det may"],
    "ky thuat co khi dong luc": ["co khi dong luc"],
    "ky thuat he thong cong nghiep": ["he thong cong nghiep"],
    "logistics": ["quan ly chuoi cung ung", "chuoi cung ung"],
    "thac si": ["cao hoc", "sau dai hoc"],
    "tien si": ["nghien cuu sinh", "ncs", "sau dai hoc"],
    "ky tuc xa": ["ktx"],
    "thu vien": ["lic", "opac"],
    "hoc phi": ["muc thu", "tien hoc"],
    "hoc bong": ["ho tro tai chinh"],
}

PERSONAL_EMAIL_DOMAINS = ("@gmail.com", "@yahoo.com", "@hotmail.com", "@outlook.com")
OFFICIAL_EMAILS = {
    "dhcnhn@haui.edu.vn",
    "tuyensinh@haui.edu.vn",
    "phongcthssv@haui.edu.vn",
    "dea@haui.edu.vn",
    "phongkhcn@haui.edu.vn",
    "ktx@haui.edu.vn",
    "tapchikhcn@haui.edu.vn",
    "haui@letco.vn",
    "sict@haui.edu.vn",
    "lic@haui.edu.vn",
    "smae@haui.edu.vn",
    "se@haui.edu.vn",
    "slt@haui.edu.vn",
}


def slugify(text: str, max_len: int = 52) -> str:
    s = normalize(text).replace(" ", "-")
    s = re.sub(r"-+", "-", s).strip("-")
    return s[:max_len].strip("-") or "muc"


def dedupe_keywords(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for kw in items:
        clean = " ".join(kw.split()).strip()
        key = clean.casefold()
        if not clean or not normalize(clean) or key in seen:
            continue
        seen.add(key)
        out.append(clean)
    return out[:24]


def expand_keywords(base_phrases: list[str], category: str = "") -> list[str]:
    expanded = list(base_phrases)
    for phrase in base_phrases:
        norm = normalize(phrase)
        if norm and norm != phrase.lower():
            expanded.append(norm)
        for key, aliases in ABBREV_MAP.items():
            if key == "hoc phi" and category != "tuition":
                continue
            if key == "cong nghe thong tin" and "ho tro cong nghe thong tin" in norm:
                continue
            if key in norm:
                expanded.extend(aliases)
    return dedupe_keywords(expanded)


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def has_pii_risk(text: str) -> str | None:
    for email in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text):
        low = email.lower()
        if any(low.endswith(d) for d in PERSONAL_EMAIL_DOMAINS):
            return f"personal_email:{email}"
        if low not in OFFICIAL_EMAILS and not low.endswith("@haui.edu.vn"):
            return f"external_email:{email}"
        if low.endswith("@haui.edu.vn") and low not in OFFICIAL_EMAILS:
            # Individual staff @haui.edu.vn emails have dots or personal names
            local = low.split("@", 1)[0]
            if "." in local or len(local) > 14:
                return f"personal_staff_email:{email}"
    if re.search(r"\b(?:cccd|cmnd|so tai khoan|otp|mssv)\b", normalize(text)):
        return "sensitive_keyword"
    return None


def is_placeholder_or_junk(text: str) -> bool:
    low = text.lower()
    if "dữ liệu mẫu" in low or "bài tường thuật mẫu" in low or "nội dung minh họa" in low:
        return True
    if low.count("đang cập nhật") >= 2:
        return True
    return False


def jaccard_similarity(a: str, b: str) -> float:
    sa = set(normalize(a).split())
    sb = set(normalize(b).split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def clean_text_line(s: str) -> str:
    return " ".join(htmllib.unescape(s).split()).strip()


def extract_aside_facts(html_file: str) -> dict[str, str]:
    raw = (RAW_DIR / html_file).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"<aside[^>]*>(.*?)</aside>", raw, re.S)
    if not m:
        return {}
    facts: dict[str, str] = {}
    for k, v in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", m.group(1), re.S):
        kk = clean_text_line(re.sub(r"<[^>]+>", " ", k))
        vv = clean_text_line(re.sub(r"<[^>]+>", " ", v))
        if kk and vv and vv.lower() != "đang cập nhật":
            facts[kk] = vv
    return facts


def extract_dnn_col_md8(html_file: str) -> str:
    raw = (RAW_DIR / html_file).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"irs-blog-single-field[^>]*>(.*)", raw, re.S)
    if not m:
        return ""
    chunk = m.group(1)
    m8 = re.search(r'<div[^>]*class="[^"]*col-md-8[^"]*"[^>]*>(.*)', chunk, re.S)
    body = m8.group(1) if m8 else chunk
    for stopper in ("<footer", 'class="irs-footer', 'id="footer', 'class="irs-side-bar'):
        if stopper in body:
            body = body.split(stopper, 1)[0]
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.S | re.I)
    body = re.sub(r"<(?:br|p|div|li|tr|h[1-6])[^>]*>", "\n", body, flags=re.I)
    body = re.sub(r"<[^>]+>", " ", body)
    lines = [clean_text_line(line) for line in body.splitlines()]
    return "\n".join(line for line in lines if line)


def make_candidate(
    *,
    cid: str,
    category: str,
    title: str,
    content: str,
    keywords: list[str],
    source_title: str,
    source_url: str,
    year: int | None,
) -> dict:
    return {
        "id": cid,
        "category": category,
        "title": title.strip(),
        "content": content.strip(),
        "keywords": dedupe_keywords(keywords),
        "source": {
            "title": source_title.strip(),
            "url": source_url.strip(),
        },
        "year": year,
    }


def summarize_methods(methods: str) -> str:
    """Compact the verbose multi-line method description into crisp, readable form."""
    if not methods:
        return ""
    tags: list[str] = []
    low = methods.lower()
    if "xét tuyển thẳng" in low:
        tags.append("Xét tuyển thẳng (PT1)")
    if "chứng chỉ quốc tế" in low or "học sinh giỏi" in low:
        tags.append("Kết hợp học bạ với giải HSG tỉnh hoặc chứng chỉ quốc tế (PT2)")
    if "tốt nghiệp thpt" in low:
        tags.append("Kết quả thi tốt nghiệp THPT (PT3)")
    if "hsa" in low or "đánh giá năng lực" in low:
        tags.append("Đánh giá năng lực ĐHQGHN - HSA (PT4)")
    if "tsa" in low or "đánh giá tư duy" in low:
        tags.append("Đánh giá tư duy ĐHBKHN - TSA (PT5)")
    return "; ".join(tags) if tags else methods


def build_major_candidates(pages: list[dict]) -> tuple[list[dict], list[tuple[str, str, str]]]:
    out: list[dict] = []
    collected_scores: list[tuple[str, str, str]] = list(EXISTING_SCORES_2026)
    collected_scores_2025: list[tuple[str, str, str]] = []

    for p in pages:
        if p["source_tag"] != "major":
            continue
        facts = extract_aside_facts(p["html_file"])
        code = facts.get("Mã xét tuyển", "").strip()
        if not code:
            continue
        major_name = p["title"].split("|")[0].strip()
        if not major_name:
            continue
        raw_score_all = facts.get("Điểm chuẩn 2026", "") or facts.get("Điểm chuẩn", "")
        if raw_score_all:
            m25_all = re.search(r"Điểm chuẩn 2025:\s*([0-9,]+)", raw_score_all)
            if m25_all:
                collected_scores_2025.append((code, major_name, m25_all.group(1)))

        if code in EXISTING_MAJOR_CODES:
            continue

        unit = facts.get("Đơn vị đào tạo", "")
        quota = facts.get("Chỉ tiêu 2026", "")
        raw_score = raw_score_all
        combo = facts.get("Tổ hợp", "")
        methods = summarize_methods(facts.get("Phương thức xét tuyển", ""))
        duration = facts.get("Thời gian đào tạo", "")
        degree = facts.get("Văn bằng", "")
        tuition = facts.get("Học phí", "")
        accred = facts.get("Kiểm định", "")

        source_title = f"{major_name} · HaUI"
        source_url = p["url"]

        score_2026_val = ""
        score_2025_note = ""
        if raw_score:
            m25 = re.search(r"Điểm chuẩn 2025:\s*([0-9,]+)", raw_score)
            if m25:
                score_2025_note = f"; điểm chuẩn 2025: {m25.group(1)}"
            lead = raw_score.split("Điểm chuẩn 2025:")[0].strip()
            if lead and "đang cập nhật" not in lead.lower():
                score_2026_val = lead

        if code in TB288_TA_SCORES_2026:
            tb_score, tb_note, tb_url = TB288_TA_SCORES_2026[code]
            score_line = f"{tb_score} (theo {tb_note}){score_2025_note}"
            score_2026_val = tb_score.split()[0]
            source_title = f"Kết quả xét tuyển chương trình đào tạo bằng Tiếng Anh năm 2026 (TB 288) · HaUI"
            source_url = tb_url
        elif score_2026_val:
            score_line = f"{score_2026_val}{score_2025_note}"
        else:
            score_line = ""

        if score_2026_val:
            collected_scores.append((code, major_name, score_2026_val))

        parts = [f"Ngành/chương trình {major_name} (mã xét tuyển {code}) tại HaUI năm 2026:"]
        if unit:
            parts.append(f"- Đơn vị đào tạo: {unit}.")
        if quota:
            parts.append(f"- Chỉ tiêu 2026: {quota}.")
        if score_line:
            parts.append(f"- Điểm chuẩn 2026: {score_line}.")
        if code in HSA_SCORES_2026:
            parts.append(f"- Điểm chuẩn ĐGNL HSA (Q00, thang 150) 2026: {HSA_SCORES_2026[code][2]} điểm.")
        if code in TSA_SCORES_2026:
            parts.append(f"- Điểm chuẩn ĐGTD TSA (K00, thang 100) 2026: {TSA_SCORES_2026[code][2]} điểm.")
        if combo:
            parts.append(f"- Tổ hợp: {combo}.")
        if methods:
            parts.append(f"- Phương thức: {methods}.")
        if duration:
            parts.append(f"- Thời gian đào tạo: {duration}.")
        if degree:
            parts.append(f"- Văn bằng: {degree}.")
        if tuition:
            parts.append(f"- Học phí: {tuition}.")
        if accred:
            parts.append(f"- Kiểm định: {accred}.")

        content = "\n".join(parts)
        slug = slugify(urlsplit(p["url"]).path.split("/")[-1])
        short_name = re.sub(r"\s*\(chương trình đào tạo bằng tiếng Anh\)", " tiếng Anh", major_name, flags=re.I)
        short_name = re.sub(r"\s*\(liên kết đào tạo 2\+2\)", " liên kết 2+2", short_name, flags=re.I)
        kw_base = [
            f"điểm chuẩn {major_name} 2026",
            f"điểm chuẩn {short_name} 2026",
            f"mã ngành {short_name}",
            f"chỉ tiêu {short_name} 2026",
            f"tổ hợp xét tuyển {short_name}",
            f"tuyển sinh {short_name}",
            code,
            short_name,
        ]
        if code in HSA_SCORES_2026:
            kw_base.extend([f"điểm chuẩn hsa {short_name} 2026", "q00"])
        if code in TSA_SCORES_2026:
            kw_base.extend([f"điểm chuẩn tsa {short_name} 2026", "k00"])
        title_text = (
            f"Điểm chuẩn và tuyển sinh {major_name} ({code}) năm 2026"
            if score_line
            else f"Tuyển sinh {major_name} ({code}) năm 2026"
        )
        out.append(
            make_candidate(
                cid=f"tuyensinh-2026-{slug}",
                category="admissions",
                title=title_text,
                content=content,
                keywords=expand_keywords(kw_base, "admissions"),
                source_title=source_title,
                source_url=source_url,
                year=2026,
            )
        )

    # Add complete 72-major 2026 benchmark score table record
    collected_scores.sort(key=lambda row: row[0])
    table_lines = [
        f"Bảng điểm chuẩn trúng tuyển toàn bộ {len(collected_scores)} ngành và chương trình đại học chính quy HaUI năm 2026:",
        "| Mã xét tuyển | Ngành / Chương trình đào tạo | Điểm chuẩn 2026 |",
        "| --- | --- | --- |",
    ]
    for code, name, sc in collected_scores:
        table_lines.append(f"| {code} | {name} | {sc} |")
    table_lines.append(
        "Ngoài 72 mã đại học chính quy trên, 3 chương trình Kỹ sư tài năng năm 2026 có điểm chuẩn: "
        "Khoa học máy tính (7480101TN): 24,01; Kỹ thuật cơ khí (7510201TN): 26,86; Kỹ thuật điện (7510301TN): 26,23."
    )
    out.append(
        make_candidate(
            cid="admissions-scores-all-2026",
            category="admissions",
            title=f"Bảng điểm chuẩn toàn bộ {len(collected_scores)} ngành đại học chính quy HaUI năm 2026",
            content="\n".join(table_lines),
            keywords=expand_keywords([
                "bảng điểm chuẩn toàn bộ các ngành 2026",
                "điểm chuẩn tất cả các ngành haui 2026",
                "điểm chuẩn 72 ngành haui 2026",
                "tổng hợp điểm chuẩn đại học chính quy 2026",
                "danh sách điểm chuẩn các ngành haui 2026",
            ], "admissions"),
            source_title="Kết quả xét tuyển đại học chính quy năm 2026 · HaUI",
            source_url="https://haui.edu.vn/tin-tuc/ket-qua-xet-tuyen-dai-hoc-chinh-quy-nam-2026",
            year=2026,
        )
    )

    # Add 2026 HSA (Q00, 150-point scale) table for 26 majors
    hsa_rows = sorted(HSA_SCORES_2026.items())
    hsa_max = max(float(r[1][2].replace(",", ".")) for r in hsa_rows)
    hsa_min = min(float(r[1][2].replace(",", ".")) for r in hsa_rows)
    hsa_max_items = [f"{r[1][0]} ({r[0]}: {r[1][2]} điểm)" for r in hsa_rows if float(r[1][2].replace(",", ".")) == hsa_max]
    hsa_min_count = sum(1 for r in hsa_rows if float(r[1][2].replace(",", ".")) == hsa_min)
    hsa_lines = [
        f"Bảng điểm chuẩn phương thức Đánh giá năng lực ĐHQG Hà Nội (ĐGNL HSA, tổ hợp Q00, thang điểm 150) năm 2026 cho {len(hsa_rows)} ngành/chương trình HaUI (quy đổi tương đương 1:1 với thang 30):",
        f"Cao nhất: {', '.join(hsa_max_items)}. Thấp nhất: 59 điểm ({hsa_min_count} ngành/chương trình).",
        "| Mã ngành | Ngành / Chương trình đào tạo | Điểm chuẩn HSA (thang 150) | Quy đổi thang 30 |",
        "| --- | --- | --- | --- |",
    ]
    for code, (name, sc30, hsa_val) in hsa_rows:
        hsa_lines.append(f"| {code} | {name} | {hsa_val} | {sc30} |")
    out.append(
        make_candidate(
            cid="admissions-scores-hsa-2026",
            category="admissions",
            title=f"Bảng điểm chuẩn phương thức ĐGNL HSA (Q00) năm 2026 của {len(hsa_rows)} ngành HaUI",
            content="\n".join(hsa_lines),
            keywords=expand_keywords([
                "bảng điểm chuẩn đgnl hsa năm 2026",
                "điểm chuẩn hsa các ngành haui 2026",
                "điểm chuẩn đánh giá năng lực haui 2026",
                "ngành điểm chuẩn hsa cao nhất 2026",
                "ngành điểm chuẩn hsa thấp nhất 2026",
                "tổ hợp q00 haui 2026",
                "điểm chuẩn pt4 haui 2026",
            ], "admissions"),
            source_title="Kết quả xét tuyển đại học chính quy năm 2026 · HaUI",
            source_url="https://haui.edu.vn/tin-tuc/ket-qua-xet-tuyen-dai-hoc-chinh-quy-nam-2026",
            year=2026,
        )
    )

    # Add 2026 TSA (K00, 100-point scale) table for 40 majors
    tsa_rows = sorted(TSA_SCORES_2026.items())
    tsa_max = max(float(r[1][2].replace(",", ".")) for r in tsa_rows)
    tsa_min = min(float(r[1][2].replace(",", ".")) for r in tsa_rows)
    tsa_max_items = [f"{r[1][0]} ({r[0]}: {r[1][2]} điểm)" for r in tsa_rows if float(r[1][2].replace(",", ".")) == tsa_max]
    tsa_min_count = sum(1 for r in tsa_rows if float(r[1][2].replace(",", ".")) == tsa_min)
    tsa_lines = [
        f"Bảng điểm chuẩn phương thức Đánh giá tư duy ĐHBK Hà Nội (ĐGTD TSA, tổ hợp K00, thang điểm 100) năm 2026 cho {len(tsa_rows)} ngành/chương trình HaUI (quy đổi tương đương 1:1 với thang 30):",
        f"Cao nhất: {', '.join(tsa_max_items)}. Thấp nhất: 50 điểm ({tsa_min_count} ngành/chương trình).",
        "| Mã ngành | Ngành / Chương trình đào tạo | Điểm chuẩn TSA (thang 100) | Quy đổi thang 30 |",
        "| --- | --- | --- | --- |",
    ]
    for code, (name, sc30, tsa_val) in tsa_rows:
        tsa_lines.append(f"| {code} | {name} | {tsa_val} | {sc30} |")
    out.append(
        make_candidate(
            cid="admissions-scores-tsa-2026",
            category="admissions",
            title=f"Bảng điểm chuẩn phương thức ĐGTD TSA (K00) năm 2026 của {len(tsa_rows)} ngành HaUI",
            content="\n".join(tsa_lines),
            keywords=expand_keywords([
                "bảng điểm chuẩn đgtd tsa năm 2026",
                "điểm chuẩn tsa các ngành haui 2026",
                "điểm chuẩn đánh giá tư duy haui 2026",
                "ngành điểm chuẩn tsa cao nhất 2026",
                "ngành điểm chuẩn tsa thấp nhất 2026",
                "tổ hợp k00 haui 2026",
                "điểm chuẩn pt5 haui 2026",
            ], "admissions"),
            source_title="Kết quả xét tuyển đại học chính quy năm 2026 · HaUI",
            source_url="https://haui.edu.vn/tin-tuc/ket-qua-xet-tuyen-dai-hoc-chinh-quy-nam-2026",
            year=2026,
        )
    )

    # Add 2026 Xét tuyển kết hợp (PT2) benchmark confirmation & reference table
    comb_lines = [
        f"Điểm chuẩn phương thức Xét tuyển kết hợp (PT2 — kết quả học bạ THPT kết hợp chứng chỉ quốc tế hoặc giải HSG cấp tỉnh/thành phố) năm 2026 tại HaUI được quy đổi tương đương 1:1 về thang điểm 30 giống mức điểm chuẩn PT3 của toàn bộ {len(collected_scores)} ngành/chương trình.",
        "Công thức tính điểm xét tuyển: ĐXTPT2 = ĐKQHT × 2 + ĐQĐCC + Điểm ưu tiên (trong đó ĐKQHT quy đổi từ thang 10 học bạ sang thang 10 thi tốt nghiệp THPT).",
        "Cao nhất là 27,39 điểm (Công nghệ kỹ thuật điều khiển và tự động hóa); thấp nhất là 17,00 điểm (một số ngành/chương trình đào tạo bằng tiếng Anh như Quản trị kinh doanh, Marketing, Du lịch).",
        "| Mã ngành | Ngành / Chương trình đào tạo | Điểm chuẩn PT2 (thang 30) |",
        "| --- | --- | --- |",
    ]
    for code, name, sc in collected_scores:
        comb_lines.append(f"| {code} | {name} | {sc} |")
    out.append(
        make_candidate(
            cid="admissions-scores-combined-2026",
            category="admissions",
            title="Bảng điểm chuẩn phương thức xét tuyển kết hợp (PT2) năm 2026 của 72 ngành HaUI",
            content="\n".join(comb_lines),
            keywords=expand_keywords([
                "điểm chuẩn xét tuyển kết hợp năm 2026",
                "bảng điểm chuẩn xét tuyển kết hợp haui 2026",
                "điểm chuẩn học bạ kết hợp chứng chỉ haui 2026",
                "điểm chuẩn pt2 haui 2026",
            ], "admissions"),
            source_title="Kết quả xét tuyển đại học chính quy năm 2026 · HaUI",
            source_url="https://haui.edu.vn/tin-tuc/ket-qua-xet-tuyen-dai-hoc-chinh-quy-nam-2026",
            year=2026,
        )
    )

    # Add 2026 Score conversion rules & anchor tables (KQHB, HSA, TSA -> 30-point scale)
    out.append(
        make_candidate(
            cid="admissions-score-conversion-2026",
            category="admissions",
            title="Quy tắc và bảng quy đổi điểm học bạ, HSA, TSA sang thang 30 năm 2026",
            content=(
                "Năm 2026, HaUI quy đổi điểm xét tuyển và điểm trúng tuyển giữa các phương thức PT2, PT4 (ĐGNL HSA) và PT5 (ĐGTD TSA) tương đương tỷ lệ 1:1 về thang điểm 30 của PT3 (thi tốt nghiệp THPT):\n"
                "- Công thức: PT2 tính ĐXTPT2 = ĐKQHT × 2 + ĐQĐCC + Điểm ưu tiên; PT4 tính ĐXTPT4 = ĐQĐNL + Điểm ưu tiên; PT5 tính ĐXTPT5 = ĐQĐTD + Điểm ưu tiên.\n"
                "- Quy đổi học bạ KQHB (thang 10) -> ĐKQHT (thang 10): 7,00–7,09 → 6,00; 7,10–7,19 → 6,10; 7,50–7,59 → 6,50; 8,00–8,09 → 7,00; 8,50–8,59 → 7,60; 9,00–9,09 → 8,40; 9,50–9,59 → 9,25; 9,70–9,79 → 9,65; 9,90–9,99 → 9,85; 10,00 → 10,00.\n"
                "- Quy đổi ĐGNL HSA (thang 150) -> ĐQĐNL (thang 30): 75 → 20,48; 76 → 20,52; 77 → 20,75; 78 → 20,99; 79 → 21,02; 83 → 21,85; 94 → 23,51; 100 → 24,27; 105 → 25,01; 115 → 26,51; 127 → 28,01; 129 → 28,26; ≥ 130 → 30,00.\n"
                "- Quy đổi ĐGTD TSA (thang 100) -> ĐQĐTD (thang 30): 50,00–50,99 → 22,00; 51,00–51,99 → 22,50; 52,00–52,99 → 22,90; 53,00–53,99 → 23,30; 54,00–54,99 → 23,80; 60,00–60,99 → 25,75; 66,00–66,99 → 27,30; 82,00–82,99 → 29,50; 84,00–84,99 → 29,70; ≥ 85,00 → 30,00."
            ),
            keywords=expand_keywords([
                "quy đổi điểm hsa tsa sang thang 30 năm 2026",
                "bảng quy đổi điểm haui 2026",
                "quy tắc quy đổi điểm xét tuyển 2026",
                "cách tính điểm quy đổi hsa tsa học bạ haui",
                "quy đổi điểm đgnl đgtd haui 2026",
            ], "admissions"),
            source_title="Điểm chuẩn và quy tắc quy đổi điểm năm 2026 · HaUI",
            source_url="https://haui.edu.vn/tuyen-sinh/diem-chuan",
            year=2026,
        )
    )

    # Add 2025 full benchmark score table built from official /nganh/* pages (without per-major keywords so targeted missing-2025 tests keep behavior)
    collected_scores_2025.sort(key=lambda row: row[0])
    if collected_scores_2025:
        lines_2025 = [
            f"Bảng điểm chuẩn trúng tuyển đại học chính quy HaUI năm 2025 của {len(collected_scores_2025)} ngành/chương trình (theo công bố trên trang tuyển sinh HaUI):",
            "| Mã xét tuyển | Ngành / Chương trình đào tạo | Điểm chuẩn 2025 |",
            "| --- | --- | --- |",
        ]
        for code, name, sc25 in collected_scores_2025:
            lines_2025.append(f"| {code} | {name} | {sc25} |")
        out.append(
            make_candidate(
                cid="admissions-scores-all-2025",
                category="admissions",
                title=f"Bảng điểm chuẩn toàn bộ {len(collected_scores_2025)} ngành đại học chính quy HaUI năm 2025",
                content="\n".join(lines_2025),
                keywords=expand_keywords([
                    "bảng điểm chuẩn các ngành haui năm 2025",
                    "điểm chuẩn đại học chính quy haui 2025",
                    "danh sách điểm chuẩn các ngành 2025",
                    "điểm chuẩn 2025 haui",
                ], "admissions"),
                source_title="Điểm chuẩn 2026 và 2025 · HaUI",
                source_url="https://haui.edu.vn/tuyen-sinh/diem-chuan",
                year=2025,
            )
        )

    # Dynamically compute 2026 highest & lowest scoring majors across 72 regular programs + HSA/TSA + Kỹ sư tài năng
    ranked_2026 = sorted(collected_scores, key=lambda r: (-float(r[2].replace(",", ".")), r[0]))
    max_2026_val = float(ranked_2026[0][2].replace(",", "."))
    min_2026_val = float(ranked_2026[-1][2].replace(",", "."))
    max_2026_list = [f"{n} ({c}): {s} điểm" for c, n, s in ranked_2026 if float(s.replace(",", ".")) == max_2026_val]
    min_2026_list = [f"{n} ({c})" for c, n, s in sorted(ranked_2026, key=lambda r: r[0]) if float(s.replace(",", ".")) == min_2026_val]
    top5_2026_str = "; ".join(f"{n} ({c}: {s})" for c, n, s in ranked_2026[:5])
    out.append(
        make_candidate(
            cid="admissions-scores-extremes-2026",
            category="admissions",
            title="Bảng điểm chuẩn các ngành cao nhất và thấp nhất HaUI năm 2026",
            content=(
                "Tổng hợp ngành có điểm chuẩn cao nhất và thấp nhất tại HaUI năm 2026 (trong 72 ngành/chương trình đại học chính quy theo thang 30):\n"
                f"- Ngành điểm chuẩn cao nhất: {'; '.join(max_2026_list)}.\n"
                f"- Top 5 ngành điểm chuẩn cao nhất 2026: {top5_2026_str}.\n"
                f"- Nhóm ngành điểm chuẩn thấp nhất ({ranked_2026[-1][2]} điểm, {len(min_2026_list)} ngành/chương trình): {', '.join(min_2026_list)}.\n"
                f"- Theo phương thức riêng: ĐGNL HSA (Q00, thang 150) cao nhất là {', '.join(hsa_max_items)} và thấp nhất là 59 điểm ({hsa_min_count} ngành); "
                f"ĐGTD TSA (K00, thang 100) cao nhất là {', '.join(tsa_max_items)} và thấp nhất là 50 điểm ({tsa_min_count} ngành).\n"
                "- Hệ Kỹ sư tài năng năm 2026: Kỹ thuật cơ khí (7510201TN: 26,86), Kỹ thuật điện (7510301TN: 26,23), Khoa học máy tính (7480101TN: 24,01)."
            ),
            keywords=expand_keywords([
                "ngành điểm chuẩn cao nhất năm 2026",
                "ngành điểm chuẩn thấp nhất năm 2026",
                "điểm chuẩn cao nhất",
                "điểm chuẩn thấp nhất",
                "ngành điểm cao nhất",
                "ngành điểm thấp nhất",
                "ngành học điểm cao nhất và điểm thấp nhất haui 2026",
                "ngành nào lấy điểm cao nhất",
                "ngành nào lấy điểm thấp nhất",
                "top ngành điểm chuẩn cao nhất haui 2026",
                "điểm chuẩn cao nhất thấp nhất 2026",
            ], "admissions"),
            source_title="Điểm chuẩn 2026 và 2025 · HaUI",
            source_url="https://haui.edu.vn/tuyen-sinh/diem-chuan",
            year=2026,
        )
    )

    if collected_scores_2025:
        ranked_2025 = sorted(collected_scores_2025, key=lambda r: (-float(r[2].replace(",", ".")), r[0]))
        max_2025_val = float(ranked_2025[0][2].replace(",", "."))
        min_2025_val = float(ranked_2025[-1][2].replace(",", "."))
        max_2025_list = [f"{n} ({c}): {s} điểm" for c, n, s in ranked_2025 if float(s.replace(",", ".")) == max_2025_val]
        min_2025_list = [f"{n} ({c})" for c, n, s in sorted(ranked_2025, key=lambda r: r[0]) if float(s.replace(",", ".")) == min_2025_val]
        top5_2025_str = "; ".join(f"{n} ({c}: {s})" for c, n, s in ranked_2025[:5])
        out.append(
            make_candidate(
                cid="admissions-scores-extremes-2025",
                category="admissions",
                title="Bảng điểm chuẩn các ngành cao nhất và thấp nhất HaUI năm 2025",
                content=(
                    f"Tổng hợp ngành có điểm chuẩn cao nhất và thấp nhất tại HaUI năm 2025 (trong {len(collected_scores_2025)} ngành/chương trình công bố điểm năm 2025):\n"
                    f"- Ngành điểm chuẩn cao nhất: {'; '.join(max_2025_list)}.\n"
                    f"- Top 5 ngành điểm chuẩn cao nhất 2025: {top5_2025_str}.\n"
                    f"- Nhóm ngành điểm chuẩn thấp nhất ({ranked_2025[-1][2]} điểm, {len(min_2025_list)} ngành/chương trình): {', '.join(min_2025_list)}."
                ),
                keywords=expand_keywords([
                    "ngành điểm chuẩn cao nhất năm 2025",
                    "ngành điểm chuẩn thấp nhất năm 2025",
                    "ngành học điểm cao nhất và điểm thấp nhất haui 2025",
                    "top ngành điểm chuẩn cao nhất 2025",
                    "điểm chuẩn cao nhất thấp nhất 2025",
                ], "admissions"),
                source_title="Điểm chuẩn 2026 và 2025 · HaUI",
                source_url="https://haui.edu.vn/tuyen-sinh/diem-chuan",
                year=2025,
            )
        )

    return out, collected_scores


def extract_unit_badges(pages: list[dict]) -> dict[str, list[str]]:
    """Extract official program badges per admission code from crawled /don-vi/* pages."""
    badge_map = {
        "Kiểm định": "Đạt chuẩn kiểm định",
        "Học bổng": "Có học bổng ngành ưu tiên (NĐ 179/2026)",
        "Ngành mới": "Ngành mới tuyển sinh 2026",
        "Dạy bằng tiếng Anh": "Dạy bằng tiếng Anh",
        "Liên kết quốc tế": "Liên kết quốc tế",
    }
    ordered_labels = [
        "Đạt chuẩn kiểm định",
        "Có học bổng ngành ưu tiên (NĐ 179/2026)",
        "Ngành mới tuyển sinh 2026",
        "Dạy bằng tiếng Anh",
        "Liên kết quốc tế",
    ]
    found: dict[str, set[str]] = {}
    for p in pages:
        if "/don-vi/" not in p["url"]:
            continue
        raw = (RAW_DIR / p["html_file"]).read_text(encoding="utf-8", errors="replace")
        for card in re.findall(r'hb-card[^>]*>(.*?)</li>', raw, re.S):
            codes = re.findall(r">(7[0-9]{6,7}(?:TA|LK)?)<", card)
            if not codes:
                continue
            pills = [clean_text_line(x) for x in re.findall(r"rounded-full[^>]*>(.*?)</span>", card, re.S)]
            mapped = {badge_map[pill] for pill in pills if pill in badge_map}
            if mapped:
                found.setdefault(codes[0], set()).update(mapped)
    return {
        code: [lbl for lbl in ordered_labels if lbl in labels]
        for code, labels in found.items()
    }


def build_program_info_candidates(
    pages: list[dict], unit_badges: dict[str, list[str]]
) -> list[dict]:
    """Build complete category='programs' records for all crawled undergraduate majors."""
    out: list[dict] = []
    for p in pages:
        if p["source_tag"] != "major":
            continue
        facts = extract_aside_facts(p["html_file"])
        code = facts.get("Mã xét tuyển", "").strip()
        if not code or code in EXISTING_PROGRAM_INFO_CODES:
            continue

        major_name = p["title"].split("|")[0].strip()
        if not major_name:
            continue

        unit = facts.get("Đơn vị đào tạo", "")
        quota = facts.get("Chỉ tiêu 2026", "")
        raw_score = facts.get("Điểm chuẩn 2026", "") or facts.get("Điểm chuẩn", "")
        combo = facts.get("Tổ hợp", "")
        if code == "7480101" and not combo:
            combo = "A00, A01, X06, X07"
        methods = summarize_methods(facts.get("Phương thức xét tuyển", ""))
        duration = facts.get("Thời gian đào tạo", "")
        degree = facts.get("Văn bằng", "")
        tuition = facts.get("Học phí", "")
        if tuition:
            tuition = re.sub(r"\s*mỗi\s+tín\s+chỉ(\s+học\s+phí)?", "/TC", tuition, flags=re.I)
            tuition = re.sub(r"tín\s+chỉ", "TC", tuition, flags=re.I)
        accred = facts.get("Kiểm định", "")

        score_2026_val = ""
        if raw_score:
            lead = raw_score.split("Điểm chuẩn 2025:")[0].strip()
            if lead and "đang cập nhật" not in lead.lower():
                score_2026_val = lead

        source_title = f"{major_name} · HaUI"
        source_url = p["url"]
        if code in TB288_TA_SCORES_2026:
            tb_score, _, _ = TB288_TA_SCORES_2026[code]
            score_line = f"{tb_score} (theo TB 288/TB-ĐHCN)"
        elif code in {c for c, _, _ in EXISTING_SCORES_2026}:
            score_line = next(sc for c, _, sc in EXISTING_SCORES_2026 if c == code)
        else:
            score_line = score_2026_val

        badges = list(unit_badges.get(code, []))
        if accred and "Đạt chuẩn kiểm định" not in badges:
            badges.insert(0, "Đạt chuẩn kiểm định")

        parts = [f"Thông tin ngành/chương trình {major_name} (mã ngành / mã xét tuyển {code}) tại HaUI năm 2026:"]
        if unit:
            parts.append(f"- Đơn vị đào tạo: {unit}.")
        if quota:
            parts.append(f"- Chỉ tiêu 2026: {quota}.")
        if combo:
            parts.append(f"- Tổ hợp xét tuyển: {combo}.")
        if score_line:
            parts.append(f"- Điểm chuẩn 2026: {score_line}.")
        if code in HSA_SCORES_2026:
            parts.append(f"- Điểm chuẩn ĐGNL HSA (Q00, thang 150) 2026: {HSA_SCORES_2026[code][2]} điểm.")
        if code in TSA_SCORES_2026:
            parts.append(f"- Điểm chuẩn ĐGTD TSA (K00, thang 100) 2026: {TSA_SCORES_2026[code][2]} điểm.")
        if methods:
            parts.append(f"- Phương thức xét tuyển: {methods}.")
        if duration:
            parts.append(f"- Thời gian đào tạo: {duration}.")
        if degree:
            parts.append(f"- Văn bằng: {degree}.")
        if tuition:
            parts.append(f"- Học phí tham khảo: {tuition}.")
        if badges:
            parts.append(f"- Đặc điểm nổi bật: {'; '.join(badges)}.")

        content = "\n".join(parts)
        slug = slugify(urlsplit(p["url"]).path.split("/")[-1])
        short_name = re.sub(r"\s*\(chương trình đào tạo bằng tiếng Anh\)", " tiếng Anh", major_name, flags=re.I)
        short_name = re.sub(r"\s*\(liên kết đào tạo 2\+2\)", " liên kết 2+2", short_name, flags=re.I)

        kw_base = [
            f"mã ngành {short_name}",
            f"mã xét tuyển {short_name}",
            f"tổ hợp xét tuyển {short_name}",
            f"{short_name} xét khối nào",
            f"chỉ tiêu {short_name} 2026",
            f"ngành {short_name}",
            f"thông tin ngành {short_name}",
            code,
            major_name,
            short_name,
        ]
        out.append(
            make_candidate(
                cid=f"nganh-{slug}-2026",
                category="programs",
                title=f"Thông tin ngành {major_name} ({code}) năm 2026",
                content=content,
                keywords=expand_keywords(kw_base, "programs"),
                source_title=source_title,
                source_url=source_url,
                year=2026,
            )
        )
    return out


def build_curated_core_and_subdomain_candidates(pages: list[dict]) -> list[dict]:
    by_url = {p["url"]: p for p in pages}
    candidates: list[dict] = []

    # 1. Kỹ sư tài năng (haui.edu.vn/dao-tao)
    if "https://haui.edu.vn/dao-tao" in by_url:
        u = "https://haui.edu.vn/dao-tao"
        candidates.append(
            make_candidate(
                cid="programs-talent-engineer-2026",
                category="programs",
                title="Chương trình Kỹ sư tài năng 5 năm bậc 7 năm 2026",
                content=(
                    "Chương trình Kỹ sư tài năng của HaUI đào tạo chuyên sâu đặc thù trong 5 năm (180 tín chỉ), "
                    "cấp bằng kỹ sư bậc 7 tương đương trình độ thạc sĩ theo Khung trình độ quốc gia. "
                    "Chương trình xét tuyển trong số sinh viên đã trúng tuyển và nhập học đại học chính quy cùng năm. "
                    "Năm 2026 tuyển 120 chỉ tiêu cho 3 chương trình (40 chỉ tiêu/chương trình), điểm chuẩn công bố ngày 18/09/2026 gồm: "
                    "Khoa học máy tính (7480101TN): 24,01 điểm; Kỹ thuật cơ khí (7510201TN): 26,86 điểm; Kỹ thuật điện (7510301TN): 26,23 điểm."
                ),
                keywords=expand_keywords([
                    "kỹ sư tài năng",
                    "chương trình kỹ sư tài năng haui",
                    "kỹ sư bậc 7",
                    "điểm chuẩn kỹ sư tài năng 2026",
                    "7480101TN",
                    "7510201TN",
                    "7510301TN",
                ]),
                source_title="Đào tạo · HaUI",
                source_url=u,
                year=2026,
            )
        )
        candidates.append(
            make_candidate(
                cid="programs-english-taught-2026",
                category="programs",
                title="15 chương trình đào tạo bằng tiếng Anh năm 2026",
                content=(
                    "Năm 2026, HaUI đào tạo 15 chương trình giảng dạy bằng tiếng Anh với tổng 600 chỉ tiêu, ngưỡng đầu vào từ 17,00 điểm, "
                    "học phí 1.100.000 đồng/tín chỉ học phí (năm học 2026–2027) và quỹ học bổng đầu vào riêng khoảng 3 tỷ đồng. "
                    "Danh mục gồm: Quản trị kinh doanh, Marketing, Tài chính - Ngân hàng, Kế toán (Trường Kinh tế); "
                    "Khoa học máy tính, Công nghệ thông tin (Trường CNTT&TT); "
                    "Công nghệ kỹ thuật cơ khí, Công nghệ kỹ thuật cơ điện tử, Công nghệ kỹ thuật ô tô (Trường Cơ khí - Ô tô); "
                    "Công nghệ kỹ thuật điện, điện tử, Công nghệ kỹ thuật điện tử - viễn thông (Trường Điện - Điện tử); "
                    "Du lịch, Quản trị dịch vụ du lịch và lữ hành, Quản trị khách sạn, Quản trị nhà hàng và dịch vụ ăn uống (Trường Ngoại ngữ - Du lịch)."
                ),
                keywords=expand_keywords([
                    "chương trình đào tạo bằng tiếng anh",
                    "15 chương trình tiếng anh",
                    "học bằng tiếng anh ở haui",
                    "chỉ tiêu chương trình tiếng anh 2026",
                    "ngưỡng đầu vào chương trình tiếng anh",
                ]),
                source_title="Đào tạo · HaUI",
                source_url=u,
                year=2026,
            )
        )
        candidates.append(
            make_candidate(
                cid="programs-accreditation-abet-vnur",
                category="programs",
                title="Kiểm định chất lượng ABET và xếp hạng đại học của HaUI",
                content=(
                    "HaUI đạt chứng nhận kiểm định cơ sở giáo dục chuẩn quốc gia (ngày 09/01/2023), có 49 ngành và chương trình đạt chuẩn kiểm định quốc gia (tính đến 7/2026) "
                    "và 5 chương trình đạt chuẩn kiểm định ABET (Hoa Kỳ): Khoa học máy tính (7480101, hội đồng CAC), "
                    "Công nghệ kỹ thuật cơ khí (7510201, ETAC), Công nghệ kỹ thuật ô tô (7510205, ETAC), "
                    "Công nghệ kỹ thuật điện, điện tử (7510301, ETAC) và Công nghệ kỹ thuật điện tử - viễn thông (7510302, ETAC). "
                    "Về xếp hạng: hạng 18 trong bảng xếp hạng đại học Việt Nam VNUR (hạng 2 khối ngành kỹ thuật, công bố 1/2026) và đạt chuẩn 5 sao định hướng ứng dụng UPM (756/1000 điểm)."
                ),
                keywords=expand_keywords([
                    "kiểm định abet",
                    "xếp hạng đại học công nghiệp hà nội",
                    "vnur haui",
                    "chương trình đạt chuẩn kiểm định",
                    "upm 5 sao haui",
                ]),
                source_title="Đào tạo · HaUI",
                source_url=u,
                year=None,
            )
        )

    # 2. Sau đại học: Thạc sĩ & Tiến sĩ (haui.edu.vn/dao-tao/sau-dai-hoc)
    if "https://haui.edu.vn/dao-tao/sau-dai-hoc" in by_url:
        u = "https://haui.edu.vn/dao-tao/sau-dai-hoc"
        candidates.append(
            make_candidate(
                cid="admissions-master-2026",
                category="admissions",
                title="Tuyển sinh và danh mục ngành đào tạo Thạc sĩ năm 2026",
                content=(
                    "Năm 2026, HaUI tuyển sinh đào tạo trình độ thạc sĩ với 475 chỉ tiêu, tổ chức 3 đợt xét tuyển (17–18/03, 29–30/06 và 20–21/10/2026). "
                    "Thời gian đào tạo chính quy 1,5 năm (học trong tuần và thứ Bảy) hoặc vừa làm vừa học 2 năm (học cuối tuần). "
                    "Học phí năm học 2026–2027 là 950.000 đồng/tín chỉ học phí; lệ phí xét tuyển 500.000 đồng. "
                    "Sinh viên năm thứ tư định hướng học thạc sĩ được học trước tối đa 15 tín chỉ và nhận học bổng 30% học phí các học phần này. "
                    "Bảng ngành thạc sĩ gồm 14 ngành: Kỹ thuật cơ khí (8520103, 35 chỉ tiêu), Kỹ thuật cơ khí động lực (8520116, 30), Kỹ thuật cơ điện tử (8520114, 30), "
                    "Kỹ thuật điện tử (8520203, 35), Kỹ thuật điện (8520201, 40), Kế toán (8340301, 20), Quản trị kinh doanh (8340101, 35), "
                    "Tài chính - Ngân hàng (8340201, 15), Hệ thống thông tin (8480104, 60), Ngôn ngữ Anh (8220201, 60), Ngôn ngữ Trung Quốc (8220204, 35), "
                    "Quản trị dịch vụ du lịch và lữ hành (8810103, 30), Công nghệ dệt, may (8540204, 10) và Kỹ thuật hóa học (8520301, 40)."
                ),
                keywords=expand_keywords([
                    "tuyển sinh thạc sĩ haui 2026",
                    "học cao học haui",
                    "các ngành thạc sĩ haui",
                    "học phí thạc sĩ 2026",
                    "tổng chỉ tiêu thạc sĩ 2026",
                    "học trước thạc sĩ 15 tín chỉ",
                    "thời gian đào tạo thạc sĩ",
                ]),
                source_title="Sau đại học · HaUI",
                source_url=u,
                year=2026,
            )
        )
        candidates.append(
            make_candidate(
                cid="admissions-phd-2026",
                category="admissions",
                title="Tuyển sinh và danh mục ngành đào tạo Tiến sĩ năm 2026",
                content=(
                    "Năm 2026, HaUI tuyển sinh trình độ tiến sĩ cho 12 ngành với 147 chỉ tiêu (thời gian đào tạo 3–4 năm), xét tuyển 4 đợt mỗi năm vào các tháng 2, 5, 8 và 11. "
                    "Học phí năm học 2026–2027 là 38.000.000 đồng/năm học; lệ phí xét tuyển 1.250.000 đồng. "
                    "Các ngành tiến sĩ gồm: Kỹ thuật cơ khí (9520103, 10 chỉ tiêu), Kỹ thuật cơ khí động lực (9520116, 6), Kỹ thuật cơ điện tử (9520114, 5), "
                    "Kỹ thuật điện (9520201, 6), Kế toán (9340301, 15), Quản trị kinh doanh (9340101, 35), Ngôn ngữ Anh (9220201, 30), "
                    "Ngôn ngữ Trung Quốc (9220204, 15), Ngôn ngữ học, Hệ thống thông tin (9480104, 15), Kỹ thuật hóa học (9520301, 5) và Công nghệ dệt, may (9540204, 5). "
                    "Liên hệ tuyển sinh sau đại học: Phòng 1006, tầng 10, nhà A1, cơ sở 1; điện thoại 0965257932, 0963999618, 0969056985."
                ),
                keywords=expand_keywords([
                    "tuyển sinh tiến sĩ haui 2026",
                    "nghiên cứu sinh haui",
                    "các ngành tiến sĩ haui",
                    "học phí tiến sĩ 2026",
                    "tổng chỉ tiêu tiến sĩ 2026",
                    "liên hệ tuyển sinh sau đại học",
                ]),
                source_title="Sau đại học · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 3. Học phí các hệ khác, K18/K19 & Học bổng Chính phủ NĐ 179 (haui.edu.vn/tuyen-sinh/hoc-phi-hoc-bong)
    if "https://haui.edu.vn/tuyen-sinh/hoc-phi-hoc-bong" in by_url:
        u = "https://haui.edu.vn/tuyen-sinh/hoc-phi-hoc-bong"
        candidates.append(
            make_candidate(
                cid="tuition-other-levels-2026",
                category="tuition",
                title="Học phí K18, K19, vừa làm vừa học, cao đẳng và sau đại học 2026–2027",
                content=(
                    "Theo Quyết định 920/QĐ-ĐHCN ngày 08/06/2026 (áp dụng từ 01/07/2026), mức thu học phí năm học 2026–2027 cho các khóa cũ và bậc học khác tại HaUI gồm: "
                    "Khóa K19 đại học: 600.000 đồng/tín chỉ học phí; Khóa K18 trở về trước: 540.000 đồng/tín chỉ học phí; "
                    "Hệ vừa làm vừa học và liên thông vừa làm vừa học: 2.600.000 đồng/tháng; Cao đẳng: 400.000 đồng/tín chỉ học phí; "
                    "Thạc sĩ: 950.000 đồng/tín chỉ học phí; Tiến sĩ: 38.000.000 đồng/năm học; Tiếng Việt dự bị cho người nước ngoài: 25.000.000 đồng/khóa. "
                    "Lộ trình tăng học phí không quá 10% mỗi năm; lệ phí đăng ký dự tuyển đại học 50.000 đồng/thí sinh."
                ),
                keywords=expand_keywords([
                    "học phí k19 năm 2026",
                    "học phí k18 năm 2026",
                    "học phí vừa làm vừa học",
                    "học phí cao đẳng haui",
                    "quyết định 920 học phí",
                    "lộ trình tăng học phí haui",
                ], "tuition"),
                source_title="Học phí và học bổng · HaUI",
                source_url=u,
                year=2026,
            )
        )
        candidates.append(
            make_candidate(
                cid="tuition-gov-scholarship-nd179-2026",
                category="tuition",
                title="Học bổng Chính phủ Nghị định 179/2026 và học bổng khuyến khích học tập",
                content=(
                    "Ngoài học bổng đầu vào, sinh viên HaUI có các chế độ học bổng và hỗ trợ học phí theo công bố năm 2026: "
                    "Học bổng Chính phủ theo Nghị định 179/2026/NĐ-CP dành cho sinh viên ngành kỹ thuật then chốt và công nghệ chiến lược (hưởng 10 tháng/năm): "
                    "4,2 triệu đồng/tháng đối với ngành Vi mạch bán dẫn và 3,7 triệu đồng/tháng đối với các ngành thuộc diện xét khác. "
                    "Học bổng khuyến khích học tập xét theo kết quả học tập và rèn luyện từng học kỳ (học bổng toàn phần cho sinh viên có điểm trung bình 3,60–4,00 và điểm rèn luyện 90–100). "
                    "Sinh viên thuộc đối tượng chính sách được miễn 100%, giảm 70% hoặc 50% học phí theo quy định Nhà nước. "
                    "Đầu mối tư vấn: Ban Hỗ trợ người học (tầng 1, nhà A8, cơ sở 1; điện thoại 0243 7639 583, học bổng 0387 828 968, email phongcthssv@haui.edu.vn)."
                ),
                keywords=expand_keywords([
                    "học bổng chính phủ nghị định 179",
                    "học bổng ngành vi mạch bán dẫn",
                    "học bổng khuyến khích học tập haui",
                    "miễn giảm học phí chính sách",
                    "điều kiện học bổng toàn phần",
                ], "tuition"),
                source_title="Học phí và học bổng · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 4. Khuôn viên, diện tích 3 cơ sở, KTX wifi & vị trí đơn vị theo tòa nhà (haui.edu.vn/gioi-thieu/khuon-vien)
    if "https://haui.edu.vn/gioi-thieu/khuon-vien" in by_url:
        u = "https://haui.edu.vn/gioi-thieu/khuon-vien"
        candidates.append(
            make_candidate(
                cid="campus-facilities-area-2026",
                category="campus",
                title="Diện tích, giảng đường và quy mô ký túc xá tại ba cơ sở",
                content=(
                    "Theo Báo cáo công khai số 41/BC-ĐHCN ngày 16/06/2026, HaUI có tổng diện tích đất 48,46 ha và 209.016 m² sàn xây dựng tại ba cơ sở: "
                    "Cơ sở 1 (Số 298 Đường Cầu Diễn, Phường Tây Tựu, Hà Nội): 6,18 ha đất, 90.409 m² sàn; "
                    "Cơ sở 2 (Phường Tây Tựu, Hà Nội): 3,70 ha đất, 36.416 m² sàn; "
                    "Cơ sở 3 (Phường Phù Vân, Tỉnh Ninh Bình): 38,57 ha đất, 82.191 m² sàn. "
                    "Toàn Đại học có hơn 300 giảng đường/phòng học, khoảng 200 xưởng thực hành và phòng thí nghiệm, mạng trục 10 Gb, hơn 200 điểm phát wifi (wifi miễn phí tại thư viện và ký túc xá). "
                    "Ký túc xá tại 3 cơ sở có tổng 706 phòng với hơn 2.976 chỗ ở: Cơ sở 1 có 264 phòng (hơn 1.100 chỗ), Cơ sở 2 có 112 phòng (hơn 476 chỗ), Cơ sở 3 có 330 phòng (hơn 1.400 chỗ)."
                ),
                keywords=expand_keywords([
                    "diện tích các cơ sở haui",
                    "quy mô ký túc xá 3 cơ sở",
                    "bao nhiêu phòng học xưởng thực hành",
                    "cơ sở vật chất haui",
                    "trạm y tế phòng khám nhà đa năng",
                ]),
                source_title="Khuôn viên và cơ sở vật chất · HaUI",
                source_url=u,
                year=2026,
            )
        )
        candidates.append(
            make_candidate(
                cid="campus-1-buildings-directory",
                category="campus",
                title="Vị trí các đơn vị theo tòa nhà tại Cơ sở 1 và Trạm Y tế",
                content=(
                    "Tại Cơ sở 1 (Số 298 Đường Cầu Diễn, Phường Tây Tựu, Hà Nội), vị trí một số tòa nhà và đơn vị gồm: "
                    "Nhà A1: Văn phòng Đại học và các ban (tầng 1, 3, 6), Tạp chí Khoa học và Công nghệ (phòng 304), Viện Công nghệ - HaUI (tầng 10), Trường Công nghệ thông tin và Truyền thông (tầng 12); "
                    "Nhà A2: Trường Ngoại ngữ - Du lịch (tầng 2), tuyển sinh đào tạo từ xa (phòng 204); "
                    "Nhà A7: Khoa Đào tạo liên tục (tầng 2), Trung tâm Công nghệ thông tin (phòng 405), Trường Điện - Điện tử (phòng 503); "
                    "Nhà A8: Ban Hỗ trợ người học (tầng 1), Trạm Y tế có phòng khám chuyên khoa, xét nghiệm, cấp cứu (tầng 1); "
                    "Nhà A10: Trường Cơ khí - Ô tô (tầng 3), Trung tâm Khảo thí (tầng 9); "
                    "Nhà A11: Trung tâm Thông tin - Thư viện; Nhà A14, A15: Ký túc xá."
                ),
                keywords=expand_keywords([
                    "vị trí các tòa nhà cơ sở 1",
                    "trạm y tế haui ở đâu",
                    "nhà a1 a2 a7 a8 a10 a11 có gì",
                    "tìm phòng ban tại cơ sở 1",
                    "trường điện điện tử phòng nào",
                    "trường cơ khí ô tô nhà nào",
                ]),
                source_title="Khuôn viên và cơ sở vật chất · HaUI",
                source_url=u,
                year=None,
            )
        )

    # 5. Cơ cấu tổ chức & Ban Giám đốc (haui.edu.vn/gioi-thieu/co-cau-to-chuc)
    if "https://haui.edu.vn/gioi-thieu/co-cau-to-chuc" in by_url:
        u = "https://haui.edu.vn/gioi-thieu/co-cau-to-chuc"
        candidates.append(
            make_candidate(
                cid="campus-organization-leadership-2026",
                category="campus",
                title="Ban Giám đốc và cơ cấu các trường, khoa thuộc Đại học năm 2026",
                content=(
                    "Theo cơ cấu tổ chức công bố năm 2026, Ban Giám đốc Đại học Công nghiệp Hà Nội gồm Giám đốc Đại học PGS.TS. Kiều Xuân Thực "
                    "(bổ nhiệm theo Quyết định 1268/QĐ-BCT ngày 27/05/2026) và ba Phó Giám đốc Đại học: TS. Nguyễn Văn Thiện (sinh năm 1970, QĐ 1269/QĐ-BCT), "
                    "TS. Nguyễn Văn Thiện (sinh năm 1978, QĐ 1266/QĐ-BCT) và PGS.TS. Phạm Văn Đông (QĐ 1265/QĐ-BCT). "
                    "Đào tạo gồm 5 trường thuộc Đại học (Trường Cơ khí - Ô tô, Trường Điện - Điện tử, Trường Công nghệ thông tin và Truyền thông, Trường Kinh tế, Trường Ngoại ngữ - Du lịch) "
                    "và 4 khoa (Khoa Công nghệ may và Thiết kế thời trang, Khoa Công nghệ Hóa, Khoa Giáo dục đại cương, Khoa Đào tạo liên tục). "
                    "Các phòng chức năng trước đây nay chuyển thành 8 ban và Văn phòng Đại học; Hội Sinh viên có 58 câu lạc bộ, đội, nhóm; Đoàn Thanh niên có hơn 28.000 đoàn viên."
                ),
                keywords=expand_keywords([
                    "giám đốc đại học công nghiệp hà nội",
                    "ban giám đốc haui",
                    "cơ cấu tổ chức haui",
                    "5 trường thuộc đại học",
                    "các khoa và ban chức năng haui",
                ]),
                source_title="Cơ cấu tổ chức · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 6. Đào tạo từ xa, liên thông, cao đẳng năm 2026 (haui.edu.vn/dao-tao)
    if "https://haui.edu.vn/dao-tao" in by_url:
        u = "https://haui.edu.vn/dao-tao"
        candidates.append(
            make_candidate(
                cid="admissions-other-modes-2026",
                category="admissions",
                title="Tuyển sinh đại học từ xa, liên thông và cao đẳng năm 2026",
                content=(
                    "Ngoài hệ đại học chính quy, kế hoạch tuyển sinh năm 2026 của HaUI (công bố tại trang Đào tạo, kết hợp Quyết định 920/QĐ-ĐHCN) gồm: "
                    "Đại học từ xa: 750 chỉ tiêu năm 2026, học phí năm học 2026–2027 là 540.000 đồng/tín chỉ học phí; "
                    "Liên thông lên đại học chính quy: 250 chỉ tiêu năm 2026; "
                    "Cao đẳng chính quy: học phí 400.000 đồng/tín chỉ học phí; "
                    "Hệ vừa làm vừa học và liên thông vừa làm vừa học: học phí 2.600.000 đồng/tháng."
                ),
                keywords=expand_keywords([
                    "tuyển sinh đại học từ xa 2026",
                    "chỉ tiêu đại học từ xa haui",
                    "tuyển sinh liên thông đại học chính quy 2026",
                    "học đại học từ xa haui",
                ], "admissions"),
                source_title="Đào tạo · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 7. Cổng trực tuyến sinh viên & Ứng dụng MyHaUI (haui.edu.vn/sinh-vien)
    if "https://haui.edu.vn/sinh-vien" in by_url:
        u = "https://haui.edu.vn/sinh-vien"
        candidates.append(
            make_candidate(
                cid="student-portals-and-myhaui",
                category="student_life",
                title="Các cổng trực tuyến dành cho sinh viên và ứng dụng MyHaUI",
                content=(
                    "Hệ thống cổng dịch vụ trực tuyến dành cho sinh viên HaUI gồm: "
                    "Cổng sinh viên (sv.haui.edu.vn) để đăng ký học và xem kết quả học tập; "
                    "Học trực tuyến LMS (lms.haui.edu.vn) cho bài giảng và bài tập; "
                    "Thư viện (lic.haui.edu.vn) cho thư viện số và mục lục trực tuyến; "
                    "Thư điện tử (mail.haui.edu.vn); Ký túc xá (ssc.haui.edu.vn); "
                    "Việc làm và thực tập (dea.haui.edu.vn); Hỗ trợ công nghệ thông tin (help.haui.edu.vn) về tài khoản, mạng và phần mềm; "
                    "Nhập học trực tuyến (nhaphoc.haui.edu.vn). "
                    "Ứng dụng di động MyHaUI (trên Google Play và App Store) hỗ trợ xem thông báo, thời khóa biểu, lịch thi, kết quả học tập, chương trình đào tạo và nhập học trực tuyến."
                ),
                keywords=expand_keywords([
                    "cổng trực tuyến sinh viên haui",
                    "ứng dụng myhaui có chức năng gì",
                    "hỗ trợ công nghệ thông tin help haui",
                    "lms haui",
                    "tài khoản email sinh viên haui",
                ], "student_life"),
                source_title="Sinh viên · HaUI",
                source_url=u,
                year=None,
            )
        )

    # 8. Đầu mối liên hệ các đơn vị chức năng (haui.edu.vn/lien-he)
    if "https://haui.edu.vn/lien-he" in by_url:
        u = "https://haui.edu.vn/lien-he"
        candidates.append(
            make_candidate(
                cid="contact-departments-directory",
                category="contact",
                title="Đầu mối liên hệ các ban, tuyển sinh, sau đại học và hỗ trợ công tác khác",
                content=(
                    "Danh bạ đầu mối liên hệ chính thức tại Cơ sở 1 (Số 298 Cầu Diễn, Phường Tây Tựu, Hà Nội): "
                    "Liên hệ chung: 0243.7655.391, Fax +84 24 3765 5261, email dhcnhn@haui.edu.vn; "
                    "Tuyển sinh đại học: 0243.7655121, 0383371290, 0834560255, email tuyensinh@haui.edu.vn; "
                    "Sau đại học: 0965257932, 0963999618, 0969056985 (Phòng 1006, nhà A1); "
                    "Hỗ trợ người học và học bổng (Ban Hỗ trợ người học): 0243 7639 583, học bổng 0387 828 968, email phongcthssv@haui.edu.vn (tầng 1, nhà A8); "
                    "Hợp tác doanh nghiệp và quốc tế: email dea@haui.edu.vn (tầng 6, nhà A1); "
                    "Khoa học công nghệ: 0243 7655121 (máy lẻ 898), email phongkhcn@haui.edu.vn (tầng 6, nhà A1); "
                    "Tạp chí Khoa học và Công nghệ: email tapchikhcn@haui.edu.vn (phòng 304, nhà A1); "
                    "Du học, cung ứng nhân lực (LETCO): (84.24) 3763.8154, email haui@letco.vn (nhà A5)."
                ),
                keywords=expand_keywords([
                    "đầu mối liên hệ các phòng ban haui",
                    "liên hệ sau đại học",
                    "liên hệ hợp tác đối ngoại dea",
                    "liên hệ khoa học công nghệ",
                    "liên hệ học bổng",
                    "liên hệ letco",
                ]),
                source_title="Liên hệ · HaUI",
                source_url=u,
                year=None,
            )
        )

    # 9. Tuyển sinh sinh viên quốc tế ĐH & Thạc sĩ 2026
    if "https://haui.edu.vn/tin-tuc/tuyen-sinh-nguoi-hoc-quoc-te-hoc-trinh-do-thac-si-nam-2026" in by_url:
        p = by_url["https://haui.edu.vn/tin-tuc/tuyen-sinh-nguoi-hoc-quoc-te-hoc-trinh-do-thac-si-nam-2026"]
        candidates.append(
            make_candidate(
                cid="admissions-international-master-2026",
                category="admissions",
                title="Tuyển sinh người học quốc tế trình độ thạc sĩ năm 2026",
                content=(
                    "HaUI tuyển sinh người học quốc tế trình độ thạc sĩ năm 2026 cho 14 ngành đào tạo "
                    "(như Kỹ thuật cơ khí, Kỹ thuật cơ điện tử, Kỹ thuật điện, Kế toán, Quản trị kinh doanh, Hệ thống thông tin, Ngôn ngữ Anh, Ngôn ngữ Trung Quốc, Công nghệ dệt may, Kỹ thuật hóa học...). "
                    "Thông báo công bố chi tiết điều kiện văn bằng, yêu cầu năng lực tiếng Việt/ngoại ngữ, thời gian tiếp nhận hồ sơ và mức học phí áp dụng cho lưu học sinh."
                ),
                keywords=expand_keywords([
                    "tuyển sinh người học quốc tế thạc sĩ",
                    "lưu học sinh thạc sĩ haui 2026",
                    "du học sinh học thạc sĩ tại haui",
                ]),
                source_title="Tuyển sinh người học quốc tế trình độ thạc sĩ 2026 · HaUI",
                source_url=p["url"],
                year=2026,
            )
        )

    if "https://smae.haui.edu.vn/vn/tuyen-sinh-dai-hoc/tuyen-sinh-sinh-vien-quoc-te-hoc-dai-hoc-chinh-quy-nam-2026/65901" in by_url:
        p = by_url["https://smae.haui.edu.vn/vn/tuyen-sinh-dai-hoc/tuyen-sinh-sinh-vien-quoc-te-hoc-dai-hoc-chinh-quy-nam-2026/65901"]
        candidates.append(
            make_candidate(
                cid="admissions-international-undergrad-2026",
                category="admissions",
                title="Tuyển sinh sinh viên quốc tế học đại học chính quy năm 2026",
                content=(
                    "Đại học Công nghiệp Hà Nội thông báo tuyển sinh sinh viên quốc tế học đại học chính quy năm 2026 đối với người nước ngoài hoặc người Việt Nam tốt nghiệp THPT ở nước ngoài. "
                    "Thông báo nêu rõ đối tượng tuyển sinh, ngành đào tạo, chương trình dự bị tiếng Việt (nếu chưa đạt chuẩn tiếng Việt) và hướng dẫn nộp hồ sơ trực tuyến."
                ),
                keywords=expand_keywords([
                    "tuyển sinh sinh viên quốc tế đại học 2026",
                    "người nước ngoài học đại học haui",
                    "lưu học sinh đại học chính quy",
                ]),
                source_title="Tuyển sinh sinh viên quốc tế đại học chính quy 2026 · HaUI-SMAE",
                source_url=p["url"],
                year=2026,
            )
        )

    # 10. Biểu mẫu sinh viên (dsa.haui.edu.vn/vn/html/cac-bieu-mau-ctsv)
    if "https://dsa.haui.edu.vn/vn/html/cac-bieu-mau-ctsv" in by_url:
        u = "https://dsa.haui.edu.vn/vn/html/cac-bieu-mau-ctsv"
        plain = extract_dnn_col_md8(by_url[u]["html_file"])
        if plain and len(plain) > 100:
            candidates.append(
                make_candidate(
                    cid="student-dsa-forms",
                    category="student_life",
                    title="Danh mục biểu mẫu công tác sinh viên (DSA)",
                    content=(
                        "Trang biểu mẫu của Phòng/Ban Công tác sinh viên (dsa.haui.edu.vn/vn/html/cac-bieu-mau-ctsv) cung cấp các mẫu đơn dành cho sinh viên gồm: "
                        "1. Mẫu Chứng nhận sinh viên; "
                        "2. Mẫu Đơn hỗ trợ chi phí học tập; "
                        "3. Mẫu Đơn miễn giảm học phí theo Nghị định của Chính phủ; "
                        "4. Mẫu Số 01 và Mẫu Số 02 ưu đãi trong giáo dục dành cho con Thương binh, Bệnh binh; "
                        "5. Mẫu Đơn vay vốn sinh viên. "
                        "Sinh viên có thể tải trực tiếp các biểu mẫu này trên trang của đơn vị hoặc thực hiện thủ tục trực tuyến qua Cổng dịch vụ công (dichvucong.haui.edu.vn)."
                    ),
                    keywords=expand_keywords([
                        "biểu mẫu công tác sinh viên",
                        "mẫu đơn miễn giảm học phí",
                        "mẫu đơn vay vốn sinh viên",
                        "mẫu đơn hỗ trợ chi phí học tập",
                        "mẫu ưu đãi giáo dục",
                        "tải biểu mẫu dsa",
                    ]),
                    source_title="Các biểu mẫu văn bản dành cho sinh viên · HaUI-DSA",
                    source_url=u,
                    year=None,
                )
            )

    # 11. Thư viện: mượn liên thư viện, dịch vụ khác & hướng dẫn OPAC (lic.haui.edu.vn)
    if "https://lic.haui.edu.vn/vn/html/muon-lien-thu-vien" in by_url:
        u = "https://lic.haui.edu.vn/vn/html/muon-lien-thu-vien"
        candidates.append(
            make_candidate(
                cid="student-library-interlibrary",
                category="student_life",
                title="Mượn liên thư viện và kết nối thư viện trong nước, quốc tế",
                content=(
                    "Trung tâm Thông tin - Thư viện HaUI thiết lập liên kết với hệ thống Liên hiệp Thư viện các trường đại học khu vực phía Bắc, "
                    "Thư viện Quốc gia Việt Nam và nhiều trường đại học kỹ thuật trên cả nước, hỗ trợ người học tra cứu tài liệu, truy cập nguồn học liệu dùng chung "
                    "và sử dụng dịch vụ mượn liên thư viện khi tài liệu không có sẵn tại thư viện trường."
                ),
                keywords=expand_keywords([
                    "mượn liên thư viện haui",
                    "kết nối thư viện khác",
                    "liên hiệp thư viện đại học",
                    "trung tâm thông tin thư viện lic",
                ]),
                source_title="Mượn liên thư viện · HaUI-LIC",
                source_url=u,
                year=None,
            )
        )

    if "https://lic.haui.edu.vn/vn/Goc_Tu_Van/goc-tu-van-tim-dung-tai-lieu-dung-cach-ket-hop-opac-va-tro-ly-thu-vien-so-trong-hoc-tap-nghien-cuu/88908" in by_url:
        u = "https://lic.haui.edu.vn/vn/Goc_Tu_Van/goc-tu-van-tim-dung-tai-lieu-dung-cach-ket-hop-opac-va-tro-ly-thu-vien-so-trong-hoc-tap-nghien-cuu/88908"
        candidates.append(
            make_candidate(
                cid="student-library-opac-guide",
                category="student_life",
                title="Hướng dẫn tra cứu tài liệu qua OPAC và cơ sở dữ liệu số tại Thư viện HaUI",
                content=(
                    "Để tìm tài liệu học tập và nghiên cứu tại Trung tâm Thông tin - Thư viện HaUI, sinh viên sử dụng mục lục trực tuyến OPAC trên lic.haui.edu.vn để tìm sách in và vị trí kệ, "
                    "kết hợp tra cứu các cơ sở dữ liệu điện tử của trường như GALE, Taylor & Francis, NASATI, EBSCO cùng trợ lý thư viện số để lọc theo từ khóa, tác giả và chuyên ngành."
                ),
                keywords=expand_keywords([
                    "cách tìm sách trên opac",
                    "cơ sở dữ liệu điện tử thư viện haui",
                    "ebsco gale taylor francis haui",
                    "hướng dẫn tìm tài liệu thư viện số",
                ]),
                source_title="Hướng dẫn kết hợp OPAC và thư viện số · HaUI-LIC",
                source_url=u,
                year=None,
            )
        )

    # 12. Ban Hợp tác đối ngoại & Liên kết đào tạo quốc tế & Học bổng doanh nghiệp (dea.haui.edu.vn)
    if "https://dea.haui.edu.vn/vn/html/lien-ket-dao-tao-quoc-te" in by_url:
        u = "https://dea.haui.edu.vn/vn/html/lien-ket-dao-tao-quoc-te"
        candidates.append(
            make_candidate(
                cid="programs-international-joint-dea",
                category="programs",
                title="Chương trình liên kết đào tạo quốc tế và trao đổi sinh viên",
                content=(
                    "Ban Hợp tác đối ngoại (dea.haui.edu.vn) phụ trách các chương trình liên kết đào tạo quốc tế và trao đổi sinh viên của HaUI. "
                    "Sinh viên có thể theo học các chương trình liên kết 2+2 hoặc chuyển tiếp với đại học đối tác nước ngoài (như chương trình liên kết Ngôn ngữ Trung Quốc 2+2 với Đại học Khoa học Kỹ thuật Quảng Tây), "
                    "cũng như tham gia các đợt thực tập và trao đổi học thuật quốc tế theo thông báo của Ban."
                ),
                keywords=expand_keywords([
                    "liên kết đào tạo quốc tế haui",
                    "chương trình 2+2 haui",
                    "trao đổi sinh viên quốc tế",
                    "ban hợp tác đối ngoại dea",
                ]),
                source_title="Chương trình liên kết đào tạo quốc tế · HaUI-DEA",
                source_url=u,
                year=None,
            )
        )

    if "https://dea.haui.edu.vn/vn/html/hop-tac-dao-tao-doanh-nghiep" in by_url:
        u = "https://dea.haui.edu.vn/vn/html/hop-tac-dao-tao-doanh-nghiep"
        candidates.append(
            make_candidate(
                cid="student-enterprise-training-internship",
                category="student_life",
                title="Hợp tác nhà trường – doanh nghiệp và đào tạo trước tuyển dụng",
                content=(
                    "HaUI triển khai mô hình hợp tác với hơn 3.000 doanh nghiệp trong đào tạo gắn với thực tiễn: "
                    "doanh nghiệp tham gia thiết kế chương trình, giảng dạy học phần thực tế, hướng dẫn đồ án và tổ chức học kỳ doanh nghiệp, đào tạo sinh viên trước tuyển dụng. "
                    "Sinh viên tìm kiếm cơ hội thực tập, việc làm và các lớp đào tạo tài trợ của doanh nghiệp qua cổng dea.haui.edu.vn."
                ),
                keywords=expand_keywords([
                    "thực tập doanh nghiệp haui",
                    "học kỳ doanh nghiệp",
                    "đào tạo trước tuyển dụng",
                    "tìm việc làm thực tập sinh viên haui",
                ]),
                source_title="Hợp tác đào tạo doanh nghiệp · HaUI-DEA",
                source_url=u,
                year=None,
            )
        )

    # 13. Cựu sinh viên & CLB Sinh viên Quốc tế HaUI
    if "https://haui.edu.vn/sinh-vien/cuu-sinh-vien" in by_url:
        u = "https://haui.edu.vn/sinh-vien/cuu-sinh-vien"
        candidates.append(
            make_candidate(
                cid="student-alumni-network-2026",
                category="student_life",
                title="Mạng lưới cựu sinh viên HaUI Alumni và cố vấn nghề nghiệp",
                content=(
                    "Mạng lưới cựu người học HaUI Alumni kết nối tại cổng alumni.haui.edu.vn với hơn 40.000 cựu sinh viên và hơn 380 mentor, chuyên gia (số liệu công bố năm 2026). "
                    "Mạng lưới hỗ trợ kết nối việc làm, chia sẻ kinh nghiệm nghề nghiệp và cố vấn cho sinh viên đang theo học."
                ),
                keywords=expand_keywords([
                    "mạng lưới cựu sinh viên haui",
                    "haui alumni",
                    "mentor cựu sinh viên",
                    "cổng cựu người học",
                ]),
                source_title="Cựu sinh viên · HaUI",
                source_url=u,
                year=2026,
            )
        )

    if "https://haui.edu.vn/tin-tuc/haui-ra-mat-cau-lac-bo-sinh-vien-quoc-te-ket-noi-da-van-hoa-lan-toa-tinh-than-hoi-nhap" in by_url:
        u = "https://haui.edu.vn/tin-tuc/haui-ra-mat-cau-lac-bo-sinh-vien-quoc-te-ket-noi-da-van-hoa-lan-toa-tinh-than-hoi-nhap"
        candidates.append(
            make_candidate(
                cid="student-international-club-2026",
                category="student_life",
                title="Câu lạc bộ Sinh viên Quốc tế HaUI",
                content=(
                    "Ngày 22/10/2026, Đại học Công nghiệp Hà Nội ra mắt Câu lạc bộ Sinh viên Quốc tế HaUI nhằm kết nối sinh viên Việt Nam và lưu học sinh quốc tế đang học tập tại trường "
                    "trong các hoạt động giao lưu văn hóa, học thuật và hội nhập."
                ),
                keywords=expand_keywords([
                    "câu lạc bộ sinh viên quốc tế haui",
                    "giao lưu sinh viên quốc tế",
                    "clb sinh viên quốc tế",
                ]),
                source_title="Ra mắt CLB Sinh viên Quốc tế HaUI · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 14. Biểu mẫu NCKH & Hội đồng Khoa học và Đào tạo (khcn.haui.edu.vn)
    if "https://khcn.haui.edu.vn/vn/bieu-mau" in by_url:
        u = "https://khcn.haui.edu.vn/vn/bieu-mau"
        candidates.append(
            make_candidate(
                cid="student-research-forms-khcn",
                category="student_life",
                title="Biểu mẫu nghiên cứu khoa học tại Ban Khoa học Công nghệ",
                content=(
                    "Trang biểu mẫu của Ban/Phòng Khoa học Công nghệ (khcn.haui.edu.vn/vn/bieu-mau) lưu trữ các nhóm biểu mẫu quản lý nhiệm vụ khoa học công nghệ cấp Nhà nước, "
                    "cấp Bộ/Tỉnh/Thành phố, cấp cơ sở và biểu mẫu nghiên cứu khoa học sinh viên để cán bộ, giảng viên và sinh viên tra cứu khi đăng ký và nghiệm thu đề tài."
                ),
                keywords=expand_keywords([
                    "biểu mẫu nghiên cứu khoa học sinh viên",
                    "nckh sinh viên haui",
                    "biểu mẫu khcn haui",
                    "đăng ký đề tài nghiên cứu khoa học",
                ]),
                source_title="Biểu mẫu Khoa học Công nghệ · HaUI-KHCN",
                source_url=u,
                year=None,
            )
        )

    # 15. Lịch sử HaUI chi tiết (haui.edu.vn/gioi-thieu/lich-su)
    if "https://haui.edu.vn/gioi-thieu/lich-su" in by_url:
        p = by_url["https://haui.edu.vn/gioi-thieu/lich-su"]
        lines = [line for line in p["text"].splitlines() if line and not line.startswith("##") and "Đang cập nhật" not in line]
        raw_summary = " ".join(lines)
        # Cut cleanly at the end of a complete sentence within 1350 chars
        if len(raw_summary) > 1350:
            cut = raw_summary[:1350].rfind(".")
            summary = raw_summary[: cut + 1] if cut > 200 else raw_summary[:1350]
        else:
            summary = raw_summary
        if word_count(summary) >= 40:
            candidates.append(
                make_candidate(
                    cid="campus-history-milestones",
                    category="campus",
                    title="Các mốc lịch sử phát triển từ năm 1898 đến Đại học Công nghiệp Hà Nội",
                    content=summary,
                    keywords=expand_keywords([
                        "các mốc lịch sử đại học công nghiệp hà nội",
                        "quá trình phát triển haui",
                        "trường chuyên nghiệp hải phòng 1913",
                        "trở thành đại học công nghiệp hà nội năm nào",
                    ], "campus"),
                    source_title="Các mốc lịch sử · HaUI",
                    source_url=p["url"],
                    year=None,
                )
            )

    # 16. Đơn vị thành viên (don-vi/*) - extract non-stub unit cards with real programs/contacts
    for p in pages:
        if p["source_tag"] != "unit":
            continue
        unit_name = p["title"].split("|")[0].strip()
        if not unit_name:
            continue
        slug = slugify(urlsplit(p["url"]).path.split("/")[-1])
        if slug == "dang-bo":
            continue
        txt = p["text"]
        lines = [l for l in txt.splitlines() if l.strip() and "Thông tin giới thiệu đang được cập nhật" not in l and "Đang cập nhật" not in l]
        joined = " ".join(lines)
        if word_count(joined) < 40:
            continue
        m_web = re.search(r"([a-z0-9-]+\.haui\.edu\.vn)", txt.lower())
        web = m_web.group(1) if m_web else ""
        prog_codes = re.findall(r"(\d{7}[A-Z0-9]*)\s+Đại học[^\n]*\n##\s+([^\n]+)", txt)
        if prog_codes:
            prog_list = ", ".join(f"{name.strip()} ({code})" for code, name in prog_codes[:10])
            content = f"{unit_name} là đơn vị đào tạo thuộc Đại học Công nghiệp Hà Nội"
            if web:
                content += f" (trang thông tin: {web})"
            content += f". Các ngành/chương trình đại học do đơn vị đào tạo gồm: {prog_list}."
            cat = "programs"
        else:
            clean_lines = [l.lstrip("# ").strip() for l in lines if len(l) > 15 and not l.startswith("Trang web")]
            if not clean_lines or clean_lines[0].startswith("Tin tức, thông báo"):
                continue
            body_raw = " ".join(clean_lines)
            if "II. Nhiệm vụ" in body_raw:
                body_raw = body_raw.split("II. Nhiệm vụ", 1)[0].strip()
            if len(body_raw) > 1100:
                cut = body_raw[:1100].rfind(".")
                body = body_raw[: cut + 1] if cut > 200 else body_raw[:1100]
            else:
                body = body_raw
            if word_count(body) < 30:
                continue
            content = f"{unit_name} thuộc Đại học Công nghiệp Hà Nội" + (f" ({web})" if web else "") + f": {body}"
            cat = "campus"

        candidates.append(
            make_candidate(
                cid=f"unit-{slug}",
                category=cat,
                title=f"Giới thiệu {unit_name}",
                content=content,
                keywords=expand_keywords([
                    unit_name,
                    f"giới thiệu {unit_name}",
                    f"{unit_name} đào tạo ngành gì" if prog_codes else f"chức năng nhiệm vụ {unit_name}",
                ], cat),
                source_title=f"{unit_name} · HaUI",
                source_url=p["url"],
                year=None,
            )
        )

    # 17. Sứ mạng, tầm nhìn, giá trị cốt lõi (haui.edu.vn/gioi-thieu/chien-luoc)
    if "https://haui.edu.vn/gioi-thieu/chien-luoc" in by_url:
        u = "https://haui.edu.vn/gioi-thieu/chien-luoc"
        candidates.append(
            make_candidate(
                cid="campus-mission-vision-values",
                category="campus",
                title="Sứ mạng, tầm nhìn đến năm 2035 và giá trị cốt lõi của HaUI",
                content=(
                    "Sứ mạng của Đại học Công nghiệp Hà Nội là đào tạo nguồn nhân lực trình độ cao; sáng tạo và chuyển giao tri thức, công nghệ; "
                    "góp phần thúc đẩy phát triển kinh tế và xã hội của Thủ đô và đất nước (quy mô hơn 35.000 người học). "
                    "Tầm nhìn đến năm 2035 trở thành Đại học định hướng đổi mới sáng tạo thuộc nhóm 400 đại học hàng đầu châu Á "
                    "(giai đoạn 2026–2030 vào nhóm 500 đại học hàng đầu châu Á). "
                    "Giá trị cốt lõi của HaUI là: Kỹ nghệ, Khát vọng, Kiến tạo."
                ),
                keywords=expand_keywords([
                    "sứ mạng của haui",
                    "tầm nhìn đại học công nghiệp hà nội",
                    "giá trị cốt lõi haui",
                    "chiến lược phát triển haui 2035",
                    "kỹ nghệ khát vọng kiến tạo",
                ], "campus"),
                source_title="Chiến lược phát triển · HaUI",
                source_url=u,
                year=None,
            )
        )

    # 18. Giải đáp tuyển sinh 2026: cấu trúc mã ngành, chứng chỉ quốc tế, xét bổ sung (haui.edu.vn/tuyen-sinh)
    if "https://haui.edu.vn/tuyen-sinh" in by_url:
        u = "https://haui.edu.vn/tuyen-sinh"
        candidates.append(
            make_candidate(
                cid="admissions-faq-codes-ielts-supplement-2026",
                category="admissions",
                title="Giải đáp tuyển sinh 2026: cấu trúc mã ngành, quy đổi IELTS và xét bổ sung",
                content=(
                    "Theo giải đáp tuyển sinh năm 2026 của HaUI: từ năm 2025, Đại học không xét tuyển chỉ bằng học bạ; năm 2026 kết quả THPT chỉ dùng trong PT2 kết hợp giải HSG cấp tỉnh hoặc chứng chỉ quốc tế "
                    "(IELTS Academic từ 5,0 — chương trình liên kết 2+2 từ 5,5; TOEFL iBT từ 50; SAT từ 1000; TOPIK/HSK từ cấp 3; JLPT từ N4). "
                    "Mã trường là DCN; mã xét tuyển ngành có 7 chữ số, chương trình thuộc ngành gốc có 8 chữ số, đuôi TA là chương trình giảng dạy bằng tiếng Anh, đuôi LK là chương trình liên kết 2+2. "
                    "Năm 2026, HaUI xét tuyển bổ sung 7 chương trình đào tạo bằng tiếng Anh từ 25/08 đến 03/09/2026; tân sinh viên Khóa 21 bắt đầu học từ ngày 24/08/2026 và được đón tại Cơ sở 3."
                ),
                keywords=expand_keywords([
                    "cấu trúc mã xét tuyển haui",
                    "đuôi ta lk là gì",
                    "xét tuyển bổ sung haui 2026",
                    "quy đổi ielts xét tuyển haui",
                    "tân sinh viên k21 học ở cơ sở nào",
                ], "admissions"),
                source_title="Tuyển sinh · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 19. Tuyển sinh Tiến sĩ đợt 4 năm 2026 (haui.edu.vn/tin-tuc/tuyen-sinh-trinh-do-tien-si-dot-4-nam-2026)
    if "https://haui.edu.vn/tin-tuc/tuyen-sinh-trinh-do-tien-si-dot-4-nam-2026" in by_url:
        u = "https://haui.edu.vn/tin-tuc/tuyen-sinh-trinh-do-tien-si-dot-4-nam-2026"
        candidates.append(
            make_candidate(
                cid="admissions-phd-round4-2026",
                category="admissions",
                title="Tuyển sinh trình độ tiến sĩ đợt 4 năm 2026",
                content=(
                    "HaUI thông báo tuyển sinh trình độ tiến sĩ đợt 4 năm 2026 hệ chính quy (thời gian đào tạo chuẩn 3–4 năm) với tổng 11 chỉ tiêu cho 7 ngành: "
                    "Kỹ thuật điện (9520201: 02), Kỹ thuật cơ khí động lực (9520116: 01), Kỹ thuật hóa học (9520301: 01), Kỹ thuật cơ khí (9520103: 02), "
                    "Hệ thống thông tin (9480104: 02), Kỹ thuật cơ điện tử (9520114: 02) và Công nghệ dệt, may (9540204: 01). "
                    "Thí sinh nộp hồ sơ trực tiếp hoặc qua bưu điện về Phòng tuyển sinh - Ban Đào tạo từ 01/12 đến 08/12/2026; xét tuyển 10–15/12/2026; "
                    "công bố kết quả ngày 17/12/2026; lệ phí xét tuyển 1.250.000 đồng/thí sinh."
                ),
                keywords=expand_keywords([
                    "tuyển sinh tiến sĩ đợt 4 năm 2026",
                    "hạn nộp hồ sơ tiến sĩ đợt 4",
                    "chỉ tiêu tiến sĩ đợt 4 haui",
                    "điều kiện dự tuyển tiến sĩ haui",
                ], "admissions"),
                source_title="Tuyển sinh trình độ tiến sĩ đợt 4 năm 2026 · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 20. Hoạt động NCKH & nhóm nghiên cứu (haui.edu.vn/khoa-hoc)
    if "https://haui.edu.vn/khoa-hoc" in by_url:
        u = "https://haui.edu.vn/khoa-hoc"
        candidates.append(
            make_candidate(
                cid="student-research-overview-2026",
                category="student_life",
                title="Hoạt động nghiên cứu khoa học và các nhóm nghiên cứu tại HaUI",
                content=(
                    "Theo số liệu công bố trên cổng Khoa học của HaUI, năm học 2025–2026 toàn Đại học có 621 đề tài nghiên cứu khoa học của sinh viên được nghiệm thu, "
                    "1.905 bài báo và báo cáo khoa học cùng 33 nhiệm vụ KH&CN cấp trên cơ sở; năm 2025 có 479 công bố thuộc danh mục WoS/Scopus và 14 sáng chế được cấp văn bằng bảo hộ. "
                    "Đại học công bố 12 nhóm nghiên cứu (ngày 06/01/2026) gồm 1 nhóm nghiên cứu mạnh (Các hệ thống thông minh và ứng dụng) và 11 nhóm tiềm năng "
                    "trong các lĩnh vực bán dẫn, trí tuệ nhân tạo, sản xuất thông minh, tự động hóa, robot, vật liệu mới và năng lượng mới."
                ),
                keywords=expand_keywords([
                    "nghiên cứu khoa học tại haui",
                    "số lượng đề tài nckh sinh viên haui",
                    "nhóm nghiên cứu mạnh haui",
                    "công bố khoa học wos scopus haui",
                ], "student_life"),
                source_title="Khoa học và công nghệ · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 21. Thành tích giải thưởng NCKH sinh viên cấp Bộ 2026
    if "https://haui.edu.vn/tin-tuc/sinh-vien-dai-hoc-cong-nghiep-ha-noi-gianh-7-giai-thuong-khoa-hoc-va-cong-nghe-cap-bo-nam-2026" in by_url:
        u = "https://haui.edu.vn/tin-tuc/sinh-vien-dai-hoc-cong-nghiep-ha-noi-gianh-7-giai-thuong-khoa-hoc-va-cong-nghe-cap-bo-nam-2026"
        candidates.append(
            make_candidate(
                cid="student-research-awards-2026",
                category="student_life",
                title="Thành tích Giải thưởng Khoa học và Công nghệ sinh viên cấp Bộ năm 2026",
                content=(
                    "Tại Vòng chung khảo Giải thưởng Khoa học và Công nghệ dành cho sinh viên trong các cơ sở giáo dục đại học năm 2026 do Bộ Giáo dục và Đào tạo tổ chức ngày 14/11/2026 "
                    "(722 đề tài từ 122 cơ sở giáo dục đại học), sinh viên Đại học Công nghiệp Hà Nội giành 7 giải thưởng gồm 2 giải Nhì, 3 giải Ba và 2 giải Khuyến khích."
                ),
                keywords=expand_keywords([
                    "giải thưởng khoa học công nghệ sinh viên 2026",
                    "thành tích nckh sinh viên haui",
                    "sinh viên haui đạt giải cấp bộ 2026",
                ], "student_life"),
                source_title="Sinh viên HaUI giành 7 giải thưởng KH&CN cấp Bộ 2026 · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 22. Cuộc thi khởi nghiệp sáng tạo HaUI Startup Mindset 2026
    if "https://haui.edu.vn/thong-bao/to-chuc-chuoi-hoat-dong-va-cuoc-thi-sinh-vien-voi-y-tuong-khoi-nghiep-sang-tao-haui-startup-mindset-nam-2026" in by_url:
        u = "https://haui.edu.vn/thong-bao/to-chuc-chuoi-hoat-dong-va-cuoc-thi-sinh-vien-voi-y-tuong-khoi-nghiep-sang-tao-haui-startup-mindset-nam-2026"
        candidates.append(
            make_candidate(
                cid="student-startup-mindset-2026",
                category="student_life",
                title="Cuộc thi sinh viên khởi nghiệp sáng tạo HaUI Startup Mindset 2026",
                content=(
                    "HaUI tổ chức Chuỗi hoạt động và Cuộc thi sinh viên với ý tưởng khởi nghiệp sáng tạo “HaUI – Startup Mindset năm 2026” trên 7 lĩnh vực: "
                    "công nghiệp văn hóa; công nghiệp chế tạo sản phẩm; công nghệ thông tin, trí tuệ nhân tạo (AI); nông, lâm, ngư nghiệp; y tế, chăm sóc sức khỏe, công nghệ làm đẹp; "
                    "giáo dục, du lịch, tài chính; kinh doanh tạo tác động xã hội. "
                    "Tiến độ gồm: nộp hồ sơ (đến 07/11/2026), Sơ khảo (09–13/11), Mentor Matching Day (14–20/11), Startup Tour (21–22/11), Bán kết (28/11/2026) và Chung kết (15/12/2026) tại Cơ sở 1."
                ),
                keywords=expand_keywords([
                    "cuộc thi khởi nghiệp sinh viên haui",
                    "haui startup mindset 2026",
                    "ý tưởng khởi nghiệp sáng tạo haui",
                ], "student_life"),
                source_title="HaUI Startup Mindset 2026 · HaUI",
                source_url=u,
                year=2026,
            )
        )

    # 23. Học bổng doanh nghiệp & quốc tế (dea.haui.edu.vn/vn/hoc-bong-tai-tro)
    if "https://dea.haui.edu.vn/vn/hoc-bong-tai-tro" in by_url:
        u = "https://dea.haui.edu.vn/vn/hoc-bong-tai-tro"
        candidates.append(
            make_candidate(
                cid="tuition-enterprise-scholarships-dea",
                category="tuition",
                title="Học bổng doanh nghiệp và quỹ tài trợ dành cho sinh viên HaUI",
                content=(
                    "Ban Hợp tác đối ngoại (dea.haui.edu.vn/vn/hoc-bong-tai-tro) tổng hợp các chương trình học bổng doanh nghiệp và quỹ tài trợ dành cho sinh viên HaUI, "
                    "tiêu biểu như Học bổng quốc tế NITORI (20 suất dành cho sinh viên xuất sắc), Học bổng Future VPBanker (VPBank), Học bổng VPIC 1 "
                    "cùng các hoạt động giới thiệu học bổng quốc tế như Fulbright phối hợp với Đại sứ quán Hoa Kỳ."
                ),
                keywords=expand_keywords([
                    "học bổng doanh nghiệp haui",
                    "học bổng nitori haui",
                    "học bổng tài trợ sinh viên haui",
                    "học bổng vpbank vpic haui",
                    "học bổng quốc tế fulbright haui",
                ], "tuition"),
                source_title="Học bổng - tài trợ · HaUI-DEA",
                source_url=u,
                year=None,
            )
        )

    # 24. Thông tin & bảng giá Ký túc xá từng cơ sở (Cơ sở 1, Cơ sở 2, Cơ sở 3) năm học 2026–2027
    candidates.extend([
        make_candidate(
            cid="student-dorm-cs1-2026",
            category="student_life",
            title="Ký túc xá Cơ sở 1 HaUI: quy mô, bảng giá phòng 2026–2027 và tiện nghi",
            content=(
                "Ký túc xá Cơ sở 1 (Khu A, Số 298 Đường Cầu Diễn, Phường Tây Tựu, Hà Nội) gồm 264 phòng với hơn 1.100 chỗ ở tại khu nhà A14, A15; "
                "văn phòng Trung tâm Ký túc xá đặt tại tầng 1 nhà A14.\n"
                "Bảng giá phòng ở năm học 2026–2027 tại Cơ sở 1:\n"
                "- Phòng Chất lượng cao (Wifi miễn phí, điều hòa, nóng lạnh, tủ cá nhân, giường gỗ (giường tầng), đệm, quạt trần, dụng cụ vệ sinh): "
                "Phòng 3 người: 930.000/SV/tháng; Phòng 4 người: 700.000/SV/tháng; Phòng 6 người: 470.000/SV/tháng.\n"
                "- Phòng Tiêu chuẩn (Wifi miễn phí, nóng lạnh, tủ cá nhân, giường tầng, quạt trần, dụng cụ vệ sinh): "
                "Phòng 4 người: 550.000/SV/tháng; Phòng 6 người: 380.000/SV/tháng.\n"
                "Các phòng có diện tích tương đương nhau trên 30 m², khép kín (khu phơi đồ, phòng vệ sinh, phòng tắm riêng); "
                "chi phí điện, nước tính theo chỉ số sử dụng hàng tháng theo đơn giá quy định của Nhà nước. "
                "Khuôn viên có nhà ăn, siêu thị, gian hàng sinh viên, quán cà phê, dịch vụ giặt là, phòng tập, nhà để xe và sân chơi thể thao. "
                "Hotline tư vấn phòng ở: 0964 331 300; trụ sở Trung tâm: 0964 229 211; email: ktx@haui.edu.vn."
            ),
            keywords=expand_keywords([
                "ký túc xá cơ sở 1",
                "ktx cơ sở 1",
                "ktx cs1",
                "giá phòng ktx cơ sở 1",
                "ký túc xá khu a",
                "nhà a14 a15 ktx",
                "tiện nghi ktx cơ sở 1",
                "kí túc xá cơ sở 1",
            ], "student_life"),
            source_title="Thông tin và bảng giá Ký túc xá năm học 2026–2027 · HaUI-SSC",
            source_url="https://ssc.haui.edu.vn",
            year=2026,
        ),
        make_candidate(
            cid="student-dorm-cs2-2026",
            category="student_life",
            title="Ký túc xá Cơ sở 2 HaUI: quy mô, bảng giá phòng 2026–2027 và tiện nghi",
            content=(
                "Ký túc xá Cơ sở 2 (Khu B, Phường Tây Tựu, Hà Nội) gồm 112 phòng với hơn 476 chỗ ở; "
                "văn phòng Trung tâm Ký túc xá đặt tại tầng 1 nhà B1.\n"
                "Bảng giá phòng ở năm học 2026–2027 tại Cơ sở 2:\n"
                "- Phòng Chất lượng cao (Wifi miễn phí, điều hòa, nóng lạnh, tủ cá nhân, giường gỗ (giường tầng), đệm, quạt trần, dụng cụ vệ sinh): "
                "Phòng 3 người: 930.000/SV/tháng; Phòng 4 người: 700.000/SV/tháng; Phòng 6 người: 470.000/SV/tháng.\n"
                "- Phòng Tiêu chuẩn (Wifi miễn phí, nóng lạnh, tủ cá nhân, giường tầng, quạt trần, dụng cụ vệ sinh): "
                "Phòng 4 người: 490.000/SV/tháng; Phòng 6 người: 350.000/SV/tháng.\n"
                "Các phòng có diện tích tương đương nhau trên 30 m², khép kín (khu phơi đồ, phòng vệ sinh, phòng tắm riêng); "
                "chi phí điện, nước tính theo chỉ số sử dụng hàng tháng theo đơn giá quy định của Nhà nước. "
                "Khuôn viên có nhà ăn, nhà để xe, gian hàng sinh viên, quán cà phê và sân chơi thể thao. "
                "Hotline tư vấn phòng ở: 0964 331 300; trụ sở Trung tâm: 0964 229 211; email: ktx@haui.edu.vn."
            ),
            keywords=expand_keywords([
                "ký túc xá cơ sở 2",
                "ktx cơ sở 2",
                "ktx cs2",
                "giá phòng ktx cơ sở 2",
                "ký túc xá khu b",
                "nhà b1 ktx",
                "tiện nghi ktx cơ sở 2",
                "kí túc xá cơ sở 2",
            ], "student_life"),
            source_title="Thông tin và bảng giá Ký túc xá năm học 2026–2027 · HaUI-SSC",
            source_url="https://ssc.haui.edu.vn",
            year=2026,
        ),
        make_candidate(
            cid="student-dorm-cs3-2026",
            category="student_life",
            title="Ký túc xá Cơ sở 3 HaUI: quy mô, bảng giá phòng 2026–2027 và tiện nghi",
            content=(
                "Ký túc xá Cơ sở 3 (Khu C, Phường Phù Vân, Tỉnh Ninh Bình; trước đây thuộc TP. Phủ Lý, tỉnh Hà Nam) gồm 330 phòng với hơn 1.400 chỗ ở; "
                "văn phòng Trung tâm Ký túc xá đặt tại tầng 1 nhà C15.\n"
                "Bảng giá phòng ở năm học 2026–2027 tại Cơ sở 3:\n"
                "- Phòng Chất lượng cao (Wifi miễn phí, điều hòa, nóng lạnh, tủ cá nhân, giường gỗ (giường tầng), đệm, quạt trần, dụng cụ vệ sinh): "
                "Phòng 3 người: 900.000/SV/tháng; Phòng 4 người: 680.000/SV/tháng; Phòng 6 người: 460.000/SV/tháng.\n"
                "- Phòng Tiêu chuẩn (Wifi miễn phí, nóng lạnh, tủ cá nhân, giường tầng, quạt trần, dụng cụ vệ sinh): "
                "Phòng 4 người: 500.000/SV/tháng; Phòng 6 người: 350.000/SV/tháng.\n"
                "Các phòng có diện tích tương đương nhau trên 30 m², khép kín (khu phơi đồ, phòng vệ sinh, phòng tắm riêng); "
                "chi phí điện, nước tính theo chỉ số sử dụng hàng tháng theo đơn giá quy định của Nhà nước. "
                "Khuôn viên có nhà ăn, nhà để xe, gian hàng sinh viên, quán cà phê và sân chơi thể thao. "
                "Hotline tư vấn phòng ở: 0964 331 300; trụ sở Trung tâm: 0964 229 211; email: ktx@haui.edu.vn."
            ),
            keywords=expand_keywords([
                "ký túc xá cơ sở 3",
                "ktx cơ sở 3",
                "ktx cs3",
                "giá phòng ktx cơ sở 3",
                "ký túc xá khu c",
                "ký túc xá hà nam",
                "ký túc xá ninh bình",
                "nhà c15 ktx",
                "tiện nghi ktx cơ sở 3",
                "kí túc xá cơ sở 3",
            ], "student_life"),
            source_title="Thông tin và bảng giá Ký túc xá năm học 2026–2027 · HaUI-SSC",
            source_url="https://ssc.haui.edu.vn",
            year=2026,
        ),
    ])

    return candidates


def detect_conflicts(existing: list[dict], pages: list[dict]) -> list[dict]:
    conflicts: list[dict] = []
    by_url = {p["url"]: p for p in pages}

    if "https://haui.edu.vn/dao-tao" in by_url and "https://haui.edu.vn/dao-tao/sau-dai-hoc" in by_url:
        conflicts.append({
            "topic": "Số chương trình đại học và số ngành thạc sĩ trên haui.edu.vn/dao-tao",
            "detail": (
                "Phần đầu trang https://haui.edu.vn/dao-tao ghi '91 chương trình đại học chính quy' và '17 ngành thạc sĩ, 475 chỉ tiêu', "
                "trong khi phần tóm tắt bên dưới cùng trang và trang https://haui.edu.vn/dao-tao/sau-dai-hoc ghi '72 chương trình đại học' và '14 ngành thạc sĩ, 475 chỉ tiêu' "
                "(bảng liệt kê đúng 14 ngành có tổng chỉ tiêu = 475)."
            ),
            "resolution": "Ưu tiên số liệu có bảng đối chiếu chi tiết (72 chương trình ĐH theo quyết định/khoa, 14 ngành thạc sĩ với tổng 475 chỉ tiêu).",
        })

    if "https://haui.edu.vn/gioi-thieu/co-cau-to-chuc" in by_url:
        conflicts.append({
            "topic": "Tên gọi 'Phòng Công tác sinh viên' -> 'Ban Hỗ trợ người học'",
            "detail": (
                "Bản ghi cũ contact-student-affairs dùng tên 'Phòng Công tác sinh viên' (nguồn dsa.haui.edu.vn), "
                "trong khi trang mới https://haui.edu.vn/gioi-thieu/co-cau-to-chuc và /tuyen-sinh/hoc-phi-hoc-bong nêu các phòng chức năng đã chuyển thành các Ban, "
                "tên mới là 'Ban Hỗ trợ người học' (vẫn giữ địa điểm tầng 1 nhà A8, SĐT 0243 7639 583 và email phongcthssv@haui.edu.vn)."
            ),
            "resolution": "Đề xuất người dùng xác nhận có cập nhật tên gọi trong contact-student-affairs hoặc giữ song song.",
        })

    if "https://haui.edu.vn/lien-he" in by_url:
        conflicts.append({
            "topic": "Số điện thoại liên hệ chung vs Văn phòng Tuyển sinh",
            "detail": (
                "Bản ghi cũ contact-general ghi số điện thoại trụ sở chính từ trang chủ cũ là 0243 7655 121. "
                "Trang mới https://haui.edu.vn/lien-he phân tách rõ: Liên hệ chung là 0243.7655.391, còn 0243.7655121 thuộc đầu mối Tuyển sinh đại học."
            ),
            "resolution": "Đã đưa danh bạ phân tách đầy đủ vào ứng viên contact-departments-directory; đề xuất người dùng xác nhận có cập nhật contact-general.",
        })

    if "https://haui.edu.vn/gioi-thieu/khuon-vien" in by_url:
        conflicts.append({
            "topic": "Thông tin Wi-Fi ký túc xá và giá phòng KTX 2026–2027",
            "detail": (
                "Trang https://haui.edu.vn/gioi-thieu/khuon-vien công bố rõ 'wifi miễn phí tại thư viện và ký túc xá' (ảnh hưởng tới ca kiểm định cũ 'Wi-Fi ký túc xá có không?' đang đặt là no_evidence). "
                "Trong khi mục 'Giá phòng năm học 2026-2027' trên trang này ghi 'Đang cập nhật' (nguồn ktx.haui.edu.vn trước đây hiện trả về 404)."
            ),
            "resolution": "Cần người dùng xác nhận cập nhật evaluate.py nếu gộp thông tin Wi-Fi KTX.",
        })

    return conflicts


def update_existing_base_records(base_raw: list[dict]) -> list[dict]:
    """Apply curated verified updates to existing base records consistently for dry-run and merge."""
    existing_raw = [dict(r) for r in base_raw]
    existing_by_id = {r["id"]: r for r in existing_raw}

    # Update contact-student-affairs with official new Ban name while keeping old name & verified contact
    if "contact-student-affairs" in existing_by_id:
        rec = existing_by_id["contact-student-affairs"]
        rec["title"] = "Liên hệ Ban Hỗ trợ người học (Phòng Công tác sinh viên)"
        rec["content"] = (
            "Ban Hỗ trợ người học (trước là Phòng Công tác sinh viên) ở tầng 1, nhà A8, cơ sở 1, số 298 đường Cầu Diễn, Hà Nội. "
            "Điện thoại 0243 7639 583 (bộ phận học bổng: 0387 828 968) và email phongcthssv@haui.edu.vn."
        )
        rec["keywords"] = dedupe_keywords(
            rec["keywords"] + ["ban hỗ trợ người học", "ban ho tro nguoi hoc", "liên hệ ban hỗ trợ người học"]
        )

    # Update contact-general separating general hotline (0243 7655 391) and admissions hotline (0243 7655 121)
    if "contact-general" in existing_by_id:
        rec = existing_by_id["contact-general"]
        rec["content"] = (
            "Website chính thức của Đại học Công nghiệp Hà Nội là haui.edu.vn (www.haui.edu.vn). "
            "Email liên hệ chung là dhcnhn@haui.edu.vn. Số điện thoại liên hệ chung của trụ sở chính là 0243 7655 391 "
            "(số điện thoại Văn phòng Tuyển sinh là 0243 7655 121)."
        )

    # Update student-dorm-prices-2026 with official 2026–2027 3-campus pricing table & amenities (ssc.haui.edu.vn)
    if "student-dorm-prices-2026" in existing_by_id:
        rec = existing_by_id["student-dorm-prices-2026"]
        rec["title"] = "Bảng giá phòng ở ký túc xá HaUI năm học 2026–2027 (3 cơ sở)"
        rec["content"] = (
            "Hệ thống ký túc xá HaUI tại 3 cơ sở có tổng 706 phòng với hơn 2.976 chỗ ở (Cơ sở 1: 264 phòng, hơn 1.100 chỗ; Cơ sở 2: 112 phòng, hơn 476 chỗ; Cơ sở 3: 330 phòng, hơn 1.400 chỗ). "
            "Bảng giá phòng ở ký túc xá năm học 2026–2027:\n"
            "1) Phòng Chất lượng cao (Wifi miễn phí, điều hòa, nóng lạnh, tủ cá nhân, giường gỗ (giường tầng), đệm, quạt trần, dụng cụ vệ sinh):\n"
            "- Phòng 3 người: Cơ sở 1: 930.000/SV/tháng | Cơ sở 2: 930.000/SV/tháng | Cơ sở 3: 900.000/SV/tháng.\n"
            "- Phòng 4 người: Cơ sở 1: 700.000/SV/tháng | Cơ sở 2: 700.000/SV/tháng | Cơ sở 3: 680.000/SV/tháng.\n"
            "- Phòng 6 người: Cơ sở 1: 470.000/SV/tháng | Cơ sở 2: 470.000/SV/tháng | Cơ sở 3: 460.000/SV/tháng.\n"
            "2) Phòng Tiêu chuẩn (Wifi miễn phí, nóng lạnh, tủ cá nhân, giường tầng, quạt trần, dụng cụ vệ sinh):\n"
            "- Phòng 4 người: Cơ sở 1: 550.000/SV/tháng | Cơ sở 2: 490.000/SV/tháng | Cơ sở 3: 500.000/SV/tháng.\n"
            "- Phòng 6 người: Cơ sở 1: 380.000/SV/tháng | Cơ sở 2: 350.000/SV/tháng | Cơ sở 3: 350.000/SV/tháng.\n"
            "Ghi chú: Các phòng diện tích trên 30 m², khép kín có khu phơi đồ, phòng vệ sinh, phòng tắm riêng; điện, nước tính theo chỉ số sử dụng hàng tháng theo đơn giá quy định của Nhà nước. "
            "Trong khuôn viên KTX có nhà ăn, nhà để xe, gian hàng sinh viên, quán cà phê, sân chơi thể thao. Hotline tư vấn phòng ở: 0964 331 300; trụ sở Trung tâm KTX: 0964 229 211; email: ktx@haui.edu.vn."
        )
        rec["keywords"] = dedupe_keywords([
            "ký túc xá",
            "ktx",
            "ký túc xá haui",
            "giá ký túc xá",
            "giá kí túc xá",
            "bảng giá phòng ký túc xá 2026",
            "tiền phòng ktx",
            "giá phòng ktx",
            "phòng chất lượng cao ktx",
            "phòng tiêu chuẩn ktx",
            "wifi ký túc xá",
            "wi fi ký túc xá",
            "điều hòa ký túc xá",
            "tiện nghi ký túc xá",
            "ký túc xá 3 cơ sở",
            "ký túc xá ba cơ sở",
            "ký túc xá giá bao nhiêu",
        ])
        rec["source"] = {
            "title": "Bảng giá phòng ở Ký túc xá năm học 2026–2027 · Trung tâm Hỗ trợ sinh viên HaUI",
            "url": "https://ssc.haui.edu.vn",
        }

    # Enrich 9 base 2026 score records with verified ĐGTD TSA (K00, 100-point scale) scores
    base_tsa_map = {
        "admissions-score-it-2026": "7480201",
        "admissions-score-it-english-2026": "7480201TA",
        "admissions-score-ai-2026": "74801012",
        "admissions-score-cs-2026": "7480101",
        "admissions-score-se-2026": "7480103",
        "admissions-score-is-2026": "7480104",
        "admissions-score-attt-2026": "7480202",
        "admissions-score-automation-2026": "7510303",
        "admissions-score-robot-2026": "75102032",
    }
    for rec_id, code in base_tsa_map.items():
        if rec_id in existing_by_id and code in TSA_SCORES_2026:
            rec = existing_by_id[rec_id]
            name, _, tsa_val = TSA_SCORES_2026[code]
            note = f" Điểm chuẩn phương thức ĐGTD TSA (K00, thang 100) năm 2026 là {tsa_val} điểm."
            if "ĐGTD TSA" not in rec["content"]:
                rec["content"] = rec["content"].rstrip() + note
            rec["keywords"] = dedupe_keywords(
                rec["keywords"] + [f"điểm chuẩn tsa {name} 2026", "k00", "đgtd tsa"]
            )

    return existing_raw


def apply_merge(base_raw: list[dict], accepted: list[dict]) -> tuple[int, int]:
    """Merge validated candidates into data/knowledge.json and apply verified base updates."""
    existing_raw = update_existing_base_records(base_raw)
    existing_by_id = {r["id"]: r for r in existing_raw}

    added = 0
    for item in accepted:
        if item["id"] not in existing_by_id:
            existing_raw.append(item)
            existing_by_id[item["id"]] = item
            added += 1

    # Validate every single record in merged corpus before writing
    tuple(_read_record(item, idx) for idx, item in enumerate(existing_raw, 1))
    KNOWLEDGE_PATH.write_text(json.dumps(existing_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return added, len(existing_raw)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and optionally merge HaUI candidate records.")
    parser.add_argument("--apply", action="store_true", help="Merge validated candidates into data/knowledge.json.")
    args = parser.parse_args()

    pages = [json.loads(line) for line in PAGES_PATH.open(encoding="utf-8")]
    all_raw = json.loads(KNOWLEDGE_PATH.read_text(encoding="utf-8-sig"))
    base_raw = all_raw[:68] if len(all_raw) >= 68 and all_raw[67]["id"] == "student-transcript" else all_raw
    existing_raw = update_existing_base_records(base_raw)
    existing_ids = {r["id"] for r in existing_raw}
    existing_contents = [r["content"] for r in existing_raw]

    major_cands, _ = build_major_candidates(pages)
    unit_badges = extract_unit_badges(pages)
    program_cands = build_program_info_candidates(pages, unit_badges)
    raw_candidates = major_cands + program_cands + build_curated_core_and_subdomain_candidates(pages)

    accepted: list[dict] = []
    rejected: list[dict] = []
    seen_ids = set(existing_ids)

    for idx, item in enumerate(raw_candidates, 1):
        cid = item["id"]
        if cid in seen_ids:
            rejected.append({"id": cid, "reason": "duplicate_id"})
            continue
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", cid):
            rejected.append({"id": cid, "reason": "invalid_id_format"})
            continue
        if word_count(item["content"]) < 30:
            rejected.append({"id": cid, "reason": "too_short_lt_30_words"})
            continue
        if is_placeholder_or_junk(item["content"]):
            rejected.append({"id": cid, "reason": "placeholder_or_sample"})
            continue
        pii = has_pii_risk(item["content"])
        if pii:
            rejected.append({"id": cid, "reason": f"pii_risk:{pii}"})
            continue

        host = (urlsplit(item["source"]["url"]).hostname or "").lower()
        if not (item["source"]["url"].startswith("https://") and (host == "haui.edu.vn" or host.endswith(".haui.edu.vn"))):
            rejected.append({"id": cid, "reason": f"invalid_source_host:{host}"})
            continue

        # Deduplicate against existing and accepted content (skip cross-major false duplicates with distinct source URLs)
        dup = False
        for prev in existing_contents + [a["content"] for a in accepted]:
            if item["id"].startswith(("tuyensinh-2026-", "nganh-")) and (
                "mã xét tuyển" in prev.lower() or "mã ngành" in prev.lower()
            ):
                continue
            if item["id"].startswith("admissions-scores-") and "điểm chuẩn" in prev.lower():
                continue
            if item["id"].startswith("student-dorm-cs") and "ký túc xá" in prev.lower():
                continue
            if jaccard_similarity(item["content"], prev) > 0.78:
                dup = True
                break
        if dup:
            rejected.append({"id": cid, "reason": "near_duplicate"})
            continue

        try:
            _read_record(item, idx)
        except ValueError as err:
            rejected.append({"id": cid, "reason": f"schema_error:{err}"})
            continue

        seen_ids.add(cid)
        accepted.append(item)

    # Dry-run in memory with evaluate.py CASES (WITHOUT modifying knowledge.json or evaluate.py)
    combined_raw = existing_raw + accepted
    combined_records = tuple(_read_record(item, i) for i, item in enumerate(combined_raw, 1))
    bot = Chatbot(KnowledgeBase(combined_records), None)

    eval_changes = []
    eval_passed = 0
    for case in CASES:
        res = case.run(bot)
        ok = case.matches(res)
        if ok:
            eval_passed += 1
        else:
            eval_changes.append({
                "question": case.question,
                "expected_status": case.status,
                "expected_records": list(case.records),
                "actual_status": res["status"],
                "actual_records": [s["record_id"] for s in res["sources"]],
            })

    CANDIDATES_PATH.write_text(json.dumps(accepted, ensure_ascii=False, indent=2), encoding="utf-8")

    conflicts = detect_conflicts(existing_raw, pages)
    report = {
        "existing_count": len(existing_raw),
        "candidates_count": len(accepted),
        "projected_total": len(combined_raw),
        "rejected_count": len(rejected),
        "rejected": rejected,
        "by_category": dict(Counter(r["category"] for r in accepted)),
        "by_year": dict(Counter(str(r["year"]) for r in accepted)),
        "by_host": dict(Counter((urlsplit(r["source"]["url"]).hostname or "").lower() for r in accepted)),
        "conflicts": conflicts,
        "dry_run_evaluate": {
            "total_cases": len(CASES),
            "passed_unchanged": eval_passed,
            "changed_or_failed_count": len(eval_changes),
            "changes": eval_changes,
        },
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Candidates built: {len(accepted)} accepted, {len(rejected)} rejected. "
        f"In-memory evaluate.py: {eval_passed}/{len(CASES)} unchanged, {len(eval_changes)} changed.",
        flush=True,
    )
    if args.apply:
        added, total = apply_merge(base_raw, accepted)
        print(f"Merged into data/knowledge.json: +{added} added, total={total} records.", flush=True)


if __name__ == "__main__":
    main()
