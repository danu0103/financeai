"""LLM(글을 이해하고 쓰는 AI 모델) 연결 — Gemini API.

환경변수 GEMINI_API_KEY, GEMINI_MODEL이 모두 있을 때만 쓴다.
없거나 호출에 실패하면 None을 돌려주고, 호출한 쪽은 규칙 방식으로 대신한다.
"""
import json
import os
import urllib.request

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def ask(prompt, timeout=30):
    key, model = os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL")
    if not key or not model:
        return None
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    req = urllib.request.Request(
        URL.format(model=model), data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = json.load(res)
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (OSError, KeyError, IndexError, TypeError, ValueError):
        return None
