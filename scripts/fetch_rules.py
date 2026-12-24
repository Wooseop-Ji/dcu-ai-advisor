"""학사 규정 수집: 전자규정집(학칙 등)·학사안내 페이지·교육과정 운영기준 → data/rules/articles.jsonl

  uv run python scripts/fetch_rules.py            # 받아 둔 원본으로 다시 정리 (없는 것만 내려받음)
  uv run python scripts/fetch_rules.py --refresh  # 모두 새로 받기

- 모두 로그인 없이 공개된 페이지다. 원본은 data/raw/regulations, data/raw/guide 에 둔다.
- 운영기준은 fetch_dcu.py 가 만든 data/raw/<학번>/rules_tables.txt 를 쓴다.
- 결과 한 줄 = 조항 하나. 필드는 src/sugang/rules.py 의 Article 과 같다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import time
import urllib.request
from pathlib import Path

from fetch_dcu import HANDBOOK, RAW, expand_table, text_of

OUT = RAW.parent / "rules" / "articles.jsonl"
LAW = "https://flow.cu.ac.kr:8089/lmxsrv/law"
GUIDE = "https://www.cu.ac.kr/life/academic"

# 전자규정집 SEQ → 재학생 학사와 관련된 규정만. 대학원·특정 학과 전용·행정 규정은 뺐다.
REGULATIONS = {
    1010: "학칙", 1011: "학칙 시행세칙", 1078: "계절학기운영 규정", 1079: "편입학생 학점인정 및 교과목 이수 규정",
    1080: "부전공이수 규정", 1082: "복수전공이수 규정", 1084: "조기졸업에 관한 규정", 1087: "연계전공 규정",
    1088: "재입학에 관한 규정", 1089: "교직과정 운영에 관한 규정", 1092: "국내·외 대학교류학생에 관한 규정",
    1342: "군 복무 중 학점인정제도 운영 규정", 1435: "창업대체학점제 운영 규정", 1511: "졸업인증제 운영 규정",
    1556: "융합전공이수 규정", 1396: "국내 현장실습수업 운영 규정", 1793: "교육과정편성 및 운영 규정",
    1853: "자기설계전공 운영 규정", 1897: "원격수업 운영 규정", 1927: "창의도전학기제 운영 규정",
    1942: "취업역량강화학점제 운영 규정", 1951: "DGM융합전공 이수 규정", 2017: "선행경험학습인정제 운영 규정",
}
LAW_CHAPTERS = (7, 18)  # 목록 페이지: 제2편 제1장 학칙, 제4편 제1장 교무
GUIDE_PAGES = {"lesson": "수업 및 성적", "affairs": "학사안내"}
# 운영기준(학번별 자료)과 겹치거나 재학생 질문과 먼 항목
GUIDE_SKIP = {"교육과정안내", "학번체계안내", "문화예술교육사(2급)안내"}
MAX_CHARS = 1100  # 이보다 긴 조항은 항(①②…)이나 줄 단위로 나눈다
ADDENDUM_SINCE = 2019  # 이 해 이후 시행된 부칙만 (2020학번부터 지원하므로)


# ---------------------------------------------------------------- 내려받기

def fetch(url: str, data: str | None = None) -> str:
    req = urllib.request.Request(url, data=data.encode() if data else None,
                                 headers={"User-Agent": "Mozilla/5.0 (sugang-fetch)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", errors="replace")


def latest_versions() -> dict[int, int]:
    """규정 SEQ → 현행 개정본 번호(SEQ_HISTORY). 목록 페이지에 나온 것이 현행이다."""
    out: dict[int, int] = {}
    for chapter in LAW_CHAPTERS:
        for page in range(1, 10):
            body = fetch(f"{LAW}/lawListManager.srv", f"SEQ={chapter}&PAGE={page}&PAGE_MODE=&LAWGROUP=1&ORDERBY_MODE=")
            found = {int(a): int(b) for a, b in re.findall(r"lawDetail\.srv\?SEQ=(\d+)&SEQ_HISTORY=(\d+)", body)}
            if not found.keys() - out.keys():
                break
            out.update(found)
            time.sleep(0.3)
    return out


def download(refresh: bool) -> dict:
    """원본을 받고 출처 정보(index.json)를 돌려준다."""
    law_dir, guide_dir = RAW / "regulations", RAW / "guide"
    index_path = law_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {"laws": {}, "guides": {}}
    today = dt.date.today().isoformat()
    law_dir.mkdir(parents=True, exist_ok=True)
    guide_dir.mkdir(parents=True, exist_ok=True)

    need = [s for s in REGULATIONS if refresh or str(s) not in index["laws"] or not (law_dir / f"{s}.html").exists()]
    if need:
        versions = latest_versions()
        for seq in need:
            if seq not in versions:
                raise SystemExit(f"전자규정집 목록에서 찾지 못함: {seq} {REGULATIONS[seq]}")
            url = f"{LAW}/lawFullContent.srv?SEQ={seq}&SEQ_HISTORY={versions[seq]}"
            body = fetch(url)
            if 'class="article"' not in body:
                raise SystemExit(f"조문이 없는 응답: {url}")
            (law_dir / f"{seq}.html").write_text(body, encoding="utf-8", newline="\n")
            index["laws"][str(seq)] = {"url": url, "collected": today}
            print("받음:", REGULATIONS[seq])
            time.sleep(0.3)
    for page in GUIDE_PAGES:
        path = guide_dir / f"{page}.html"
        if refresh or page not in index["guides"] or not path.exists():
            body = fetch(f"{GUIDE}/{page}")
            start = body.find("<h4", body.find('class="c_tab'))
            if start < 0:
                raise SystemExit(f"안내 페이지 구조가 바뀜: {page}")
            path.write_text(body, encoding="utf-8", newline="\n")
            index["guides"][page] = {"url": f"{GUIDE}/{page}", "collected": today}
            print("받음:", GUIDE_PAGES[page])
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return index


# ---------------------------------------------------------------- HTML → 줄

def table_lines(table: str) -> list[str]:
    grid = expand_table(re.sub(r"(?i)<(/?)th\b", r"<\1td", table))
    out, seen = [], set()
    for row in grid:
        cells = []
        for c in row:
            if len(c) > 150:  # 여러 행에 걸친 긴 설명 칸은 한 번만 쓴다
                if c in seen:
                    continue
                seen.add(c)
            cells.append(c)
        if len(set(cells)) == 1:  # 한 줄 전체를 합친 칸. 그 밖에는 값이 같아도(39 | 39) 합치지 않는다
            cells = cells[:1]
        if any(cells):
            out.append(" | ".join(cells))
    return out


def lines_of(fragment: str) -> list[str]:
    """표는 '칸 | 칸' 줄로, 나머지는 문단·목록 항목마다 한 줄로."""
    fragment = re.sub(r"(?is)<!--.*?-->|<(script|style|caption)\b.*?</\1>", "", fragment)
    out: list[str] = []
    pos = 0
    for m in [*re.finditer(r"(?is)<table.*?</table>", fragment), None]:
        part = fragment[pos:m.start() if m else len(fragment)]
        part = re.sub(r"(?i)<(/?)(p|div|li|ol|ul|h\d|dt|dd|br)\b[^>]*>", "\n", re.sub(r"\s+", " ", part))
        out += [t for x in part.split("\n") if (t := text_of(x))]
        if m:
            out += table_lines(m.group(0))
            pos = m.end()
    return out


def split_long(lines: list[str]) -> list[str]:
    """MAX_CHARS 를 넘으면 줄 경계에서 나눈다. 표가 나뉘면 머리글 줄을 다시 붙인다."""
    parts, cur, header = [], [], ""
    for i, line in enumerate(lines):
        is_row = " | " in line
        if is_row and (i == 0 or " | " not in lines[i - 1]):
            header = line
        if cur and cur != [header] and sum(map(len, cur)) + len(line) > MAX_CHARS:
            parts.append(cur)
            cur = [header] if is_row and line != header else []
        cur.append(line)
    if cur:
        parts.append(cur)
    return ["\n".join(p) for p in parts]


def records(base: dict, id_: str, lines: list[str]) -> list[dict]:
    parts = split_long(lines)
    return [{**base, "id": id_ if len(parts) == 1 else f"{id_}-{i}", "text": t}
            for i, t in enumerate(parts, 1)]


# ---------------------------------------------------------------- 자료별 정리

def parse_law(seq: int, page: str, info: dict) -> list[dict]:
    name = REGULATIONS[seq]
    title = text_of(re.search(r'(?s)class="lawname"[^>]*>(.*?)</div>', page)[1])
    if re.sub(r"\W", "", name.replace("ㆍ", "")) not in re.sub(r"\W", "", title.replace("ㆍ", "")):
        raise SystemExit(f"규정 이름이 다름: {seq} {name} ≠ {title}")
    history = " ".join(text_of(x) for x in re.findall(r'(?s)class="history"[^>]*>(.*?)</div>', page))
    dates = re.findall(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", history)
    revised = "-".join(f"{int(x):02}" for x in max(tuple(map(int, d)) for d in dates)) if dates else ""
    base = {"kind": "regulation", "source": name, "years": None, "url": info["url"],
            "revised": revised, "collected": info["collected"], "contact": ""}

    out: list[dict] = []
    marks = list(re.finditer(r'(?s)<div class="(chapter|article|addenda)"[^>]*>(.*?)</div>', page))
    # 부칙 안에도 "제1조(시행일)"이 있어 본칙 조문과 섞이지 않게, 첫 부칙부터는 부칙 단위로만 나눈다
    first_add = next((i for i, m in enumerate(marks) if m[1] == "addenda"), len(marks))
    marks = marks[:first_add] + [m for m in marks[first_add:] if m[1] == "addenda"]
    chapter = ""
    n_add = 0
    for i, m in enumerate(marks):
        kind, head = m[1], text_of(m[2])
        body = page[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(page)]
        lines = lines_of(body)
        if kind == "chapter":
            chapter = head
        elif kind == "article":
            if not lines or re.fullmatch(r"[①\s]*삭\s*제.*", " ".join(lines)):
                continue
            num = re.match(r"제\s*\d+\s*조(\s*의\s*\d+)?", head)
            label = re.sub(r"\s", "", num[0]) if num else head
            heading = re.sub(r"^[(（]|[)）]$", "", head[num.end():].strip()) if num else head
            lines = [x for x in lines if not re.fullmatch(r"([①-⑳\d.\s]*|제\s*\d+조.*)삭\s*제\.?", x)]
            out += records({**base, "article": label, "heading": heading, "chapter": chapter},
                           f"reg-{seq}-{label}", lines)
        elif "부칙" in head.replace(" ", ""):
            n_add += 1
            since = re.search(r"(\d{4})\s*년", " ".join(lines[:2]))
            # 시행일만 있는 부칙은 답변 근거로 쓸 내용이 없다
            keep = [x for x in lines if re.search(r"학년도|학번|입학|경과", x)]
            if since and int(since[1]) >= ADDENDUM_SINCE and any("경과" in x or "입학" in x for x in keep):
                out += records({**base, "article": f"부칙({since[1]}년 시행)", "heading": "시행일과 경과조치",
                                "chapter": "부칙"}, f"reg-{seq}-부칙{n_add}", lines)
    return out


GUIDE_NOISE = re.compile(r"좌우 스크롤로|^페이지 담당부서|^연락처|^자주하는 질문$|^관련규정$|^참고$")


def parse_guide(page_key: str, page: str, info: dict) -> list[dict]:
    page = re.sub(r"(?s)<!--.*?-->", "", page)
    out: list[dict] = []
    tabs = list(re.finditer(r"(?s)<h4[^>]*>(.*?)</h4>", page))
    footer = re.search(r"페이지\s*담당부서", page[tabs[-1].end():])
    last_end = tabs[-1].end() + footer.start() if footer else len(page)
    for i, tab in enumerate(tabs):
        topic = text_of(tab[1])
        if topic in GUIDE_SKIP:
            continue
        body = page[tab.end():tabs[i + 1].start() if i + 1 < len(tabs) else last_end]
        body = re.split(r"페이지\s*담당부서", body)[0]
        phone = re.search(r"053\)?\s*[-)]?\s*850\s*-\s*\d{4}", body)
        base = {"kind": "guide", "source": f"학사안내 - {topic}", "years": None, "url": info["url"], "revised": "",
                "collected": info["collected"], "chapter": GUIDE_PAGES[page_key],
                "contact": re.sub(r"\D+", "-", phone[0]).strip("-") if phone else ""}
        slug = re.sub(r"[^0-9A-Za-z가-힣]", "", topic)

        faq_at = body.rfind("<", 0, max(0, body.find('class="faq-list"')))  # 태그 중간이 아니라 여는 < 에서 자른다
        main, faq = (body[:faq_at], body[faq_at:]) if faq_at >= 0 else (body, "")
        heads = list(re.finditer(r"(?s)<h5[^>]*>(.*?)</h5>", main))
        chunks = [("개요", main[:heads[0].start()] if heads else main)]
        chunks += [(text_of(h[1]), main[h.end():heads[k + 1].start() if k + 1 < len(heads) else len(main)])
                   for k, h in enumerate(heads)]
        for k, (heading, frag) in enumerate(chunks):
            lines = [x for x in lines_of(frag) if not GUIDE_NOISE.search(x)]
            if sum(map(len, lines)) >= 15:
                out += records({**base, "article": heading, "heading": heading}, f"guide-{slug}-{k}", lines)
        for k, (q, a) in enumerate(re.findall(r'(?s)<a\b[^>]*>(.*?)</a>.*?<div class="article"[^>]*>(.*?)</div>', faq), 1):
            lines = lines_of(a)
            if lines:
                out += records({**base, "article": "자주하는 질문", "heading": text_of(q)}, f"guide-{slug}-faq{k}", lines)
    return out


def parse_handbook(year: int, text: str, collected: str) -> list[dict]:
    """교육과정 편성 및 운영기준: 번호(1.) → 가나다 항목 단위. 별표1(학과별 학점표)은 requirements 데이터로 따로 쓴다."""
    text = re.split(r"(?m)^\[ ?별표 ?1 ?\]", text)[0]
    base = {"kind": "handbook", "source": f"{year}학번 교육과정 편성 및 운영기준", "years": [year], "url": HANDBOOK,
            "revised": "", "collected": collected, "contact": "", "chapter": ""}
    out: list[dict] = []
    sec_no = sec = item_no = item = ""
    lines: list[str] = []

    def flush() -> None:
        if lines:
            label = f"{sec_no}-{item_no}" if item_no else sec_no
            out.extend(records({**base, "chapter": sec, "article": f"{sec_no}. {sec}" + (f" {item_no}." if item_no else ""),
                                "heading": item or sec}, f"hb-{year}-{label}", list(lines)))
            lines.clear()

    for raw in text.splitlines()[1:]:
        line = raw.strip()
        if not line:
            continue
        if " | " not in line and (m := re.match(r"(\d)\.\s*(\D.*)", line)):
            flush()
            sec_no, sec, item_no, item = m[1], m[2].strip(), "", ""
        elif " | " not in line and (m := re.match(r"([가-차])\.\s*([^:]{2,20}?)\s*(?::\s*(.*))?$", line)):
            flush()
            item_no, item = m[1], m[2]
            if m[3]:
                lines.append(m[3])
        else:
            lines.append(line)
    flush()
    return [r for r in out if not r["id"].startswith(f"hb-{year}-1")]  # 1. 교육목표는 질문 근거가 아니다


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", action="store_true", help="받아 둔 원본이 있어도 새로 받기")
    args = ap.parse_args()

    index = download(args.refresh)
    rows: list[dict] = []
    for seq in REGULATIONS:
        rows += parse_law(seq, (RAW / "regulations" / f"{seq}.html").read_text(encoding="utf-8"), index["laws"][str(seq)])
    for page in GUIDE_PAGES:
        rows += parse_guide(page, (RAW / "guide" / f"{page}.html").read_text(encoding="utf-8"), index["guides"][page])
    for path in sorted(RAW.glob("20*/rules_tables.txt")):
        # 편람은 2026-12-16에 수집했다(docs/references.md)
        rows += parse_handbook(int(path.parent.name), path.read_text(encoding="utf-8"), "2026-12-16")

    ids = [r["id"] for r in rows]
    if dup := {i for i in ids if ids.count(i) > 1}:
        raise SystemExit(f"id 중복: {sorted(dup)[:5]}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    keys = ["id", "kind", "source", "chapter", "article", "heading", "text", "years", "url", "revised", "collected", "contact"]
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps({k: r[k] for k in keys}, ensure_ascii=False) + "\n")
    count = {k: sum(r["kind"] == k for r in rows) for k in ("regulation", "guide", "handbook")}
    print(f"조항 {len(rows)}개 → {OUT} {count}")


if __name__ == "__main__":
    main()
