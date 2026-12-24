"""교육과정이 바뀌면서 이전 학번에 적용되는 경과조치.

근거: 「교육과정편성 및 운영 규정」 부칙 (data/rules/articles.jsonl)
- 2025-01-01 시행(reg-1793-부칙53): 2024학번 이전이 듣지 못한 '진로와취업을위한전공별직업윤리'는 이수하지 않아도 된다.
- 2025-03-01 시행(reg-1793-부칙54): 2024학번 이전이 2024학년도까지 듣지 못한
  건학이념 과목은 새 과목으로, AI·SW 학과선정은 AI활용창의적문제해결(사범대·의대는 다른 과목)로 이수하고,
  AI·SW 계열필수는 인문사회·예체능계열과 간호대학이면 이수하지 않아도 된다.
- 2026-03-01 시행(reg-1793-부칙57): 2025학번 이전이 2025학년도까지 듣지 못한
  문제해결과컴퓨팅적사고(사범대는 교사와인성교육도)는 새 과목으로 이수한다.
유스티노자유대학·경북미래라이프대학은 단과대학 규정을 따르므로 교양 경과조치를 적용하지 않는다.

학사안내 '졸업요건안내' FAQ에 따라 2023학번 이전 자연공학계열도 AI활용앱프로그래밍을 계열필수로 들을 수 있다.

이미 들은 예전 과목은 그대로 인정한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .data import Course

OWN_RULES = ("유스티노자유대학", "경북미래라이프대학")
WAIVED_MAJOR = "진로와취업을위한전공별직업윤리"
SELECTED = "학과선정"
ADDED_FIELD_COURSE = "AI활용앱프로그래밍"
SELECTED_COURSE = {"사범대학": "AI시대의디지털교육", "의과대학": "인공지능과건강관리"}


def nospace(s: str) -> str:
    return "".join(s.split())


@dataclass(frozen=True)
class Transition:
    """한 학번·학과에 적용되는 경과조치. 과목 이름은 모두 공백을 뺀 형태."""
    replaced: dict[str, str] = field(default_factory=dict)  # 예전 과목 → 대신 들을 과목
    selected: str = ""             # AI·SW 학과선정으로 들을 과목 (바뀌지 않은 학번이면 빈 문자열)
    waives_field_aisw: bool = False  # AI·SW 계열필수를 듣지 않아도 되는지
    waived_major: str = ""         # 듣지 않아도 되는 전공필수

    def canonical(self, name: str) -> str:
        """예전 과목과 새 과목을 같은 과목으로 보기 위한 이름."""
        return self.replaced.get(nospace(name), nospace(name))


def transition_for(year: int, college: str, field_name: str) -> Transition:
    waived = WAIVED_MAJOR if year <= 2024 else ""
    if college in OWN_RULES or year > 2025:
        return Transition(waived_major=waived)
    replaced = {"문제해결과컴퓨팅적사고": "인공지능시대의컴퓨팅적사고", "교사와인성교육": "교사의인성과윤리"}
    if year == 2025:
        return Transition(replaced)
    replaced |= {"가톨릭사상": "참삶의길Ⅰ", "참삶의길": "참삶의길Ⅱ"}
    return Transition(replaced, SELECTED_COURSE.get(college, "AI활용창의적문제해결"),
                      nospace(field_name) != "자연공학" or college == "간호대학", waived)


def with_new_courses(generals: list[Course], newest: list[Course], t: Transition) -> list[Course]:
    """그 학번 교양 목록에 대신 들을 새 과목을 더한다. 영역은 예전 과목의 것을 따른다."""
    out = {c.code: c for c in generals}

    def add(new_name: str, old: Course | None) -> None:
        for c in newest if old else ():
            if nospace(c.name) == new_name and c.code not in out:
                out[c.code] = replace(c, section=old.section, area=old.area)

    for old_name, new_name in t.replaced.items():
        add(new_name, next((c for c in generals if nospace(c.name) == old_name), None))
    if t.selected:
        add(t.selected, next((c for c in generals if SELECTED in nospace(c.area)), None))
        if not t.waives_field_aisw:
            add(ADDED_FIELD_COURSE, next((c for c in generals if "계열필수" in nospace(c.area)), None))
    return list(out.values())
