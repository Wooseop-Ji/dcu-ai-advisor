"""학사 규정 조항(data/rules/articles.jsonl) 읽기와 검색. 자료는 scripts/fetch_rules.py 가 만든다.

- 학번을 주면 그 학번 운영기준과 모든 학번 공통 규정만 찾는다. 다른 학번 기준은 나오지 않는다.
- 검색은 BM25(단어 + 한글 두 글자 조각)로, 외부 API 없이 서버 안에서 한다.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache

from .data import DATA

ARTICLES = DATA / "rules" / "articles.jsonl"
KIND_LABEL = {"regulation": "규정", "guide": "학사안내", "handbook": "운영기준"}

# 학생들이 쓰는 줄임말 → 규정에 나오는 말
ALIASES = {
    "복전": "복수전공", "부전": "부전공", "연전": "연계전공", "융전": "융합전공", "조졸": "조기졸업",
    "졸논": "졸업논문", "학고": "학사경고", "졸업유예": "학사학위취득 유예", "졸유": "학사학위취득 유예",
    "수포": "수강포기", "드랍": "수강포기", "군휴학": "입영휴학", "군대": "군 복무 입영", "과 옮기": "전과",
    "전필": "전공필수", "전선": "전공선택", "교필": "교양필수", "교선": "교양선택", "평점": "평점평균",
    "몇 학점까지": "이수학점 기준학점 원칙",
}


# 절 제목에 없지만 그 절이 정하는 말 (운영기준 "다. 교양과목"이 교양필수·교양선택 기준이다)
HEADING_TERMS = {"교양과목": "교양과목 교양필수 교양선택"}


@dataclass(frozen=True)
class Article:
    id: str
    kind: str                 # regulation(전자규정집) / guide(학사안내 페이지) / handbook(학번별 운영기준)
    source: str               # 규정 이름 또는 안내 제목
    chapter: str
    article: str              # 제14조, 3. 교육과정의 이수 다. …
    heading: str
    text: str
    years: tuple[int, ...] | None  # 적용 학번. None 이면 모든 학번
    url: str
    revised: str              # 개정일 (규정만)
    collected: str            # 학교 사이트에서 받은 날
    contact: str              # 담당부서 전화번호 (안내 페이지만)

    @property
    def is_addendum(self) -> bool:
        return self.article.startswith("부칙")

    @property
    def citation(self) -> str:
        """화면에 보여 줄 출처. 예: 학칙 시행세칙 제14조(재수강 및 학점포기)"""
        if self.kind == "regulation":
            return f"{self.source} {self.article}({self.heading})"
        if self.kind == "handbook":
            return f"{self.source} {self.article} {self.heading}" if self.heading not in self.article \
                else f"{self.source} {self.article}"
        return f"{self.source} > {self.heading}"

    def applies_to(self, year: int | None) -> bool:
        return year is None or self.years is None or year in self.years

    def to_dict(self) -> dict:
        return {**asdict(self), "citation": self.citation}


@dataclass(frozen=True)
class Hit:
    article: Article
    score: float


@lru_cache(maxsize=1)
def articles() -> tuple[Article, ...]:
    with ARTICLES.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return tuple(Article(**{**r, "years": tuple(r["years"]) if r["years"] else None}) for r in rows)


def get(article_id: str) -> Article | None:
    return next((a for a in articles() if a.id == article_id), None)


_WORD = re.compile(r"[0-9A-Za-z가-힣]+")


def tokenize(text: str) -> list[str]:
    """단어와 한글 두 글자 조각. 조사가 붙거나 띄어쓰기가 달라도 부분적으로 맞는다."""
    out = []
    for w in _WORD.findall(text.lower()):
        if len(w) == 1 and re.match(r"[가-힣]", w):  # "한", "수", "및" 처럼 뜻이 없는 한 글자
            continue
        out.append(w)
        if len(w) > 2 and re.search(r"[가-힣]", w):
            out += [w[i:i + 2] for i in range(len(w) - 1)]
    return out


# 어느 질문에나 붙는 말. 남겨 두면 "몇 … 할 수 있나요?" 꼴의 FAQ가 내용과 상관없이 올라온다
_FILLER = re.compile(
    r"몇|까지|싶\S*|(할|될|들을|받을|갈|쓸)\s*수\s*(가\s*)?(있|없)\S*"
    r"|어떻게|어떡\S*|어디\S*|언제\S*|무엇\S*|무슨|뭐\S*|뭘|왜|얼마나|얼마|꼭|혹시|궁금\S*|알려\S*"
    r"|(해야|들어야|써야|되어야|돼야)\s*(하|되|돼|해|함)\S*|(하|되|인|한|있|없)(나요|가요|는지|는지요)|(해|돼|되|됨|하면|되면|받으면)(요)?(?=[\s?.!]|$)"
)


def query_terms(query: str) -> list[str]:
    """검색어 목록. 붙여 쓴 말과도 맞도록 이웃한 두 낱말을 이은 것도 넣는다 (성적 포기 → 성적포기)."""
    text = strip_filler(expand(query))
    words = _WORD.findall(text.lower())
    return list(dict.fromkeys(tokenize(text) + [t for a, b in zip(words, words[1:]) for t in tokenize(a + b)]))


def strip_filler(query: str) -> str:
    """질문투 표현을 뺀다. 남는 말이 없으면 원래 질문을 쓴다."""
    rest = _FILLER.sub(" ", query)
    return rest if _WORD.search(rest) else query


def expand(query: str) -> str:
    """줄임말이 있으면 규정 용어를 덧붙인다."""
    flat = query.replace(" ", "")
    return " ".join([query, *(full for short, full in ALIASES.items()
                              if short.replace(" ", "") in flat and full.replace(" ", "") not in flat)])


class _Index:
    """BM25. 제목은 본문보다 질문과 바로 맞닿으므로 여러 번 센다."""

    K1, B, HEADING_WEIGHT = 1.4, 0.6, 3

    def __init__(self, docs: list[Article], by_year: bool):
        self.docs, self.by_year = docs, by_year
        # 운영기준 표는 교양필수·교양선택을 교필·교선으로 줄여 쓴다
        self.tfs = [Counter(tokenize(a.text.replace("교필", "교양필수").replace("교선", "교양선택")) + tokenize(a.source)
                            + tokenize(HEADING_TERMS.get(a.heading, a.heading)) * self.HEADING_WEIGHT) for a in docs]
        self.lens = [tf.total() for tf in self.tfs]
        self.avg = sum(self.lens) / max(1, len(docs))
        df = Counter(t for tf in self.tfs for t in tf)
        self.idf = {t: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    def search(self, query: str) -> list[Hit]:
        terms = [t for t in query_terms(query) if t in self.idf]
        hits = []
        for a, tf, length in zip(self.docs, self.tfs, self.lens):
            norm = self.K1 * (1 - self.B + self.B * length / self.avg)
            s = sum(self.idf[t] * tf[t] * (self.K1 + 1) / (tf[t] + norm) for t in terms if t in tf)
            if a.is_addendum:
                s *= 0.5  # 학과 개편 이력이 대부분이라, 본칙에 답이 없을 때만 올라오게 한다
            elif a.kind == "handbook" and self.by_year:
                s *= 1.5  # 그 학번에만 적용되는 기준이 공통 안내보다 정확하다
            if s > 0:
                hits.append(Hit(a, round(s, 3)))
        return sorted(hits, key=lambda h: (-h.score, h.article.id))


@lru_cache(maxsize=16)
def _index(year: int | None) -> _Index:
    return _Index([a for a in articles() if a.applies_to(year)], year is not None)


def search(query: str, year: int | None = None, limit: int = 6) -> list[Hit]:
    """질문과 가까운 조항. year(입학년도)를 주면 그 학번에 적용되는 것만."""
    return _index(year).search(query)[:max(1, limit)]
