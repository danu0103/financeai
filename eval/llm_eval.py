"""LLM 실제 호출 측정: python eval/llm_eval.py  (무료 구간 호출 33회)

1) 현금 전용 항목 분류: 정답을 먼저 정한 가상 항목 20개를 3번 반복
2) 페르소나 지출 항목 분류: 3명 x 5번 (정답은 personas.json의 cash_only)
3) 설명 문장: 가상 페르소나 3명 x 5번. 안전장치가 통과시킨 글과 버린 글을 모두 저장
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from travelpay import (agent1_schedule, agent5_verifier, agent6_writer,  # noqa: E402
                       data_loader, llm, pipeline)

ITEMS = [  # (항목, 현금이 꼭 필요한가)
    ("숙박", False), ("식비", False), ("쇼핑", False), ("교통 (현금 충전)", True), ("팁 (현금)", True),
    ("시장 현금 지출", True), ("노점 간식", True), ("렌터카", False), ("백화점 쇼핑", False),
    ("현금 없는 매장 쇼핑", False), ("호텔 팁 카드 결제", False), ("동전 세탁기", True),
    ("사찰 헌금함", True), ("박물관 온라인 예매", False), ("택시 앱 자동 결제", False),
    ("현금만 받는 식당", True), ("면세점", False), ("코인 로커 (동전)", True),
    ("시장조사용 도서 온라인 구매", False), ("길거리 공연 동전", True)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    real = llm.ask
    names, gold = [n for n, _ in ITEMS], [g for _, g in ITEMS]
    out = {"date": str(date.today()), "items": ITEMS,
           "rule": agent1_schedule.classify_by_rule(names), "llm": [], "texts": []}

    calls = []

    def ask(prompt, timeout=30):
        start = time.time()
        text = real(prompt, timeout)
        calls.append({"sec": round(time.time() - start, 1), "ok": text is not None, "error": llm.last_error})
        time.sleep(6)
        return text

    llm.ask = ask
    for _ in range(3):
        out["llm"].append(agent1_schedule.classify_by_llm(names))

    out["persona_class"] = []
    for pid in data_loader.persona_ids():
        ex = data_loader.load_persona(pid)["expenses"]
        for _ in range(5):
            out["persona_class"].append({"persona": pid, "names": [e["name"] for e in ex],
                                         "gold": [e["cash_only"] for e in ex],
                                         "llm": agent1_schedule.classify_by_llm([e["name"] for e in ex])})
    llm.ask = lambda *a, **k: None  # 배분안 계산에는 LLM을 쓰지 않는다
    fees = data_loader.load_fees()
    runs = {p: pipeline.run(data_loader.load_persona(p)) for p in data_loader.persona_ids()}
    for pid, r in runs.items():
        base = agent6_writer.explain(r["plan"], r["cost"], r["trip"], fees)
        for _ in range(5):
            llm.ask = ask
            text = llm.ask(agent6_writer.prompt(base))
            issues = agent5_verifier.check_text(text, base) if text else []
            out["texts"].append({"persona": pid, "base": base, "text": text,
                                 "issues": [i.message for i in issues]})
    out["calls"] = calls
    import os
    out["model"] = os.getenv("GEMINI_MODEL")
    path = ROOT / "results" / "llm_eval.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    def score(flags):
        return sum(a == b for a, b in zip(flags, gold)) if flags else None
    print("규칙 맞힌 수", score(out["rule"]), "/ 20, LLM", [score(x) for x in out["llm"]])
    for x in out["llm"]:
        print(" 틀린 항목:", [n for n, g, f in zip(names, gold, x or []) if g != f])
    print("규칙이 틀린 항목:", [n for n, g, f in zip(names, gold, out["rule"]) if g != f])
    wrong = [(x["persona"], n, f) for x in out["persona_class"]
             for n, g, f in zip(x["names"], x["gold"], x["llm"] or []) if g != f]
    total = sum(len(x["gold"]) for x in out["persona_class"])
    print("페르소나 분류 항목", total, "틀린 것", wrong, "응답 없음", sum(x["llm"] is None for x in out["persona_class"]))
    print("호출", len(calls), "성공", sum(c["ok"] for c in calls), "초", [c["sec"] for c in calls])
    print("실패 이유", {c["error"] for c in calls if not c["ok"]})
    for t in out["texts"]:
        print(t["persona"], "통과" if t["text"] and not t["issues"] else t["issues"] or "응답 없음", "|", t["text"])


if __name__ == "__main__":
    main()
