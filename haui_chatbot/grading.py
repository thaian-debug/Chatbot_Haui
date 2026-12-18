"""Công cụ tra cứu thang điểm và tính GPA theo Quy chế đào tạo HaUI 2026.

Căn cứ: Điều 12 khoản 4 và Điều 13 Quy chế đào tạo trình độ đại học ban hành kèm
Quyết định số 2345/QĐ-ĐHCN ngày 10/11/2026 (bản ghi `student-gpa-2026`).
Phép tính thực hiện tất định bằng Decimal, không dùng mô hình ngôn ngữ.
"""

from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata

SOURCE_RECORD_ID = "student-gpa-2026"

# (điểm chữ, cận dưới thang 10, cận trên thang 10, điểm thang 4)
GRADES = (
    ("A", "8.50", "10.0", "4.0"),
    ("B+", "7.70", "8.49", "3.5"),
    ("B", "7.00", "7.69", "3.0"),
    ("C+", "6.20", "6.99", "2.5"),
    ("C", "5.50", "6.19", "2.0"),
    ("D+", "4.70", "5.49", "1.5"),
    ("D", "4.00", "4.69", "1.0"),
    ("F", "0.00", "3.99", "0"),
)
POINTS = {letter: Decimal(point) for letter, _, _, point in GRADES}
SPECIAL_GRADES = {
    "P": "Điểm **P** là mức **đạt không phân mức** (từ **5,00** trở lên trên thang 10), áp dụng cho học phần chỉ yêu cầu đạt và **không tính vào điểm trung bình học tập (GPA)**.",
    "I": "Điểm **I** là **điểm chưa hoàn thiện** do sinh viên được phép hoãn đánh giá kết quả học tập, **không tính vào GPA**; sau khi hoàn thiện sẽ chuyển điểm tính lần đầu vào điểm trung bình chung tích lũy.",
    "X": "Điểm **X** là **điểm chưa hoàn thiện** do chưa đủ dữ liệu, **không tính vào GPA**; sau khi hoàn thiện sẽ chuyển điểm tính lần đầu vào điểm trung bình chung tích lũy.",
    "R": "Điểm **R** là điểm học phần được **miễn học và công nhận tín chỉ**, **không tính vào GPA**.",
}
CLASSIFICATION = (
    (Decimal("3.60"), "Xuất sắc", "3,60 – 4,00"),
    (Decimal("3.20"), "Giỏi", "3,20 – 3,59"),
    (Decimal("2.50"), "Khá", "2,50 – 3,19"),
    (Decimal("2.00"), "Trung bình", "2,00 – 2,49"),
    (Decimal("1.00"), "Yếu", "1,00 – 1,99"),
    (Decimal("0"), "Kém", "dưới 1,00"),
)
CLASS_TARGETS = {"xuat sac": Decimal("3.60"), "gioi": Decimal("3.20"), "kha": Decimal("2.50"), "trung binh": Decimal("2.00")}

_LETTER = r"(?<![a-z0-9])(a|b\+|b|c\+|c|d\+|d|f)(?![a-z0-9+])"
_CREDIT = r"(?:tin\s*chi|tins|tin|tcs|tc)\b"
_NUM = r"(\d{1,2}(?:[.,]\d{1,2})?)"
_IMPROVE = re.compile(
    r"\b(?:cai thien|hoc cai thien|hoc lai|nang|sua|doi)\s*"
    r"(?:(?:mon|hoc phan)\s*)?(\d{1,2})\s*" + _CREDIT
    + r"\s*(?:(?:tu|diem)\s*)?" + _LETTER
    + r"\s*(?:len|thanh|sang|duoc|dat)\s*(?:diem\s*)?" + _LETTER
)
_COURSE = re.compile(r"(?<![a-z\d.,])(\d{1,2})\s*" + _CREDIT + r"\s*(?:mon\s*|hoc phan\s*)?(?:diem\s*|loai\s*|dat\s*)?" + _LETTER)
_COURSE_REV = re.compile(r"(?:diem\s*)?" + _LETTER + r"\s*(?:voi\s*|co\s*)?(\d{1,2})\s*" + _CREDIT)
_COURSE_NUM = re.compile(
    r"(?<![a-z\d.,])(\d{1,2})\s*" + _CREDIT + r"\s*(?:"
    r"(?:diem|dat)\s*" + _NUM + r"(?:\s*diem)?"
    r"|" + _NUM + r"\s*diem"
    r"|(\d{1,2}[.,]\d{1,2})"
    r")(?![a-z\d])"
)
_GPA = re.compile(
    r"\b(?:gpa|cpa|dtb|diem trung binh(?: chung)?(?: tich luy| hoc ky)?)\s*"
    r"(?:(?:hien tai|hien gio|hien|cua (?:em|minh|toi)|dang o|dang la|dang|o muc|muc|la|a|thi|khoang|tam|duoc|dat)\s*|[=:]\s*)*"
    r"(\d{1,2}(?:[.,]\d{1,2})?)(?![\d.,]*\d)(?!\s*" + _CREDIT + r")"
)
_REMAIN = re.compile(r"\b(?:con lai|con|sap hoc|chua hoc|hoc them)\s*(\d{1,3})\s*" + _CREDIT)
_TARGET_NUM = re.compile(r"\b(?:muon|de|can|len|dat muc tieu)\s*(?:dat|len|duoc|co|toi)?\s*(?:gpa|cpa)?\s*(?:la\s*)?(\d(?:[.,]\d{1,2})?)(?![\d.,]*\d)")
_TARGET_CLASS = re.compile(r"\b(?:muon|de|can|len)\s*(?:dat|len|duoc)?\s*(?:loai|bang|hang)?\s*(xuat sac|gioi|kha|trung binh)\b")
_CREDITS_ANY = re.compile(r"(?<![a-z\d.,])(\d{1,3})\s*" + _CREDIT)
_LETTER_Q = re.compile(
    r"(?:diem|muc|loai)?\s*" + _LETTER
    + r"\s*(?:la\s*)?(?:muc\s*)?(?:diem\s*)?(?:bao nhieu|may|tuong ung|quy doi|tu bao nhieu|nhu the nao|the nao|he 10|he 4|thang 10|thang 4)"
)
_LETTER_Q2 = re.compile(r"\bdiem\s*" + _LETTER + r".*\b(?:bao nhieu|may diem|la gi|the nao|quy doi)\b")
_SPECIAL_HEAD = re.compile(r"\bdiem(?:\s+chu)?\s+(?:p|i|x|r)(?![a-z0-9+])")
_SPECIAL_Q = re.compile(r"\b(?:la gi|nghia la|y nghia|nhu the nao|the nao|bao nhieu|tinh (?:vao )?gpa)\b")
_SPECIAL_LETTERS = re.compile(r"(?<![a-z0-9])(p|i|x|r)(?![a-z0-9+])")
_NUM_Q = re.compile(
    r"(?<![a-z\d.,])" + _NUM + r"\s*(?:"
    r"diem\s*(?:(?:thi|la|duoc|thuoc|ra|se|co|bi)\s*)*(?:diem\s*chu|chu|loai|muc|he 4|thang 4|qua mon|dat|truot|rot|hoc lai)"
    r"|(?:(?:thi|la|duoc|thuoc|ra|se)\s*)+(?:diem\s*chu|chu\s*(?:gi|nao)|he 4|thang 4)"
    r")"
)
_CLASS_Q = re.compile(r"\b(?:xep loai|loai gi|loai nao|hoc luc|bang gi|hang gi)\b")
_EXCLUDE = re.compile(
    r"\b(?:diem chuan|diem san|hoc phi|hsa|tsa|xet tuyen|trung tuyen|nguong|hoc ba|ielts|ky tuc xa|to hop|ma nganh|diem ren luyen)\b"
)
_GPA_WORDS = re.compile(r"\b(?:gpa|cpa|diem trung binh|tinh diem|trung binh|he 4)\b")


def fold(text):
    """Bỏ dấu, chữ thường, giữ dấu câu để đọc số thập phân và điểm chữ có dấu cộng."""
    plain = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    plain = re.sub(r"\b([bcd])\s*(?:cong|plus)\b(?!\s*(?:them\s*)?\d)", r"\1+", plain)
    plain = re.sub(r"\b([bcd])\s+\+", r"\1+", plain)
    return " ".join(plain.split())


def _dec(raw):
    return Decimal(raw.replace(",", "."))


def _fmt(value, places=2):
    quant = Decimal(1).scaleb(-places)
    return f"{value.quantize(quant, rounding=ROUND_HALF_UP)}".replace(".", ",")


def _range_text(letter):
    for name, low, high, _ in GRADES:
        if name == letter:
            if name == "F":
                return "dưới 4,00"
            return f"{_fmt(Decimal(low))} – {_fmt(Decimal(high), 1 if name == 'A' else 2)}"
    return ""


def letter_for(score10):
    score = score10.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    for name, low, _, _ in GRADES:
        if score >= Decimal(low):
            return name
    return "F"


def classify(gpa):
    value = gpa.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    for low, name, span in CLASSIFICATION:
        if value >= low:
            return name, span
    return CLASSIFICATION[-1][1], CLASSIFICATION[-1][2]


def _mask(text, spans):
    chars = list(text)
    for start, end in spans:
        for index in range(start, end):
            chars[index] = " "
    return "".join(chars)


def _courses(text):
    courses, spans = [], []
    for match in _COURSE.finditer(text):
        courses.append((int(match[1]), match[2].upper(), None))
        spans.append(match.span())
    masked = _mask(text, spans)
    for match in _COURSE_NUM.finditer(masked):
        raw_score = match[2] or match[3] or match[4]
        score = _dec(raw_score)
        if score <= 10:
            courses.append((int(match[1]), letter_for(score), score))
            spans.append(match.span())
    masked = _mask(text, spans)
    for match in _COURSE_REV.finditer(masked):
        courses.append((int(match[2]), match[1].upper(), None))
        spans.append(match.span())
    return [course for course in courses if course[0] > 0], _mask(text, spans)


def _course_label(credits, letter, score):
    base = f"{credits} tín {letter}"
    if score is not None:
        base = f"{credits} tín điểm {_fmt(score)} ({letter})"
    return f"{base} = {_fmt(POINTS[letter], 1)} × {credits}"


_BENIGN_NUMBERS = re.compile(
    r"\b(?:(?:thang(?: diem)?|he)\s*(?:4|10)|(?:hoc\s*)?ky\s*[1-4]|nam\s*[1-6]|(?:19|20)\d{2}|7\d{6,}|k\d{2}|(?:dieu|khoan)\s*\d+)\b"
)
_ANY_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _find_unassigned_numbers(rest):
    """Tìm các con số còn lại trong câu chưa được gán vai trò (loại trừ năm, mã ngành, thang điểm, học kỳ)."""
    cleaned = _BENIGN_NUMBERS.sub(" ", rest)
    return _ANY_NUMBER.findall(cleaned)


def _format_number_list(numbers):
    formatted = [num.replace(".", ",") for num in numbers]
    if len(formatted) == 1:
        return formatted[0]
    return ", ".join(formatted[:-1]) + " và " + formatted[-1]


def _reply(status, text, detail):
    return {"status": status, "text": text, "detail": detail, "record_id": SOURCE_RECORD_ID}


def grading_reply(message):
    """Trả về dict câu trả lời nếu câu hỏi là tra cứu thang điểm/tính GPA, ngược lại None."""
    text = fold(message)
    if _EXCLUDE.search(text):
        return None

    # Tách mẫu học cải thiện / thay điểm cũ trước khi tách học phần mới
    improves, improve_spans = [], []
    for match in _IMPROVE.finditer(text):
        credits = int(match[1])
        if credits > 0:
            improves.append((credits, match[2].upper(), match[3].upper()))
            improve_spans.append(match.span())
    after_improve = _mask(text, improve_spans)

    courses, rest = _courses(after_improve)

    target, target_label = None, ""
    target_match = _TARGET_CLASS.search(rest)
    if target_match:
        target = CLASS_TARGETS[target_match[1]]
        target_label = f" (mức {classify(target)[0]})"
        rest = _mask(rest, [target_match.span()])
    else:
        target_match = _TARGET_NUM.search(rest)
        if target_match and _dec(target_match[1]) <= 4:
            target = _dec(target_match[1])
            rest = _mask(rest, [target_match.span()])

    gpa = None
    gpa_match = _GPA.search(rest)
    if gpa_match:
        gpa_val = _dec(gpa_match[1])
        if gpa_val > 4:
            return _reply(
                "clarify",
                f"Thang điểm GPA của HaUI là thang điểm 4,0 (tối đa 4,00), nên mức GPA {_fmt(gpa_val)} chưa hợp lệ. Bạn hãy kiểm tra và nhập lại GPA hệ 4 nhé.",
                "GPA vượt quá thang điểm 4,0.",
            )
        gpa = gpa_val
        rest = _mask(rest, [gpa_match.span()])

    remain = None
    remain_match = _REMAIN.search(rest)
    if remain_match:
        remain = int(remain_match[1])
        rest = _mask(rest, [remain_match.span()])

    current_credits = None
    credit_match = _CREDITS_ANY.search(rest)
    if credit_match and int(credit_match[1]) > 0:
        current_credits = int(credit_match[1])
        rest = _mask(rest, [credit_match.span()])

    # Kiểm tra an toàn: nếu câu hỏi là phép tính GPA mà còn số chưa gán vai trò thì hỏi lại, không đoán
    is_gpa_calc = bool(
        improves
        or (target is not None and (gpa is not None or remain or courses))
        or (gpa is not None and (courses or remain or current_credits is not None))
        or (current_credits is not None and courses)
        or (courses and (len(courses) >= 2 or _GPA_WORDS.search(text)))
    )
    unassigned = _find_unassigned_numbers(rest) if is_gpa_calc else []
    if unassigned:
        nums_str = _format_number_list(unassigned)
        return _reply(
            "clarify",
            f"Mình chưa chắc {nums_str} là gì trong phép tính GPA. Bạn cho mình biết rõ số tín chỉ đã tích lũy, GPA hiện tại và các học phần cần tính nhé?",
            f"Còn số chưa xác định vai trò: {nums_str}.",
        )

    # 0) Học cải thiện / học lại thay điểm cũ (tổng tín chỉ giữ nguyên cho học phần đã đạt)
    if improves and gpa is not None:
        if current_credits is None:
            return _reply("clarify", "Bạn đã tích lũy được bao nhiêu tín chỉ (ứng với GPA hiện tại) để mình tính GPA sau khi cải thiện?", "Thiếu số tín chỉ hiện tại.")
        imp_credits = sum(credit for credit, _, _ in improves)
        if imp_credits > current_credits:
            return _reply("clarify", f"Số tín chỉ cải thiện ({imp_credits} tín) đang lớn hơn tổng số tín chỉ hiện có ({current_credits} tín). Bạn hãy kiểm tra lại số tín chỉ nhé.", "Số tín cải thiện lớn hơn tổng tín hiện có.")
        deltas = []
        delta_points = Decimal("0")
        for credits, old_l, new_l in improves:
            gain = max(Decimal("0"), POINTS[new_l] - POINTS[old_l])
            delta_points += gain * credits
            deltas.append(f"{credits} tín từ {old_l} ({_fmt(POINTS[old_l], 1)}) lên {new_l} ({_fmt(POINTS[new_l], 1)})")
        if delta_points == 0:
            lines = [
                f"GPA của bạn giữ nguyên ở mức **{_fmt(gpa)}**.",
                "Theo Điều 13 khoản 1c, khi học lại hoặc học cải thiện nhiều lần, HaUI dùng **điểm cao nhất** trong các lần học nên điểm mới không cao hơn điểm cũ sẽ không làm giảm GPA.",
            ]
            return _reply("answered", "\n\n".join(lines), "Kiểm tra quy tắc giữ điểm cao nhất khi học cải thiện.")
        raw_new = (gpa * current_credits + delta_points) / current_credits
        new_gpa = min(Decimal("4.00"), raw_new)
        rank, span = classify(new_gpa)
        lines = [
            f"GPA mới sau khi cải thiện ≈ **{_fmt(new_gpa)}** (xếp loại **{rank}**, khung {span}).",
            f"Cách tính (tổng số tín giữ nguyên {current_credits} tín): "
            f"({_fmt(gpa)} × {current_credits} + {_fmt(delta_points)}) / {current_credits} "
            f"= {_fmt(gpa * current_credits + delta_points)} / {current_credits} ≈ {_fmt(new_gpa, 4)} → làm tròn **{_fmt(new_gpa)}**.",
            f"Thay đổi áp dụng: {'; '.join(deltas)} (theo Điều 13 khoản 1c, lấy điểm cao nhất trong các lần học).",
            "Kết quả là ước tính vì GPA hiện tại đã được làm tròn 2 chữ số thập phân.",
        ]
        if any(old_l == "F" for _, old_l, _ in improves):
            add_f_credits = sum(c for c, old_l, _ in improves if old_l == "F")
            add_f_pts = sum(POINTS[new_l] * c for c, old_l, new_l in improves if old_l == "F")
            cpa_if_excl = (gpa * current_credits + add_f_pts) / (current_credits + add_f_credits)
            lines.append(
                f"Lưu ý với điểm F: phép tính trên giả định {current_credits} tín đã bao gồm môn F; "
                f"nếu {current_credits} tín là **tín chỉ tích lũy đã đạt** (chưa tính môn F), GPA tích lũy mới sẽ là "
                f"({_fmt(gpa)} × {current_credits} + {_fmt(add_f_pts)}) / ({current_credits} + {add_f_credits}) ≈ **{_fmt(cpa_if_excl)}**."
            )
        return _reply("answered", "\n\n".join(lines), "Tính GPA sau học cải thiện theo Điều 13.")

    # 1) Tính tín chỉ/điểm trung bình cần đạt để lên GPA mục tiêu
    if target is not None and gpa is not None and (remain or courses):
        if current_credits is None:
            return _reply("clarify", "Bạn đã tích lũy được bao nhiêu tín chỉ để mình tính điểm trung bình cần đạt?", "Thiếu số tín chỉ hiện tại.")
        remain = remain or sum(credit for credit, _, _ in courses)
        need = (target * (current_credits + remain) - gpa * current_credits) / remain
        lines = [
            f"Để GPA tích lũy đạt **{_fmt(target)}**{target_label} với {current_credits} tín hiện có (GPA {_fmt(gpa)}) và {remain} tín sắp học, "
        ]
        formula = (
            f"Cách tính: điểm cần đạt = ({_fmt(target)} × {current_credits + remain} − {_fmt(gpa)} × {current_credits}) / {remain} "
            f"≈ **{_fmt(need)}** (thang 4)."
        )
        if need > 4:
            lines[0] += f"bạn cần trung bình **{_fmt(need)}** trên số tín còn lại — vượt mức tối đa 4,0 nên **không thể đạt** chỉ với {remain} tín này."
        elif need <= 0:
            lines[0] += "bạn đã chắc chắn đạt mục tiêu dù kết quả các tín còn lại thế nào."
        else:
            letter = next(name for name, _, _, point in reversed(GRADES) if Decimal(point) >= need)
            lines[0] += f"bạn cần đạt trung bình tối thiểu **{_fmt(need)}** trên thang 4 cho các tín còn lại (tương đương mức **{letter}** trở lên nếu đồng đều)."
        lines.append(formula)
        lines.append("Kết quả là ước tính vì GPA hiện tại đã được làm tròn 2 chữ số thập phân.")
        return _reply("answered", "\n\n".join(lines), "Tính điểm trung bình cần đạt theo Điều 13.")

    # 2) Cộng thêm học phần mới vào GPA hiện tại
    if gpa is not None and courses:
        if current_credits is None:
            return _reply("clarify", "Bạn đã tích lũy được bao nhiêu tín chỉ (ứng với GPA hiện tại) để mình tính GPA mới?", "Thiếu số tín chỉ hiện tại.")
        add_credits = sum(credit for credit, _, _ in courses)
        add_points = sum(POINTS[letter] * credit for credit, letter, _ in courses)
        total_credits = current_credits + add_credits
        new_gpa = (gpa * current_credits + add_points) / total_credits
        rank, span = classify(new_gpa)
        added = "; ".join(_course_label(*course) for course in courses)
        lines = [
            f"GPA mới của bạn ≈ **{_fmt(new_gpa)}** (xếp loại **{rank}**, khung {span}).",
            f"Cách tính: ({_fmt(gpa)} × {current_credits} + {_fmt(add_points)}) / ({current_credits} + {add_credits}) "
            f"= ({_fmt(gpa * current_credits)} + {_fmt(add_points)}) / {total_credits} = {_fmt(gpa * current_credits + add_points)} / {total_credits} "
            f"≈ {_fmt(new_gpa, 4)} → làm tròn **{_fmt(new_gpa)}**.",
            f"Học phần thêm: {added} (điểm hệ 4 × số tín).",
            "GPA tính theo trung bình có trọng số số tín chỉ, làm tròn 2 chữ số thập phân; kết quả là ước tính vì GPA hiện tại đã được làm tròn.",
        ]
        if any(letter == "F" for _, letter, _ in courses):
            lines.append("Lưu ý: điểm F tính 0 trong điểm trung bình học kỳ; điểm trung bình chung tích lũy chỉ tính các học phần đã đạt.")
        return _reply("answered", "\n\n".join(lines), "Cộng học phần mới vào GPA hiện tại theo Điều 13.")

    # 2b) Có số tín hiện tại + học phần thêm/cải thiện nhưng thiếu GPA hiện tại -> hỏi lại
    if gpa is None and current_credits is not None and (courses or improves):
        return _reply(
            "clarify",
            f"Mình thấy bạn có {current_credits} tín chỉ hiện tại nhưng chưa có mức GPA hiện tại. Bạn cho mình biết GPA hiện tại (thang 4) để tính GPA mới nhé?",
            "Thiếu GPA hiện tại.",
        )

    # 3) Tính GPA từ danh sách học phần
    if courses and (len(courses) >= 2 or _GPA_WORDS.search(text)):
        total_credits = sum(credit for credit, _, _ in courses)
        total_points = sum(POINTS[letter] * credit for credit, letter, _ in courses)
        value = total_points / total_credits
        rank, span = classify(value)
        parts = " + ".join(f"{_fmt(POINTS[letter], 1)} × {credit}" for credit, letter, _ in courses)
        lines = [
            f"GPA của các học phần trên ≈ **{_fmt(value)}** (xếp loại **{rank}**, khung {span}).",
            f"Cách tính: ({parts}) / {total_credits} = {_fmt(total_points)} / {total_credits} ≈ {_fmt(value, 4)} → làm tròn **{_fmt(value)}**.",
            "Quy đổi thang 4: A = 4,0; B+ = 3,5; B = 3,0; C+ = 2,5; C = 2,0; D+ = 1,5; D = 1,0; F = 0.",
        ]
        return _reply("answered", "\n\n".join(lines), "Tính GPA có trọng số tín chỉ theo Điều 13.")

    # 4) GPA hiện tại thuộc xếp loại nào
    if gpa is not None and _CLASS_Q.search(text):
        rank, span = classify(gpa)
        text_out = f"GPA **{_fmt(gpa)}** thuộc xếp loại học lực **{rank}** (khung {span} trên thang điểm 4)."
        return _reply("answered", text_out, "Xếp loại học lực theo Điều 13 khoản 4.")

    # 5) Điểm số thang 10 quy đổi sang điểm chữ / kiểm tra qua môn
    num_match = _NUM_Q.search(text)
    if num_match and _dec(num_match[1]) <= 10 and not _GPA.search(text):
        score = _dec(num_match[1])
        letter = letter_for(score)
        if letter == "F":
            text_out = (
                f"Điểm học phần **{_fmt(score)}** (thang 10) thuộc mức **F** (dưới 4,00), "
                f"quy đổi **0** trên thang điểm 4 và **không đạt** (chưa qua môn, cần học lại nếu là học phần bắt buộc hoặc học lại/học đổi nếu là học phần tự chọn)."
            )
        else:
            extra = " Lưu ý: với học phần chỉ yêu cầu đạt (không phân mức, điểm P), ngưỡng đạt là từ **5,00** trở lên." if score < Decimal("5.00") else ""
            text_out = (
                f"Điểm học phần **{_fmt(score)}** (thang 10) thuộc mức **{letter}** ({_range_text(letter)}), "
                f"quy đổi **{_fmt(POINTS[letter], 1)}** trên thang điểm 4 và được tính là **đạt** (qua môn).{extra}"
            )
        return _reply("answered", text_out, "Quy đổi thang 10 sang điểm chữ theo Điều 12 khoản 4.")

    # 6) Điểm chữ đặc biệt (P, I, X, R)
    if _SPECIAL_HEAD.search(text) and _SPECIAL_Q.search(text):
        found_special = list(dict.fromkeys(m[1].upper() for m in _SPECIAL_LETTERS.finditer(text)))
        if found_special:
            text_out = "\n\n".join(SPECIAL_GRADES[code] for code in found_special)
            return _reply("answered", text_out, "Tra cứu điểm chữ đặc biệt theo Điều 12 khoản 4.")

    # 7) Điểm chữ (A..F) tương ứng khoảng điểm nào
    letter_match = _LETTER_Q.search(text) or _LETTER_Q2.search(text)
    if letter_match:
        letter = letter_match[1].upper()
        if letter == "F":
            text_out = (
                "Điểm **F** là mức **không đạt**: điểm học phần **dưới 4,00** (thang 10) với học phần tính vào điểm trung bình, "
                "hoặc dưới 5,00 với học phần chỉ yêu cầu đạt; quy đổi **0** trên thang điểm 4."
            )
        else:
            text_out = (
                f"Điểm **{letter}** tương ứng điểm học phần từ **{_range_text(letter)}** (thang 10), "
                f"quy đổi **{_fmt(POINTS[letter], 1)}** trên thang điểm 4 và được tính là đạt."
            )
        return _reply("answered", text_out, "Tra cứu điểm chữ theo Điều 12 khoản 4 và Điều 13 khoản 2.")
    return None
