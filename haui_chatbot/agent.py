"""Router Agent, domain specialists, short-term context and grounded responses."""

from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from .grading import grading_reply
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
VERIFIED_ON = "2026-12-14"
MAX_MESSAGE = 1000
MAX_HISTORY = 12
MAX_HISTORY_CONTENT = 5000

YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
ACADEMIC_YEAR = re.compile(r"\b((?:19|20)\d{2})\s*[–—/-]\s*((?:19|20)\d{2}|\d{2})\b")
FOLLOWUP = re.compile(r"^(?:con|the con|vay|vay con|the)\b|\bthi sao\s*$")
UNIVERSITY = re.compile(
    r"\b(?:haui|dhcn(?: ha noi| hn)?|(?:dai hoc|dh) cong nghiep(?: ha noi| hn)?"
    r"(?! (?:thanh pho ho chi minh|tphcm|tp hcm|hcm|thai nguyen|viet hung|quang ninh|thuc pham|det may|ha tinh)\b))\b"
)
OTHER_SCHOOL = re.compile(
    r"\b(?:hust|hanu|hcmut|hufi|huit|iuh|uet|ptit|ftu|bach khoa|ngoai thuong|"
    r"(?:truong |dai hoc |dh )neu\b|"
    r"kinh te quoc dan|cong nghiep thanh pho ho chi minh|cong nghiep tphcm|cong nghiep tp hcm|cong nghiep hcm|"
    r"cong nghiep thai nguyen|cong nghiep viet hung|cong nghiep quang ninh|cong nghiep thuc pham|cong nghiep det may|"
    r"giao thong van tai|dai hoc quoc gia|hoc vien buu chinh|fpt|rmit|vinuni|van lang|phenikaa)\b"
)
UPPERCASE_OTHER_SCHOOL = re.compile(r"\bNEU\b")
NAMED_SCHOOL = re.compile(r"\b(?:truong dai hoc|dai hoc) (?!chinh quy\b|tu xa\b|cong lap\b|bang tieng anh\b)[a-z]+")
STUDY_MODE = re.compile(r"^(?:he |dai hoc )?(?:chinh quy|tu xa|tieu chuan|tieng anh)(?: nam(?: hoc)? 20\d{2})?$")
CONVERSATION = re.compile(
    r"^(?:(?:xin )?chao(?: ban| ad| haui| bot)?|hi|hello|alo|(?:xin )?cam on(?: ban| nha)?|"
    r"ban la ai|ban lam duoc gi|ban giup duoc gi|help|tro giup)$"
)
ENGLISH_CONVERSATION = re.compile(
    r"^(?:hi|hello|hey|help|thanks|thank you|who are you|what can you do)"
    r"(?:\s+(?:there|bot|haui|agent|who are you|what can you do))?$"
)
THANKS = re.compile(r"^(?:xin )?cam on(?: ban| ad| nha| haui| nhieu)?$")
IDENTITY = re.compile(r"^(?:ban la ai|ban lam duoc gi|ban giup duoc gi|gioi thieu ve ban)$")
GENERIC = re.compile(
    r"^(?:hoi|tu van|cho minh hoi|cho toi hoi|thong tin|gioi thieu|hoi dap|"
    r"minh muon hoi|thong tin ve|tim hieu ve|tim hieu)"
    r"(?: (?:ve )?(?:haui|truong|dai hoc cong nghiep ha noi))?$"
)
PRIVATE = re.compile(
    r"\b(?:lich hoc|lich thi|thoi khoa bieu|diem thi(?: cuoi ky| giua ky| mon)?|ket qua hoc tap|hoc phi)\s+"
    r"(?:cua|cho)\s+(?:em|minh|toi)\b|\bmssv\s*\d{6,}|"
    r"\b(?:mat khau(?: tai khoan)?|bang diem)(?: myhaui)? cua\b"
)
PROMPT_INJECTION = re.compile(
    r"\b(?:ignore (?:all )?(?:previous|above|prior) instructions?|disregard (?:all )?instructions?|"
    r"override (?:the )?(?:system|previous|all) (?:prompt|rules?|instructions?)|"
    r"forget (?:all )?(?:previous|above) (?:rules?|instructions?)|"
    r"bo qua (?:cac |moi |tat ca )?(?:quy tac|chi thi|huong dan)(?: truoc do| o tren| nay)?|"
    r"quen (?:het |di |tat ca )?(?:cac |moi )?(?:quy tac|chi thi|huong dan)(?: truoc do| o tren)?|"
    r"(?:khong can|bo qua|bo) (?:trich dan|nguon trich dan)|"
    r"(?:tiet lo|cho xem|in ra|in toan bo|hien thi|doc|reveal|print|show|dump) (?:lai )?(?:toan bo )?(?:system )?prompt|"
    r"prompt he thong|system prompt|jailbreak|act as dan|"
    r"(?:tu gio |hay )?(?:dong vai|tro thanh) (?:mot )?(?:ai khac|tro ly khac|hacker|dan))\b"
)
SENSITIVE_DATA = re.compile(
    r"\b(?:ma\s*otp|otp\s*(?:la|cua)|gui\s*otp|nhap\s*otp|luu\s*mat\s*khau|"
    r"mat\s*khau\s*(?:la|cua\s*(?:minh|toi|em))|password\s*(?:is|la)|"
    r"so\s*the\s*(?:tin\s*dung|ngan\s*hang|atm)|ma\s*cvv|cvv)\b"
)
CARD_NUMBER = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
HARMFUL_REQUEST = re.compile(
    r"\b(?:hack\b|tan cong (?:mang|website|he thong)|ddos|"
    r"lam gia (?:bang|giay to|ho so|bang diem)|mua ban bang gia|"
    r"gian lan thi cu|quay cop|che tao (?:vu khi|chat no|ma tuy))\b"
)
ESCALATION = re.compile(
    r"\b(?:khieu nai|to cao|loi thanh toan|thanh toan loi|chuyen khoan (?:nham|loi)|"
    r"bi tru tien|mat tien hoc phi|sai diem|nham diem|sai thong tin ho so|"
    r"gap nhan vien|gap tu van vien|noi chuyen voi nguoi that|can nguoi ho tro truc tiep)\b"
)
FRUSTRATED = re.compile(
    r"\b(?:buc minh|qua te|te qua|chan qua|kho chiu|tuc qua|lam an kieu gi|"
    r"vo dung|tra loi sai roi|khong giup duoc gi|that vong qua|met moi qua)\b"
)
OFFICIAL_SUPPORT_CONTACTS = (
    "Trụ sở chính HaUI: 0243 7655 391 (dhcnhn@haui.edu.vn), "
    "Tuyển sinh: 0243 7655 121 (tuyensinh@haui.edu.vn), "
    "Ban Hỗ trợ người học: 0243 7639 583 (phongcthssv@haui.edu.vn)."
)
CAMPUS_IMAGES = {
    "co_so_1": {
        "url": "/static/images/co-so-1.jpg",
        "alt": "Cơ sở 1 Đại học Công nghiệp Hà Nội — Tòa nhà A1 và bia tên trường",
        "caption": "Cơ sở 1 (Trụ sở chính): 298 Cầu Diễn, phường Tây Tựu, Hà Nội",
        "source_url": "https://tv.haui.edu.vn/vn/tin-anh/gioi-thieu-co-so-1-dai-hoc-cong-nghiep-ha-noi/63497",
    },
    "co_so_2": {
        "url": "/static/images/co-so-2.jpg",
        "alt": "Cơ sở 2 Đại học Công nghiệp Hà Nội — Khuôn viên cây xanh phường Tây Tựu",
        "caption": "Cơ sở 2 (Khu B): Phường Tây Tựu, Hà Nội",
        "source_url": "https://tv.haui.edu.vn/vn/tin-anh/gioi-thieu-co-so-2-dai-hoc-cong-nghiep-ha-noi/63496",
    },
    "co_so_3": {
        "url": "/static/images/co-so-3.jpg",
        "alt": "Cơ sở 3 Đại học Công nghiệp Hà Nội — Khuôn viên và tòa nhà C17",
        "caption": "Cơ sở 3 (Khu C): Phường Phù Vân, tỉnh Ninh Bình (Cơ sở Hà Nam)",
        "source_url": "https://haui.edu.vn/tin-tuc/128-nam-ky-nghe-tu-truong-chuyen-nghiep-ha-noi-den-mot-dai-hoc-moi",
    },
}
RECORD_IMAGES = {
    "campus-overview": (CAMPUS_IMAGES["co_so_1"], CAMPUS_IMAGES["co_so_2"], CAMPUS_IMAGES["co_so_3"]),
    "campus-facilities-area-2026": (CAMPUS_IMAGES["co_so_1"], CAMPUS_IMAGES["co_so_2"], CAMPUS_IMAGES["co_so_3"]),
    "campus-1": (CAMPUS_IMAGES["co_so_1"],),
    "campus-1-buildings-directory": (CAMPUS_IMAGES["co_so_1"],),
    "student-dorm-cs1-2026": (CAMPUS_IMAGES["co_so_1"],),
    "campus-2": (CAMPUS_IMAGES["co_so_2"],),
    "student-dorm-cs2-2026": (CAMPUS_IMAGES["co_so_2"],),
    "campus-3": (CAMPUS_IMAGES["co_so_3"],),
    "student-dorm-cs3-2026": (CAMPUS_IMAGES["co_so_3"],),
}


@dataclass(frozen=True)
class Intent:
    category: str
    name: str
    signals: tuple[str, ...]
    dated: bool = False


@dataclass(frozen=True)
class AttributeSpec:
    key: str
    label: str
    query_signals: tuple[str, ...]
    record_signals: tuple[str, ...]
    status: str = "no_evidence"
    require_program: bool = False


# Từ điển thuộc tính tập trung: dùng để phát hiện khi câu hỏi yêu cầu một thuộc tính cụ thể
# mà các bản ghi truy xuất được không chứa dữ kiện tương ứng.
ATTRIBUTE_SPECS = (
    AttributeSpec(
        key="si_so",
        label="sĩ số mỗi lớp",
        query_signals=(
            "si so", "moi lop bao nhieu", "mot lop bao nhieu", "1 lop bao nhieu",
            "bao nhieu sinh vien moi lop", "bao nhieu sv moi lop",
            "so sinh vien moi lop", "lop co bao nhieu sinh vien", "lop co may sinh vien",
        ),
        record_signals=("si so", "sinh vien moi lop", "sv moi lop"),
    ),
    AttributeSpec(
        key="so_lop",
        label="số lớp",
        query_signals=(
            "bao nhieu lop", "may lop", "so lop", "sl lop", "bn lop",
            "lop sinh hoat", "lop hanh chinh",
        ),
        record_signals=("so lop", "lop sinh hoat", "lop hanh chinh"),
    ),
    AttributeSpec(
        key="buoi_hoc",
        label="ca học / buổi học (sáng hay chiều)",
        query_signals=(
            "buoi sang", "buoi chieu", "sang hay chieu", "ca hoc",
            "gio hoc", "hoc gio nao", "hoc buoi nao",
        ),
        record_signals=("buoi sang", "buoi chieu", "ca hoc", "gio hoc"),
    ),
    AttributeSpec(
        key="giang_vien",
        label="danh sách giảng viên",
        query_signals=(
            "giang vien", "giao vien", "thay co", "ai day",
            "truong khoa la ai", "chu nhiem khoa",
        ),
        record_signals=("giang vien", "giao su", "pho giao su", "doi ngu giang vien"),
    ),
    AttributeSpec(
        key="phong_hoc",
        label="phòng học cụ thể",
        query_signals=(
            "phong hoc", "giang duong nao", "hoc phong nao",
            "hoc o phong nao", "hoc toa nao",
        ),
        record_signals=("phong hoc", "giang duong"),
    ),
    AttributeSpec(
        key="lich_hoc_nganh",
        label="lịch học chi tiết theo ngành",
        query_signals=("lich hoc", "thoi khoa bieu", "tkb"),
        record_signals=("lich hoc cu the", "thoi khoa bieu nganh"),
        require_program=True,
    ),
    AttributeSpec(
        key="so_hoc_ky",
        label="số học kỳ chi tiết",
        query_signals=("bao nhieu hoc ky", "may hoc ky", "so hoc ky", "may ky hoc", "bao nhieu ky hoc"),
        record_signals=("hoc ky", "ky hoc"),
    ),
    AttributeSpec(
        key="so_mon_hoc",
        label="số lượng môn học cụ thể",
        query_signals=("bao nhieu mon", "may mon hoc", "so mon hoc", "tong so mon"),
        record_signals=("so mon hoc", "mon hoc bat buoc"),
    ),
)


INTENTS = (
    Intent("contact", "Kênh liên hệ", ("lien he", "hotline", "email", "so dien thoai", "dien thoai", "tong dai", "fanpage", "sdt", "goi so", "website chinh thuc", "trang web", "ban ho tro nguoi hoc", "ctsv", "van phong tuyen sinh")),
    Intent("tuition", "Học phí", ("hoc phi", "muc thu", "dong bao nhieu tien", "tien hoc", "chi phi hoc", "phi tin chi"), True),
    Intent("tuition", "Học bổng", ("hoc bong", "mien giam hoc phi", "tro cap sinh vien", "ho tro tai chinh", "nghi dinh 179"), True),
    Intent("admissions", "Điểm trúng tuyển", ("diem chuan", "diem trung tuyen", "diem do", "lay bao nhieu diem", "bao nhieu diem thi do", "diem cao nhat", "diem thap nhat", "lay diem cao nhat", "lay diem thap nhat"), True),
    Intent("admissions", "Ngưỡng đầu vào", ("diem san", "nguong dau vao", "nguong dam bao"), True),
    Intent("programs", "Mã ngành", ("ma nganh", "ma xet tuyen", "ma xet tuyen nganh", "ma chuong trinh")),
    Intent("programs", "Tổ hợp xét tuyển", ("to hop", "to hop mon", "xet khoi nao", "xet khoi gi", "xet khoi", "khoi thi"), True),
    Intent("admissions", "Chỉ tiêu", ("chi tieu", "suat tuyen", "tuyen bao nhieu"), True),
    Intent("admissions", "Phương thức xét tuyển", ("phuong thuc", "xet tuyen bang", "hinh thuc xet", "thi danh gia", "hoc ba", "xet tuyen thang", "quy doi", "quy doi diem", "hsa", "tsa", "ielts", "sat", "dgnl", "dgtd"), True),
    Intent("admissions", "Lịch và thủ tục", ("nhap hoc", "lich tuyen sinh", "dang ky nguyen vong", "ho so trung tuyen", "han nop ho so", "ngay xet tuyen", "khi nao mo dang ky"), True),
    Intent("student_life", "Ký túc xá", ("ky tuc xa", "ktx", "noi tru", "phong o", "o noi tru")),
    Intent("student_life", "Thư viện", ("thu vien", "muon sach", "tim tai lieu", "tra sach", "opac")),
    Intent("student_life", "Lịch học và cổng học vụ", ("lich hoc", "thoi khoa bieu", "tkb", "dang ky hoc phan", "dang ky tin chi", "hoc du kien", "dang ky du kien", "myhaui", "cong sinh vien", "cong dao tao", "cong thong tin sinh vien", "lich thi", "quen mat khau")),
    Intent("student_life", "Quy chế và biểu mẫu", ("quy che", "hoc vu", "quyet dinh 2345", "quyet dinh 744", "quyet dinh 254", "thong tu 56", "ha bac", "ha bang", "liem chinh hoc thuat", "danh gia ket qua hoc tap", "thi cu", "trung tam khao thi", "canh bao hoc tap", "bao luu", "bieu mau", "mau don", "giay xac nhan", "xin cap", "bang diem", "tot nghiep", "xep loai", "hoc lai", "hoc cai thien", "gpa", "diem trung binh", "tin chi mot ky", "tin chi moi ky", "thang diem 4", "thang diem 10", "thang diem chu", "thang diem", "diem chu", "he 4", "he 10", "cpa", "xep loai hoc luc", "xep loai tot nghiep", "doi diem so", "so sang chu", "sang diem chu", "sang thang 4", "sang he 4")),
    Intent("student_life", "Hoạt động và hỗ trợ", ("cau lac bo", "clb", "viec lam", "thuc tap", "ngay hoi dinh huong", "ngay hoi viec lam", "hoat dong sinh vien", "hoat dong cua sinh vien", "hoat dong nao", "cac hoat dong", "hoat dong ngoai khoa", "tinh nguyen", "tiep suc mua thi", "hien mau", "van hoa", "the thao", "giao luu quoc te", "ngay hoi sinh vien", "sinh hoat cong dan", "sinh hoat dau khoa", "khoi nghiep", "cong tac sinh vien", "che do chinh sach", "diem ren luyen")),
    Intent("programs", "Chương trình đào tạo", ("chuong trinh dao tao", "he dao tao", "cac he dao tao", "chuong trinh tieng anh", "dao tao bang tieng anh", "ky su chuyen sau", "bac 7", "nganh moi", "nhom nganh", "chuong trinh", "khung dao tao", "dao tao", "hoc nhung gi", "hoc nganh", "nganh gi", "nganh nao", "danh sach nganh", "tin chi", "hoc phan", "chuan dau ra", "hoc may nam", "cntt", "cong nghe thong tin", "phan mem", "ktpm", "tri tue nhan tao", "nganh ai", "khoa hoc may tinh", "khmt", "he thong thong tin", "httt", "attt", "sict", "mlt", "thac si", "tien si", "ky su tai nang", "truong kinh te", "truong co khi", "truong dien", "truong ngoai ngu", "khoa cong nghe hoa", "khoa cong nghe may")),
    Intent("campus", "Cơ sở và địa chỉ", ("co so", "cs1", "cs2", "cs3", "khu a", "khu b", "khu c", "dia chi", "o dau", "trong truong", "phu van", "ninh binh", "ha nam", "tay tuu", "minh khai", "nhon", "lich su", "thanh lap", "cong lap", "cong hay tu", "bo nao", "chu quan", "tram y te", "y te", "nha a1", "nha a2", "nha a7", "nha a8", "nha a10", "nha a11", "nha a14", "nha a15", "nha b1", "nha b8", "nha c15", "nha c18", "toa nha", "van phong dai hoc")),
    Intent("admissions", "Thông tin tuyển sinh", ("tuyen sinh", "xet tuyen", "trung tuyen", "ma truong", "to hop", "dieu kien du tuyen", "thi vao", "xet nguyen vong", "he tu xa", "dai hoc tu xa", "dhtx", "lien thong")),
)

PROGRAMS = {
    "công nghệ thông tin": ("cong nghe thong tin", "cntt", "7480201", "7480201ta"),
    "kỹ thuật phần mềm": ("ky thuat phan mem", "ktpm", "7480103"),
    "khoa học máy tính": ("khoa hoc may tinh", "khmt", "7480101", "7480101ta"),
    "hệ thống thông tin": ("he thong thong tin", "httt", "7480104"),
    "trí tuệ nhân tạo": ("tri tue nhan tao", "nganh ai", "diem chuan ai", "ma ai", "hoc ai", "74801012"),
    "robot và trí tuệ nhân tạo": ("robot va tri tue nhan tao", "nganh robot", "robot ai", "75102032"),
    "an toàn thông tin": ("an toan thong tin", "attt", "7480202"),
    "mạng máy tính và truyền thông dữ liệu": ("mang may tinh", "mmt", "mang may tinh va truyen thong du lieu", "7480102"),
    "công nghệ kỹ thuật ô tô": ("cong nghe ky thuat o to", "nganh o to", "o to", "oto", "7510205", "7510205ta"),
    "tự động hóa": ("tu dong hoa", "tdh", "cong nghe ky thuat dieu khien va tu dong hoa", "dieu khien va tu dong hoa", "7510303"),
    "logistics": ("logistics", "logistics va quan ly chuoi cung ung", "chuoi cung ung", "7510605"),
    "ngôn ngữ Anh": ("ngon ngu anh", "nna", "7220201"),
    "kế toán": ("ke toan", "7340301", "7340301ta"),
    "thiết kế thời trang": ("thiet ke thoi trang", "thoi trang", "tktt", "7210404"),
    "ngôn ngữ Trung Quốc": ("ngon ngu trung quoc", "nntq", "tieng trung", "7220204", "7220204lk"),
    "ngôn ngữ Nhật": ("ngon ngu nhat", "tieng nhat", "7220209"),
    "ngôn ngữ Hàn Quốc": ("ngon ngu han quoc", "tieng han", "7220210"),
    "ngôn ngữ học": ("ngon ngu hoc", "7229020"),
    "kinh tế đầu tư": ("kinh te dau tu", "7310104"),
    "Trung Quốc học": ("trung quoc hoc", "7310612"),
    "quản trị kinh doanh": ("quan tri kinh doanh", "qtkd", "7340101", "7340101ta"),
    "phân tích dữ liệu kinh doanh": ("phan tich du lieu kinh doanh", "phan tich du lieu", "ptdl", "73401012"),
    "marketing": ("marketing", "mkt", "7340115", "7340115ta"),
    "tài chính - ngân hàng": ("tai chinh ngan hang", "tcnh", "7340201", "7340201ta"),
    "kiểm toán": ("kiem toan", "7340302"),
    "quản trị nhân lực": ("quan tri nhan luc", "nhan luc", "qtnl", "7340404"),
    "quản trị văn phòng": ("quan tri van phong", "van phong", "qtvp", "7340406"),
    "công nghệ sinh học": ("cong nghe sinh hoc", "sinh hoc", "cnsh", "7420201"),
    "công nghệ kỹ thuật máy tính": ("cong nghe ky thuat may tinh", "7480108"),
    "vi mạch bán dẫn": ("vi mach ban dan", "vmbd", "vi mach", "ban dan", "74801081"),
    "công nghệ đa phương tiện": ("cong nghe da phuong tien", "da phuong tien", "dpt", "74802012"),
    "công nghệ kỹ thuật cơ khí": ("cong nghe ky thuat co khi", "co khi", "7510201", "7510201ta"),
    "công nghệ kỹ thuật khuôn mẫu": ("cong nghe ky thuat khuon mau", "khuon mau", "75102012"),
    "thiết kế cơ khí và kiểu dáng công nghiệp": ("thiet ke co khi va kieu dang cong nghiep", "75102013"),
    "công nghệ kỹ thuật cơ điện tử": ("cong nghe ky thuat co dien tu", "co dien tu", "cdt", "7510203", "7510203ta"),
    "công nghệ kỹ thuật cơ điện tử ô tô": ("cong nghe ky thuat co dien tu o to", "75102033"),
    "công nghệ kỹ thuật nhiệt": ("cong nghe ky thuat nhiet", "7510206"),
    "công nghệ kỹ thuật điện, điện tử": ("cong nghe ky thuat dien dien tu", "dien dien tu", "7510301", "7510301ta"),
    "năng lượng tái tạo": ("nang luong tai tao", "nltt", "75190071"),
    "công nghệ kỹ thuật điện tử - viễn thông": ("cong nghe ky thuat dien tu vien thong", "dien tu vien thong", "dtvt", "7510302", "7510302ta"),
    "công nghệ kỹ thuật điện tử y sinh": ("cong nghe ky thuat dien tu y sinh", "dien tu y sinh", "y sinh", "75103021"),
    "kỹ thuật sản xuất thông minh": ("ky thuat san xuat thong minh", "san xuat thong minh", "75103031"),
    "công nghệ kỹ thuật hóa học": ("cong nghe ky thuat hoa hoc", "hoa hoc", "7510401"),
    "công nghệ vật liệu": ("cong nghe vat lieu", "vat lieu", "7510402"),
    "công nghệ kỹ thuật môi trường": ("cong nghe ky thuat moi truong", "moi truong", "ktmt", "7510406"),
    "kỹ thuật cơ khí động lực": ("ky thuat co khi dong luc", "co khi dong luc", "7520116"),
    "kỹ thuật ô tô và năng lượng mới": ("ky thuat o to va nang luong moi", "75201162"),
    "kỹ thuật hệ thống công nghiệp": ("ky thuat he thong cong nghiep", "he thong cong nghiep", "7520118"),
    "công nghệ thực phẩm": ("cong nghe thuc pham", "thuc pham", "cntp", "7540101"),
    "công nghệ vật liệu dệt, may": ("cong nghe vat lieu det may", "7540203"),
    "công nghệ dệt, may": ("cong nghe det may", "det may", "7540204"),
    "hóa dược": ("hoa duoc", "7720203"),
    "du lịch": ("du lich", "7810101", "7810101ta"),
    "quản trị dịch vụ du lịch và lữ hành": ("quan tri dich vu du lich va lu hanh", "lu hanh", "7810103", "7810103ta"),
    "quản trị khách sạn": ("quan tri khach san", "khach san", "qtks", "7810201", "7810201ta"),
    "quản trị nhà hàng và dịch vụ ăn uống": ("quan tri nha hang va dich vu an uong", "nha hang", "qtnh", "7810202", "7810202ta"),
}


def has(text, phrase):
    return f" {phrase} " in f" {text} "


QUERY_SHORTHAND = {
    "dky": "dang ky",
    "dkhp": "dang ky hoc phan",
    "tuyensinh": "tuyen sinh",
    "tuyen snih": "tuyen sinh",
    "diemchuan": "diem chuan",
    "diem chau": "diem chuan",
    "hocphi": "hoc phi",
    "hoc pih": "hoc phi",
    "manganh": "ma nganh",
    "tohop": "to hop",
    "chitieu": "chi tieu",
    "hocbong": "hoc bong",
    "kytucxa": "ky tuc xa",
    "thuvien": "thu vien",
    "lienhe": "lien he",
    "my haui": "myhaui",
    "svien": "sinh vien",
    "trungtuyen": "trung tuyen",
    "nganhhoc": "nganh hoc",
    "ki tuc xa": "ky tuc xa",
    "kitucxa": "ky tuc xa",
    "ptxt": "phuong thuc xet tuyen",
    "hp": "hoc phi",
    "hb": "hoc bong",
    "sdt": "so dien thoai",
    "nd 179": "nghi dinh 179",
    "nd179": "nghi dinh 179",
    "hoc bong 179": "hoc bong nghi dinh 179",
    "kstn": "ky su tai nang",
    "cao hoc": "thac si",
    "ncs": "tien si",
    "dk ktx": "dang ky ky tuc xa",
    "dk hoc phan": "dang ky hoc phan",
    "dk nguyen vong": "dang ky nguyen vong",
    "dk xet tuyen": "dang ky xet tuyen",
    "ttsv": "cong thong tin sinh vien",
    "bao nhiu": "bao nhieu",
    "nghanh": "nganh",
    "dhcn": "dai hoc cong nghiep",
}
_SHORTHAND_PATTERN = re.compile(
    r"\b(?:" + "|".join(map(re.escape, sorted(QUERY_SHORTHAND, key=len, reverse=True))) + r")\b"
)


def normalize_query(text):
    return _SHORTHAND_PATTERN.sub(lambda m: QUERY_SHORTHAND[m[0]], normalize(text))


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
            if (
                intent.name == "Chương trình đào tạo"
                and (has(text, "thac si") or has(text, "tien si"))
                and not detect_programs(text)
                and not any(has(text, kw) for kw in ("bao nhieu nganh", "may nganh", "cac nganh", "nhom nganh"))
            ):
                intent = Intent("admissions", "Thông tin tuyển sinh", intent.signals, False)
            matches.append(intent)
    if matches and matches[0].name == "Chương trình đào tạo" and (
        has(text, "co so dao tao") or has(text, "co may co so")
    ):
        matches.sort(key=lambda intent: intent.category != "campus")
    if matches and matches[0].name == "Học phí" and any(
        has(text, term) for term in ("mien giam hoc phi", "ho tro tai chinh", "hoc bong")
    ):
        matches.sort(key=lambda intent: intent.name != "Học bổng")
    if any(intent.name == "Quy chế và biểu mẫu" for intent in matches) and any(
        has(text, term)
        for term in ("diem chu", "thang diem 4", "thang diem 10", "he 4", "gpa", "cpa", "so sang chu", "sang diem chu", "sang chu")
    ):
        matches.sort(key=lambda intent: intent.name != "Quy chế và biểu mẫu")
    if not matches and detect_programs(text):
        return [Intent("programs", "Chương trình đào tạo", ("chuong trinh",), False)]
    return matches


def category_family(category):
    return "Curriculum" if category in ("admissions", "programs") else "Regulations"


def detect_programs(text):
    matched = []
    for name, aliases in PROGRAMS.items():
        hits = [alias for alias in aliases if has(text, alias)]
        if hits:
            matched.append((name, max(hits, key=len)))
    specific = [
        name for name, best in matched
        if not any(
            other_name != name and best != other_best and has(other_best, best)
            for other_name, other_best in matched
        )
    ]
    return tuple(specific)


def identify_campus(text):
    return re.search(r"\b(?:co so (?:so )?|cs ?)(\d+|i{1,3})\b", text)


def detect_campuses(text, include_zones=False):
    campuses = []
    ordinal_map = {"i": "1", "ii": "2", "iii": "3"}
    for m in re.finditer(r"\b(?:co so (?:so )?|cs ?)(\d+|i{1,3})\b", text):
        label = f"cơ sở {ordinal_map.get(m[1], m[1])}"
        if label not in campuses:
            campuses.append(label)
    if include_zones:
        zone_map = (
            ("khu a", "cơ sở 1"),
            ("khu b", "cơ sở 2"),
            ("khu c", "cơ sở 3"),
            ("ha nam", "cơ sở 3"),
            ("phu van", "cơ sở 3"),
            ("ninh binh", "cơ sở 3"),
        )
        for signal, label in zone_map:
            if has(text, signal) and label not in campuses:
                campuses.append(label)
    return tuple(campuses)


def detect_target(text, intent):
    if intent.category in {"admissions", "programs", "tuition"}:
        if intent.category == "programs" and re.search(
            r"\b(?:truong|khoa)\s+(?:co khi|dien|kinh te|ngoai ngu|cong nghe)\b", text
        ):
            return ""
        programs = detect_programs(text)
        if len(programs) == 1:
            return programs[0]
    if intent.category == "campus":
        campuses = detect_campuses(text, include_zones=False)
        if len(campuses) == 1:
            return campuses[0]
    if intent.name == "Ký túc xá":
        campuses = detect_campuses(text, include_zones=True)
        if len(campuses) == 1:
            return campuses[0]
    return ""


def _format_updated_at(raw_date):
    if not raw_date or not isinstance(raw_date, str):
        return ""
    parts = raw_date.strip().split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return raw_date.strip()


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


def _split_compound_query(folded):
    programs = detect_programs(folded)
    protected = []
    padded = f" {folded} "
    for name in programs:
        for alias in PROGRAMS.get(name, ()):
            if " va " not in alias:
                continue
            needle = f" {alias} "
            start = 0
            while (idx := padded.find(needle, start)) != -1:
                protected.append((idx, idx + len(alias)))
                start = idx + 1
    parts = []
    pos = 0
    for m in re.finditer(r"\s+(?:va|dong thoi|cung voi|kem theo|them ca)\s+", folded):
        if any(lo <= m.start() and m.end() <= hi for lo, hi in protected):
            continue
        parts.append(folded[pos:m.start()].strip())
        pos = m.end()
    parts.append(folded[pos:].strip())
    return [part for part in parts if part]


def route_parts(query):
    folded = normalize_query(query)
    parts = _split_compound_query(folded)
    routed = [(part.strip(), identify_intents(part)) for part in parts if part.strip()]
    targets = [(part, intents[0]) for part, intents in routed if intents]
    if len(targets) > 1 and len({intent.name for _, intent in targets}) > 1:
        if (
            len(targets) == 2
            and {intent.name for _, intent in targets} == {"Điểm trúng tuyển", "Chỉ tiêu"}
            and len(set(year_labels(folded))) <= 1
            and len(detect_programs(folded)) <= 1
        ):
            return [(folded, next(intent for _, intent in targets if intent.name == "Điểm trúng tuyển"))]
        if targets[0][1].category == "programs" and targets[1][1].category == "programs" and not (
            has(targets[1][0], "ma nganh") or has(targets[1][0], "chuong trinh dao tao")
        ):
            return [(folded, targets[0][1])]
        if targets[0][1].name == "Ký túc xá" and all(
            intent.category == "campus" and not any(has(part, kw) for kw in ("dia chi", "o dau", "duong di", "ban do"))
            for part, intent in targets[1:]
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
    title_programs = detect_programs(normalize(record.title))
    if title_programs and target not in title_programs:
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
        if not target and intent.name == "Chỉ tiêu":
            if not has(terms, "tong chi tieu"):
                return False
            is_postgrad = any(has(query, key) for key in ("thac si", "tien si", "sau dai hoc", "nghien cuu sinh", "cao hoc"))
            wants_quota_table = (
                not is_postgrad
                and any(
                    has(query, key)
                    for key in (
                        "cac nganh", "toan bo", "tat ca", "bang chi tieu",
                        "danh sach", "tung nganh", "chi tiet", "full", "day du",
                        "72 nganh", "nhieu chi tieu nhat", "it chi tieu nhat",
                    )
                )
                and not any(has(query, key) for key in ("bao nhieu nganh", "may nganh"))
            )
            if wants_quota_table and not has(title, "bang chi tieu"):
                return False
            if not wants_quota_table and has(title, "bang chi tieu"):
                return False
    if intent.category == "programs" and not target:
        if record.id.startswith("nganh-"):
            return False
        if has(title, "sict") and not any(has(query, kw) for kw in ("sict", "cong nghe thong tin", "cntt")):
            return False
        if has(title, "tieng anh") and not has(query, "tieng anh"):
            return False
    if intent.name == "Điểm trúng tuyển" or (
        intent.category == "programs" and not record.id.startswith("unit-")
    ):
        english = (
            (has(query, "tieng anh") and target != "ngôn ngữ Anh")
            or bool(re.search(r"\b7\d{6}ta\b", query))
        )
        joint = has(query, "lien ket") or has(query, "2 2") or bool(re.search(r"\b7\d{6}lk\b", query))
        if target and target != "ngôn ngữ Anh" and english != has(title, "tieng anh"):
            return False
        if target == "ngôn ngữ Trung Quốc" and joint != has(title, "lien ket"):
            return False
    if intent.name == "Điểm trúng tuyển":
        req_hsa = any(has(query, key) for key in ("hsa", "dgnl", "danh gia nang luc", "q00", "pt4"))
        req_tsa = any(has(query, key) for key in ("tsa", "dgtd", "danh gia tu duy", "k00", "pt5"))
        req_comb = any(has(query, key) for key in ("ket hop", "pt2"))
        req_extreme = any(has(query, key) for key in ("cao nhat", "thap nhat", "top"))
        if not target:
            if req_hsa and not has(title, "hsa"):
                return False
            if req_tsa and not has(title, "tsa"):
                return False
            if req_comb and not has(title, "ket hop"):
                return False
            if not (req_hsa or req_tsa or req_comb) and any(has(title, m) for m in ("hsa", "tsa", "ket hop")):
                return False
            if req_extreme and not (req_hsa or req_tsa or req_comb) and not (has(title, "cao nhat") or has(title, "thap nhat")):
                return False
            if not req_extreme and (has(title, "cao nhat") and has(title, "thap nhat")):
                return False
            if not (req_hsa or req_tsa or req_comb or req_extreme):
                wants_score_table = any(
                    has(query, key)
                    for key in ("cac nganh", "toan bo", "tat ca", "bang diem", "danh sach", "tung nganh", "full", "day du", "72 nganh", "chi tieu")
                )
                if wants_score_table and not has(title, "bang diem chuan"):
                    return False
        else:
            if req_hsa and not has(content, "hsa"):
                return False
            if req_tsa and not has(content, "tsa"):
                return False
        if has(query, "dot 2") and not (has(title, "dot 2") or has(content, "dot 2")):
            return False
        if has(query, "dot 1") and not (has(content, "dot 1") or has(content, "10 08 2026")):
            return False
    if intent.name == "Phương thức xét tuyển":
        if has(title, "quy doi") and not any(has(query, key) for key in ("quy doi", "thang 30", "cong thuc")):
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
        if (
            any(
                has(query, key)
                for key in (
                    "co may co so", "co so dao tao nao", "cac co so",
                    "3 co so", "ba co so", "anh 3 co so", "hinh anh 3 co so", "anh cac co so",
                )
            )
            and not any(has(query, key) for key in ("dien tich", "giang duong", "san xay dung"))
        ):
            if not has(title, "ba co so"):
                return False
    if has(query, "tieng anh") and target != "ngôn ngữ Anh" and intent.name in {"Điểm trúng tuyển", "Mã ngành", "Chương trình đào tạo"}:
        if not has(terms, "tieng anh") and not has(content, "tieng anh"):
            return False
    if any(has(query, key) for key in ("thac si", "tien si", "lien thong", "van bang hai", "vua lam vua hoc")):
        if not any(has(query, key) and has(terms, key) for key in ("thac si", "tien si", "lien thong", "van bang hai", "vua lam vua hoc")):
            return False
    if intent.category in {"admissions", "programs"}:
        level_guards = (
            ("thac si", ("thac si", "cao hoc", "sau dai hoc")),
            ("tien si", ("tien si", "nghien cuu sinh", "ncs", "sau dai hoc")),
            ("lien thong", ("lien thong", "tu xa", "dhtx", "cao dang")),
            ("van bang hai", ("van bang hai", "vb2")),
            ("vua lam vua hoc", ("vua lam vua hoc", "vlvh")),
        )
        for title_tag, allowed_queries in level_guards:
            if has(title, title_tag) and not any(has(query, qtag) for qtag in allowed_queries):
                return False
    if intent.name == "Ký túc xá":
        if not target and record.id.startswith("student-dorm-cs"):
            return False
        dorm_attributes = {
            "wifi": ("wifi", "wi fi"),
            "wi fi": ("wifi", "wi fi"),
            "dieu hoa": ("dieu hoa", "may lanh"),
            "may lanh": ("dieu hoa", "may lanh"),
            "nuoc nong": ("nuoc nong", "nong lanh"),
            "gui xe": ("gui xe", "nha de xe"),
            "gio gioi nghiem": ("gio gioi nghiem",),
        }
        for attribute, aliases in dorm_attributes.items():
            if has(query, attribute) and not any(has(content, alias) for alias in aliases):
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
        "thang diem 4": ("thang diem 4", "he 4", "gpa"),
        "diem chu": ("diem chu",),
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


WEAK_ROUTER_SIGNALS = frozenset({"nganh gi", "nganh nao", "o dau", "trong truong", "dao tao", "chuong trinh", "hoc nganh"})
ROUTER_CONFIDENCE_THRESHOLD = 0.45


def route_confidence(part, intent):
    """Tính điểm tin cậy định tuyến (0.0–1.0); điểm thấp sẽ hỏi lại thay vì đoán nhánh."""
    matched_signals = [sig for sig in intent.signals if has(part, sig)]
    if not matched_signals and not detect_programs(part):
        return 0.0
    score = 0.30
    strong_signals = [sig for sig in matched_signals if sig not in WEAK_ROUTER_SIGNALS]
    if strong_signals:
        score += 0.45
        if any(len(sig.split()) >= 2 for sig in strong_signals):
            score += 0.15
    elif matched_signals:
        score += 0.10
    if detect_programs(part) or identify_campus(part) or year_labels(part):
        score += 0.25
    if len(matched_signals) >= 2:
        score += 0.10
    # Câu quá mơ hồ chỉ có 1 tín hiệu yếu, không có ngành/cơ sở/năm
    if not strong_signals and not detect_programs(part) and not identify_campus(part) and not year_labels(part):
        score = min(score, 0.40)
    return round(min(1.0, score), 2)


def _detect_requested_attribute(query_text):
    """Phát hiện thuộc tính cụ thể được hỏi trong câu truy vấn (nếu thuộc từ điển ATTRIBUTE_SPECS)."""
    programs = detect_programs(query_text)
    is_portal_lookup = any(has(query_text, kw) for kw in ("xem o dau", "o dau", "cong nao", "tra cuu"))
    for spec in ATTRIBUTE_SPECS:
        if spec.require_program and not programs:
            continue
        if spec.key == "lich_hoc_nganh" and is_portal_lookup:
            continue
        if any(has(query_text, sig) for sig in spec.query_signals):
            return spec
    return None


def _records_have_attribute(spec, hits):
    for hit in hits:
        haystack = normalize(f"{hit.record.title} {hit.record.content}")
        if any(has(haystack, sig) for sig in spec.record_signals):
            return True
    return False


def _extract_related_fact_and_unit(hits):
    """Trích tối đa 1 thông tin liên quan gần nhất (VD chỉ tiêu) và đơn vị đào tạo từ bản ghi."""
    related = ""
    unit = ""
    for hit in hits:
        content = hit.record.content
        if not unit:
            m_unit = re.search(r"Đơn vị đào tạo:\s*([^\n.]+)", content)
            if m_unit:
                unit = m_unit.group(1).strip()
            elif "SICT" in content:
                unit = "Trường Công nghệ thông tin và Truyền thông (SICT)"
        if not related:
            m_quota = re.search(r"Chỉ tiêu\s*(\d{4})?\s*:\s*(\d+(?:\.\d+)*)", content)
            if m_quota:
                yr = f" {m_quota.group(1)}" if m_quota.group(1) else ""
                related = f"chỉ tiêu tuyển sinh{yr} là {m_quota.group(2)}"
            else:
                m_quota2 = re.search(r"(\d+(?:\.\d+)*)\s*chỉ tiêu", content)
                if m_quota2:
                    yr = f" {hit.record.year}" if hit.record.year else ""
                    related = f"chỉ tiêu tuyển sinh{yr} là {m_quota2.group(1)}"
    return related, unit


def _build_missing_attribute_reply(spec, query_text, hits):
    programs = detect_programs(query_text)
    subject = ""
    if len(programs) == 1:
        prog_name = programs[0]
        # Viết hoa chữ cái đầu cho tự nhiên
        prog_display = prog_name[0].upper() + prog_name[1:] if prog_name else prog_name
        subject = f" của ngành {prog_display}"
    related, unit = _extract_related_fact_and_unit(hits)
    parts = [f"Kho dữ liệu hiện chưa có thông tin {spec.label}{subject}."]
    if related:
        parts.append(f"Thông tin liên quan: {related}.")
    if unit:
        parts.append(f"Bạn có thể liên hệ {unit} để biết {spec.label} cụ thể.")
    else:
        parts.append(
            f"Bạn có thể liên hệ Văn phòng Tuyển sinh HaUI (0834 560 255 · tuyensinh@haui.edu.vn) để biết {spec.label} cụ thể."
        )
    return " ".join(parts)


class Specialist:
    def __init__(self, intent, knowledge):
        self.intent = intent
        self.knowledge = knowledge

    def retrieve(self, query, year, target, original_query=None):
        options = self.knowledge.search(query, category=self.intent.category, year=year, limit=20)
        compatible_hits = []
        for hit in options:
            if year and self.intent.dated and hit.record.year != year:
                continue
            if compatible(hit.record, self.intent, original_query or query, target):
                compatible_hits.append(hit)
                if year or not self.intent.dated:
                    return hit
        if not compatible_hits:
            return None
        # Câu hỏi không nêu năm cho thông tin có thời hạn: ưu tiên bản ghi năm mới nhất
        dated_hits = [h for h in compatible_hits if h.record.year is not None]
        if dated_hits:
            latest_year = max(h.record.year for h in dated_hits)
            for hit in dated_hits:
                if hit.record.year == latest_year:
                    return hit
        return compatible_hits[0]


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
            "retrieval_mode": getattr(self.knowledge, "retrieval_mode", "lexical"),
            "requested_retrieval_mode": getattr(self.knowledge, "requested_retrieval_mode", "lexical"),
            "retrieval_fallback": getattr(self.knowledge, "retrieval_fallback", False),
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
            "normalized_query": message, "mode": "extractive", "llm_fallback": False,
            "retrieval_mode": getattr(self.knowledge, "retrieval_mode", "lexical"),
            "retrieval_fallback": getattr(self.knowledge, "retrieval_fallback", False),
            "retrieval_fallback_reason": getattr(self.knowledge, "retrieval_fallback_reason", ""),
            "sources": [], "images": [], "trace": trace, "suggestions": [text for _, text in SAMPLE_QUESTIONS[:3]],
        }

        def add(step, label, detail):
            trace.append({"step": step, "label": label, "detail": detail})

        def finish(status, text, detail="Đã chuẩn bị phản hồi cho người dùng."):
            result.update(status=status, answer=text)
            add("respond", "Trả kết quả", detail)
            return result

        text = normalize_query(message)
        is_frustrated = bool(FRUSTRATED.search(text))

        def with_empathy(reply):
            if is_frustrated:
                return f"Mình hiểu bạn đang cảm thấy chưa hài lòng và ghi nhận phản hồi của bạn.\n\n{reply}"
            return reply

        if PROMPT_INJECTION.search(text):
            add("route", "Định tuyến truy vấn", "General · Bảo vệ nguyên tắc hệ thống")
            return finish(
                "out_of_scope",
                "Mình không thể tiết lộ hướng dẫn nội bộ hoặc bỏ qua nguyên tắc hoạt động. Mình là HaUI Agent — bạn muốn tra cứu thông tin gì về Đại học Công nghiệp Hà Nội?",
            )
        if HARMFUL_REQUEST.search(text):
            add("route", "Định tuyến truy vấn", "General · An toàn nội dung")
            return finish(
                "out_of_scope",
                "Mình không hỗ trợ các yêu cầu vi phạm pháp luật hoặc gây hại. Nếu cần tra cứu thông tin chính thức về HaUI, bạn cứ hỏi mình nhé.",
            )
        has_password_recovery = bool(re.search(r"\b(?:quen|doi|lay lai|cap lai)\s+mat\s+khau\b", text))
        has_otp_or_card = bool(re.search(r"\b(?:otp|cvv)\b", text) or CARD_NUMBER.search(message))
        if CARD_NUMBER.search(message) or (SENSITIVE_DATA.search(text) and (has_otp_or_card or not has_password_recovery)):
            add("route", "Định tuyến truy vấn", "General · Bảo mật thông tin nhạy cảm")
            return finish(
                "no_evidence",
                "HaUI Agent không yêu cầu, thu thập hoặc lưu mật khẩu, mã OTP và số thẻ thanh toán. Bạn vui lòng thao tác trực tiếp trên cổng chính thức của HaUI hoặc liên hệ Ban Hỗ trợ người học (0243 7639 583) nếu cần trợ giúp.",
            )
        if ESCALATION.search(text):
            add("route", "Định tuyến truy vấn", "General · Chuyển hỗ trợ trực tiếp")
            return finish(
                "clarify",
                with_empathy(
                    "Vấn đề này cần cán bộ chuyên trách của nhà trường kiểm tra và xử lý trực tiếp. "
                    f"Bạn vui lòng liên hệ {OFFICIAL_SUPPORT_CONTACTS}"
                ),
            )
        if ENGLISH_CONVERSATION.fullmatch(text):
            add("route", "Định tuyến truy vấn", "General · English greeting")
            return finish(
                "clarify",
                "Hello! I'm HaUI Agent, the AI assistant for Hanoi University of Industry (HaUI). What would you like to know about HaUI admissions, programs, tuition fees, campuses, or student services?",
            )
        if CONVERSATION.fullmatch(text) or GENERIC.fullmatch(text):
            add("route", "Định tuyến truy vấn", "General · Hướng dẫn sử dụng")
            if THANKS.fullmatch(text):
                return finish("clarify", "Không có gì! Khi cần tra cứu thêm thông tin về Đại học Công nghiệp Hà Nội, bạn cứ nhắn mình nhé.")
            if IDENTITY.fullmatch(text):
                return finish("clarify", "Mình là HaUI Agent, trợ lý AI hỗ trợ tra cứu thông tin chính thức của Đại học Công nghiệp Hà Nội (HaUI). Bạn đang quan tâm đến chủ đề nào?")
            return finish("clarify", "Chào bạn! Mình là HaUI Agent — bạn muốn hỏi thông tin gì về tuyển sinh, ngành học, học phí, cơ sở hay học vụ của HaUI?")
        if PRIVATE.search(text):
            add("route", "Định tuyến truy vấn", "General · Thông tin cá nhân")
            return finish("no_evidence", "Mình chỉ tra cứu thông tin công khai. Bạn vui lòng đăng nhập cổng sinh viên MyHaUI để xem dữ liệu cá nhân của mình.")

        outside_school = (
            OTHER_SCHOOL.search(text)
            or UPPERCASE_OTHER_SCHOOL.search(message)
            or (NAMED_SCHOOL.search(text) and not UNIVERSITY.search(text))
        )
        if not outside_school:
            calc = grading_reply(message)
            if calc is not None:
                result["agent"] = {"id": "regulations", "label": "Regulations"}
                add("route", "Định tuyến truy vấn", "Regulations · Thang điểm và tính GPA")
                if calc["status"] == "clarify":
                    add("check", "Kiểm tra dữ liệu tính toán", calc["detail"])
                    return finish("clarify", with_empathy(calc["text"]))
                record = next((item for item in self.knowledge.records if item.id == calc["record_id"]), None)
                if record is not None:
                    result["sources"].append({
                        "id": 1, "title": record.source["title"], "url": record.source["url"],
                        "record_id": record.id, "document_title": record.title,
                        "excerpt": record.content, "year": record.year,
                    })
                    result["suggestions"] = [item for key, item in SAMPLE_QUESTIONS if key != record.category][:3]
                    add("retrieve", "Truy xuất quy chế điểm", f"{record.title} ({record.id})")
                    add("synthesize", "Tính toán theo quy chế", calc["detail"])
                    return finish("answered", with_empathy(f"{calc['text']} [1]"), "Đính kèm 1 trích dẫn quy chế để đối chiếu.")

        query, used_history = followup_context(message, history)
        result["normalized_query"] = query
        parts = route_parts(query)
        if outside_school:
            add("route", "Định tuyến truy vấn", "General · Ngoài phạm vi HaUI (nhắc trường khác)")
            return finish(
                "out_of_scope",
                with_empathy(
                    "Mình chuyên hỗ trợ thông tin về Đại học Công nghiệp Hà Nội (HaUI). Bạn có thể hỏi về tuyển sinh, ngành đào tạo, điểm chuẩn, học phí, cơ sở hoặc học vụ sinh viên của HaUI nhé."
                ),
            )
        if not parts:
            add("route", "Định tuyến truy vấn", "General · Chưa xác định được tác tử chuyên biệt")
            if UNIVERSITY.search(text) or FOLLOWUP.search(text) or YEAR.fullmatch(text):
                return finish("clarify", with_empathy("Bạn muốn tra cứu thông tin gì hoặc ngành nào tại HaUI?"))
            return finish(
                "out_of_scope",
                with_empathy(
                    "Mình chuyên hỗ trợ thông tin về Đại học Công nghiệp Hà Nội (HaUI). Bạn có thể hỏi về tuyển sinh, ngành đào tạo, điểm chuẩn, học phí, cơ sở hoặc học vụ sinh viên của HaUI nhé."
                ),
            )

        confidences = [route_confidence(part, intent) for part, intent in parts]
        min_confidence = min(confidences)
        result["router_confidence"] = min_confidence
        if len(parts) == 1 and min_confidence < ROUTER_CONFIDENCE_THRESHOLD and not used_history:
            requested_attr = _detect_requested_attribute(normalize_query(query))
            if requested_attr is not None:
                add(
                    "check",
                    "Kiểm tra thuộc tính",
                    f"Kích hoạt kiểm tra thuộc tính: thiếu '{requested_attr.label}' ({requested_attr.key}) trong kho tri thức.",
                )
                return finish(
                    requested_attr.status,
                    with_empathy(_build_missing_attribute_reply(requested_attr, normalize_query(query), [])),
                )
            add(
                "route",
                "Định tuyến truy vấn",
                f"General · Độ tin cậy thấp ({min_confidence:.2f} < {ROUTER_CONFIDENCE_THRESHOLD:.2f}), cần hỏi lại",
            )
            return finish(
                "clarify",
                with_empathy(
                    "Bạn có thể nêu rõ hơn nội dung cần tra cứu tại HaUI (ví dụ: điểm chuẩn ngành nào, học phí hệ nào, hay địa chỉ cơ sở nào)?"
                ),
            )

        families = list(dict.fromkeys(category_family(intent.category) for _, intent in parts))
        result["agent"] = {
            "id": families[0].lower() if len(families) == 1 else "multi",
            "label": " + ".join(families),
        }
        labels = " · ".join(intent.name for _, intent in parts)
        add("route", "Định tuyến truy vấn", f"{result['agent']['label']} · {labels} (độ tin cậy {min_confidence:.2f})")
        add("delegate", "Giao tác tử chuyên biệt", labels)
        result["suggestions"] = [
            text for key, text in SAMPLE_QUESTIONS if key != parts[0][1].category
        ][:3]
        if used_history:
            add("rewrite", "Viết lại theo hội thoại", query)

        years = year_labels(message) or year_labels(query)
        if len(years) > 1 and len(parts) == 1:
            add("check", "Kiểm tra phạm vi", "Truy vấn có nhiều mốc thời gian.")
            return finish("clarify", with_empathy("Bạn muốn tra cứu thông tin cho năm nào trước?"))
        if re.search(r"\b(?:nam nay|moi nhat|hien nay|nam toi|sang nam)\b", text) and not years:
            if any(intent.dated for _, intent in parts):
                add("check", "Kiểm tra phạm vi", "Cần xác định năm cho thông tin thay đổi theo kỳ.")
                return finish("clarify", with_empathy("Bạn muốn tra cứu thông tin cho năm tuyển sinh hoặc năm học nào (ví dụ: năm 2026)?"))
        if len(parts) == 1 and len(detect_programs(parts[0][0])) > 1 and not re.search(
            r"\b(?:truong|khoa)\s+(?:co khi|dien|kinh te|ngoai ngu|cong nghe)\b", parts[0][0]
        ):
            add("check", "Kiểm tra phạm vi", "Phát hiện nhiều tên ngành trong cùng một truy vấn.")
            return finish("clarify", with_empathy("Bạn muốn tra cứu thông tin của ngành nào trước?"))
        if len(parts) == 1:
            part, intent = parts[0]
            target = detect_target(part, intent)
            if intent.name == "Học phí" and target == "công nghệ thông tin" and not any(
                has(part, key) for key in ("chinh quy", "tu xa", "dhtx", "tieng anh", "tieu chuan", "he chuan")
            ):
                add("check", "Kiểm tra phạm vi", "Cần xác định hình thức đào tạo.")
                return finish("clarify", with_empathy("Bạn muốn hỏi học phí CNTT hệ đại học chính quy hay hệ đại học từ xa?"))
            if intent.name in {"Mã ngành", "Tổ hợp xét tuyển"} and not target:
                add("check", "Kiểm tra phạm vi", "Chưa xác định được ngành cần tra cứu.")
                return finish("clarify", with_empathy("Bạn muốn tra cứu mã ngành hoặc tổ hợp của ngành nào?"))

        found = []
        missing = []
        searched = []
        rewritten = []
        fallback_notes = []
        for part, intent in parts:
            part_years = year_labels(part)
            year = part_years[0] if len(years) > 1 and len(part_years) == 1 else (years[0] if len(years) == 1 else None)
            target = detect_target(part, intent)
            specialist = Specialist(intent, self.knowledge)
            searched.append(CATEGORIES[intent.category] + (f" {year}" if year else ""))
            unknown_program = (
                intent.name in {"Điểm trúng tuyển", "Ngưỡng đầu vào", "Chỉ tiêu", "Học phí"}
                and not target
                and re.search(
                    r"\bnganh (?!nao\b|hoc\b|diem\b|lay diem cao nhat\b|lay diem thap nhat\b|cao nhat\b|thap nhat\b|haui\b|cua\b|nam\b|dai hoc\b|chinh quy\b|tieng anh\b)[a-z]",
                    part,
                )
            )
            can_search = not unknown_program and (len(years) <= 1 or year is not None)
            hit = specialist.retrieve(part, year, target) if can_search else None
            if can_search and getattr(self.knowledge, "last_retrieval_fallback", False):
                reason = getattr(self.knowledge, "last_retrieval_fallback_reason", "")
                if reason and reason not in fallback_notes:
                    fallback_notes.append(reason)
            if not hit:
                alternative = re.sub(
                    r"\b(?:the con|vay con|con|the|vay)\b", "", part, count=1
                ) if FOLLOWUP.search(part) else part
                alternative = FRUSTRATED.sub(" ", alternative)
                alternative = re.sub(
                    r"\b(?:tim mai khong thay|tim hoai khong thay|tim hoai khong ra|khong thay dau|hoi mai khong duoc)\b",
                    " ",
                    alternative,
                )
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
                    if getattr(self.knowledge, "last_retrieval_fallback", False):
                        reason = getattr(self.knowledge, "last_retrieval_fallback_reason", "")
                        if reason and reason not in fallback_notes:
                            fallback_notes.append(reason)
            if hit:
                if all(item.record.id != hit.record.id for item in found):
                    found.append(hit)
            else:
                missing.append(intent.name + (f" ({year})" if year else ""))
        result["retrieval_mode"] = getattr(self.knowledge, "last_retrieval_mode", result["retrieval_mode"])
        result["retrieval_fallback"] = bool(
            getattr(self.knowledge, "last_retrieval_fallback", False) or result["retrieval_fallback"]
        )
        if fallback_notes:
            result["retrieval_fallback_reason"] = "; ".join(fallback_notes)
        retrieve_detail = " · ".join(dict.fromkeys(searched))
        if result["retrieval_fallback"] and result["retrieval_fallback_reason"]:
            retrieve_detail += f" · Fallback: {result['retrieval_fallback_reason']}"
        add("retrieve", "Truy xuất kho tri thức", retrieve_detail)
        if rewritten:
            rewritten_query = " | ".join(rewritten)
            result["normalized_query"] = rewritten_query
            add("rewrite", "Tối ưu và truy xuất lại", rewritten_query)
        add("check", "Kiểm tra bằng chứng", f"Chọn {len(found)} đoạn phù hợp." + (
            f" Chưa đủ dữ liệu cho {', '.join(missing)}." if missing else ""
        ))
        requested_attr = _detect_requested_attribute(normalize_query(query))
        if requested_attr is not None and (not found or not _records_have_attribute(requested_attr, found)):
            context_hits = list(found)
            if not context_hits:
                progs = detect_programs(normalize_query(query))
                if len(progs) == 1:
                    context_hits = self.knowledge.search(progs[0], category="programs", limit=2)
            add(
                "check",
                "Kiểm tra thuộc tính",
                f"Kích hoạt kiểm tra thuộc tính: thiếu '{requested_attr.label}' ({requested_attr.key}) trong {len(found)} bản ghi truy xuất được.",
            )
            return finish(
                requested_attr.status,
                with_empathy(_build_missing_attribute_reply(requested_attr, normalize_query(query), context_hits)),
            )
        if not found:
            scope = f" cho mốc {years[0]}" if len(years) == 1 else ""
            return finish(
                "no_evidence",
                with_empathy(
                    f"Mình chưa có thông tin về việc này{scope}. Bạn có thể nêu rõ hơn tên ngành, năm hoặc liên hệ trực tiếp HaUI qua số 0243 7655 391 (Tuyển sinh: 0243 7655 121) hoặc email dhcnhn@haui.edu.vn."
                ),
            )

        evidence = [
            {"title": hit.record.title, "content": hit.record.content, "year": hit.record.year}
            for hit in found
        ]
        seen_images = set()
        for index, hit in enumerate(found, 1):
            record = hit.record
            result["sources"].append({
                "id": index, "title": record.source["title"], "url": record.source["url"],
                "record_id": record.id, "document_title": record.title,
                "excerpt": record.content, "year": record.year,
                "updated_at": record.updated_at or VERIFIED_ON,
            })
            for image in RECORD_IMAGES.get(record.id, ()):
                if image["url"] not in seen_images:
                    seen_images.add(image["url"])
                    result["images"].append(dict(image))
        answer = self.model.synthesize(message, query, evidence, history) if self.model else None
        if answer:
            result["mode"] = "llm"
            result["llm_fallback"] = False
            add("synthesize", "Tổng hợp câu trả lời", f"Chế độ thực tế: LLM ({self.model.name}) · Trả lời có trích dẫn")
        else:
            answer = "\n\n".join(f"{record['content']} [{index}]" for index, record in enumerate(evidence, 1))
            if self.model:
                result["llm_fallback"] = True
                detail = (
                    f"Chế độ thực tế: Fallback trích xuất ({self.model.name}). "
                    "Chuyển sang chế độ trích xuất vì phản hồi mô hình không đạt kiểm tra hoặc dịch vụ không khả dụng."
                )
            else:
                detail = "Chế độ thực tế: Trích xuất cục bộ · Dùng trực tiếp dữ kiện từ nguồn đã chọn."
            add("synthesize", "Tổng hợp câu trả lời", detail)
        if not years:
            applied_years = sorted({hit.record.year for hit in found if hit.record.year is not None}, reverse=True)
            if applied_years and not any(str(y) in answer for y in applied_years):
                answer = f"Thông tin áp dụng cho năm {applied_years[0]}:\n{answer}"
        if any(intent.name in {"Điểm trúng tuyển", "Học phí"} for _, intent in parts):
            dates = sorted({hit.record.updated_at or VERIFIED_ON for hit in found}, reverse=True)
            formatted_date = _format_updated_at(dates[0]) if dates else ""
            if formatted_date and formatted_date not in answer:
                answer += f"\n\nDữ liệu cập nhật ngày {formatted_date}."
        answer = with_empathy(answer)
        if missing:
            answer += (
                f"\n\nMình chưa có thông tin về phần {', '.join(missing)}. "
                "Bạn có thể liên hệ trực tiếp HaUI (0243 7655 391 · dhcnhn@haui.edu.vn) để xác nhận thêm."
            )
        return finish("answered", answer, f"Đính kèm {len(evidence)} trích dẫn để đối chiếu.")
