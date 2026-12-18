"""Local, accent-insensitive information retrieval for the HaUI corpus."""

import json
import math
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import Sequence
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


CATEGORIES = frozenset({"admissions", "programs", "tuition", "campus", "contact", "student_life"})
YEAR_PATTERN = re.compile(r"\b(?:19|20)[0-9]{2}\b")
RETRIEVAL_MODES = ("lexical", "embedding", "hybrid")
# Tài liệu chính thức Gemini Embeddings: https://aistudio.google.com/docs/embeddings
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
DEFAULT_EMBED_DIM = 768
HYBRID_LEXICAL_WEIGHT = 0.6
HYBRID_EMBED_WEIGHT = 0.4
EMBED_MIN_SIMILARITY = 0.45
DEFAULT_EMBEDDINGS_PATH = Path(__file__).resolve().parent.parent / "data" / "embeddings.json"

_INSTITUTION = re.compile(
    r"\b(?:truong )?(?:(?:dai hoc|dh) cong nghiep(?: (?:ha noi|hn))?"
    r"|dhcn(?: (?:ha noi|hn))?|haui)\b"
)
_ALIASES = {
    "cntt": "cong nghe thong tin",
    "cong nghe tt": "cong nghe thong tin",
    "ktx": "ky tuc xa",
    "ki tuc xa": "ky tuc xa",
    "dang ki": "dang ky",
    "clb": "cau lac bo",
    "qtkd": "quan tri kinh doanh",
    "ktpm": "ky thuat phan mem",
    "khmt": "khoa hoc may tinh",
    "httt": "he thong thong tin",
    "attt": "an toan thong tin",
    "mkt": "marketing",
    "tcnh": "tai chinh ngan hang",
    "nna": "ngon ngu anh",
    "nntq": "ngon ngu trung quoc",
    "vmbd": "vi mach ban dan",
    "dtvt": "dien tu vien thong",
    "cdt": "co dien tu",
    "tdh": "tu dong hoa",
    "oto": "o to",
    "tktt": "thiet ke thoi trang",
    "cntp": "cong nghe thuc pham",
    "cnsh": "cong nghe sinh hoc",
    "mmt": "mang may tinh",
    "qtnl": "quan tri nhan luc",
    "qtvp": "quan tri van phong",
    "qtks": "quan tri khach san",
    "qtnh": "quan tri nha hang",
    "ptdl": "phan tich du lieu kinh doanh",
    "nltt": "nang luong tai tao",
    "dpt": "cong nghe da phuong tien",
    "ktmt": "cong nghe ky thuat moi truong",
    "khoi thi": "to hop",
    "xet khoi": "to hop",
    "ctdt": "chuong trinh dao tao",
    "hp": "hoc phi",
    "sv": "sinh vien",
    "dky": "dang ky",
    "dkhp": "dang ky hoc phan",
    "tuyensinh": "tuyen sinh",
    "diemchuan": "diem chuan",
    "hocphi": "hoc phi",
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
    "tuyen snih": "tuyen sinh",
    "hoc pih": "hoc phi",
    "diem chau": "diem chuan",
    "ptxt": "phuong thuc xet tuyen",
    "hb": "hoc bong",
    "sdt": "so dien thoai",
    "ctsv": "cong tac sinh vien",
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
}
_ALIAS_PATTERN = re.compile(
    r"\b(?:" + "|".join(map(re.escape, sorted(_ALIASES, key=len, reverse=True))) + r")\b"
)
_FILLER = re.compile(
    r"\b(?:co the cho (?:em|minh|toi) biet|cho (?:em|minh|toi|ban) hoi"
    r"|cho (?:em|minh|toi) biet|thong tin ve|vui long|xin hoi"
    r"|la gi|la ai|bao nhieu|nhu the nao|the nao|co khong|khong a)\b"
    r"|(?<!khu )(?<!nha )(?<!toa )\ba\s*$"
)
_ACADEMIC_YEAR = re.compile(r"\b((?:19|20)[0-9]{2})\s*[-–—/]\s*((?:19|20)[0-9]{2}|[0-9]{2})\b")
_YEAR_INTRODUCTION = re.compile(r"\bnam (?:hoc )?(?=(?:19|20)[0-9]{2}\b)")
_FOLDED_ACADEMIC_YEAR = re.compile(r"(?<=\bnam hoc )((?:19|20)[0-9]{2}) ((?:19|20)[0-9]{2}|[0-9]{2})\b")
_CAMPUS_NOTATION = re.compile(r"\b(?:cs\s?|co so (?:so )?)([0-9]+|i{1,3}|iv|v|mot|hai|ba)\b")
_ORDINALS = {
    "i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5",
    "mot": "1", "hai": "2", "ba": "3",
}
_AI_ABBREVIATION = re.compile(
    r"\b(nganh|diem chuan|ctdt|chuong trinh|chi tieu|ma nganh|dao tao|xet tuyen|hoc) ai\b"
)
_SPACED_PROGRAM_CODE = re.compile(r"\b(7[0-9]{6}) (ta|lk)\b")
_IDENTIFIERS = re.compile(r"\b(?:co so [0-9]+|7[0-9]{6,7}[a-z]{0,3})\b")
_STOP_WORDS = frozenset(
    "ah ai oi em minh toi dang can muon biet la gi nao nhung"
    " cho va cua tai ve duoc tu den trong theo mot thi chu nha"
    " nhe vay khong giup the voi do nay nhat how what where".split()
)


def normalize(text: str) -> str:
    """Fold Vietnamese accents, case, and punctuation while keeping word boundaries."""
    letters = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    plain = "".join(char for char in letters if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def _academic_year(match: re.Match[str]) -> str:
    first, second = match.groups()
    if len(second) == 2:
        second = first[:2] + second
    return first if int(second) == int(first) + 1 else match[0]


def _terms(text: str) -> tuple[str, ...]:
    text = _ACADEMIC_YEAR.sub(_academic_year, text)
    plain = _FILLER.sub(" ", _INSTITUTION.sub(" ", normalize(text)))
    plain = _FOLDED_ACADEMIC_YEAR.sub(_academic_year, plain)
    plain = _YEAR_INTRODUCTION.sub("", plain)
    plain = _CAMPUS_NOTATION.sub(lambda match: f"co so {_ORDINALS.get(match[1], match[1])}", plain)
    plain = _AI_ABBREVIATION.sub(r"\1 tri tue nhan tao", plain)
    plain = _SPACED_PROGRAM_CODE.sub(r"\1\2", plain)
    plain = _ALIAS_PATTERN.sub(lambda match: _ALIASES[match[0]], plain)
    return tuple(
        word for word in plain.split()
        if word not in _STOP_WORDS and not YEAR_PATTERN.fullmatch(word)
    )


@dataclass(frozen=True)
class Record:
    id: str
    category: str
    title: str
    content: str
    keywords: tuple[str, ...]
    source: dict[str, str]
    year: int | None
    updated_at: str = ""


@dataclass(frozen=True)
class SearchHit:
    record: Record
    score: float
    coverage: float
    matched_terms: tuple[str, ...]


@dataclass(frozen=True)
class _IndexedRecord:
    record: Record
    title: Counter[str]
    keywords: Counter[str]
    content: Counter[str]
    length: int
    terms: frozenset[str]
    phrases: frozenset[tuple[str, ...]]
    aliases: frozenset[tuple[str, ...]]
    ngrams: Counter[str]
    identifiers: frozenset[str]


def _phrases(words: tuple[str, ...]) -> set[tuple[str, ...]]:
    return {
        words[start:start + size]
        for size in (2, 3, 4)
        for start in range(len(words) - size + 1)
    }


def _ngrams(words: tuple[str, ...]) -> Counter[str]:
    grams: Counter[str] = Counter()
    for word in words:
        padded = f"^{word}$"
        for size in (3, 4):
            grams.update(padded[start:start + size] for start in range(len(padded) - size + 1))
    return grams


def _unit_vector(counts: Counter[str], idf: dict[str, float]) -> dict[str, float]:
    weighted = {
        gram: (1 + math.log(count)) * idf[gram]
        for gram, count in counts.items() if gram in idf
    }
    length = math.sqrt(sum(weight ** 2 for weight in weighted.values()))
    return {gram: weight / length for gram, weight in weighted.items()} if length else {}


def _index(record: Record) -> _IndexedRecord:
    title = _terms(record.title)
    keywords = [_terms(keyword) for keyword in record.keywords]
    content = _terms(record.content)
    intent_phrases = _phrases(title)
    intent_phrases.update(phrase for terms in keywords for phrase in _phrases(terms))
    intent_terms = Counter(term for terms in keywords for term in set(terms))
    salient_text = title * 3 + tuple(intent_terms.elements()) * 2 + content
    identifiers = frozenset(
        identifier for words in (title, *keywords, content)
        for identifier in _IDENTIFIERS.findall(" ".join(words))
    )
    return _IndexedRecord(
        record=record,
        title=Counter(title),
        keywords=intent_terms,
        content=Counter(content),
        length=len(content),
        terms=frozenset(title) | frozenset(intent_terms) | frozenset(content),
        phrases=frozenset(intent_phrases),
        aliases=frozenset((title, *keywords)),
        ngrams=_ngrams(salient_text),
        identifiers=identifiers,
    )


def _one_edit_apart(first: str, second: str) -> bool:
    """Recognize common typing mistakes, including one adjacent transposition."""
    if abs(len(first) - len(second)) > 1:
        return False
    if len(first) == len(second):
        differences = [index for index, pair in enumerate(zip(first, second)) if pair[0] != pair[1]]
        if len(differences) == 1:
            return True
        if len(differences) == 2:
            left, right = differences
            return right == left + 1 and first[left:right + 1] == second[left:right + 1][::-1]
        return False
    shorter, longer = sorted((first, second), key=len)
    return any(shorter == longer[:index] + longer[index + 1:] for index in range(len(longer)))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Tính độ tương đồng cosine giữa hai vector bằng Python thuần."""
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def embed_text(
    text: str,
    *,
    api_key: str,
    model: str = DEFAULT_EMBED_MODEL,
    task_type: str = "RETRIEVAL_QUERY",
    output_dimensionality: int | None = DEFAULT_EMBED_DIM,
    timeout: int = 15,
) -> list[float]:
    """Gọi Gemini Embeddings REST API bằng thư viện chuẩn urllib."""
    clean_model = model.removeprefix("models/").strip() or DEFAULT_EMBED_MODEL
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(clean_model, safe='')}:embedContent"
    payload: dict[str, object] = {
        "model": f"models/{clean_model}",
        "content": {"parts": [{"text": text}]},
        "taskType": task_type,
    }
    if output_dimensionality is not None:
        payload["outputDimensionality"] = int(output_dimensionality)
    request = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
        result = json.loads(response.read(256_000))
    values = result.get("embedding", {}).get("values")
    if not isinstance(values, list) or not values:
        raise ValueError("Phản hồi embedding không chứa vector hợp lệ.")
    floats: list[float] = []
    for val in values:
        if not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError("Vector embedding chứa giá trị không hợp lệ.")
        floats.append(float(val))
    return floats


class GeminiEmbedder:
    """Trình tạo vector truy vấn dùng Gemini Embeddings REST API."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_EMBED_MODEL,
        dimensions: int | None = DEFAULT_EMBED_DIM,
        timeout: int = 12,
    ):
        self.api_key = api_key
        self.model = model.removeprefix("models/").strip() or DEFAULT_EMBED_MODEL
        self.dimensions = dimensions
        self.timeout = timeout

    @classmethod
    def from_environment(cls) -> "GeminiEmbedder | None":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None
        model = os.getenv("HAUI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip() or DEFAULT_EMBED_MODEL
        raw_dim = os.getenv("HAUI_EMBED_DIM", str(DEFAULT_EMBED_DIM)).strip()
        try:
            dimensions = int(raw_dim)
            if dimensions <= 0:
                dimensions = DEFAULT_EMBED_DIM
        except ValueError:
            dimensions = DEFAULT_EMBED_DIM
        return cls(api_key=api_key, model=model, dimensions=dimensions)

    def embed(self, text: str, task_type: str = "RETRIEVAL_QUERY") -> list[float] | None:
        """Trả về vector cho câu truy vấn, hoặc None nếu lỗi mạng/API."""
        try:
            return embed_text(
                text,
                api_key=self.api_key,
                model=self.model,
                task_type=task_type,
                output_dimensionality=self.dimensions,
                timeout=self.timeout,
            )
        except (OSError, HTTPException, URLError, ValueError, TypeError, KeyError):
            return None


def load_embeddings_file(
    path: str | Path,
    *,
    expected_model: str | None = None,
    expected_dimensions: int | None = None,
    expected_ids: set[str] | None = None,
) -> tuple[dict[str, tuple[float, ...]] | None, int | None, str | None]:
    """Đọc và kiểm tra tính hợp lệ của tệp data/embeddings.json."""
    file_path = Path(path)
    if not file_path.is_file():
        return None, None, f"Chưa có tệp vector {file_path.name}, tự chuyển về lexical."
    try:
        data = json.loads(file_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None, None, "Không đọc được tệp embeddings.json hợp lệ, tự chuyển về lexical."
    if not isinstance(data, dict):
        return None, None, "Cấu trúc embeddings.json không hợp lệ, tự chuyển về lexical."
    model_name = data.get("model")
    dimensions = data.get("dimensions")
    records = data.get("records")
    if not isinstance(model_name, str) or not model_name.strip():
        return None, None, "Thiếu thông tin model trong embeddings.json, tự chuyển về lexical."
    if type(dimensions) is not int or dimensions <= 0:
        return None, None, "Số chiều vector không hợp lệ trong embeddings.json, tự chuyển về lexical."
    if expected_model and model_name.removeprefix("models/").strip() != expected_model.removeprefix("models/").strip():
        return None, None, "Lệch model trong embeddings.json, tự chuyển về lexical."
    if expected_dimensions and dimensions != expected_dimensions:
        return None, None, "Lệch số chiều vector trong embeddings.json, tự chuyển về lexical."
    if not isinstance(records, list) or not records:
        return None, None, "Danh sách vector trong embeddings.json bị trống, tự chuyển về lexical."
    vectors: dict[str, tuple[float, ...]] = {}
    for entry in records:
        if not isinstance(entry, dict):
            return None, None, "Phần tử vector không hợp lệ trong embeddings.json, tự chuyển về lexical."
        rid = entry.get("id")
        vec = entry.get("vector")
        if not isinstance(rid, str) or not rid.strip() or not isinstance(vec, list) or len(vec) != dimensions:
            return None, None, "Bản ghi vector thiếu id hoặc lệch kích thước, tự chuyển về lexical."
        if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in vec):
            return None, None, "Vector chứa giá trị không hữu hạn, tự chuyển về lexical."
        vectors[rid] = tuple(float(v) for v in vec)
    if expected_ids and not expected_ids.issubset(vectors):
        return None, None, "Tệp embeddings.json chưa phủ đủ bản ghi hiện tại, tự chuyển về lexical."
    return vectors, dimensions, None


def _normalize_unit(scores: dict[str, float]) -> dict[str, float]:
    """Chuẩn hóa điểm trên tập ứng viên về đoạn [0, 1]."""
    if not scores:
        return {}
    lo = min(scores.values())
    hi = max(scores.values())
    if hi > lo:
        span = hi - lo
        return {key: (val - lo) / span for key, val in scores.items()}
    return {key: max(0.0, min(1.0, val)) for key, val in scores.items()}


class KnowledgeBase:
    """Validated source records and a small in-memory retrieval index."""

    def __init__(
        self,
        records: tuple[Record, ...],
        *,
        retrieval_mode: str | None = None,
        embeddings_path: str | Path | None = None,
        embedder: object | None = None,
        offline: bool = False,
    ):
        if not records:
            raise ValueError("Kho dữ liệu phải có ít nhất một bản ghi.")
        if len(set(record.id for record in records)) != len(records):
            raise ValueError("Mã bản ghi trong kho dữ liệu phải duy nhất.")
        self.records = tuple(records)
        self._documents = tuple(_index(record) for record in records)
        frequencies = Counter(term for document in self._documents for term in document.terms)
        self._idf = {
            term: 1 + math.log((len(records) + 1) / (frequency + 1))
            for term, frequency in frequencies.items()
        }
        self._known_intent_terms = frozenset(
            term for document in self._documents for term in document.title.keys() | document.keywords.keys()
        )
        self._average_length = max(1, sum(document.length for document in self._documents) / len(records))
        gram_frequencies = Counter(gram for document in self._documents for gram in document.ngrams)
        self._gram_idf = {
            gram: 1 + math.log((len(records) + 1) / (frequency + 1))
            for gram, frequency in gram_frequencies.items()
        }
        self._vectors = {
            document.record.id: _unit_vector(document.ngrams, self._gram_idf)
            for document in self._documents
        }

        requested = (retrieval_mode if retrieval_mode is not None else os.getenv("HAUI_RETRIEVAL", "lexical")).strip().lower() or "lexical"
        self.requested_retrieval_mode = requested
        self.retrieval_mode = "lexical"
        self.retrieval_fallback = False
        self.retrieval_fallback_reason = ""
        self._embedder = None
        self._embed_vectors: dict[str, tuple[float, ...]] | None = None
        self._embed_dimensions: int | None = None

        if requested not in RETRIEVAL_MODES:
            self.retrieval_fallback = True
            self.retrieval_fallback_reason = "Chế độ HAUI_RETRIEVAL không hợp lệ, tự chuyển về lexical."
        elif requested in ("embedding", "hybrid"):
            if offline:
                self.retrieval_fallback = True
                self.retrieval_fallback_reason = "Chế độ offline không gọi API embedding, tự chuyển về lexical."
            else:
                resolved_embedder = embedder if embedder is not None else GeminiEmbedder.from_environment()
                if resolved_embedder is None:
                    self.retrieval_fallback = True
                    self.retrieval_fallback_reason = "Thiếu GEMINI_API_KEY để truy xuất embedding, tự chuyển về lexical."
                else:
                    vec_path = Path(embeddings_path) if embeddings_path is not None else DEFAULT_EMBEDDINGS_PATH
                    vectors, dims, reason = load_embeddings_file(
                        vec_path,
                        expected_model=getattr(resolved_embedder, "model", None),
                        expected_dimensions=getattr(resolved_embedder, "dimensions", None),
                        expected_ids={record.id for record in self.records},
                    )
                    if vectors is None:
                        self.retrieval_fallback = True
                        self.retrieval_fallback_reason = reason or "Không nạp được embeddings.json, tự chuyển về lexical."
                    else:
                        self.retrieval_mode = requested
                        self._embedder = resolved_embedder
                        self._embed_vectors = vectors
                        self._embed_dimensions = dims

        self.last_retrieval_mode = self.retrieval_mode
        self.last_retrieval_fallback = self.retrieval_fallback
        self.last_retrieval_fallback_reason = self.retrieval_fallback_reason

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        retrieval_mode: str | None = None,
        embeddings_path: str | Path | None = None,
        embedder: object | None = None,
        offline: bool = False,
    ) -> "KnowledgeBase":
        with Path(path).open(encoding="utf-8-sig") as stream:
            items = json.load(stream)
        if not isinstance(items, list):
            raise ValueError("Kho dữ liệu phải là một danh sách JSON.")
        return cls(
            tuple(_read_record(item, index) for index, item in enumerate(items, 1)),
            retrieval_mode=retrieval_mode,
            embeddings_path=embeddings_path,
            embedder=embedder,
            offline=offline,
        )

    def _correct_typo(self, term: str) -> str:
        if term in self._idf or len(term) < 5 or not term.isalpha():
            return term
        close = [
            candidate for candidate in self._known_intent_terms
            if candidate.startswith(term[0]) and len(candidate) >= 4 and _one_edit_apart(term, candidate)
        ]
        return close[0] if len(close) == 1 else term

    def _score_lexical(
        self,
        document: _IndexedRecord,
        query_terms: tuple[str, ...],
        weights: dict[str, float],
        total_weight: float,
        query_phrases: set[tuple[str, ...]],
        query_vector: dict[str, float],
        years: set[int],
    ) -> tuple[float, float, float, tuple[str, ...]]:
        record = document.record
        matching = tuple(term for term in weights if term in document.terms)
        coverage = sum(weights[term] for term in matching) / total_weight
        intent = sum(weights[term] for term in matching if term in document.title or term in document.keywords)
        length_norm = 0.55 + 0.45 * document.length / self._average_length
        lexical = 0.0
        for term in matching:
            term_frequency = (
                3 * document.title[term]
                + 2 * min(document.keywords[term], 3)
                + min(document.content[term], 5) / length_norm
            )
            lexical += weights[term] * term_frequency / (term_frequency + 1.2)
        phrase = max(
            (len(words) / min(4, len(query_terms)) for words in query_phrases & document.phrases),
            default=0,
        )
        document_vector = self._vectors[record.id]
        cosine = sum(weight * document_vector.get(gram, 0) for gram, weight in query_vector.items())
        pre_alias = 0.46 * coverage + (0.25 * intent + 0.18 * lexical) / total_weight + 0.05 * phrase + 0.06 * cosine
        # Cụm từ khóa khớp nguyên vẹn được ưu tiên hơn khớp từng từ rời.
        score = 0.9 * pre_alias + 0.085 * (query_terms in document.aliases)
        if years and record.year in years:
            score += 0.015
        return score, pre_alias, coverage, matching

    def search(
        self,
        query: str,
        category: str | None = None,
        year: int | None = None,
        limit: int = 4,
        mode: str | None = None,
    ) -> list[SearchHit]:
        """Truy xuất có thứ tự, luôn lọc cứng theo chủ đề, năm và mã định danh trước."""
        year_text = _ACADEMIC_YEAR.sub(_academic_year, query)
        years = {year} if year is not None else {int(match) for match in YEAR_PATTERN.findall(year_text)}
        query_terms = tuple(self._correct_typo(term) for term in _terms(query))
        if not query_terms or limit <= 0:
            self.last_retrieval_mode = self.retrieval_mode
            self.last_retrieval_fallback = self.retrieval_fallback
            self.last_retrieval_fallback_reason = self.retrieval_fallback_reason
            return []

        active_mode = (mode or self.retrieval_mode).strip().lower()
        runtime_fallback = self.retrieval_fallback
        runtime_reason = self.retrieval_fallback_reason
        if active_mode not in RETRIEVAL_MODES:
            active_mode = "lexical"
            runtime_fallback = True
            runtime_reason = "Chế độ truy xuất không hợp lệ, tự chuyển về lexical."
        elif active_mode in ("embedding", "hybrid") and (self._embedder is None or not self._embed_vectors):
            active_mode = "lexical"
            runtime_fallback = True
            runtime_reason = runtime_reason or "Chế độ embedding chưa sẵn sàng, tự chuyển về lexical."

        query_vec: list[float] | None = None
        if active_mode in ("embedding", "hybrid"):
            query_vec = self._embedder.embed(query, task_type="RETRIEVAL_QUERY")
            if (
                not isinstance(query_vec, list)
                or len(query_vec) != self._embed_dimensions
                or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in query_vec)
            ):
                active_mode = "lexical"
                runtime_fallback = True
                runtime_reason = "Lỗi gọi API embedding khi truy vấn, tự chuyển về lexical."
                query_vec = None

        self.last_retrieval_mode = active_mode
        self.last_retrieval_fallback = runtime_fallback
        self.last_retrieval_fallback_reason = runtime_reason

        weights = {term: self._idf.get(term, 1 + math.log(len(self.records) + 1)) for term in query_terms}
        total_weight = sum(weights.values())
        query_phrases = _phrases(query_terms)
        query_vector = _unit_vector(_ngrams(query_terms), self._gram_idf)
        identifiers = frozenset(_IDENTIFIERS.findall(" ".join(query_terms)))

        # Luôn áp dụng bộ lọc cứng (chủ đề, năm, mã định danh) trước khi xếp hạng.
        filtered_docs: list[_IndexedRecord] = []
        for document in self._documents:
            record = document.record
            if category is not None and record.category != category:
                continue
            if years and record.year is not None and record.year not in years:
                continue
            if identifiers and not identifiers & document.identifiers:
                continue
            filtered_docs.append(document)

        if active_mode == "lexical":
            hits = []
            for document in filtered_docs:
                score, pre_alias, coverage, matching = self._score_lexical(
                    document, query_terms, weights, total_weight, query_phrases, query_vector, years
                )
                if coverage < 0.44 or pre_alias < 0.44:
                    continue
                hits.append(SearchHit(document.record, score, coverage, matching))
            return sorted(hits, key=lambda hit: (-hit.score, -hit.coverage, hit.record.id))[:limit]

        if active_mode == "embedding":
            hits = []
            assert query_vec is not None and self._embed_vectors is not None
            for document in filtered_docs:
                record = document.record
                sim = max(0.0, cosine_similarity(query_vec, self._embed_vectors[record.id]))
                if sim < EMBED_MIN_SIMILARITY:
                    continue
                matching = tuple(term for term in weights if term in document.terms)
                coverage = sum(weights[term] for term in matching) / total_weight
                score = sim + (0.015 if years and record.year in years else 0.0)
                hits.append(SearchHit(record, score, coverage, matching))
            return sorted(hits, key=lambda hit: (-hit.score, -hit.coverage, hit.record.id))[:limit]

        # Chế độ hybrid: chuẩn hóa điểm lexical và embedding về [0, 1] trên tập ứng viên sau lọc rồi trộn theo trọng số.
        assert query_vec is not None and self._embed_vectors is not None
        candidates: list[tuple[_IndexedRecord, float, float, tuple[str, ...], float]] = []
        raw_lex_scores: dict[str, float] = {}
        raw_emb_scores: dict[str, float] = {}
        for document in filtered_docs:
            record = document.record
            lex_score, pre_alias, coverage, matching = self._score_lexical(
                document, query_terms, weights, total_weight, query_phrases, query_vector, years
            )
            year_bonus = 0.015 if years and record.year in years else 0.0
            base_lex = lex_score - year_bonus
            sim = max(0.0, cosine_similarity(query_vec, self._embed_vectors[record.id]))
            if (coverage >= 0.44 and pre_alias >= 0.44) or sim >= EMBED_MIN_SIMILARITY:
                candidates.append((document, base_lex, coverage, matching, sim))
                raw_lex_scores[record.id] = base_lex
                raw_emb_scores[record.id] = sim

        norm_lex = _normalize_unit(raw_lex_scores)
        norm_emb = _normalize_unit(raw_emb_scores)
        hits = []
        for document, _, coverage, matching, _ in candidates:
            record = document.record
            combined = (
                HYBRID_LEXICAL_WEIGHT * norm_lex[record.id]
                + HYBRID_EMBED_WEIGHT * norm_emb[record.id]
                + (0.015 if years and record.year in years else 0.0)
            )
            hits.append(SearchHit(record, combined, coverage, matching))
        return sorted(hits, key=lambda hit: (-hit.score, -hit.coverage, hit.record.id))[:limit]


def _read_record(item: object, index: int) -> Record:
    if not isinstance(item, dict):
        raise ValueError(f"Bản ghi {index} phải là một đối tượng JSON.")
    fields = ("id", "category", "title", "content")
    if any(not isinstance(item.get(key), str) or not item[key].strip() for key in fields):
        raise ValueError(f"Bản ghi {index} thiếu mã, chủ đề, tiêu đề hoặc nội dung hợp lệ.")
    if item["category"] not in CATEGORIES:
        raise ValueError(f"Bản ghi {index} có chủ đề không hợp lệ.")
    keywords = item.get("keywords")
    if not isinstance(keywords, list) or not keywords or any(
        not isinstance(word, str) or not word.strip() for word in keywords
    ):
        raise ValueError(f"Bản ghi {index} cần có từ khóa hợp lệ.")
    source = item.get("source")
    if not isinstance(source, dict) or any(
        not isinstance(source.get(key), str) or not source[key].strip() for key in ("title", "url")
    ):
        raise ValueError(f"Bản ghi {index} cần có tiêu đề và đường dẫn nguồn.")
    url = urlsplit(source["url"])
    if url.scheme not in {"https", "http"} or not url.hostname or url.username or url.password:
        raise ValueError(f"Bản ghi {index} có đường dẫn nguồn không hợp lệ.")
    year = item.get("year")
    if year is not None and (type(year) is not int or not 1900 <= year <= 2099):
        raise ValueError(f"Bản ghi {index} có năm không hợp lệ.")
    updated_at = item.get("updated_at", "")
    if updated_at is None:
        updated_at = ""
    if not isinstance(updated_at, str):
        raise ValueError(f"Bản ghi {index} có trường updated_at không hợp lệ.")
    return Record(
        id=item["id"].strip(),
        category=item["category"],
        title=item["title"].strip(),
        content=item["content"].strip(),
        keywords=tuple(keyword.strip() for keyword in keywords),
        source={key: source[key].strip() for key in ("title", "url")},
        year=year,
        updated_at=updated_at.strip(),
    )
