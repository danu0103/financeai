"""⑤ 검증: 결과를 보여주기 전에 다시 확인한다.

②와 다른 방식으로 검산한다. ②는 수수료를 항목별로 더하고,
여기서는 '실제로 나간 원화 - 돌려받은 원화 - 매매기준율 금액'으로 구해 두 값을 비교한다.
"""
import re
from datetime import date

from .agent4_optimizer import used_by_method
from .models import Issue

MAX_AGE_DAYS = 90      # 수수료 확인일이 이보다 오래되면 경고
MAX_STAY_AGE_DAYS = 14  # 할인 안내문 확인일이 이보다 오래되면 경고
MAX_FX_AGE_DAYS = 7    # 환율 기준일이 이보다 오래되면 경고
# 숫자가 없어도 사실과 다를 수 있거나 규제 경계를 넘는 표현
RISKY_WORDS = ("무료", "수수료 없", "전액", "보장", "무조건", "가입", "발급", "해지", "오를", "내릴", "절약", "아낄")
TOLERANCE = 1.0        # 검산 허용 오차(원)


def recompute(plan, trip, fees, rates):
    r, usd = rates[trip.currency], rates["USD"]
    cash_price = r.base + (r.cash_buy - r.base) * (1 - trip.cash_discount)
    paid, back, loaded = 0.0, 0.0, {}

    for m, a in plan.pay.items():
        f = fees[m]
        if f["type"] == "credit":
            billed = (a * r.base / usd.base) * usd.tts
            paid += billed + billed * f["brand_fee"] + billed * f["service_fee"]
        else:
            loaded[m] = loaded.get(m, 0) + a
    for m, a in plan.atm.items():
        if a:
            rule = fees[m]["atm"]
            loaded[m] = loaded.get(m, 0) + a + trip.atm_operator_fee
            amount_usd = a * r.base / usd.base
            if rule["free_usd"] is not None and amount_usd > rule["free_usd"]:
                paid += ((amount_usd - rule["free_usd"]) * rule["over_rate"] + rule["over_fixed_usd"]) * usd.base
    paid += plan.exchange * cash_price

    if plan.buffer:
        b, n = plan.buffer_method, plan.buffer
        if fees[b]["type"] == "cash":
            paid += n * cash_price
            back += n * r.cash_sell
        elif fees[b]["type"] == "prepaid":
            loaded[b] = loaded.get(b, 0) + n
            ref = fees[b]["refund"]
            price = {"base": r.base,
                     "ttb_minus_rate": r.ttb * (1 - ref.get("rate", 0)),
                     "ttb_spread_discount": r.ttb + (r.base - r.ttb) * ref.get("discount", 0),
                     "unknown_unless_used": r.base}[ref["kind"]]
            back += n * price
    paid += sum(loaded.values()) * r.base
    planned = sum(plan.pay.values()) + plan.exchange + sum(plan.atm.values())
    return paid - back - planned * r.base


def check_data(trip, fees, fx_info, today):
    issues = []
    for m in trip.methods:
        f = fees[m]
        if not f.get("sources") or not f.get("checked_at"):
            issues.append(Issue("error", "NO_SOURCE", f"{f['name']}: 출처나 확인일이 없습니다."))
            continue
        age = (today - date.fromisoformat(f["checked_at"])).days
        if age < 0:
            issues.append(Issue("error", "FUTURE_DATE", f"{f['name']}: 확인일이 미래입니다."))
        elif age > MAX_AGE_DAYS:
            issues.append(Issue("warning", "OLD_FEE", f"{f['name']}: 수수료 확인일이 {age}일 지났습니다."))
        for k in ("brand_fee", "service_fee"):
            if k in f and not 0 <= f[k] <= 0.1:
                issues.append(Issue("error", "FEE_RANGE", f"{f['name']}: {k} 값이 범위를 벗어났습니다."))
    age = (today - date.fromisoformat(fx_info["base_date"])).days
    if age < 0:
        issues.append(Issue("error", "FUTURE_DATE", "환율 기준일이 미래입니다."))
    elif age > MAX_FX_AGE_DAYS:
        issues.append(Issue("warning", "OLD_FX", f"환율 기준일이 {age}일 지났습니다."))
    return issues


def check_classification(trip):
    """AI와 규칙이 현금 필요 여부를 다르게 봤고 사용자가 정하지 않은 항목은 확인을 요청한다."""
    return [Issue("warning", "CONFIRM_CASH", f"'{i['name']}'에 현금이 꼭 필요한지 확인해 주세요 "
                  f"(AI 판단: {'필요' if i['cash_only'] else '불필요'}). 답에 따라 비용이 달라집니다.")
            for i in trip.items if i["unsure"]]


def check_plan(plan, cost, trip, fees, rates):
    issues = []

    def error(code, message, retry="optimize", ban=None):
        issues.append(Issue("error", code, message, retry, ban))

    for m in cost.unknown:
        error("UNKNOWN_FEE", f"{fees[m]['name']}: 환급 수수료를 몰라 예비비를 둘 수 없습니다.", ban=("buffer", m))
    if not cost.unknown and abs(recompute(plan, trip, fees, rates) - cost.total) > TOLERANCE:
        error("CALC_MISMATCH", "검산 결과가 비용 계산과 다릅니다.", retry="cost")
    numbers = list(plan.pay.values()) + list(plan.atm.values()) + [plan.exchange, plan.buffer]
    if any(x < -1e-6 for x in numbers):
        error("NEGATIVE", "음수 금액이 있습니다.")
    total = sum(plan.pay.values()) + plan.exchange + sum(plan.atm.values())
    if abs(total - trip.card_need - trip.cash_need) > 0.01:
        error("SUM", "배분 합계가 예상 지출과 다릅니다.")
    if abs(plan.buffer - trip.buffer) > 0.01:
        error("BUFFER", "예비비가 입력과 다릅니다.")
    if plan.exchange + sum(plan.atm.values()) + 0.01 < trip.cash_need:
        error("CASH_SHORT", "현금이 필요한 금액보다 적습니다.")
    for m, a in used_by_method(plan, trip).items():
        if m not in trip.methods:
            error("NOT_OWNED", f"가지고 있지 않은 수단입니다: {m}")
        if a > trip.caps.get(m, float("inf")) + 0.01:
            error("CAP", f"{m} 한도를 넘었습니다.")
    usd, r = rates["USD"], rates[trip.currency]
    for m, a in plan.atm.items():
        free = fees[m]["atm"]["free_usd"]
        if free is not None and a * r.base / usd.base > free + 0.01:
            issues.append(Issue("warning", "ATM_LIMIT", f"{fees[m]['name']}: ATM 면제 한도를 넘어 수수료가 붙습니다."))
    return issues


def check_stays(stay, offers, cards, rates, today):
    """숙소 할인 배정을 다시 확인한다. 할인액은 '원래 요금 - 실제로 낼 요금'으로 다시 구한다."""
    issues, used, known = [], {}, {o["id"]: o for o in offers}
    for r in stay["rows"]:
        if not r["pick"]:
            continue
        s, o = r["stay"], known.get(r["pick"]["offer"]["id"])
        if o is None or not o.get("url") or not o.get("checked_at"):
            issues.append(Issue("error", "STAY_SOURCE", f"{s['name']}: 할인의 출처나 확인일이 없습니다."))
            continue
        used[o["id"]] = used.get(o["id"], 0) + 1
        pay = s["room"] * (100 - o["rates"].get(s["country"], o["rates"].get("*", 0))) / 100
        if o["cap_usd"] is not None:
            pay = max(pay, s["room"] - o["cap_usd"] * rates["USD"].base)
        if abs(s["room"] - pay - r["pick"]["discount"]) > TOLERANCE:
            issues.append(Issue("error", "STAY_CALC", f"{s['name']}: 할인액 검산이 다릅니다."))
        late = o["book_end"] < today.isoformat() or (o["stay_end"] or "9999") < s["checkout"].isoformat()
        if late or not any(c in o["cards"] for c in cards):
            issues.append(Issue("error", "STAY_RULE", f"{s['name']}: 할인 조건(기간·카드)에 맞지 않습니다."))
        age = (today - date.fromisoformat(o["checked_at"])).days
        if age > MAX_STAY_AGE_DAYS:
            issues.append(Issue("warning", "OLD_STAY",
                                f"{o['name']}: 안내문을 확인한 지 {age}일 지났습니다. 예약 전에 다시 확인하세요."))
    for i, n in used.items():
        if known[i]["max_uses"] and n > known[i]["max_uses"]:
            issues.append(Issue("error", "STAY_USES", f"{known[i]['name']}: 쓸 수 있는 횟수를 넘었습니다."))
    return issues


def numbers_in(text):
    """글에 나온 숫자들. '1,000'과 '1000'은 같은 숫자로 본다."""
    return {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def check_text(text, allowed_text):
    """AI가 쓴 설명에 계산 결과에 없는 숫자나 근거 없는 표현이 있으면 지적한다."""
    issues = []
    extra = numbers_in(text) - numbers_in(allowed_text)
    if extra:
        issues.append(Issue("error", "INVENTED_NUMBER", f"계산 결과에 없는 숫자: {sorted(extra)}"))
    missing = numbers_in(allowed_text) - numbers_in(text)
    if missing:
        issues.append(Issue("error", "MISSING_NUMBER", f"빠진 숫자: {sorted(missing)}"))
    odd = sorted(set(re.findall(r"[^ -~\s가-힣·~–—‘’“”…]", text)))
    if odd:
        issues.append(Issue("error", "ODD_CHARACTER", f"이상한 글자: {odd}"))
    claims = [w for w in RISKY_WORDS if w in text and w not in allowed_text]
    if claims:
        issues.append(Issue("error", "UNSUPPORTED_CLAIM", f"근거 없는 표현: {claims}"))
    return issues
