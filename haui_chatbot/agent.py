"""Router Agent, domain specialists, short-term context and grounded responses."""

from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from .retrieval import normalize


CATEGORIES = {
    "admissions": "Tuyển sinh",
    "programs": "Chương trình đào tạo",
    "tuition": "Học phí",
    "campus": "Cơ sở và địa chỉ",
    "contact": "Liên hệ",
    "student_life": "Học vụ và sinh viên",
}
SAMPLE_QUESTIONS = (
    ("admissions", "HaUI có những phương thức xét tuyển nào năm 2026?"),
    ("programs", "Mã ngành Công nghệ thông tin của HaUI là gì?"),
    ("tuition", "Học phí đại học chính quy năm học 2026–2027 là bao nhiêu?"),
    ("campus", "Cơ sở 3 của HaUI ở đâu?"),
    ("student_life", "Tân sinh viên đăng ký ký túc xá như thế nào?"),
    ("contact", "Liên hệ tư vấn tuyển sinh HaUI qua số nào?"),
)
VERIFIED_ON = "2026-11-29"
MAX_MESSAGE = 1000
MAX_HISTORY = 12
MAX_HISTORY_CONTENT = 5000

YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
ACADEMIC_YEAR = re.compile(r"\b((?:19|20)\d{2})\s*[–—/-]\s*((?:19|20)\d{2}|\d{2})\b")
FOLLOWUP = re.compile(r"^(?:con|the con|vay|vay con|the)\b")
UNIVERSITY = re.compile(r"\b(?:haui|(?:dai hoc|dh) cong nghiep (?:ha noi|hn)|dhcn hn)\b")
OTHER_SCHOOL = re.compile(
    r"\b(?:hust|hanu|hcmut|hufi|huit|neu|uet|ptit|ftu|bach khoa|ngoai thuong|"
    r"kinh te quoc dan|cong nghiep thanh pho ho chi minh|cong nghiep tphcm|cong nghiep tp hcm|"
    r"giao thong van tai|dai hoc quoc gia|hoc vien buu chinh|fpt|rmit|vinuni|van lang|phenikaa)\b"
)
NAMED_SCHOOL = re.compile(r"\b(?:truong dai hoc|dai hoc) (?!chinh quy\b|tu xa\b|cong lap\b|bang tieng anh\b)[a-z]+")
STUDY_MODE = re.compile(r"^(?:he |dai hoc )?(?:chinh quy|tu xa|tieu chuan|tieng anh)(?: nam(?: hoc)? 20\d{2})?$")
CONVERSATION = re.compile(
    r"^(?:(?:xin )?chao(?: ban| ad| haui| bot)?|hi|hello|alo|(?:xin )?cam on(?: ban| nha)?|"
    r"ban la ai|ban lam duoc gi|ban giup duoc gi|help|tro giup)$"
)
GENERIC = re.compile(
    r"^(?:hoi|tu van|cho minh hoi|cho toi hoi|thong tin|gioi thieu|hoi dap|"
    r"minh muon hoi|thong tin ve|tim hieu ve|tim hieu)"
    r"(?: (?:ve )?(?:haui|truong|dai hoc cong nghiep ha noi))?$"
)
PRIVATE = re.compile(
    r"\b(?:lich hoc|thoi khoa bieu|diem thi|ket qua hoc tap|hoc phi)\s+"
    r"(?:cua|cho)\s+(?:em|minh|toi)\b|\bmssv\s*\d{6,}|"
    r"\b(?:mat khau(?: tai khoan)?|bang diem)(?: myhaui)? cua\b"
)


@dataclass(frozen=True)
class Intent:
    category: str
    name: str
    signals: tuple[str, ...]
    dated: bool = False


INTENTS = (
    Intent("contact", "Kênh liên hệ", ("lien he", "hotline", "email", "so dien thoai", "dien thoai", "tong dai", "fanpage", "sdt", "goi so", "website chinh thuc", "trang web")),
    Intent("tuition", "Học phí", ("hoc phi", "muc thu", "dong bao nhieu tien", "tien hoc", "chi phi hoc", "phi tin chi"), True),
    Intent("tuition", "Học bổng", ("hoc bong", "mien giam hoc phi", "tro cap sinh vien", "ho tro tai chinh"), True),
    Intent("admissions", "Điểm trúng tuyển", ("diem chuan", "diem trung tuyen", "diem do", "lay bao nhieu diem", "bao nhieu diem thi do"), True),
    Intent("admissions", "Ngưỡng đầu vào", ("diem san", "nguong dau vao", "nguong dam bao"), True),
    Intent("programs", "Mã ngành", ("ma nganh", "ma xet tuyen nganh", "ma chuong trinh")),
    Intent("programs", "Tổ hợp xét tuyển", ("to hop", "xet khoi nao", "xet khoi gi"), True),
    Intent("admissions", "Chỉ tiêu", ("chi tieu", "suat tuyen", "tuyen bao nhieu"), True),
    Intent("admissions", "Phương thức xét tuyển", ("phuong thuc", "xet tuyen bang", "hinh thuc xet", "thi danh gia", "hoc ba", "xet tuyen thang", "hsa", "tsa", "ielts", "sat", "dgnl", "dgtd"), True),
    Intent("admissions", "Lịch và thủ tục", ("nhap hoc", "lich tuyen sinh", "dang ky nguyen vong", "ho so trung tuyen", "han nop ho so", "ngay xet tuyen", "khi nao mo dang ky"), True),
    Intent("student_life", "Ký túc xá", ("ky tuc xa", "ktx", "noi tru", "phong o", "o noi tru")),
    Intent("student_life", "Thư viện", ("thu vien", "muon sach", "tim tai lieu", "tra sach", "opac")),
    Intent("student_life", "Lịch học và cổng học vụ", ("lich hoc", "thoi khoa bieu", "tkb", "dang ky hoc phan", "dang ky tin chi", "hoc du kien", "dang ky du kien", "myhaui", "cong sinh vien", "cong dao tao", "cong thong tin sinh vien", "lich thi", "quen mat khau")),
    Intent("student_life", "Quy chế và biểu mẫu", ("quy che", "hoc vu", "canh bao hoc tap", "bao luu", "bieu mau", "mau don", "giay xac nhan", "xin cap", "bang diem", "tot nghiep", "xep loai", "hoc lai", "hoc cai thien", "gpa", "diem trung binh", "tin chi mot ky", "tin chi moi ky")),
    Intent("student_life", "Hoạt động và hỗ trợ", ("cau lac bo", "clb", "viec lam", "hoat dong sinh vien", "cong tac sinh vien", "che do chinh sach", "diem ren luyen")),
    Intent("programs", "Chương trình đào tạo", ("chuong trinh", "khung dao tao", "dao tao", "hoc nhung gi", "hoc nganh", "nganh gi", "nganh nao", "danh sach nganh", "tin chi", "hoc phan", "chuan dau ra", "hoc may nam", "cntt", "cong nghe thong tin", "phan mem", "ktpm", "tri tue nhan tao", "nganh ai", "khoa hoc may tinh", "khmt", "he thong thong tin", "httt", "attt", "sict", "mlt", "thac si", "tien si")),
    Intent("campus", "Cơ sở và địa chỉ", ("co so", "cs1", "cs2", "cs3", "khu a", "khu b", "khu c", "dia chi", "o dau", "trong truong", "phu van", "ninh binh", "ha nam", "tay tuu", "minh khai", "nhon", "lich su", "thanh lap", "cong lap", "cong hay tu", "bo nao", "chu quan")),
    Intent("admissions", "Thông tin tuyển sinh", ("tuyen sinh", "xet tuyen", "trung tuyen", "ma truong", "to hop", "dieu kien du tuyen", "thi vao", "xet nguyen vong")),
)

PROGRAMS = {
    "công nghệ thông tin": ("cong nghe thong tin", "cntt", "7480201", "7480201ta"),
    "kỹ thuật phần mềm": ("ky thuat phan mem", "ktpm", "7480103"),
    "khoa học máy tính": ("khoa hoc may tinh", "khmt", "7480101"),
    "hệ thống thông tin": ("he thong thong tin", "httt", "7480104"),
    "trí tuệ nhân tạo": ("tri tue nhan tao", "nganh ai", "diem chuan ai", "ma ai", "hoc ai", "74801012"),
    "robot và trí tuệ nhân tạo": ("robot va tri tue nhan tao", "nganh robot", "robot ai"),
    "an toàn thông tin": ("an toan thong tin", "attt", "7480202"),
    "mạng máy tính và truyền thông dữ liệu": ("mang may tinh", "7480102"),
    "công nghệ kỹ thuật ô tô": ("cong nghe ky thuat o to", "nganh o to", "7510205"),
    "tự động hóa": ("tu dong hoa", "7510303"),
    "logistics": ("logistics", "7510605"),
    "ngôn ngữ Anh": ("ngon ngu anh", "7220201"),
    "kế toán": ("ke toan", "7340301"),
}


def has(text, phrase):
    return f" {phrase} " in f" {text} "


def year_labels(message):
    matched = ACADEMIC_YEAR.search(message)
    if matched:
        first = int(matched[1])
        second = int(matched[2]) + (first // 100 * 100 if len(matched[2]) == 2 else 0)
        if second == first + 1:
            remainder = message[:matched.start()] + message[matched.end():]
            return tuple(dict.fromkeys((first, *(int(value) for value in YEAR.findall(remainder)))))
    return tuple(dict.fromkeys(int(value) for value in YEAR.findall(message)))


def identify_intents(text):
    matches = []
    for intent in INTENTS:
        if any(has(text, term) for term in intent.signals):
            if intent.name == "Chỉ tiêu" and detect_programs(text):
                intent = Intent("programs", intent.name, intent.signals, intent.dated)
            if intent.name == "Phương thức xét tuyển" and detect_programs(text) and not any(
                has(text, signal) for signal in ("hsa", "tsa", "ielts", "hoc ba", "dgnl", "dgtd")
            ):
                intent = Intent("programs", intent.name, intent.signals, intent.dated)
            matches.append(intent)
    if matches and matches[0].name == "Chương trình đào tạo" and (
        has(text, "co so dao tao") or has(text, "co may co so")
    ):
        matches.sort(key=lambda intent: intent.category != "campus")
    if matches and matches[0].name == "Học phí" and any(
        has(text, term) for term in ("mien giam hoc phi", "ho tro tai chinh", "hoc bong")
    ):
        matches.sort(key=lambda intent: intent.name != "Học bổng")
    return matches


def category_family(category):
    return "Curriculum" if category in ("admissions", "programs") else "Regulations"


def detect_programs(text):
    matches = [name for name, aliases in PROGRAMS.items() if any(has(text, alias) for alias in aliases)]
    if "robot và trí tuệ nhân tạo" in matches and has(text, "robot va tri tue nhan tao"):
        matches.remove("trí tuệ nhân tạo")
    return tuple(matches)


def identify_campus(text):
    return re.search(r"\b(?:co so (?:so )?|cs ?)(\d+|i{1,3})\b", text)


def detect_target(text, intent):
    if intent.category in {"admissions", "programs", "tuition"}:
        programs = detect_programs(text)
        if len(programs) == 1:
            return programs[0]
    if intent.category == "campus" and (campus := identify_campus(text)):
        ordinal = {"i": "1", "ii": "2", "iii": "3"}.get(campus[1], campus[1])
        return f"cơ sở {ordinal}"
    return ""


def cleaned_message(message):
    message = unicodedata.normalize("NFC", message)
    return " ".join(message.split())


def contextualize(message, previous):
    current = normalize(message)
    if not previous or not (
        FOLLOWUP.search(current) or re.fullmatch(r"(?:nam )?20\d{2}", current) or STUDY_MODE.fullmatch(current)
    ):
        return message, False
    previous_text = normalize(previous)
    previous_intents = identify_intents(previous_text)
    if not previous_intents or OTHER_SCHOOL.search(previous_text):
        return message, False
    current_intents = identify_intents(current)
    same_subject = detect_programs(current) or identify_campus(current)
    bits = [message]
    previous_target = detect_target(previous_text, previous_intents[0])
    if previous_target and not same_subject:
        retained_target = previous_target
        if previous_target.startswith("cơ sở") and current_intents and current_intents[0].category != "campus":
            retained_target = ""
        if retained_target:
            bits.append(retained_target)
    if not current_intents or (
        same_subject and all(intent.name in {"Chương trình đào tạo", "Cơ sở và địa chỉ"} for intent in current_intents)
        and len(current.split()) <= 8
    ):
        bits.append(previous_intents[0].name)
        if not previous_target and previous_intents[0].name == "Lịch và thủ tục":
            bits.append("nhập học")
    last_years = year_labels(previous)
    if not year_labels(message) and len(last_years) == 1:
        bits.append(f"năm {last_years[0]}")
    if len(bits) == 1:
        return message, False
    if has(previous_text, "tieng anh") and not has(current, "tieu chuan"):
        bits.append("dạy bằng tiếng Anh")
    return " · ".join(bits), True


def followup_context(message, history):
    previous = ""
    for item in history[-MAX_HISTORY:]:
        if item["role"] == "user":
            previous, _ = contextualize(item["content"], previous)
    return contextualize(message, previous)


def route_parts(query):
    folded = normalize(query)
    parts = re.split(r"\s+(?:va|dong thoi|cung voi|kem theo|them ca)\s+", folded)
    routed = [(part.strip(), identify_intents(part)) for part in parts if part.strip()]
    targets = [(part, intents[0]) for part, intents in routed if intents]
    if len(targets) > 1 and len({intent.name for _, intent in targets}) > 1:
        if targets[0][1].category == "programs" and targets[1][1].category == "programs" and not (
            has(targets[1][0], "ma nganh") or has(targets[1][0], "chuong trinh dao tao")
        ):
            return [(folded, targets[0][1])]
        return targets[:3]
    intents = identify_intents(folded)
    return [(folded, intents[0])] if intents else []


def record_terms(record):
    return normalize(f"{record.title} {' '.join(record.keywords)}")


def matches_target(record, target):
    if not target:
        return True
    terms = record_terms(record)
    if target.startswith("cơ sở"):
        return has(terms, normalize(target))
    if target == "công nghệ thông tin" and has(normalize(record.title), "sict"):
        return False
    if target == "trí tuệ nhân tạo" and has(normalize(record.title), "robot"):
        return False
    return any(has(terms, alias) for alias in PROGRAMS.get(target, (normalize(target),)))


def compatible(record, intent, query, target):
    if not matches_target(record, target) and intent.category != "tuition":
        return False
    terms = record_terms(record)
    title = normalize(record.title)
    content = normalize(record.content)
    if intent.name in {"Điểm trúng tuyển", "Ngưỡng đầu vào", "Mã ngành", "Tổ hợp xét tuyển", "Chỉ tiêu", "Phương thức xét tuyển"}:
        intent_terms = ("phuong thuc", "phuong thuc xet tuyen") if intent.category == "programs" and intent.name == "Phương thức xét tuyển" else intent.signals
        if not any(has(terms, signal) or has(content, signal) for signal in intent_terms):
            return False
        if intent.name == "Điểm trúng tuyển" and not (
            has(title, "diem chuan") or has(title, "diem trung tuyen")
        ):
            return False
        if not target and intent.name == "Điểm trúng tuyển" and not (
            has(title, "tra cuu diem chuan") or has(title, "bang diem chuan")
        ):
            return False
        if not target and intent.name == "Chỉ tiêu" and not has(terms, "tong chi tieu"):
            return False
    if intent.name == "Điểm trúng tuyển":
        english = has(query, "tieng anh") or has(query, "7480201ta")
        if target == "công nghệ thông tin" and english != has(title, "tieng anh"):
            return False
        if has(query, "dot 2") and not (has(title, "dot 2") or has(content, "dot 2")):
            return False
        if has(query, "dot 1") and not (has(content, "dot 1") or has(content, "10 08 2026")):
            return False
    if intent.name == "Học phí":
        requested_distance = any(has(query, key) for key in ("tu xa", "dhtx", "online", "truc tuyen"))
        if not title.startswith("hoc phi ") or requested_distance != has(title, "tu xa"):
            return False
    if intent.name == "Học bổng":
        if not has(title, "hoc bong"):
            return False
        if has(query, "dau vao") and not has(title, "dau vao"):
            return False
        if has(title, "duy tri") and not any(has(query, term) for term in ("duy tri", "giu", "mat", "gpa", "ren luyen")):
            return False
    if intent.category == "contact":
        if any(has(query, term) for term in ("hieu truong", "giam doc", "giao vien", "giang vien")):
            return False
        groups = {
            "sict": ("sict", "truong cong nghe thong tin va truyen thong", "khoa cntt"),
            "tuyen sinh": ("tuyen sinh",),
            "cong tac sinh vien": ("cong tac sinh vien", "ctsv"),
            "ky tuc xa": ("ky tuc xa", "ktx"),
        }
        if any(any(has(query, key) for key in keys) and not has(title, group) for group, keys in groups.items()):
            return False
        if any(has(query, key) for key in ("dien thoai", "hotline", "sdt", "tong dai")) and not (
            has(content, "dien thoai") or has(content, "hotline")
        ):
            return False
    if intent.category == "campus" and not target:
        if any(has(query, key) for key in ("co may co so", "co so dao tao nao", "cac co so")):
            if not has(title, "ba co so"):
                return False
    if has(query, "tieng anh") and target != "ngôn ngữ Anh" and intent.name in {"Điểm trúng tuyển", "Mã ngành", "Chương trình đào tạo"}:
        if not has(terms, "tieng anh") and not has(content, "tieng anh"):
            return False
    if any(has(query, key) for key in ("thac si", "tien si", "lien thong", "van bang hai", "vua lam vua hoc")):
        if not any(has(query, key) and has(terms, key) for key in ("thac si", "tien si", "lien thong", "van bang hai", "vua lam vua hoc")):
            return False
    if intent.name == "Ký túc xá":
        for attribute in ("wifi", "wi fi", "dieu hoa", "may lanh", "nuoc nong", "gio gioi nghiem", "gui xe"):
            if has(query, attribute) and not has(content, attribute):
                return False
        if any(has(query, term) for term in ("gia", "phi phong", "tien phong", "bao nhieu tien")) and not has(terms, "gia"):
            return False
    if intent.name in {"Ký túc xá", "Thư viện", "Cơ sở và địa chỉ"}:
        if any(has(query, place) and not has(content, place) for place in ("da nang", "nha trang", "hai phong", "ho chi minh", "phu quoc")):
            return False
    key_fields = {
        "tin chi": ("tin chi", "khoi luong"),
        "chuan dau ra": ("chuan dau ra",),
        "hoc may nam": ("thoi gian", "thoi luong", "nam hoc"),
        "canh bao hoc tap": ("canh bao",),
        "bao luu": ("bao luu", "tam dung"),
        "giay xac nhan": ("giay xac nhan", "giay chung nhan"),
        "bang diem": ("bang diem", "phieu diem"),
        "hoc du kien": ("du kien",),
        "dang ky du kien": ("du kien",),
        "dang ky hoc phan": ("dang ky hoc phan",),
        "thoi khoa bieu": ("thoi khoa bieu", "lich hoc"),
        "lich hoc": ("lich hoc", "thoi khoa bieu"),
        "muon sach": ("muon sach", "muon tra", "muon tai lieu"),
        "hoc bong": ("hoc bong",),
        "hoc lai": ("hoc lai",),
        "gpa": ("gpa", "diem trung binh"),
        "tin chi mot ky": ("khoi luong tin chi", "tin chi mot ky"),
        "tin chi moi ky": ("khoi luong tin chi", "tin chi mot ky"),
        "hoc ky dau": ("hoc ky dau", "ky 1"),
        "ky dau": ("hoc ky dau", "ky 1"),
        "diem ren luyen": ("diem ren luyen",),
        "hoc ba": ("hoc ba",),
        "xet tuyen thang": ("xet tuyen thang", "tuyen thang"),
        "diem san": ("diem san", "nguong dau vao", "nguong dam bao"),
    }
    return all(
        any(has(terms, tag) or has(content, tag) for tag in allowed)
        for signal, allowed in key_fields.items() if has(query, signal)
    )


class Specialist:
    def __init__(self, intent, knowledge):
        self.intent = intent
        self.knowledge = knowledge

    def retrieve(self, query, year, target, original_query=None):
        options = self.knowledge.search(query, category=self.intent.category, year=year, limit=20)
        for hit in options:
            if year and self.intent.dated and hit.record.year != year:
                continue
            if compatible(hit.record, self.intent, original_query or query, target):
                return hit
        return None


class Chatbot:
    def __init__(self, knowledge, model=None):
        self.knowledge = knowledge
        self.model = model

    def source_catalog(self):
        sources = {}
        for record in self.knowledge.records:
            link = record.source["url"]
            source = sources.setdefault(link, {
                "title": record.source["title"], "url": link, "record_count": 0, "categories": []
            })
            source["record_count"] += 1
            if record.category not in source["categories"]:
                source["categories"].append(record.category)
        return sorted(sources.values(), key=lambda source: source["title"].casefold())

    def metadata(self):
        counts = Counter(record.category for record in self.knowledge.records)
        return {
            "name": "HaUI Agent",
            "record_count": len(self.knowledge.records),
            "source_count": len(self.source_catalog()),
            "mode": "llm" if self.model else "extractive",
            "model": self.model.name if self.model else None,
            "verified_on": VERIFIED_ON,
            "categories": [
                {"id": key, "label": label, "count": counts[key]} for key, label in CATEGORIES.items()
            ],
            "sample_questions": [
                {"category": category, "text": question} for category, question in SAMPLE_QUESTIONS
            ],
        }

    def answer(self, message, history=()):
        message = cleaned_message(message)
        trace = [{"step": "receive", "label": "Tiếp nhận câu hỏi", "detail": message}]
        result = {
            "answer": "", "status": "clarify", "agent": {"id": "general", "label": "General"},
            "normalized_query": message, "mode": "extractive", "sources": [],
            "trace": trace, "suggestions": [text for _, text in SAMPLE_QUESTIONS[:3]],
        }

        def add(step, label, detail):
            trace.append({"step": step, "label": label, "detail": detail})

        def finish(status, text, detail="Đã chuẩn bị phản hồi cho người dùng."):
            result.update(status=status, answer=text)
            add("respond", "Trả kết quả", detail)
            return result

        text = normalize(message)
        if CONVERSATION.fullmatch(text) or GENERIC.fullmatch(text):
            add("route", "Định tuyến truy vấn", "General · Hướng dẫn sử dụng")
            return finish("clarify", "Mình là HaUI Agent. Bạn muốn hỏi về tuyển sinh, chương trình đào tạo, học phí, cơ sở hay học vụ và đời sống sinh viên?")
        if PRIVATE.search(text):
            add("route", "Định tuyến truy vấn", "General · Thông tin cá nhân")
            return finish("no_evidence", "Mình chỉ tra cứu thông tin công khai. Bạn có thể đăng nhập cổng sinh viên HaUI để xem dữ liệu riêng của mình.")

        query, used_history = followup_context(message, history)
        result["normalized_query"] = query
        parts = route_parts(query)
        outside_school = OTHER_SCHOOL.search(text) or (NAMED_SCHOOL.search(text) and not UNIVERSITY.search(text))
        if outside_school or not parts:
            add("route", "Định tuyến truy vấn", "General · Chưa xác định được tác tử chuyên biệt")
            if UNIVERSITY.search(text) or FOLLOWUP.search(text) or YEAR.fullmatch(text):
                return finish("clarify", "Bạn cho mình biết rõ chủ đề hoặc tên ngành bạn muốn tra cứu tại HaUI nhé. Với thông tin tuyển sinh hoặc học phí, bạn có thể ghi thêm năm.")
            return finish("out_of_scope", "Mình hỗ trợ hỏi đáp về Đại học Công nghiệp Hà Nội. Bạn có thể hỏi về tuyển sinh, chương trình đào tạo, học phí, cơ sở hoặc dịch vụ sinh viên của HaUI.")

        families = list(dict.fromkeys(category_family(intent.category) for _, intent in parts))
        result["agent"] = {
            "id": families[0].lower() if len(families) == 1 else "multi",
            "label": " + ".join(families),
        }
        labels = " · ".join(intent.name for _, intent in parts)
        add("route", "Định tuyến truy vấn", f"{result['agent']['label']} · {labels}")
        add("delegate", "Giao tác tử chuyên biệt", labels)
        result["suggestions"] = [
            text for key, text in SAMPLE_QUESTIONS if key != parts[0][1].category
        ][:3]
        if used_history:
            add("rewrite", "Viết lại theo hội thoại", query)

        years = year_labels(message) or year_labels(query)
        if len(years) > 1 and len(parts) == 1:
            add("check", "Kiểm tra phạm vi", "Truy vấn có nhiều mốc thời gian.")
            return finish("clarify", "Bạn muốn tra cứu năm nào trước? Hãy gửi một năm tuyển sinh hoặc một năm học cho mỗi chủ đề.")
        if re.search(r"\b(?:nam nay|moi nhat|hien nay|nam toi|sang nam)\b", text) and not years:
            if any(intent.dated for _, intent in parts):
                add("check", "Kiểm tra phạm vi", "Cần xác định năm cho thông tin thay đổi theo kỳ.")
                return finish("clarify", "Bạn muốn tra cứu năm tuyển sinh hoặc năm học nào? Ví dụ, bạn có thể ghi rõ năm 2026 hoặc năm học 2026–2027.")
        if len(parts) == 1 and len(detect_programs(parts[0][0])) > 1:
            add("check", "Kiểm tra phạm vi", "Phát hiện nhiều tên ngành trong cùng một truy vấn.")
            return finish("clarify", "Bạn muốn tra cứu ngành nào trước? Nếu bạn cần nhiều thông tin, hãy ghi riêng câu hỏi cho từng ngành.")
        if len(parts) == 1:
            part, intent = parts[0]
            target = detect_target(part, intent)
            if intent.name == "Học phí" and target == "công nghệ thông tin" and not any(
                has(part, key) for key in ("chinh quy", "tu xa", "dhtx", "tieng anh", "tieu chuan", "he chuan")
            ):
                add("check", "Kiểm tra phạm vi", "Cần xác định hình thức đào tạo.")
                return finish("clarify", "Bạn muốn hỏi học phí CNTT hệ đại học chính quy hay hệ đại học từ xa? Ghi thêm năm học nếu bạn cần mức thu của một năm cụ thể.")
            if intent.name in {"Mã ngành", "Tổ hợp xét tuyển"} and not target:
                add("check", "Kiểm tra phạm vi", "Chưa xác định được ngành cần tra cứu.")
                return finish("clarify", "Bạn muốn tra cứu ngành nào? Ví dụ, mã ngành Công nghệ thông tin năm 2026.")

        found = []
        missing = []
        searched = []
        rewritten = []
        for part, intent in parts:
            part_years = year_labels(part)
            year = part_years[0] if len(years) > 1 and len(part_years) == 1 else (years[0] if len(years) == 1 else None)
            target = detect_target(part, intent)
            specialist = Specialist(intent, self.knowledge)
            searched.append(CATEGORIES[intent.category] + (f" {year}" if year else ""))
            unknown_program = (
                intent.name in {"Điểm trúng tuyển", "Ngưỡng đầu vào", "Chỉ tiêu", "Học phí"}
                and not target and re.search(r"\bnganh (?!nao\b|lay diem cao nhat\b|cao nhat\b)[a-z]", part)
            )
            can_search = not unknown_program and (len(years) <= 1 or year is not None)
            hit = specialist.retrieve(part, year, target) if can_search else None
            if not hit:
                alternative = re.sub(
                    r"\b(?:the con|vay con|con|the|vay)\b", "", part, count=1
                ) if FOLLOWUP.search(part) else part
                alternative = " ".join(alternative.split())
                if target and not has(alternative, normalize(target)):
                    aliases = PROGRAMS.get(target, ())
                    for alias in sorted(aliases, key=len, reverse=True):
                        if has(alternative, alias):
                            alternative = re.sub(rf"\b{re.escape(alias)}\b", normalize(target), alternative)
                            break
                if intent.name == "Học phí" and target == "công nghệ thông tin" and any(
                    has(part, key) for key in ("chinh quy", "tieu chuan", "he chuan", "tieng anh", "tu xa", "dhtx")
                ):
                    track = "tu xa" if any(has(part, key) for key in ("tu xa", "dhtx")) else "chinh quy"
                    alternative = f"hoc phi dai hoc {track}"
                if alternative != part and can_search:
                    rewritten.append(alternative)
                    hit = specialist.retrieve(alternative, year, target, part)
            if hit:
                if all(item.record.id != hit.record.id for item in found):
                    found.append(hit)
            else:
                missing.append(intent.name + (f" ({year})" if year else ""))
        add("retrieve", "Truy xuất kho tri thức", " · ".join(dict.fromkeys(searched)))
        if rewritten:
            rewritten_query = " | ".join(rewritten)
            result["normalized_query"] = rewritten_query
            add("rewrite", "Tối ưu và truy xuất lại", rewritten_query)
        add("check", "Kiểm tra bằng chứng", f"Chọn {len(found)} đoạn phù hợp." + (
            f" Chưa đủ dữ liệu cho {', '.join(missing)}." if missing else ""
        ))
        if not found:
            scope = f" cho mốc {years[0]}" if len(years) == 1 else ""
            return finish("no_evidence", f"Kho tri thức hiện chưa có nguồn đủ phù hợp{scope}. Bạn có thể thử ghi rõ ngành, năm hoặc tên thủ tục, hoặc mở Kho nguồn để đến kênh chính thức của HaUI.")

        evidence = [
            {"title": hit.record.title, "content": hit.record.content, "year": hit.record.year}
            for hit in found
        ]
        for index, hit in enumerate(found, 1):
            record = hit.record
            result["sources"].append({
                "id": index, "title": record.source["title"], "url": record.source["url"],
                "record_id": record.id, "document_title": record.title,
                "excerpt": record.content, "year": record.year,
            })
        answer = self.model.synthesize(message, query, evidence) if self.model else None
        if answer:
            result["mode"] = "llm"
            add("synthesize", "Tổng hợp câu trả lời", f"{self.model.name} · Trả lời có trích dẫn")
        else:
            answer = "\n\n".join(f"{record['content']} [{index}]" for index, record in enumerate(evidence, 1))
            detail = "Dùng trực tiếp dữ kiện từ nguồn đã chọn."
            if self.model:
                detail += " Chuyển sang chế độ trích xuất vì phản hồi mô hình không đạt kiểm tra hoặc dịch vụ không khả dụng."
            add("synthesize", "Tổng hợp câu trả lời", detail)
        if missing:
            answer += f"\n\nMình chưa có nguồn đủ rõ cho phần {', '.join(missing)}."
        return finish("answered", answer, f"Đính kèm {len(evidence)} trích dẫn để đối chiếu.")
