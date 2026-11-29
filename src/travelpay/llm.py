"""LLM(글을 이해하고 쓰는 AI 모델) 연결 — Gemini API.

GEMINI_API_KEY, GEMINI_MODEL이 모두 있을 때만 쓴다. 저장소에 올리지 않는 .env 파일에서 읽는다.
없거나 호출에 실패하면 None을 돌려주고, 호출한 쪽은 규칙 방식으로 대신한다.
"""
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
last_error = None  # 마지막 호출이 실패한 이유 (키는 담지 않는다)


def load_env(path=ENV_FILE):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and not name.startswith("#"):
            value = value.strip().strip("\"'")
            if value:
                os.environ.setdefault(name.strip(), value)


load_env()


def ask(prompt, timeout=30):
    global last_error
    key, model = os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL")
    if not key or not model:
        last_error = "GEMINI_API_KEY 또는 GEMINI_MODEL이 비어 있음"
        return None
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    try:
        req = urllib.request.Request(
            URL.format(model=model), data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = json.load(res)
        cand = data["candidates"][0]
        # 답이 여러 조각으로 나뉘어 올 수 있어 모두 잇는다. 생각 과정(thought)은 뺀다.
        text = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
        if cand.get("finishReason") != "STOP" or not text.strip():
            last_error = f"답이 끝까지 오지 않음 ({cand.get('finishReason')})"
            return None
        last_error = None
        return text
    except urllib.error.HTTPError as e:
        last_error = f"HTTP {e.code}"
        try:
            last_error += f" {json.load(e)['error']['message']}"
        except (OSError, KeyError, TypeError, ValueError):
            pass
        last_error = last_error.replace(key, "***")
        return None
    except (OSError, KeyError, IndexError, TypeError, ValueError) as e:
        last_error = type(e).__name__
        return None
