"""tkinter GUI — 과목 목록에서 이수 과목을 체크하고 졸업요건 충족 현황을 본다."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .checker import Report, evaluate
from .data import Catalog, Course, UserState, available_years, load_catalog

FONT = "맑은 고딕"
CHECK, EMPTY = "✔", ""
GREEN, ORANGE, RED, GREY = "#1e8e3e", "#e37400", "#c5221f", "#5f6368"


class App(tk.Tk):
    def __init__(self, year: int | None = None) -> None:
        super().__init__()
        self.title("수강과목 관리 — 대구가톨릭대학교 컴퓨터공학전공")
        self.geometry("1180x760")
        self.minsize(960, 600)
        self._style()

        years = available_years()
        self.year_var = tk.StringVar(value=str(year or years[-1]))
        self.catalog: Catalog
        self.state: UserState
        self.report: Report

        self._header(years)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.major_tab = MajorTab(self.nb, self)
        self.general_tab = GeneralTab(self.nb, self)
        self.req_tab = RequirementTab(self.nb, self)
        self.nb.add(self.major_tab, text="  전공 과목  ")
        self.nb.add(self.general_tab, text="  교양 과목  ")
        self.nb.add(self.req_tab, text="  졸업요건  ")
        self.load_year()

    # ------------------------------------------------------------ 공통
    def _style(self) -> None:
        s = ttk.Style(self)
        if "vista" in s.theme_names():
            s.theme_use("vista")
        self.option_add("*Font", (FONT, 10))
        s.configure(".", font=(FONT, 10))
        s.configure("Treeview", rowheight=26, font=(FONT, 10))
        s.configure("Treeview.Heading", font=(FONT, 10, "bold"))
        s.configure("Title.TLabel", font=(FONT, 15, "bold"))
        s.configure("Sub.TLabel", foreground=GREY)
        s.configure("H.TLabel", font=(FONT, 12, "bold"))
        s.configure("Stat.TLabel", font=(FONT, 11, "bold"))
        for name, color in (("ok", GREEN), ("warn", ORANGE)):
            s.configure(f"{name}.Horizontal.TProgressbar", background=color,
                        troughcolor="#e8eaed", thickness=14)

    def _header(self, years: list[int]) -> None:
        bar = ttk.Frame(self, padding=(14, 12, 14, 8))
        bar.pack(fill="x")
        left = ttk.Frame(bar)
        left.pack(side="left")
        ttk.Label(left, text="수강과목 관리", style="Title.TLabel").pack(anchor="w")
        ttk.Label(left, text="대구가톨릭대학교 소프트웨어융합대학 · 컴퓨터공학전공",
                  style="Sub.TLabel").pack(anchor="w")

        right = ttk.Frame(bar)
        right.pack(side="right")
        ttk.Label(right, text="학번(입학년도)").pack(side="left", padx=(0, 6))
        cb = ttk.Combobox(right, textvariable=self.year_var, values=[str(y) for y in years],
                          width=6, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.load_year())

        self.stats = ttk.Frame(bar)
        self.stats.pack(side="right", padx=24)
        self.stat_labels = {}
        for key in ("총 학점", "전공", "교양필수", "상태"):
            box = ttk.Frame(self.stats, padding=(10, 0))
            box.pack(side="left")
            ttk.Label(box, text=key, style="Sub.TLabel").pack()
            lbl = ttk.Label(box, text="-", style="Stat.TLabel")
            lbl.pack()
            self.stat_labels[key] = lbl

    def load_year(self) -> None:
        year = int(self.year_var.get())
        self.catalog = load_catalog(year)
        self.state = UserState.load(year)
        self.major_tab.reload()
        self.general_tab.reload()
        self.changed(save=False)

    def toggle(self, codes: list[str]) -> None:
        for code in codes:
            self.state.taken ^= {code}
        self.changed()

    def changed(self, save: bool = True) -> None:
        if save:
            self.state.save()
        self.report = evaluate(self.catalog, self.state)
        self.major_tab.refresh_marks()
        self.general_tab.refresh_marks()
        self.req_tab.render()
        self._update_stats()

    def _update_stats(self) -> None:
        g = self.report.groups
        total, major = g["총 이수학점"][0], g["전공"][0]
        la = g["교양필수"]
        la_got = sum(min(c.earned, c.required) for c in la)
        la_need = sum(c.required for c in la)
        for key, (got, need) in {"총 학점": (total.earned, total.required),
                                 "전공": (major.earned, major.required),
                                 "교양필수": (la_got, la_need)}.items():
            self.stat_labels[key].configure(text=f"{got:g} / {need:g}",
                                            foreground=GREEN if got >= need else "black")
        ok = self.report.ok
        self.stat_labels["상태"].configure(text="졸업 가능" if ok else "진행 중",
                                         foreground=GREEN if ok else ORANGE)


class CourseTable(ttk.Frame):
    """검색·필터·체크가 되는 과목 표. 하위 클래스가 columns/row_values/filters를 정한다."""

    columns: tuple[tuple[str, str, int, str], ...] = ()  # (id, 제목, 폭, 정렬)

    def __init__(self, master, app: App) -> None:
        super().__init__(master, padding=10)
        self.app = app
        self.courses: list[Course] = []
        self.search = tk.StringVar()
        self.only_todo = tk.BooleanVar()

        self.toolbar = ttk.Frame(self)
        self.toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(self.toolbar, text="검색").pack(side="left")
        ent = ttk.Entry(self.toolbar, textvariable=self.search, width=24)
        ent.pack(side="left", padx=(6, 14))
        self.search.trace_add("write", lambda *a: self.fill())
        self.build_filters(self.toolbar)
        ttk.Checkbutton(self.toolbar, text="미이수만", variable=self.only_todo,
                        command=self.fill).pack(side="left", padx=(14, 0))
        self.count = ttk.Label(self.toolbar, style="Sub.TLabel")
        self.count.pack(side="right")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.build_side(body)
        tbl = ttk.Frame(body)
        tbl.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(tbl, columns=[c[0] for c in self.columns], show="headings",
                                 selectmode="extended")
        for cid, title, width, anchor in self.columns:
            self.tree.heading(cid, text=title)
            self.tree.column(cid, width=width, anchor=anchor, stretch=cid == "name")
        sb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("done", background="#e6f4ea")
        self.tree.tag_configure("required", foreground=RED)
        self.tree.tag_configure("odd", background="#f8f9fa")
        self.tree.bind("<Double-1>", self._on_toggle)
        self.tree.bind("<space>", self._on_toggle)

        ttk.Label(self, text="더블클릭 또는 Space: 이수 체크/해제 · 여러 개 선택 가능 (Ctrl/Shift)",
                  style="Sub.TLabel").pack(anchor="w", pady=(6, 0))

    # 하위 클래스에서 재정의
    def build_filters(self, bar: ttk.Frame) -> None: ...
    def build_side(self, body: ttk.Frame) -> None: ...
    def source(self) -> list[Course]: return []
    def matches(self, c: Course) -> bool: return True
    def row_values(self, c: Course) -> tuple: return ()

    def reload(self) -> None:
        self.courses = self.source()
        self.fill()

    def fill(self) -> None:
        q = self.search.get().strip().lower()
        taken = self.app.state.taken if hasattr(self.app, "state") else set()
        self.tree.delete(*self.tree.get_children())
        n = 0
        for c in self.courses:
            if q and q not in f"{c.name} {c.name_en} {c.code}".lower():
                continue
            if self.only_todo.get() and c.code in taken:
                continue
            if not self.matches(c):
                continue
            self.tree.insert("", "end", iid=c.code, values=self.row_values(c))
            n += 1
        self.count.configure(text=f"{n}과목")
        self.refresh_marks()
        self.tree.yview_moveto(0)

    def refresh_marks(self) -> None:
        taken = self.app.state.taken
        for i, iid in enumerate(self.tree.get_children()):
            done = iid in taken
            self.tree.set(iid, "chk", CHECK if done else EMPTY)
            tags = ["done"] if done else (["odd"] if i % 2 else [])
            if self.tree.set(iid, "cat") == "전공필수":
                tags.append("required")
            self.tree.item(iid, tags=tags)

    def _on_toggle(self, event) -> str | None:
        if event.type == tk.EventType.ButtonPress and self.tree.identify_region(event.x, event.y) != "cell":
            return None
        sel = list(self.tree.selection())
        if sel:
            self.app.toggle(sel)
            if self.only_todo.get():
                self.fill()
        return "break"


class MajorTab(CourseTable):
    columns = (("chk", "이수", 46, "center"), ("grade", "학년", 50, "center"),
               ("sem", "학기", 50, "center"), ("cat", "구분", 90, "center"),
               ("code", "과목번호", 80, "center"), ("name", "교과목", 420, "w"),
               ("cr", "학점", 50, "center"), ("note", "비고", 190, "w"))

    def build_filters(self, bar) -> None:
        ttk.Label(bar, text="학년").pack(side="left")
        self.grade = tk.StringVar(value="전체")
        cb = ttk.Combobox(bar, textvariable=self.grade, values=["전체", "1", "2", "3", "4"],
                          width=5, state="readonly")
        cb.pack(side="left", padx=(6, 14))
        cb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        ttk.Label(bar, text="구분").pack(side="left")
        self.cat = tk.StringVar(value="전체")
        cb = ttk.Combobox(bar, textvariable=self.cat, width=10, state="readonly",
                          values=["전체", "전공필수", "전공선택", "크로스리스팅", "교직"])
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.fill())

    def source(self) -> list[Course]:
        order = {"전공필수": 0, "전공선택": 1, "크로스리스팅": 2, "교직": 3}
        return sorted(self.app.catalog.majors,
                      key=lambda c: (c.year, c.semester, order.get(c.category, 9), c.name))

    def matches(self, c: Course) -> bool:
        return (self.grade.get() in ("전체", c.year)) and (self.cat.get() in ("전체", c.category))

    def row_values(self, c: Course) -> tuple:
        return ("", c.year, c.semester, c.category, c.code,
                f"{c.name}  ({c.name_en})" if c.name_en else c.name, f"{c.credits:g}", c.note)


class GeneralTab(CourseTable):
    columns = (("chk", "이수", 46, "center"), ("cat", "영역", 190, "w"),
               ("code", "과목번호", 80, "center"), ("name", "과목명", 300, "w"),
               ("cr", "학점", 50, "center"), ("sem", "개설학기", 130, "center"),
               ("dept", "강의지원학과", 150, "w"))

    def build_side(self, body) -> None:
        side = ttk.Frame(body)
        side.pack(side="left", fill="y", padx=(0, 10))
        ttk.Label(side, text="영역", style="H.TLabel").pack(anchor="w", pady=(0, 4))
        self.sections = tk.Listbox(side, width=26, activestyle="none", exportselection=False,
                                   font=(FONT, 10), borderwidth=1, relief="solid",
                                   selectbackground="#d2e3fc", selectforeground="black")
        self.sections.pack(fill="y", expand=True)
        self.sections.bind("<<ListboxSelect>>", lambda e: self.fill())

    def source(self) -> list[Course]:
        courses = self.app.catalog.generals
        names = ["전체"] + list(dict.fromkeys(c.section for c in courses))
        self.sections.delete(0, "end")
        for n in names:
            self.sections.insert("end", f"  {n}")
        self.sections.selection_set(0)
        return courses

    def matches(self, c: Course) -> bool:
        sel = self.sections.curselection()
        name = self.sections.get(sel[0]).strip() if sel else "전체"
        return name in ("전체", c.section)

    def row_values(self, c: Course) -> tuple:
        return ("", c.section, c.code, c.name, f"{c.credits:g}", c.semester, c.note)


class RequirementTab(ttk.Frame):
    def __init__(self, master, app: App) -> None:
        super().__init__(master)
        self.app = app
        canvas = tk.Canvas(self, highlightthickness=0, background="white")
        sb = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        self.inner = tk.Frame(canvas, background="white", padx=24, pady=16)
        self.inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=self.inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units")
                        if self.winfo_ismapped() else None)
        self.extra = tk.StringVar()

    def _lbl(self, parent, text, size=10, bold=False, fg="black", **kw) -> tk.Label:
        return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                        fg=fg, bg="white", anchor="w", justify="left", **kw)

    def render(self) -> None:
        for w in self.inner.winfo_children():
            w.destroy()
        self.inner.columnconfigure(1, weight=1)
        r = 0
        cat, state = self.app.catalog, self.app.state
        self._lbl(self.inner, f"{cat.year}학번 졸업요건", 14, True).grid(row=r, column=0, columnspan=4, sticky="w")
        r += 1
        self._lbl(self.inner, "출처: 교육과정편람 · [별표1] 이수학점 기준표 · 졸업인증제 안내 — 자세한 내용은 docs/references.md",
                  9, fg=GREY).grid(row=r, column=0, columnspan=4, sticky="w", pady=(0, 8))
        r += 1

        for group, checks in self.app.report.groups.items():
            ok = all(c.ok for c in checks)
            self._lbl(self.inner, f"{group}   {'✔ 충족' if ok else '· 미충족'}", 12, True,
                      fg=GREEN if ok else "black").grid(row=r, column=0, columnspan=4, sticky="w", pady=(14, 4))
            r += 1
            for c in checks:
                self._lbl(self.inner, c.label, width=34).grid(row=r, column=0, sticky="w")
                pb = ttk.Progressbar(self.inner, maximum=max(c.required, 1),
                                     value=min(c.earned, c.required),
                                     style=("ok" if c.ok else "warn") + ".Horizontal.TProgressbar")
                pb.grid(row=r, column=1, sticky="ew", padx=10, pady=3)
                self._lbl(self.inner, f"{c.earned:g} / {c.required:g}", bold=True,
                          fg=GREEN if c.ok else ORANGE, width=9).grid(row=r, column=2, sticky="w")
                self._lbl(self.inner, c.detail, 9, fg=GREY, wraplength=360).grid(row=r, column=3, sticky="w")
                r += 1
                if c.missing:
                    self._lbl(self.inner, "미이수: " + " · ".join(c.missing), 9, fg=RED,
                              wraplength=900).grid(row=r, column=0, columnspan=4, sticky="w", padx=(16, 0))
                    r += 1
            if group == "총 이수학점":
                r = self._extra_row(r)
            if group == "졸업인증제":
                r = self._cert_options(r)

    def _extra_row(self, r: int) -> int:
        f = tk.Frame(self.inner, bg="white")
        f.grid(row=r, column=0, columnspan=4, sticky="w", pady=(2, 0))
        self._lbl(f, "목록에 없는 과목(일반선택·교양선택 등) 학점").pack(side="left")
        self.extra.set(f"{self.app.state.extra_credits:g}")
        sp = ttk.Spinbox(f, from_=0, to=200, width=6, textvariable=self.extra, command=self._set_extra)
        sp.pack(side="left", padx=8)
        sp.bind("<Return>", lambda e: self._set_extra())
        sp.bind("<FocusOut>", lambda e: self._set_extra())
        return r + 1

    def _set_extra(self) -> None:
        try:
            v = float(self.extra.get())
        except ValueError:
            return
        if v != self.app.state.extra_credits:
            self.app.state.extra_credits = v
            self.app.after_idle(self.app.changed)

    def _cert_options(self, r: int) -> int:
        cert, state = self.app.catalog.certification, self.app.state
        f = tk.Frame(self.inner, bg="white")
        f.grid(row=r, column=0, columnspan=4, sticky="w", padx=(16, 0), pady=(4, 0))

        def box(parent, key, text):
            var = tk.BooleanVar(value=state.cert.get(key, False))

            def on():
                state.cert[key] = var.get()
                self.app.after_idle(self.app.changed)
            tk.Checkbutton(parent, text=text, variable=var, command=on, bg="white",
                           activebackground="white", font=(FONT, 10), anchor="w").pack(anchor="w")

        box(f, "social_service", "사회봉사영역 충족 (총 32시간, 사랑나눔봉사단 12시간 포함)")
        dept = cert.get("department", {})
        if not dept:
            self._lbl(f, "학과지정요건 없음 (학사공지 기준)", 9, fg=GREY).pack(anchor="w")
        elif self.app.catalog.year >= dept.get("applies_from_year", 0):
            for n, area in enumerate(dept.get("areas", []), 1):
                self._lbl(f, f"{area['name']} ({area.get('required', 1)}개 이상{', 채우면 다른 영역 면제' if area.get('exempts_others') else ''})", bold=True).pack(anchor="w", pady=(8, 0))
                for i, opt in enumerate(area.get("options", [])):
                    box(f, f"area{n}.{i}", opt)
            if not dept.get("areas"):
                box(f, "department", "학과지정요건 충족 (세부 항목은 학과 사무실 확인)")
            self._lbl(f, "※ " + dept.get("note", "세부 기준은 학과 사무실 확인"), 9, fg=GREY).pack(anchor="w", pady=(6, 0))
        else:
            self._lbl(f, f"학과지정요건은 {dept.get('applies_from_year')}학번부터 적용 — 해당 없음",
                      9, fg=GREY).pack(anchor="w")
        return r + 1


def run(year: int | None = None) -> None:
    App(year).mainloop()
