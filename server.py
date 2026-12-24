"""배포용 시작 파일. Vercel이 이 파일의 app(ASGI)을 찾아 실행한다. 로컬에서는 `uv run sugang-web`을 쓴다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from sugang.web import app  # noqa: E402,F401
