"""교육과정 데이터(data/curriculum, data/requirements)와 사용자 이수 상태(data/user)를 읽고 쓴다."""

from __future__ import annotations

import csv
import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .transitions import Transition, transition_for, with_new_courses

DATA = Path(__file__).resolve().parents[2] / "data"
DEFAULT_DEPT = "컴퓨터공학전공"


@dataclass(frozen=True)
class Course:
    code: str
    name: str
    credits: float
    category: str          # 전공필수/전공선택/교직/크로스리스팅/교양
    year: str = ""         # 권장 학년 (전공)
    semester: str = ""     # 개설 학기
    section: str = ""      # 교양 영역 (예: 기초교양-외국어)
    area: str = ""         # 교양 과목영역 원문
    name_en: str = ""
    note: str = ""

    @property
    def is_major(self) -> bool:
        return self.category != "교양"


@dataclass
class Catalog:
    year: int
    majors: list[Course]
    generals: list[Course]
    credits: dict          # requirements/<year>/<학과>.toml
    certification: dict    # certification.toml 의 공통 요건 + 이 학과의 학과지정요건(없으면 빈 dict)
    dept: str = DEFAULT_DEPT
    college: str = ""
    transition: Transition = field(default_factory=Transition)  # 이전 학번에 적용되는 경과조치

    def by_code(self) -> dict[str, Course]:
        return {c.code: c for c in self.generals + self.majors}


def _year_dirs() -> list[Path]:
    return sorted((p for p in (DATA / "curriculum").iterdir() if p.name.isdigit()), key=lambda p: int(p.name))


def departments() -> dict[str, dict]:
    """지원 학과 → {college, school, field, file, years}. 각 연도 departments.json(fetch_dcu.py 생성)을 합친다."""
    out: dict[str, dict] = {}
    for d in _year_dirs():
        info = json.loads((d / "departments.json").read_text(encoding="utf-8"))
        for x in info["departments"]:
            item = out.setdefault(x["name"], {"years": []})
            item.update(college=x["college"], school=x["school"], field=x["field"], file=x["file"])
            item["years"].append(int(d.name))
    return out


def available_years(dept: str = DEFAULT_DEPT) -> list[int]:
    return departments().get(dept, {}).get("years", [])


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _load_generals(year: int) -> list[Course]:
    generals: dict[str, Course] = {}
    for r in _read_csv(DATA / "curriculum" / str(year) / "general_courses.csv"):
        if r["code"] in generals:  # 같은 과목이 여러 학기에 나오면 학기만 합친다
            old = generals[r["code"]]
            generals[r["code"]] = Course(**{**old.__dict__, "semester": f"{old.semester}, {r['semester']}"})
            continue
        generals[r["code"]] = Course(
            code=r["code"], name=r["name"], credits=float(r["credits"] or 0), category="교양",
            semester=r["semester"], section=r["section"], area=r["area"], note=r["dept"])
    return list(generals.values())


def load_catalog(year: int, dept: str = DEFAULT_DEPT) -> Catalog:
    base = DATA / "curriculum" / str(year)
    info = next((x for x in json.loads((base / "departments.json").read_text(encoding="utf-8"))["departments"]
                 if x["name"] == dept), None)
    if info is None:
        raise FileNotFoundError(f"{year}학번 {dept} 교육과정 자료가 없습니다")
    majors = [
        Course(code=r["code"], name=r["name"], credits=float(r["credits"]),
               category=r["category"], year=r["year"], semester=r["semester"],
               name_en=r["name_en"], note=r["note"])
        for r in _read_csv(base / "majors" / f"{info['file']}.csv")
    ]
    generals = _load_generals(year)
    transition = transition_for(year, info["college"], info["field"])
    if transition.replaced:
        generals = with_new_courses(generals, _load_generals(int(_year_dirs()[-1].name)), transition)
    req = DATA / "requirements"
    with (req / str(year) / f"{info['file']}.toml").open("rb") as f:
        credits = tomllib.load(f)
    with (req / "certification.toml").open("rb") as f:
        cert = tomllib.load(f)
    dept_cert = cert.get("department", {}).get(dept, {})
    # 사회봉사 기준이 다른 학과(예: 유스티노자유대학 12시간)는 학과 항목의 social_service 로 덮어쓴다
    certification = {"social_service": {**cert.get("social_service", {}), **dept_cert.get("social_service", {})},
                     "department": {k: v for k, v in dept_cert.items() if k != "social_service"}}
    return Catalog(year, majors, generals, credits, certification, dept, info["college"], transition)


@dataclass
class UserState:
    """사용자가 체크한 이수 과목과 졸업인증 항목. data/user/taken_<학번>.json 에 저장."""
    year: int
    taken: set[str] = field(default_factory=set)
    extra_credits: float = 0.0          # 목록에 없는 과목(일반선택 등) 학점
    cert: dict[str, bool] = field(default_factory=dict)

    @property
    def path(self) -> Path:
        return DATA / "user" / f"taken_{self.year}.json"

    @classmethod
    def load(cls, year: int) -> "UserState":
        state = cls(year)
        if state.path.exists():
            raw = json.loads(state.path.read_text(encoding="utf-8"))
            state.taken = set(raw.get("taken", []))
            state.extra_credits = float(raw.get("extra_credits", 0))
            state.cert = dict(raw.get("cert", {}))
        return state

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "taken": sorted(self.taken),
            "extra_credits": self.extra_credits,
            "cert": self.cert,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
