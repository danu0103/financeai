"""⑥ 결과 작성: 배분안 설명과 할 일 목록을 만든다.

할 일 목록은 계산 결과에서 규칙으로 만든다. LLM은 설명 문장만 다듬고,
계산 결과에 없는 숫자를 쓰면 그 글을 버리고 규칙으로 만든 글을 쓴다.
"""
from . import llm
from .agent2_cost import prepaid_use
from .agent5_verifier import check_text


def local(x, cur):
    return f"{x:,.0f} JPY" if cur == "JPY" else f"{x:,.2f} {cur}"


def todo(plan, trip, fees):
    cur, out = trip.currency, []
    for m in trip.methods:
        if fees[m]["type"] == "credit":
            out.append(("출국 전", f"{fees[m]['name']} 해외 원화결제(DCC) 차단 신청"))
        if fees[m]["type"] == "prepaid":
            load = prepaid_use(plan, trip, m) + (plan.buffer if plan.buffer_method == m else 0)
            if load > 0:
                out.append(("출국 전", f"{fees[m]['name']}에 {local(load, cur)} 충전"))
    cash = plan.exchange + (plan.buffer if plan.buffer_method == "cash" else 0)
    if cash > 0:
        out.append(("출국 전", f"현금 {local(cash, cur)} 환전"))
    for m, a in plan.atm.items():
        if a > 0:
            out.append(("현지", f"{fees[m]['name']} 카드로 ATM에서 {local(a, cur)} 인출"))
    out.append(("현지", f"결제 화면에서 원화(KRW)가 아닌 현지 통화({cur}) 선택"))
    if plan.buffer > 0 and fees[plan.buffer_method]["type"] != "credit":
        where = "현금으로" if plan.buffer_method == "cash" else f"{fees[plan.buffer_method]['name']}에"
        out.append(("귀국 후", f"{where} 남은 외화의 환급 조건 확인"))
    return out


def explain(plan, cost, trip, fees):
    cur = trip.currency
    parts = []
    if plan.exchange:
        parts.append(f"출국 전 현금 환전 {local(plan.exchange, cur)}")
    parts += [f"여행 중 {fees[m]['name']} 결제 {local(a, cur)}" for m, a in plan.pay.items()]
    parts += [f"여행 중 {fees[m]['name']} ATM 인출 {local(a, cur)}" for m, a in plan.atm.items()]
    text = ", ".join(parts) + f". 매매기준율보다 더 드는 비용은 {cost.total:,.0f}원입니다."
    if plan.buffer:
        name, amount = fees[plan.buffer_method]["name"], local(plan.buffer, cur)
        text += {"credit": f" 예비비 {amount}: 미리 바꾸지 않고, 모자랄 때만 {name} 사용.",
                 "prepaid": f" 예비비 {amount}: 출국 전 {name}에 추가 충전.",
                 "cash": f" 예비비 {amount}: 출국 전 현금으로 추가 환전."}[fees[plan.buffer_method]["type"]]
    return text


def prompt(base):
    return ("아래 사실만 써서 초보 여행자에게 2~3문장으로 설명하세요. 앞으로 할 계획으로 쓰고, "
            "'출국 전'과 '여행 중'을 바꾸지 말고, 숫자는 빠짐없이 그대로 쓰되 새 숫자를 만들지 말고, "
            f"새 카드 가입을 권하지 마세요.\n{base}")


def run(plan, cost, trip, fees):
    """(설명, 작성 방식, 할 일 목록)"""
    base = explain(plan, cost, trip, fees)
    ai = llm.ask(prompt(base))
    if ai and not check_text(ai, base):
        return ai.strip(), "AI가 작성한 설명", todo(plan, trip, fees)
    return base, "규칙으로 작성한 설명", todo(plan, trip, fees)
