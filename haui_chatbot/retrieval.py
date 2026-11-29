"""Local, accent-insensitive information retrieval for the HaUI corpus."""

import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


CATEGORIES = frozenset({"admissions", "programs", "tuition", "campus", "contact", "student_life"})
YEAR_PATTERN = re.compile(r"\b(?:19|20)[0-9]{2}\b")

_INSTITUTION = re.compile(
    r"\b(?:truong )?(?:dai hoc cong nghiep (?:ha noi|hn)|dh cong nghiep (?:ha noi|hn)"
    r"|dhcn (?:ha noi|hn)|haui)\b"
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
    "ctdt": "chuong trinh dao tao",
    "hp": "hoc phi",
    "sv": "sinh vien",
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
_SPACED_PROGRAM_CODE = re.compile(r"\b(7[0-9]{6}) ta\b")
_IDENTIFIERS = re.compile(r"\b(?:co so [0-9]+|7[0-9]{6}[a-z]{0,3})\b")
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
    plain = _SPACED_PROGRAM_CODE.sub(r"\1ta", plain)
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


class KnowledgeBase:
    """Validated source records and a small in-memory retrieval index."""

    def __init__(self, records: tuple[Record, ...]):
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

    @classmethod
    def load(cls, path: str | Path) -> "KnowledgeBase":
        with Path(path).open(encoding="utf-8-sig") as stream:
            items = json.load(stream)
        if not isinstance(items, list):
            raise ValueError("Kho dữ liệu phải là một danh sách JSON.")
        return cls(tuple(_read_record(item, index) for index, item in enumerate(items, 1)))

    def _correct_typo(self, term: str) -> str:
        if term in self._idf or len(term) < 5 or not term.isalpha():
            return term
        close = [
            candidate for candidate in self._known_intent_terms
            if candidate.startswith(term[0]) and len(candidate) >= 4 and _one_edit_apart(term, candidate)
        ]
        return close[0] if len(close) == 1 else term

    def search(
        self,
        query: str,
        category: str | None = None,
        year: int | None = None,
        limit: int = 4,
    ) -> list[SearchHit]:
        """Return evidence ranked from strongest to weakest, excluding other years."""
        # Academic years have a primary year. A date range is not a request to compare years.
        year_text = _ACADEMIC_YEAR.sub(_academic_year, query)
        years = {year} if year is not None else {int(match) for match in YEAR_PATTERN.findall(year_text)}
        query_terms = tuple(self._correct_typo(term) for term in _terms(query))
        if not query_terms or limit <= 0:
            return []
        weights = {term: self._idf.get(term, 1 + math.log(len(self.records) + 1)) for term in query_terms}
        total_weight = sum(weights.values())
        query_phrases = _phrases(query_terms)
        query_vector = _unit_vector(_ngrams(query_terms), self._gram_idf)
        identifiers = frozenset(_IDENTIFIERS.findall(" ".join(query_terms)))
        hits = []
        for document in self._documents:
            record = document.record
            if category is not None and record.category != category:
                continue
            if years and record.year is not None and record.year not in years:
                continue
            if identifiers and not identifiers & document.identifiers:
                continue
            matching = tuple(term for term in weights if term in document.terms)
            coverage = sum(weights[term] for term in matching) / total_weight
            if coverage < 0.44:
                continue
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
            score = 0.46 * coverage + (0.25 * intent + 0.18 * lexical) / total_weight + 0.05 * phrase + 0.06 * cosine
            if score < 0.44:
                continue
            # A curated verbatim alias is stronger evidence than matching isolated words.
            score = 0.9 * score + 0.085 * (query_terms in document.aliases)
            if years and record.year in years:
                score += 0.015
            hits.append(SearchHit(record, score, coverage, matching))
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
    return Record(
        id=item["id"].strip(),
        category=item["category"],
        title=item["title"].strip(),
        content=item["content"].strip(),
        keywords=tuple(keyword.strip() for keyword in keywords),
        source={key: source[key].strip() for key in ("title", "url")},
        year=year,
    )
