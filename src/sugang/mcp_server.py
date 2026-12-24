"""MCP 서버(stdio): 졸업요건 판정·추천 플랜을 Claude 같은 MCP 클라이언트가 도구로 쓰게 한다.

도구 내용은 service.py(CLI와 공용)에 있다. 여기서는 등록하고 오류를 MCP 오류로 바꾸기만 한다.
이수내역은 호출마다 인자로만 받고 어디에도 저장하지 않는다.

실행: uv run sugang-mcp
"""

from __future__ import annotations

import functools

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import service
from .service import NOTICE, SugangError

server = MCPServer(
    name="sugang",
    title="대구가톨릭대 수강계획 도우미",
    instructions=(
        "대구가톨릭대학교 4년제 학과(2020~2026학번)의 교육과정·졸업요건 자료로 이수 현황을 판정하고 "
        "남은 학기 수강계획을 추천한다. 학번(입학년도)과 학과가 먼저 필요하다. 학과 이름은 list_departments로 확인한다. "
        "이수 과목은 과목번호나 과목명으로 넘긴다. 결과를 학생에게 전할 때는 '" + NOTICE + "'를 함께 알린다."
    ),
)


def _tool(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except SugangError as e:
            raise ToolError(str(e).replace("학과 목록(depts)으로", "list_departments로")) from e
    server.tool()(wrapper)
    return wrapper


list_departments = _tool(service.list_departments)
get_requirements = _tool(service.get_requirements)
search_courses = _tool(service.search_courses)
check_graduation = _tool(service.check_graduation)
recommend_plan = _tool(service.recommend_plan)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
