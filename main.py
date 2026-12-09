"""실행: python main.py P1   (P1~P4는 가상 페르소나)
결과 저장: python main.py --save
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
from travelpay import data_loader, pipeline  # noqa: E402


def report(pid):
    p = data_loader.load_persona(pid)
    fees = data_loader.load_fees()
    r = pipeline.run(p, fees=fees)
    out = [f"## {pid}. {p['title']}", "", "### 실행 기록", ""] + [f"- {x}" for x in r["log"]]
    if r["status"] != "완료":
        return "\n".join(out + ["", "**결과를 내지 않음**"] + [f"- {i.message}" for i in r["issues"]])

    out += ["", "### 비교 기준보다 덜 내는 돈 (원, 음수는 더 냄)", "",
            "| 비교 대상 | 현지 지출 | 숙소 할인 | 합계 |", "|---|--:|--:|--:|"]
    for n, s in r["saving"].items():
        out.append(f"| {n} | {s['local']:,.0f} | {s['stay']:,.0f} | {s['total']:,.0f} |")
    if r["stay"]:
        out += ["", "### 숙소 할인", "", "| 숙소 | 쓸 할인 | 할인액 | 신용카드 사용자 대비 | 트래블카드 사용자 대비 |",
                "|---|---|--:|--:|--:|"]
        for x in r["stay"]["rows"]:
            p = x["pick"]
            out.append(f"| {x['stay']['name']} | {p['offer']['name'] if p else '없음'} | "
                       + (f"{p['discount']:,.0f} | {p['gain']:,.0f} | {p['gain_travel']:,.0f} |" if p else "- | - | - |"))
    out += ["", "### ① 금액 배분안", "", f"{r['explanation']} ({r['explanation_label']})", "",
            "### ② 총비용 비교 (원, 매매기준율보다 더 드는 돈)", "",
            "| 전략 | 결제 수수료 | 환전 스프레드 | ATM | 재환전 손실 | 합계 |", "|---|--:|--:|--:|--:|--:|"]
    for n, t in r["table"].items():
        c = t["cost"]
        refund = "요율 미확인" if c.unknown else f"{c.refund_loss:,.0f}"
        total = "계산 불가" if c.unknown else f"{c.total:,.0f}"
        out.append(f"| {n} | {c.card_fee:,.0f} | {c.exchange_spread:,.0f} | {c.atm_fee:,.0f} | {refund} | {total} |")
    lo, hi = r["dcc_exposure"]
    if hi:
        out += ["", f"원화결제(DCC)를 막지 않으면 신용카드 결제에 약 {lo:,.0f}~{hi:,.0f}원이 더 붙을 수 있음"]
    out += ["", "### ③ 환율 시나리오 (실제로 나가는 원화)", "", "| 전략 | -5% | 0% | +5% |", "|---|--:|--:|--:|"]
    for n, t in r["table"].items():
        cells = [f"{v:,.0f}" for v in t["scenario"].values()] if t["scenario"] else ["계산 불가"] * 3
        out.append(f"| {n} | " + " | ".join(cells) + " |")
    out += ["", "### ④ 할 일 목록", ""] + [f"- [ ] ({w}) {t}" for w, t in r["todo"]]
    out += ["", "### 검증에서 남은 알림", ""] + ([f"- {i.level}: {i.message}" for i in r["issues"]] or ["- 없음"])
    fx = r["fx"]
    checked = ", ".join(f"{fees[m]['name']} {fees[m]['checked_at']}" for m in r["trip"].methods)
    out += ["", f"환율: {fx['bank']} 기준일 {fx['base_date']} · 수수료 확인일: {checked} · 최종 결정은 사용자가 합니다"]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["--save"]:
        head = ("# 가상 페르소나 실행 결과\n\n`python main.py --save`로 만든 파일이다. 사용자 데이터와 "
                f"현지 ATM 운영사 수수료는 모두 가상 값이다. 실행일: {date.today()}\n\n")
        path = Path(__file__).parent / "results" / "실행결과.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(head + "\n\n".join(report(i) for i in data_loader.persona_ids()) + "\n", encoding="utf-8")
        print("저장:", path.name)
    else:
        for i in sys.argv[1:] or data_loader.persona_ids():
            print(report(i), "\n")
