"""④ 배분 최적화: 조건을 지키면서 총비용이 가장 낮은 배분안을 찾는다.

후보를 모두 계산해 비교한다(전수 탐색). 지출은 10% 간격에 한도 지점을 더해 나눈다.
예비비는 후보마다 되바꿀 때 손해가 가장 적은 곳부터 채워 나눠 담는다.
"""
import math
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
    for m, a in plan.buffer.items():
        used[m] = used.get(m, 0) + a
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


def fill_buffer(plan, trip, fees, rates, banned):
    """예비비를 손해가 적은 곳부터 담는다. 다 담지 못하면 None.

    사용 비율 조건이 있는 카드는, ⑤ 검증이 제외를 요청한 뒤에는 조건을 지키는 금액까지만 담는다.
    """
    if trip.buffer <= 0:
        return {}
    rate, used = rates[trip.currency], used_by_method(plan, trip)
    options = []
    for i, m in enumerate(trip.methods):
        room = trip.caps.get(m, float("inf")) - used.get(m, 0)
        kind, unit = fees[m]["type"], 0.0
        if kind == "cash":
            unit = agent2_cost.cash_buffer_unit(trip, rate)
        elif kind == "prepaid":
            refund = fees[m]["refund"]
            if refund["kind"] != "unknown_unless_used":
                unit = rate.base - agent2_cost.refund_rate(m, plan, trip, fees, rate)
            elif ("buffer", m) in banned:
                spent, need = agent2_cost.prepaid_use(plan, trip, m), refund["min_used_ratio"]
                room = min(room, math.floor(spent * (1 - need) / need))
        if room > EPS:
            # 손해가 같으면 한 곳에 다 담을 수 있는 쪽, 이미 쓰는 쪽을 먼저 고른다.
            options.append((round(unit, 6), -room, m not in used, i, m, room))
    out, left = {}, trip.buffer
    for *_, m, room in sorted(options):
        if left <= EPS:
            break
        out[m] = min(left, room)
        left -= out[m]
    return out if left <= EPS else None


def candidates(trip, fees, rates, banned=()):
    rate, usd = rates[trip.currency], rates["USD"]
    cards = [m for m in trip.methods if fees[m]["type"] in ("credit", "prepaid")]
    cash_ch = [("exchange", "cash")] if "cash" in trip.methods else []
    if trip.atm_operator_fee is not None:
        cash_ch += [("atm", m) for m in trip.methods if fees[m]["type"] == "prepaid"]

    caps = list(trip.caps.values())
    limits = [fees[m]["atm"]["free_usd"] * usd.base / rate.base
              for k, m in cash_ch if k == "atm" and fees[m]["atm"]["free_usd"]]
    # 카드로 낼 수 있는 지출은 환전한 현금으로도 낼 수 있다.
    pay_ch = cards + (["cash"] if "cash" in trip.methods else [])

    for pay, csh in product(splits(trip.card_need, pay_ch, caps),
                            splits(trip.cash_need, cash_ch, caps + limits)):
        pay = dict(pay)
        ex = pay.pop("cash", 0) + csh.get(("exchange", "cash"), 0)
        plan = Plan(pay=pay, exchange=ex,
                    atm={m: a for (k, m), a in csh.items() if k == "atm"})
        buffer = fill_buffer(plan, trip, fees, rates, banned)
        if buffer is None:
            continue
        plan.buffer = buffer
        if all(a <= trip.caps.get(m, float("inf")) + EPS for m, a in used_by_method(plan, trip).items()):
            yield plan


def run(trip, fees, rates, banned=()):
    """(배분안, 비용, 비교한 후보 수)"""
    best, count = None, 0
    for plan in candidates(trip, fees, rates, banned):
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


BASELINE = "일반 신용카드 사용자"
BASELINE_CARD = "credit_kb_master"
TRAVEL = "트래블카드 사용자"
TRAVEL_CARD = "toss"  # 결제·환급 수수료가 모두 0원이라 트래블카드 중 가장 유리한 쪽으로 잡는다


def baselines(trip, fees):
    """비교 기준 두 가지. 사용자가 가진 결제수단과 상관없이 같은 사람과 비교한다.

    1. 일반 신용카드 사용자(기본): 2025년 거주자 카드 해외 사용액 중 신용카드가 68.5%였다
       (한국은행 2026-02-25 발표, 보도 재인용). 카드로 낼 수 있는 지출은 모두 신용카드
       (KB국민 마스터 수수료 기준)로 내고, 예비비도 신용카드에 둔다(쓰지 않으면 비용이 없다).
    2. 트래블카드 사용자(둘째 줄): 토스뱅크 외화통장 + 체크카드로 내고 예비비도 거기에 둔다.
    둘 다 현금만 되는 지출은 은행에서 환전한다.
    """
    out = {}
    for label, card in ((BASELINE, BASELINE_CARD), (TRAVEL, TRAVEL_CARD)):
        out[label] = Plan(pay={card: trip.card_need} if trip.card_need else {}, exchange=trip.cash_need,
                          buffer={card: trip.buffer} if trip.buffer else {})
    return out
