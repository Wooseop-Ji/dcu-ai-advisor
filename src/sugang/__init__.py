"""대구가톨릭대학교 컴퓨터공학전공 수강과목·졸업요건 관리."""


def main() -> None:
    import argparse

    from .gui import run

    ap = argparse.ArgumentParser(prog="sugang", description=__doc__)
    ap.add_argument("--year", type=int, help="학번(입학년도), 예: 2026")
    run(ap.parse_args().year)
