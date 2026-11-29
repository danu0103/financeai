"""Gemini 연결 확인: python check_llm.py  (키 값은 출력하지 않는다)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
from travelpay import llm  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
answer = llm.ask("'연결 성공'이라고만 답하세요.")
print("응답:", answer.strip() if answer else f"실패 - {llm.last_error}")
