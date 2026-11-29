"""계산 정확도: 손으로 계산한 값과 프로그램 결과를 비교한다.

손계산에는 하나은행 2026-11-27 고시환율을 직접 적어 썼다. 데이터 파일이 바뀌면 이 값도 다시 계산해야 한다.
"""
import pytest

from travelpay import agent2_cost, data_loader
from travelpay.agent5_verifier import recompute
from travelpay.models import Plan, Trip

FEES = data_loader.load_fees()
_, RATES = data_loader.load_fx()

CASES = [
    # 이름, 통화, 배분안, Trip에 넣을 값, 손으로 계산한 비용(원)
    ("USD 100 신용카드: (1351.60 x 1.0125 - 1338.50) x 100",
     "USD", Plan(pay={"credit_kb_master": 100}), {}, 2999.50),
    ("JPY 10000 신용카드: 83887 x (1351.60/1338.50 x 1.0125 - 1)",
     "JPY", Plan(pay={"credit_kb_master": 10000}), {}, 1879.86),
    ("JPY 10000 현금 환전: (8.5355 - 8.3887) x 10000",
     "JPY", Plan(exchange=10000), {}, 1468.00),
    ("USD 100 현금 환전 50% 우대: (1361.92 - 1338.50) x 0.5 x 100",
     "USD", Plan(exchange=100), {"cash_discount": 0.5}, 1171.00),
    ("USD 100 트래블카드 결제: 수수료 없음",
     "USD", Plan(pay={"travelwallet": 100}), {}, 0.00),
    ("USD 600 트래블월렛 인출: (100 x 2% + 3) x 1338.50",
     "USD", Plan(atm={"travelwallet": 600}), {"atm_operator_fee": 3}, 6692.50),
    ("USD 500 트래블월렛 인출(한도 안): 3 x 1338.50",
     "USD", Plan(atm={"travelwallet": 500}), {"atm_operator_fee": 3}, 4015.50),
    ("USD 800 토스 인출: (100 x 1% + 3) x 1338.50",
     "USD", Plan(atm={"toss": 800}), {"atm_operator_fee": 0}, 5354.00),
    ("JPY 10000 트래블로그 예비비: 83887 - 83065 x 0.99",
     "JPY", Plan(buffer_method="travlog", buffer=10000), {}, 1652.65),
    ("EUR 100 SOL트래블 예비비: (1463.65 - 1449.02) x 0.5 x 100",
     "EUR", Plan(buffer_method="soltravel", buffer=100), {}, 731.50),
    ("JPY 10000 현금 예비비: 1468 + (8.3887 - 8.2419) x 10000",
     "JPY", Plan(buffer_method="cash", buffer=10000), {}, 2936.00),
    ("USD 트래블월렛 60 사용 + 40 남김(60%): 환급 수수료 없음",
     "USD", Plan(pay={"travelwallet": 60}, buffer_method="travelwallet", buffer=40), {}, 0.00),
]


def trip_for(cur, plan, extra):
    return Trip(currency=cur, days=5, methods=list(FEES), card_need=sum(plan.pay.values()),
                cash_need=plan.exchange + sum(plan.atm.values()), buffer=plan.buffer, **extra)


@pytest.mark.parametrize("name,cur,plan,extra,expected", CASES, ids=[c[0] for c in CASES])
def test_hand_calculation(name, cur, plan, extra, expected):
    cost = agent2_cost.run(plan, trip_for(cur, plan, extra), FEES, RATES)
    assert cost.total == pytest.approx(expected, abs=0.01)
    assert not cost.unknown


@pytest.mark.parametrize("name,cur,plan,extra,expected", CASES, ids=[c[0] for c in CASES])
def test_verifier_uses_another_path_but_agrees(name, cur, plan, extra, expected):
    assert recompute(plan, trip_for(cur, plan, extra), FEES, RATES) == pytest.approx(expected, abs=0.01)


def test_unknown_refund_fee_is_not_treated_as_zero():
    plan = Plan(pay={"travelwallet": 59}, buffer_method="travelwallet", buffer=41)
    assert agent2_cost.run(plan, trip_for("USD", plan, {}), FEES, RATES).unknown == ["travelwallet"]
