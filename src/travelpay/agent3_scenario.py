"""③ 환율 시나리오: 출국 후 환율이 -5% / 0% / +5% 움직이면 실제로 내는 원화가 얼마나 달라지나.

예측이 아니라 고정한 가정이다. 미리 환전·충전한 금액은 출국 전 환율로 고정되고,
신용카드 청구와 남은 외화 환급은 움직인 환율을 따른다.
(카드사 ATM 수수료의 환율 변동은 금액이 작아 반영하지 않는다.)
"""
from . import agent2_cost

SHOCKS = (-0.05, 0.0, 0.05)


def outlay(plan, trip, fees, rates, shock):
    """계획한 지출을 마치고 예비비를 돌려받은 뒤, 실제로 나간 원화."""
    rate = rates[trip.currency]
    cost = agent2_cost.run(plan, trip, fees, rates)
    planned = sum(plan.pay.values()) + plan.exchange + sum(plan.atm.values())
    total = planned * rate.base + cost.total
    for mid, amt in plan.pay.items():
        if fees[mid]["type"] == "credit":
            total += shock * amt * rate.base * agent2_cost.credit_factor(rates, fees[mid])
    if plan.buffer > 0:
        kind = fees[plan.buffer_method]["type"]
        if kind == "cash":
            total -= shock * plan.buffer * rate.cash_sell
        elif kind == "prepaid":
            total -= shock * plan.buffer * agent2_cost.refund_rate(plan.buffer_method, plan, trip, fees, rate)
    return total


def run(plan, trip, fees, rates):
    return {s: outlay(plan, trip, fees, rates, s) for s in SHOCKS}
