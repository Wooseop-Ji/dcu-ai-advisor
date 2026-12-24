"""학사 규정 자료와 검색: 자료가 온전한지, 학번이 섞이지 않는지, 학생 질문에 맞는 조항이 나오는지."""

import re

import pytest

from sugang import cli, rules

YEARS = range(2020, 2027)

# (학번, 질문, 상위 5개 안에 하나는 있어야 할 조항 id 앞부분)
CASES = [
    (2024, "재수강은 몇 번까지 할 수 있어?", ["reg-1011-제14조"]),
    (2024, "C+ 받은 과목 재수강 돼?", ["reg-1011-제14조"]),
    (2023, "한 학기에 최대 몇 학점까지 들을 수 있어?", ["reg-1010-제39조", "guide-수강신청-6"]),
    (2023, "최소 몇 학점은 신청해야 돼?", ["reg-1011-제8조", "guide-수강신청-6", "guide-수강신청-faq3"]),
    (2025, "평점 4.0 넘으면 학점 더 들을 수 있나요", ["reg-1010-제39조", "guide-수강신청-6", "guide-수강신청-faq7"]),
    (2022, "학고 받으면 어떻게 돼?", ["reg-1010-제36조", "reg-1011-제23조의3", "guide-시험과성적평가-5"]),
    (2022, "수강포기 언제까지 할 수 있어?", ["reg-1011-제15조", "guide-수강포기-"]),
    (2024, "휴학은 최대 몇 학기까지 가능해?", ["reg-1010-제22조", "reg-1011-제32조", "guide-휴학복학안내-"]),
    (2026, "신입생도 휴학할 수 있어?", ["guide-휴학복학안내-", "reg-1011-제32조"]),
    (2021, "군대 갔다 오면 복학 언제 해야 돼?", ["reg-1011-제36조", "guide-휴학복학안내-"]),
    (2021, "조졸 하려면 평점 몇 이상이어야 해?", ["reg-1084-", "guide-조기졸업안내-", "reg-1010-제3조의2"]),
    (2023, "복전 신청은 언제 해?", ["reg-1082-제3조", "reg-1082-제5조", "guide-복수전공연계전공안내-1"]),
    (2023, "복수전공 포기하면 들은 학점은 어떻게 돼?", ["guide-복수전공연계전공안내-faq3", "guide-졸업요건안내-faq3", "hb-2023-3-마"]),
    (2024, "부전공은 몇 학점 들어야 해?", ["reg-1080-제5조", "guide-부전공안내-", "hb-2024-3-사"]),
    (2025, "전과는 몇 학년 때 할 수 있어?", ["reg-1010-제20조", "reg-1011-제39조", "reg-1011-제40조", "guide-전과안내-"]),
    (2020, "계절학기 최대 몇 학점?", ["reg-1078-", "guide-계절학기-"]),
    (2020, "졸업인증제 안 하면 졸업 못 해?", ["reg-1511-", "guide-졸업인증제안내-"]),
    (2020, "졸업논문 꼭 써야 하나요?", ["reg-1010-제43조", "guide-졸업요건안내-2", "guide-조기졸업안내-faq5"]),
    (2026, "크로스리스팅 과목은 몇 학점까지 전공으로 인정돼?", ["hb-2026-3-라", "guide-크로스리스팅-"]),
    (2026, "교양필수 뭐 들어야 해?", ["hb-2026-3-다"]),
    (2022, "교양필수 뭐 들어야 해?", ["hb-2022-3-다"]),
    (2023, "폐지된 전공필수 과목은 어떻게 해?", ["hb-2023-4", "reg-1011-제2조"]),
    (2024, "아파서 결석하면 출석 인정돼?", ["reg-1011-제23조의2", "guide-출석인정-"]),
    (2021, "졸업유예 신청할 수 있어?", ["reg-1010-제44조의4", "guide-학사학위취득유예졸업연기안내-"]),
    (2025, "F 받은 과목도 평점에 들어가?", ["guide-시험과성적평가-", "reg-1010-제35조", "reg-1011-제23조"]),
]


def test_articles_are_complete():
    arts = rules.articles()
    assert len(arts) > 700
    assert len({a.id for a in arts}) == len(arts)
    for a in arts:
        assert a.text.strip() and a.source and a.heading and a.collected, a.id
        assert a.url.startswith("https://") and "cu.ac.kr" in a.url, a.id
        assert not re.search(r"</?[a-z]+|&nbsp;", a.heading + a.text), a.id
        if a.kind == "regulation":
            assert re.fullmatch(r"20\d\d-\d\d-\d\d", a.revised), a.id


def test_main_articles_are_not_mixed_with_addenda():
    """부칙의 '제1조(시행일)'가 본칙 제1조로 들어오면 안 된다."""
    for a in rules.articles():
        if a.kind == "regulation" and not a.is_addendum:
            assert "시행일" not in a.heading, a.id


def test_known_facts():
    text = rules.get("reg-1011-제14조").text
    assert "C+등급 이하" in text and "1회" in text and "94점" in text
    assert "17학점" in rules.get("reg-1010-제39조").text


@pytest.mark.parametrize("year", YEARS)
def test_year_isolation(year):
    """그 학번 운영기준은 있고, 다른 학번 운영기준은 하나도 나오지 않는다."""
    hits = [h.article for h in rules.search("교양필수 전공 졸업 복수전공 이수학점", year, limit=1000)]
    books = [a for a in hits if a.kind == "handbook"]
    assert books and all(a.years == (year,) for a in books)
    assert any(a.kind == "regulation" for a in hits)


@pytest.mark.parametrize("year,query,expected", CASES, ids=[f"{y}-{q}" for y, q, _ in CASES])
def test_search_finds_article(year, query, expected):
    ids = [h.article.id for h in rules.search(query, year, limit=5)]
    assert any(i.startswith(e) for i in ids for e in expected), ids


def test_equal_table_cells_are_kept():
    """옆 칸과 값이 같아도 합치지 않는다 (주전공 39 | 복수전공 39)."""
    assert "39 | 39 | -" in rules.get("guide-복수전공연계전공안내-2").text


def test_no_match_returns_empty():
    assert rules.search("zzzz qqqq", 2024) == []


def test_cli_rules(capsys):
    assert cli.main(["rules", "재수강", "횟수", "--year", "2024"]) == 0
    out = capsys.readouterr().out
    assert "학칙 시행세칙 제14조" in out and "cu.ac.kr" in out
    assert cli.main(["rules", "재수강", "--json"]) == 0
    assert '"citation"' in capsys.readouterr().out
