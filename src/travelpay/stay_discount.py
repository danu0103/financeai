"""숙소 할인 찾기: 저장한 공식 행사 가운데 내 카드·나라·날짜에 맞는 것을 골라 숙소마다 하나씩 배정한다.

기본 비교: 할인을 모르고 일반 신용카드로 원래 요금을 결제하는 사람.
  이득 = 할인액 + 줄어든 카드 수수료
       = 할인액 + (원래 요금에 붙는 카드 수수료 - 할인받은 요금에 붙는 카드 수수료).
둘째 비교: 할인을 모르고 수수료 0원인 트래블카드로 결제하는 사람.
  이득 = 할인액 - 할인받은 요금에 붙는 카드 수수료.
카드 수수료는 KB국민 마스터 신용카드의 공식 값으로 모두 똑같이 어림한다(카드사마다 다를 수 있음).
"""
import math
from datetime import date
from itertools import product

from .agent2_cost import credit_factor
from .models import InputError

MAX_STAYS = 5      # 더 많으면 비교할 조합이 너무 많아진다
FEE_CARD = "credit_kb_master"


def _date(x, name):
    try:
        return date.fromisoformat(str(x)[:10])
    except ValueError:
        raise InputError(f"{name} 날짜를 확인해 주세요.") from None


def _money(x, name):
    try:
        v = float(x or 0)
    except (TypeError, ValueError):
        v = -1
    if not math.isfinite(v) or not 0 <= v < 1e9:
        raise InputError(f"{name} 금액을 확인해 주세요.")
    return v


def read(stays):
    """입력한 숙소를 확인해 계산하기 좋은 모양으로 바꾼다."""
    if len(stays) > MAX_STAYS:
        raise InputError(f"숙소는 {MAX_STAYS}곳까지 입력할 수 있습니다.")
    out = []
    for n, s in enumerate(stays, 1):
        name = s.get("name") or f"숙소 {n}"
        start, end = _date(s.get("checkin"), f"{name} 체크인"), _date(s.get("checkout"), f"{name} 체크아웃")
        if end <= start:
            raise InputError(f"{name}: 체크아웃은 체크인보다 뒤여야 합니다.")
        room = _money(s.get("room_krw"), f"{name} 객실 요금")
        if room == 0:
            raise InputError(f"{name} 객실 요금을 입력해 주세요.")
        out.append({"name": name, "country": s.get("country"), "checkin": start, "checkout": end,
                    "room": room, "tax": _money(s.get("tax_krw"), f"{name} 세금")})
    return out


def rate(offer, country):
    """할인율(%). 대상 나라가 아니면 None."""
    return offer["rates"].get(country, offer["rates"].get("*"))


def reject_reason(offer, stay, cards, today):
    """이 행사를 쓸 수 없는 이유. 쓸 수 있으면 None. 안내문에 없는 조건(null)은 제한이 없다고 본다."""
    d = {k: offer[k] and date.fromisoformat(offer[k]) for k in ("book_start", "book_end", "stay_start", "stay_end")}
    if not set(cards) & set(offer["cards"]):
        return "대상 카드 없음"
    if rate(offer, stay["country"]) is None:
        return "대상 나라 아님"
    if stay["checkin"] < today:
        return "체크인 날짜가 지남"
    if (d["book_start"] and today < d["book_start"]) or today > d["book_end"]:
        return "예약 기간 아님"
    if (d["stay_start"] and stay["checkin"] < d["stay_start"]) or (d["stay_end"] and stay["checkout"] > d["stay_end"]):
        return "숙박 기간 아님"
    if (stay["checkout"] - stay["checkin"]).days < offer["min_nights"]:
        return f"{offer['min_nights']}박 이상만 가능"
    return None


def value(offer, stay, fees, rates):
    """할인액, 할인받은 요금의 카드 수수료, 이득(신용카드 사용자 대비), 이득(트래블카드 사용자 대비).
    원화로만 결제하는 행사는 수수료를 몰라 이득이 None이다."""
    discount = stay["room"] * rate(offer, stay["country"]) / 100
    if offer["cap_usd"] is not None:
        discount = min(discount, offer["cap_usd"] * rates["USD"].base)
    if offer["currencies"] == ["KRW"]:
        return discount, None, None, None
    extra = credit_factor(rates, fees[FEE_CARD]) - 1
    fee = (stay["room"] + stay["tax"] - discount) * extra
    base_fee = (stay["room"] + stay["tax"]) * extra  # 일반 신용카드로 원래 요금을 낼 때의 수수료
    # 트래블카드 사용자는 원래 요금을 수수료 0원으로 낸다.
    return discount, fee, discount + base_fee - fee, discount - fee


def run(stays, cards, offers, fees, rates, today):
    rows = []
    for s in read(stays):
        options, rejected = [], []
        for o in offers:
            why = reject_reason(o, s, cards, today)
            if why:
                rejected.append({"offer": o, "why": why})
                continue
            discount, fee, gain, gain_travel = value(o, s, fees, rates)
            options.append({"offer": o, "discount": discount, "fee": fee, "gain": gain, "gain_travel": gain_travel})
        options.sort(key=lambda x: (x["gain"] is None, -(x["discount"] if x["gain"] is None else x["gain"])))
        rows.append({"stay": s, "options": options, "rejected": rejected, "pick": None})

    # 어느 숙소에나 쓸 수 있고 이득이 계산되는 행사끼리 모든 조합을 비교한다. 쓸 수 있는 횟수를 지킨다.
    # 수수료 0원 카드로 할인 없이 내는 것보다도 싼 행사만 고른다(트래블카드 사용자 대비 이득 > 0).
    # 그래야 어느 기준으로 봐도 손해가 아니다.
    choices = [[None] + [x for x in r["options"] if not x["offer"]["only_hotels"] and (x["gain_travel"] or 0) > 0]
               for r in rows]
    best, best_gain, count = (None,) * len(rows), 0.0, 0
    for combo in product(*choices):
        count += 1
        used = {}
        for x in combo:
            if x:
                used[x["offer"]["id"]] = used.get(x["offer"]["id"], 0) + 1
        if any(x and x["offer"]["max_uses"] and used[x["offer"]["id"]] > x["offer"]["max_uses"] for x in combo):
            continue
        gain = sum(x["gain_travel"] for x in combo if x)
        if gain > best_gain + 1e-9:
            best, best_gain = combo, gain
    for r, x in zip(rows, best):
        r["pick"] = x
    return {"rows": rows, "gain": sum(x["gain"] for x in best if x), "gain_travel": best_gain,
            "discount": sum(x["discount"] for x in best if x), "fee": sum(x["fee"] for x in best if x),
            "count": count}


def todo(result):
    out = []
    for r in result["rows"]:
        if r["pick"]:
            o = r["pick"]["offer"]
            code = f", 할인 코드 {o['code']}" if o["code"] else ""
            out.append(("숙소 예약", f"{r['stay']['name']}: {o['name']}. {o['how']}{code} ({o['book_end']}까지 예약)"))
    if out:
        out.append(("숙소 예약", "할인이 없는 다른 사이트의 최종 금액과 비교하고, 결제 화면에서 할인 적용 확인"))
        out.append(("숙소 예약", "무료 취소 요금으로 예약했다면 취소 마감 전에 가격을 다시 확인 "
                                "(더 싸졌으면 새 예약에도 할인이 적용되는지 본 뒤 기존 예약 취소)"))
    return out
