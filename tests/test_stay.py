"""숙소 할인: 손계산 비교, 조건에 맞지 않는 행사 거르기, 검증이 오류를 잡는지 확인."""
import copy
from datetime import date

import pytest

from travelpay import agent5_verifier, data_loader, llm, pipeline, stay_discount
from travelpay.models import InputError

TODAY = date(2026, 11, 29)
FEES = data_loader.load_fees()
_, RATES = data_loader.load_fx()
CARDS, OFFERS = data_loader.load_stays()


def stay(**change):
    return {"name": "호텔", "country": "이탈리아", "checkin": "2027-02-08", "checkout": "2027-02-10",
            "room_krw": 500000, "tax_krw": 50000} | change


def find(stays, cards, today=TODAY):
    return stay_discount.run(stays, cards, OFFERS, FEES, RATES, today)


def picks(result):
    return [r["pick"] and r["pick"]["offer"]["id"] for r in result["rows"]]


def reasons(result):
    return {x["offer"]["id"]: x["why"] for x in result["rows"][0]["rejected"]}


def test_hand_calculation():
    # 할인 500000 x 15% = 75000, 카드 비용 (550000 - 75000) x (1351.60/1338.50 x 1.0125 - 1) = 10644.47
    # 비교 기준(할인 없이 신용카드)의 카드 비용 550000 x (같은 값) = 12325.18
    # 이득 = 75000 + 12325.18 - 10644.47 = 76680.71
    # 트래블카드 사용자(할인 없이 수수료 0원) 대비 이득 = 75000 - 10644.47 = 64355.53
    r = find([stay()], ["visa_credit"])
    assert picks(r) == ["visa_hotels15"]
    assert r["discount"] == pytest.approx(75000) and r["fee"] == pytest.approx(10644.47, abs=0.01)
    assert r["gain"] == pytest.approx(76680.71, abs=0.01)
    assert r["gain_travel"] == pytest.approx(64355.53, abs=0.01)


def test_cap_is_70_usd():
    r = next(x for x in find([stay(room_krw=2000000)], ["visa_check"])["rows"][0]["options"]
             if x["offer"]["id"] == "visa_hotels15")
    assert r["discount"] == pytest.approx(70 * 1338.50)


@pytest.mark.parametrize("country, percent", [("미국", 10), ("이탈리아", 7), ("기타", 7)])
def test_rate_depends_on_country(country, percent):
    r = find([stay(country=country)], ["shinhan"])
    assert r["discount"] == pytest.approx(500000 * percent / 100)


def test_rejected_with_reason():
    assert reasons(find([stay()], ["shinhan"]))["amex_hotels"] == "대상 카드 없음"
    assert reasons(find([stay()], ["jcb"]))["jcb_renew"] == "대상 나라 아님"
    assert reasons(find([stay()], ["shinhan"], date(2027, 1, 1)))["shinhan_agoda"] == "예약 기간 아님"
    late = stay(checkin="2027-06-29", checkout="2027-07-01")
    assert reasons(find([late], ["shinhan"]))["shinhan_agoda"] == "숙박 기간 아님"
    one = stay(country="일본", checkin="2026-12-20", checkout="2026-12-21")
    assert reasons(find([one], ["visa_credit"]))["visa_banyan"] == "2박 이상만 가능"
    past = stay(checkin="2026-11-20", checkout="2026-11-22")
    assert reasons(find([past], ["shinhan"]))["shinhan_agoda"] == "체크인 날짜가 지남"


def test_last_allowed_day_is_included():
    s = stay(checkin="2027-06-28", checkout="2027-06-30")
    assert picks(find([s], ["shinhan"], date(2026, 12, 31))) == ["shinhan_agoda"]


def test_one_time_coupon_goes_to_the_stay_that_gains_most():
    # 4월 이후라 VISA15를 쓸 수 없다. 1회용 익스피디아 8%는 비싼 숙소에, 나머지는 트립닷컴 6%
    a = stay(name="싼 곳", checkin="2027-05-01", checkout="2027-05-02", room_krw=300000)
    b = stay(name="비싼 곳", checkin="2027-05-02", checkout="2027-05-03", room_krw=900000)
    assert picks(find([a, b], ["visa_credit"])) == ["visa_trip", "visa_expedia"]


def test_hotel_only_and_unknown_fee_offers_are_shown_but_not_picked():
    r = find([stay(country="일본", checkin="2026-12-20", checkout="2026-12-23")], ["visa_credit"])
    shown = {x["offer"]["id"]: x for x in r["rows"][0]["options"]}
    assert "visa_banyan" in shown and shown["visa_hotels8"]["gain"] is None
    assert picks(r) == ["visa_hotels15"]


def test_no_card_means_no_discount():
    r = find([stay()], [])
    assert picks(r) == [None] and r["gain"] == 0 and stay_discount.todo(r) == []


@pytest.mark.parametrize("bad", [dict(checkout="2027-02-08"), dict(checkin="NaT"), dict(room_krw=0),
                                 dict(room_krw=-1), dict(tax_krw=float("nan"))])
def test_bad_input(bad):
    with pytest.raises(InputError):
        find([stay(**bad)], ["visa_credit"])


def test_too_many_stays():
    with pytest.raises(InputError):
        find([stay()] * 6, ["visa_credit"])


def test_every_offer_has_source_and_evidence():
    assert len(OFFERS) == 11
    for o in OFFERS:
        assert o["url"].startswith("https://") and o["checked_at"] and o["quotes"] and set(o["cards"]) <= set(CARDS)


def codes(r, cards=("visa_credit",), today=TODAY):
    return [i.code for i in agent5_verifier.check_stays(r, OFFERS, cards, RATES, today)]


def test_verifier_catches_planted_errors():
    good = find([stay()], ["visa_credit"])
    assert codes(good) == []
    assert codes(good, cards=["amex"]) == ["STAY_RULE"]
    assert "STAY_RULE" in codes(good, today=date(2027, 1, 1))
    assert codes(good, today=date(2026, 12, 20)) == ["OLD_STAY"]
    bad = copy.deepcopy(good)
    bad["rows"][0]["pick"]["discount"] += 1000
    assert codes(bad) == ["STAY_CALC"]
    bad = copy.deepcopy(good)
    bad["rows"][0]["pick"]["offer"]["id"] = "없는 행사"
    assert codes(bad) == ["STAY_SOURCE"]
    bad = find([stay(checkin="2027-05-01", checkout="2027-05-02")], ["visa_credit"])
    assert picks(bad) == ["visa_expedia"]
    bad["rows"] *= 2
    assert codes(bad) == ["STAY_USES"]


def test_pipeline_hides_discount_when_verifier_fails(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: None)
    real = stay_discount.run

    def broken(*a):
        r = real(*a)
        r["rows"][0]["pick"]["discount"] += 1000
        return r
    p = data_loader.load_persona("P4")
    ok = pipeline.run(p, today=TODAY)
    assert ok["stay"]["gain"] == pytest.approx(254983.80, abs=0.01) and ok["todo"][0][0] == "숙소 예약"
    monkeypatch.setattr(stay_discount, "run", broken)
    r = pipeline.run(p, today=TODAY)
    assert r["status"] == "완료" and r["stay"] is None and all(w != "숙소 예약" for w, _ in r["todo"])


def test_todo_asks_to_check_price_again():
    """할인을 고른 경우에만, 예약 뒤 가격을 다시 확인하라는 할 일이 한 번 들어간다."""
    pick = {"offer": {"name": "행사", "how": "방법", "code": None, "book_end": "2026-12-31"}}
    todos = stay_discount.todo({"rows": [{"stay": {"name": "A"}, "pick": pick}]})
    assert sum("가격을 다시 확인" in text for _, text in todos) == 1
    assert "2026-12-31까지 예약" in todos[0][1]
