"""④ 배분 최적화: 조건을 지키면서 총비용이 가장 낮은 배분안을 찾는다.

후보를 모두 계산해 비교한다(전수 탐색). 금액은 10% 간격에 한도 지점을 더해 나눈다.
"""
from itertools import product

from . import agent2_cost
from .models import InputError, Plan

STEPS = 10
EPS = 1e-6


def used_by_method(plan, trip):
    """한도와 비교할 수단별 총사용액(예비비 포함)."""
    used = dict(plan.pay)
    for m, a in plan.atm.items():
        used[m] = used.get(m, 0) + a + (trip.atm_operator_fee if a else 0)
    if plan.exchange:
        used["cash"] = used.get("cash", 0) + plan.exchange
    if plan.buffer:
        used[plan.buffer_method] = used.get(plan.buffer_method, 0) + plan.buffer
    return used


def splits(total, channels, points):
    """total을 channels에 나누는 모든 후보. points는 추가로 시험할 금액."""
    if total <= 0:
        return [{}]
    if not channels:
        return []
    grid = sorted({total * i / STEPS for i in range(STEPS + 1)}
                  | {p for p in points if 0 < p < total} | {total - p for p in points if 0 < p < total})

    def go(left, chs):
        if len(chs) == 1:
            yield {chs[0]: left} if left > EPS else {}
            return
        for g in grid:
            if g <= left + EPS:
                for rest in go(left - g, chs[1:]):
                    yield ({chs[0]: g} if g > EPS else {}) | rest
    return list(go(total, channels))


def candidates(trip, fees, rates):
    rate, usd = rates[trip.currency], rates["USD"]
    cards = [m for m in trip.methods if fees[m]["type"] in ("credit", "prepaid")]
    cash_ch = [("exchange", "cash")] if "cash" in trip.methods else []
    if trip.atm_operator_fee is not None:
        cash_ch += [("atm", m) for m in trip.methods if fees[m]["type"] == "prepaid"]
    buffers = trip.methods if trip.buffer > 0 else [None]

    caps = list(trip.caps.values())
    limits = [fees[m]["atm"]["free_usd"] * usd.base / rate.base
              for k, m in cash_ch if k == "atm" and fees[m]["atm"]["free_usd"]]
    # 카드로 낼 수 있는 지출은 환전한 현금으로도 낼 수 있다.
    pay_ch = cards + (["cash"] if "cash" in trip.methods else [])

    for pay, csh, buf in product(splits(trip.card_need, pay_ch, caps),
                                 splits(trip.cash_need, cash_ch, caps + limits), buffers):
        pay = dict(pay)
        ex = pay.pop("cash", 0) + csh.get(("exchange", "cash"), 0)
        plan = Plan(pay=pay, exchange=ex,
                    atm={m: a for (k, m), a in csh.items() if k == "atm"},
                    buffer_method=buf, buffer=trip.buffer if buf else 0.0)
        if all(a <= trip.caps.get(m, float("inf")) + EPS for m, a in used_by_method(plan, trip).items()):
            yield plan


def run(trip, fees, rates, banned=()):
    """(배분안, 비용, 비교한 후보 수)"""
    best, count = None, 0
    for plan in candidates(trip, fees, rates):
        cost = agent2_cost.run(plan, trip, fees, rates)
        # ⑤가 제외하라고 한 수단이라도, 요율이 확인되는 배분안이면 남긴다.
        if any(("buffer", m) in banned for m in cost.unknown):
            continue
        count += 1
        # 비용이 같으면 쓰는 수단이 적은 쪽을 고른다.
        key = (round(cost.total, 4), len(used_by_method(plan, trip)))
        if best is None or key < best[0]:
            best = (key, plan, cost)
    if best is None:
        raise InputError("조건을 모두 지키는 배분안이 없습니다. 한도나 결제수단을 확인해 주세요.")
    return best[1], best[2], count


def baselines(trip, fees):
    """비교용 단순 전략. 현금 전용 지출은 어느 전략이든 환전 현금으로 낸다."""
    out = {}
    if "cash" not in trip.methods and trip.cash_need:
        return out
    for kind, label in (("credit", "신용카드 중심"), ("prepaid", "트래블카드 중심")):
        for m in trip.methods:
            if fees[m]["type"] == kind:
                out[label] = Plan(pay={m: trip.card_need} if trip.card_need else {}, exchange=trip.cash_need,
                                  buffer_method=m if trip.buffer else None, buffer=trip.buffer)
                break
    if "cash" in trip.methods:
        out["전액 현금 환전"] = Plan(exchange=trip.card_need + trip.cash_need,
                                buffer_method="cash" if trip.buffer else None, buffer=trip.buffer)
    return out
