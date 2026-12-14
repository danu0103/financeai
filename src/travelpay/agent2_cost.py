"""② 비용 계산: 배분안에 수수료 공식을 적용한다. (항목별 비용을 더하는 방식)

기준: 비용 = 매매기준율로만 바꿨을 때보다 더 드는 돈.
"""
from .models import Cost


def credit_factor(rates, fee):
    """신용카드로 매매기준율 1원어치를 쓸 때 실제 청구되는 원화.

    공식은 미화 환산 후 전신환매도율을 쓴다. 현지통화 -> 미화는 매매기준율의 비율로 바꾼다고 가정한다.
    두 수수료는 모두 전신환매도율로 바꾼 금액에 붙는다고 가정한다.
    """
    usd = rates["USD"]
    return usd.tts / usd.base * (1 + fee["brand_fee"] + fee["service_fee"])


def atm_issuer_fee_usd(amount_usd, rule):
    """카드사 인출 수수료(미화). 수단마다 1회 인출로 가정하므로 횟수 한도는 넘지 않는다."""
    if rule["free_usd"] is None or amount_usd <= rule["free_usd"]:
        return 0.0
    return (amount_usd - rule["free_usd"]) * rule["over_rate"] + rule["over_fixed_usd"]


def prepaid_use(plan, trip, mid):
    """선불 수단에서 실제로 쓴 금액(결제 + 인출 + 현지 운영사 수수료)."""
    atm = plan.atm.get(mid, 0)
    return plan.pay.get(mid, 0) + atm + (trip.atm_operator_fee if atm else 0)


def refund_rate(mid, plan, trip, fees, rate):
    """남은 1 현지통화를 되돌려 받을 때의 원화. 요율을 모르면 None."""
    r = fees[mid]["refund"]
    if r["kind"] == "base":
        return rate.base
    if r["kind"] == "ttb_minus_rate":
        return rate.ttb * (1 - r["rate"])
    if r["kind"] == "ttb_spread_discount":
        return rate.base - (rate.base - rate.ttb) * (1 - r["discount"])
    used = prepaid_use(plan, trip, mid)
    charged = used + plan.buffer.get(mid, 0)
    return rate.base if charged and used / charged >= r["min_used_ratio"] else None


def cash_buffer_unit(trip, rate):
    """예비비 1단위를 현금으로 가져갔다가 되팔 때 드는 원화(살 때 차이 + 팔 때 차이)."""
    buy = rate.cash_buy - (rate.cash_buy - rate.base) * trip.cash_discount
    return (buy - rate.base) + (rate.base - rate.cash_sell)


def run(plan, trip, fees, rates):
    rate, usd = rates[trip.currency], rates["USD"]
    c = Cost()
    buy = rate.cash_buy - (rate.cash_buy - rate.base) * trip.cash_discount

    for mid, amt in plan.pay.items():
        if fees[mid]["type"] == "credit":
            c.card_fee += amt * rate.base * (credit_factor(rates, fees[mid]) - 1)
    c.exchange_spread += plan.exchange * (buy - rate.base)

    for mid, amt in plan.atm.items():
        if amt <= 0:
            continue
        issuer = atm_issuer_fee_usd(amt * rate.base / usd.base, fees[mid]["atm"])
        c.atm_fee += issuer * usd.base + trip.atm_operator_fee * rate.base

    for b, amount in plan.buffer.items():
        kind = fees[b]["type"]
        if kind == "cash":
            c.exchange_spread += amount * (buy - rate.base)
            c.refund_loss += amount * (rate.base - rate.cash_sell)
        elif kind == "prepaid":
            rr = refund_rate(b, plan, trip, fees, rate)
            if rr is None:
                c.unknown.append(b)
            else:
                c.refund_loss += amount * (rate.base - rr)
        # 신용카드에 둔 예비비는 쓰지 않으면 비용이 없다.
    return c
