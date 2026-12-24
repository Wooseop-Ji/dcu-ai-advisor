"""대구가톨릭대학교 교육과정편람에서 학과(전공)별 교육과정과 졸업학점 기준을 받아 정리한다.

사용법:
    uv run python scripts/fetch_dcu.py                          # 2020~2026학번, 모든 학과
    uv run python scripts/fetch_dcu.py --years 2026 --dept 컴퓨터공학전공
    uv run python scripts/fetch_dcu.py --refresh                # 교양·기준표 HWP도 다시 받기

결과:
    data/raw/<연도>/                      받은 원본 (교양·기준표 HTML·HWP·XHTML, 학과 페이지의 표)
    data/curriculum/<연도>/general_courses.csv        교양 과목 (학교 공통)
    data/curriculum/<연도>/majors/<학과>.csv          학과 과목 (학부 1학년 공통 과목 포함)
    data/curriculum/<연도>/departments.json           지원 학과 목록과 빠진 학과(이유)
    data/requirements/<연도>/<학과>.toml              졸업학점 기준(영역별 최소 학점)

지원하는 학과: 편람에 과목표와 [별표1] 기준표 행이 모두 있고, 졸업학점이 100~140학점(4년제)인 곳.

HWP 변환에는 pyhwp(hwp5html)를 쓴다. pyhwp는 최신 파이썬을 지원하지 않아
`uvx --python 3.11 --with six --from pyhwp hwp5html` 로 따로 실행한다.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://blue.cu.ac.kr"
HANDBOOK = BASE + "/DCU_Edu/SCH/Action/BZ_SUE145R01.do"
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CURRICULUM = ROOT / "data" / "curriculum"
REQUIREMENTS = ROOT / "data" / "requirements"

# 교육과정편람 트리에서 찾을 공통 문서 노드 → 저장할 파일 이름
COMMON = {
    "Ⅱ. 교육과정편성 및 운영기준": "rules",
    "Ⅲ. 교양교육과정": "general",
}
MAJOR_ROOT = "전공과정"     # "Ⅴ. 전공과정" 아래가 학과 노드
MIN_COURSES = 5            # 이보다 과목이 적으면 학과 과목표로 보지 않는다
CREDIT_RANGE = (100, 140)  # 4년제 학과만 (5·6년제·2년제 과정은 학기 칸이 달라 아직 지원하지 않음)

MAJOR_FIELDS = ["year", "semester", "category", "code", "name", "name_en",
                "credits", "hours", "note", "source"]
GENERAL_FIELDS = ["section", "semester", "code", "name", "dept", "credits",
                  "kind", "area"]


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sugang-fetch)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def fetch_text(url: str) -> str:
    return fetch(url).decode("cp949", errors="replace")


def text_of(fragment: str) -> str:
    fragment = re.sub(r"(?i)<br\s*/?>", " ", fragment)
    fragment = html.unescape(re.sub(r"<[^>]+>", " ", fragment))
    fragment = re.sub(r"[-]", "·", fragment)  # HWP 기호 글꼴의 사용자 정의 문자(예: AI·SW의 가운뎃점)
    return re.sub(r"\s+", " ", fragment).strip()


# ---------------------------------------------------------------- 트리 탐색

def tree_nodes(year: int) -> list[dict]:
    """편람 트리(jstree JSON)의 노드: id, parent, text, url, path(루트부터 이름 목록)."""
    page = fetch_text(f"{HANDBOOK}?SYS=SCH&SUBSYS=SUE&YEAR={year}&SEQ=1&VIEW_YN=N&DCU_POPUP=Y")
    nodes = []
    for blk in page.split('{ "id"')[1:]:
        blk = '"id"' + blk
        get = lambda k: (re.search(rf'"{k}"\s*:\s*"([^"]*)"', blk) or [None, ""])[1]
        href = re.search(r'"href"\s*:\s*"([^"]+)"', blk)
        nodes.append({"id": get("id"), "parent": get("parent"), "text": get("text").strip(),
                      "url": BASE + href.group(1).replace("\\", "") + "&DCU_POPUP=Y" if href else ""})
    by_id = {n["id"]: n for n in nodes}
    for n in nodes:
        path, cur = [], n
        while cur:
            path.append(cur["text"])
            cur = by_id.get(cur["parent"]) if cur["parent"] != cur["id"] else None
        n["path"] = path[::-1][1:]  # 맨 앞 "<연도> 학번 교육과정" 루트는 뺀다
    return nodes


def safe_name(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", name)


def norm_dept(name: str) -> str:
    """학과 이름 비교용: 공백 제거, 전각 기호를 반각으로."""
    name = "".join(name.split()).replace("＆", "&")
    return re.sub("[·ㆍ․‧•]", "·", name)  # 가운뎃점 모양 문자(HWP마다 다름)를 하나로


# ---------------------------------------------------------------- 전공 과목표

def split_name(full: str) -> tuple[str, str]:
    """'자료구조(Data Structures)' → ('자료구조', 'Data Structures')"""
    m = re.match(r"^(.*?)\(([A-Za-z][^()]*(?:\([^()]*\)[^()]*)*)\)\s*$", full)
    return (m.group(1).strip(), m.group(2).strip()) if m else (full, "")


def parse_major_page(page: str, source: str) -> list[dict]:
    rows = []
    for table in re.findall(r"(?is)<table.*?</table>", page):
        for tr in re.findall(r"(?is)<tr.*?</tr>", table):
            cells = [text_of(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]
            if len(cells) != 8 or not re.fullmatch(r"\d{6}", cells[3]):
                continue
            year, semester, category, code, full, credits, hours, note = cells
            if not category.startswith(("전공", "교직")):  # CROSS-LISTING: 3번째 칸이 개설학과
                note = f"크로스리스팅({category}) {note}".strip()
                category = "크로스리스팅"
            name, name_en = split_name(full)
            rows.append(dict(year=year, semester=semester, category=category, code=code,
                             name=name, name_en=name_en, credits=float(credits),
                             hours=hours, note=note, source=source))
    return rows


# ---------------------------------------------------------------- HWP 첨부

def download_hwp(page: str, dest_dir: Path, stem: str) -> Path | None:
    m = re.search(r"curr-file-download'\s+href=([^\s>]+)", page)
    if not m:
        return None
    url = m.group(1).strip("'\"")
    head, name = url.rsplit("/", 1)
    url = head + "/" + urllib.parse.quote(name)  # 서버는 UTF-8 퍼센트 인코딩만 받는다
    dest = dest_dir / f"{stem}.hwp"
    dest.write_bytes(fetch(url))
    if not dest.read_bytes().startswith(b"\xd0\xcf\x11\xe0"):  # OLE(HWP 5.0) 시그니처
        print(f"  ! {stem}.hwp 가 HWP 파일이 아닙니다: {url}", file=sys.stderr)
        return None
    return dest


def hwp_to_xhtml(hwp: Path) -> Path | None:
    out_dir = hwp.with_suffix("")  # rules.hwp → rules/
    if out_dir.exists():
        shutil.rmtree(out_dir)
    cmd = ["uvx", "--python", "3.11", "--with", "six", "--from", "pyhwp",
           "hwp5html", "--output", str(out_dir), str(hwp)]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    xhtml = out_dir / "index.xhtml"
    if result.returncode != 0 or not xhtml.exists():
        print(f"  ! HWP 변환 실패 ({hwp.name}): {result.stderr[-500:]}", file=sys.stderr)
        return None
    return xhtml


def xhtml_blocks(xhtml: str):
    """문서 순서대로 ('text', 문단) 또는 ('table', 행 목록)을 낸다. 행은 rowspan/colspan을 펼친 칸 목록."""
    pos = 0
    for m in re.finditer(r"(?is)<table.*?</table>", xhtml):
        for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", xhtml[pos:m.start()]):
            if (t := text_of(p)):
                yield "text", t
        yield "table", expand_table(m.group(0))
        pos = m.end()
    for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", xhtml[pos:]):
        if (t := text_of(p)):
            yield "text", t


def expand_table(table: str) -> list[list[str]]:
    grid: list[list[str]] = []
    pending: dict[int, tuple[str, int]] = {}  # 열 → (값, 남은 행 수)
    for tr in re.findall(r"(?is)<tr.*?</tr>", table):
        row: list[str] = []
        col = 0
        cells = re.findall(r"(?is)<td([^>]*)>(.*?)</td>", tr)
        it = iter(cells)
        while True:
            if col in pending:
                value, left = pending.pop(col)
                row.append(value)
                if left > 1:
                    pending[col] = (value, left - 1)
                col += 1
                continue
            try:
                attrs, body = next(it)
            except StopIteration:
                break
            value = text_of(body)
            cs = int((re.search(r'colspan="(\d+)"', attrs) or [0, 1])[1])
            rs = int((re.search(r'rowspan="(\d+)"', attrs) or [0, 1])[1])
            for _ in range(cs):
                row.append(value)
                if rs > 1:
                    pending[col] = (value, rs - 1)
                col += 1
        grid.append(row)
    return grid


def tables_to_text(xhtml: str) -> str:
    out = []
    for kind, block in xhtml_blocks(xhtml):
        if kind == "text":
            out.append(block)
        else:
            out.append("\n".join(" | ".join(r) for r in block))
            out.append("")
    return "\n".join(out)


def parse_general(xhtml: str) -> list[dict]:
    """교양교육과정 문서의 교과목 표를 '【 영역-소영역 】' 제목과 함께 읽는다."""
    rows, section = [], ""
    for kind, block in xhtml_blocks(xhtml):
        if kind == "text":
            if (m := re.search(r"【\s*(.+?)\s*】", block)):
                section = re.sub(r"\(\s*\d+\s*과목\s*\).*", "", m.group(1))
                section = re.sub(r"\s*-\s*", "-", section).strip(" -")
            continue
        header = [re.sub(r"\s", "", c) for c in block[0]] if block else []
        if "과목번호" not in header:
            continue
        idx = {h: i for i, h in enumerate(header)}
        for r in block[1:]:
            code = r[idx["과목번호"]].strip() if len(r) > idx["과목번호"] else ""
            if not re.fullmatch(r"\d{6}", code):
                continue
            get = lambda h: r[idx[h]].strip() if h in idx and idx[h] < len(r) else ""
            rows.append(dict(section=section, semester=get("개설학기"), code=code,
                             name=get("과목명"), dept=get("강의지원학과"),
                             credits=get("학점"), kind=get("과목유형"), area=get("과목영역")))
    return rows


# ---------------------------------------------------------------- 졸업학점 기준표

SECTION_KEYS = {"교양필수": "liberal_arts", "전공": "major", "학문기초": "academic_basics"}


def parse_requirements(xhtml: str, year: int) -> dict[str, dict]:
    """[별표1] 학과(전공)별 계열 및 이수학점 기준표의 모든 학과 행을 읽는다.

    연도마다 열 구성이 달라서, 머리행(여러 줄)을 이어 붙여 열 이름을 만든다.
    돌려주는 값: norm_dept(학과명) → {"name", "field", "graduation_credits", "sections"}
    """
    out: dict[str, dict] = {}
    for kind, table in xhtml_blocks(xhtml):
        if kind != "table" or not table or not table[0] or "학과(전공)명" not in table[0][0]:
            continue
        # 일부 페이지는 이름 칸이 2칸(colspan)이라 펼치면 첫 칸이 두 번 나온다
        table = [r[:1] + r[2:] if len(r) > 1 and r[1] == r[0] else r for r in table]
        n_head = next((i for i, r in enumerate(table) if r and "학과(전공)명" not in r[0]), len(table))
        header = table[:n_head]
        width = len(header[0])
        # 2014학번 등 일부 연도 표에는 '계열' 열이 없다
        has_field = any("계열" in re.sub(r"\s+", "", h[1]) for h in header if len(h) > 1)
        for cells in table[n_head:]:
            if not cells or not cells[0].strip():
                continue
            sections: dict[str, dict[str, int]] = {}
            grad = 0
            for col in range(2 if has_field else 1, min(width, len(cells))):
                parts = []
                for h in header:
                    p = re.sub(r"\s+", "", h[col]) if col < len(h) else ""
                    if p and p not in parts:
                        parts.append(p)
                value = cells[col].strip()
                if not re.fullmatch(r"\d+", value):
                    continue
                if parts[0] == "졸업학점":
                    grad = int(value)
                    continue
                sec = SECTION_KEYS.get(parts[0], parts[0])
                leaf = "/".join(parts[1:]) or parts[0]
                # 교양 '타계열' 칸이 둘로 나뉜 행(2020~2021학번 일부)은 앞 칸이 기준 학점이라 덮어쓰지 않는다.
                # 전공 칸은 반대로 뒤 칸이 맞다(2021학번 예술치료학과 복수전공[타] 42).
                items = sections.setdefault(sec, {})
                if not (sec == "liberal_arts" and leaf in items):
                    items[leaf] = int(value)
            name = " ".join(cells[0].split())
            out.setdefault(norm_dept(name), {"name": name, "field": cells[1] if has_field else "",
                                             "graduation_credits": grad, "sections": sections})
    return out


def requirements_toml(req: dict, dept: str, year: int) -> str:
    lines = [
        "# fetch_dcu.py 가 [별표1] 학과(전공)별 계열 및 이수학점 기준표에서 자동 생성",
        "# 열 이름은 원문 표 머리행을 '/'로 이은 것. 원문: data/raw/%d/rules_tables.txt" % year,
        f"year = {year}",
        f'department = "{dept}"',
        f'field = "{req["field"]}"',
        f"graduation_credits = {req['graduation_credits']}",
    ]
    for sec, items in req["sections"].items():
        # 영문 키는 그대로, 한글 등은 따옴표로 감싼다(TOML 표 이름 규칙)
        lines.append(f"\n[{sec}]" if re.fullmatch(r"[A-Za-z0-9_-]+", sec) else f'\n["{sec}"]')
        lines += [f'"{k}" = {v}' for k, v in items.items()]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 실행

def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:  # 엑셀에서 바로 열리도록 BOM
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def common_doc(year: int, key: str, url: str, refresh: bool) -> str | None:
    """교양교육과정·운영기준 문서(HWP 첨부)를 XHTML 문자열로. 이미 변환해 둔 것이 있으면 다시 쓰지 않는다."""
    raw = RAW / str(year)
    xhtml_path = raw / key / "index.xhtml"
    if refresh or not xhtml_path.exists():
        page = fetch_text(url)
        (raw / f"{key}.html").write_text(page, encoding="utf-8")
        hwp = download_hwp(page, raw, key)
        if not (hwp and hwp_to_xhtml(hwp)):
            return None
    xhtml = xhtml_path.read_text(encoding="utf-8")
    (raw / f"{key}_tables.txt").write_text(tables_to_text(xhtml), encoding="utf-8")
    return xhtml


def tables_only(page: str) -> str:
    """학과 페이지에서 표만 남긴다(원본 보관용, 용량 절약)."""
    return "\n".join(re.findall(r"(?is)<table.*?</table>", page))


def run_year(year: int, only: set[str] | None, refresh: bool) -> None:
    print(f"[{year}학번]")
    raw = RAW / str(year)
    raw.mkdir(parents=True, exist_ok=True)
    nodes = tree_nodes(year)
    common = {COMMON[n["text"]]: n["url"] for n in nodes if n["text"] in COMMON and n["url"]}
    if set(COMMON.values()) - common.keys():
        raise SystemExit(f"  ! 편람 트리에서 공통 문서를 못 찾음: {sorted(set(COMMON.values()) - common.keys())}")

    general_x = common_doc(year, "general", common["general"], refresh)
    rules_x = common_doc(year, "rules", common["rules"], refresh)
    if not (general_x and rules_x):
        raise SystemExit("  ! 교양·기준표 문서를 읽지 못함")
    general = parse_general(general_x)
    write_csv(CURRICULUM / str(year) / "general_courses.csv", GENERAL_FIELDS, general)
    print(f"  교양 과목 {len(general)}개")
    reqs = parse_requirements(rules_x, year)
    print(f"  기준표 학과 행 {len(reqs)}개")

    # 학과 노드: "Ⅴ. 전공과정" 아래, 링크가 있고 자식이 없는 노드. 부모가 학부(단과대학 아래)면 학부 과목도 합친다.
    by_id = {n["id"]: n for n in nodes}
    has_child = {n["parent"] for n in nodes}
    under = lambda n: len(n["path"]) >= 3 and MAJOR_ROOT in n["path"][0]
    depts = [n for n in nodes if under(n) and n["url"] and n["id"] not in has_child]
    if only:
        depts = [n for n in depts if n["text"] in only]
    page_cache: dict[str, list[dict]] = {}

    def courses_of(node: dict, source: str) -> list[dict]:
        if node["url"] not in page_cache:
            page = fetch_text(node["url"])
            out = raw / "majors" / f"{safe_name(node['text'])}.html"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(tables_only(page), encoding="utf-8")
            page_cache[node["url"]] = parse_major_page(page, source="")
            time.sleep(0.2)  # 학교 서버에 부담을 주지 않게
        return [{**r, "source": source} for r in page_cache[node["url"]]]

    majors_dir = CURRICULUM / str(year) / "majors"
    req_dir = REQUIREMENTS / str(year)
    if not only:  # 전체를 다시 만들 때는 예전 파일을 지운다(없어진 학과가 남지 않게)
        for d in (majors_dir, req_dir):
            if d.exists():
                shutil.rmtree(d)
    supported, skipped = [], []
    for n in depts:
        name = n["text"]
        parent = by_id.get(n["parent"])
        school = parent if parent and len(parent["path"]) >= 3 and parent["url"] else None
        rows = courses_of(n, "major")
        if len(rows) < MIN_COURSES:
            skipped.append({"name": name, "reason": f"편람 과목표가 없거나 {len(rows)}과목뿐"})
            continue
        if school:
            # 학부 페이지가 소속 전공 과목까지 모두 싣는 곳(예: 인터내셔널학부)이 있어,
            # 형제 전공 페이지 어디에도 없는 과목(1학년 학부 공통 과목)만 합친다
            siblings = {r["code"] for m in depts if m["parent"] == n["parent"] for r in courses_of(m, "major")}
            rows = [r for r in courses_of(school, "school") if r["code"] not in siblings] + rows
        req = reqs.get(norm_dept(name))
        if not req:
            skipped.append({"name": name, "reason": "졸업학점 기준표에 행이 없음"})
            continue
        grad = req["graduation_credits"]
        if not (CREDIT_RANGE[0] <= grad <= CREDIT_RANGE[1]):
            skipped.append({"name": name, "reason": f"졸업학점 {grad} (4년제 외 과정은 아직 지원하지 않음)"})
            continue
        if not req["sections"].get("major", {}).get("단수"):
            skipped.append({"name": name, "reason": "기준표에 단수전공 학점이 없음"})
            continue
        write_csv(majors_dir / f"{safe_name(name)}.csv", MAJOR_FIELDS, rows)
        req_dir.mkdir(parents=True, exist_ok=True)
        (req_dir / f"{safe_name(name)}.toml").write_text(requirements_toml(req, name, year), encoding="utf-8")
        supported.append({"name": name, "file": safe_name(name), "college": n["path"][1],
                          "school": school["text"] if school else "", "field": req["field"],
                          "graduation_credits": grad, "courses": len(rows)})
    if not only:
        out = CURRICULUM / str(year) / "departments.json"
        out.write_text(json.dumps({"year": year, "departments": supported, "skipped": skipped},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  학과 {len(supported)}곳 저장 · 빠진 곳 {len(skipped)}곳")
    for s in skipped:
        print(f"    - {s['name']}: {s['reason']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--years", type=int, nargs="+", default=list(range(2020, 2027)))
    ap.add_argument("--dept", nargs="+", help="이 학과만 다시 받기 (departments.json은 그대로)")
    ap.add_argument("--refresh", action="store_true", help="교양·기준표 HWP도 다시 받아 변환")
    args = ap.parse_args()
    for y in args.years:
        run_year(y, set(args.dept) if args.dept else None, args.refresh)


if __name__ == "__main__":
    main()
