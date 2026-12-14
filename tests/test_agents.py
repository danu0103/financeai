"""에이전트 흐름, 검증 에이전트 효과, 입력 오류 확인. 날짜는 고정해서 언제 돌려도 같은 결과가 나오게 한다."""
import copy
from datetime import date

import pytest

from travelpay import (agent1_schedule, agent2_cost, agent3_scenario, agent4_optimizer,
                       agent5_verifier, agent6_writer, data_loader, llm, pipeline)
from travelpay.models import InputError, Plan

TODAY = date(2026, 11, 29)
FEES = data_loader.load_fees()
FX_INFO, RATES = data_loader.load_fx()


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """테스트는 실제 AI를 부르지 않는다."""
    monkeypatch.setattr(llm, "ask", lambda *a, **k: None)


def user(**change):
    u = copy.deepcopy(data_loader.load_persona("P1"))
    u.update(change)
    return u


# ---- 전체 흐름 ----

@pytest.mark.parametrize("pid", data_loader.persona_ids())
def test_every_persona_finishes_and_saving_adds_up(pid):
    p = data_loader.load_persona(pid)
    r = pipeline.run(p, today=TODAY)
    assert r["status"] == "완료"
    assert list(r["table"]) == ["추천 배분안", "일반 신용카드 사용자", "트래블카드 사용자"]
    for label, card in (("일반 신용카드 사용자", "credit_kb_master"), ("트래블카드 사용자", "toss")):
        s = r["saving"][label]
        assert s["local"] == pytest.approx(r["table"][label]["cost"].total - r["cost"].total)
        assert s["total"] == pytest.approx(s["local"] + s["stay"])
        # 기준 카드와 현금을 가졌으면 기준과 같은 배분안도 후보이므로 기준보다 비쌀 수 없다.
        if {card, "cash"} <= set(p["methods"]):
            assert s["local"] >= -0.01
    assert r["explanation_label"] in ("AI가 작성한 설명", "규칙으로 작성한 설명")
    # 트래블카드 사용자는 수수료가 없어 신용카드 사용자보다 비교 금액이 작다.
    assert r["saving"]["트래블카드 사용자"]["total"] <= r["saving"]["일반 신용카드 사용자"]["total"] + 0.01


def test_without_credit_card_can_cost_more_than_baseline():
    # P2는 신용카드가 없어 예비비 일부를 현금으로 들고 가야 하고, 남은 돈을 되바꿀 때 손해가 난다.
    # 쓰지 않은 예비비에 비용이 없는 트래블카드 사용자보다 비싸게 나오는 것이 맞다.
    r = pipeline.run(data_loader.load_persona("P2"), today=TODAY)
    assert r["saving"]["트래블카드 사용자"]["local"] < 0 and r["plan"].buffer["cash"] > 0


def test_buffer_is_split_to_keep_the_60_percent_rule():
    r = pipeline.run(data_loader.load_persona("P2"), today=TODAY)
    plan, trip = r["plan"], r["trip"]
    spent = agent2_cost.prepaid_use(plan, trip, "travelwallet")
    assert set(plan.buffer) == {"travelwallet", "cash"}
    assert sum(plan.buffer.values()) == pytest.approx(trip.buffer)
    assert spent / (spent + plan.buffer["travelwallet"]) >= 0.60 and not r["cost"].unknown


def test_verifier_sends_back_to_optimizer_when_fee_is_unknown():
    r = pipeline.run(data_loader.load_persona("P2"), today=TODAY)
    assert any("④ 배분 최적화로 되돌아감" in x for x in r["log"])
    assert not r["cost"].unknown


def test_retry_keeps_plans_that_meet_the_60_percent_rule():
    p = copy.deepcopy(data_loader.load_persona("P2"))
    p["buffer_krw"] = 700000   # 현금을 전부 환전하면 60% 미만, 인출을 섞으면 60% 이상
    trip, _ = agent1_schedule.run(p, FEES, RATES)
    plan, cost, _ = agent4_optimizer.run(trip, FEES, RATES, {("buffer", "travelwallet")})
    assert list(plan.buffer) == ["travelwallet"] and not cost.unknown


def test_verifier_sends_back_to_cost_when_numbers_differ(monkeypatch):
    real, broken = agent4_optimizer.run, {"first": True}

    def run(*a, **k):
        plan, cost, n = real(*a, **k)
        if broken.pop("first", False):
            cost.card_fee += 5000
        return plan, cost, n
    monkeypatch.setattr(agent4_optimizer, "run", run)
    r = pipeline.run(user(), today=TODAY)
    assert any("② 비용 계산으로 되돌아감" in x for x in r["log"]) and r["status"] == "완료"


def test_gives_no_result_when_it_cannot_be_fixed(monkeypatch):
    monkeypatch.setattr(agent5_verifier, "recompute", lambda *a: -99999)
    assert pipeline.run(user(), today=TODAY)["status"] == "실패"


def test_caps_are_respected():
    r = pipeline.run(user(caps_krw={"travlog": 333333}), today=TODAY)
    used = agent4_optimizer.used_by_method(r["plan"], r["trip"])
    assert used["travlog"] * RATES["JPY"].base <= 333333.1


def test_impossible_caps_raise():
    with pytest.raises(InputError):
        pipeline.run(user(caps_krw={"travlog": 1, "cash": 1, "credit_kb_master": 1}), today=TODAY)


# ---- ③ 시나리오 ----

def test_prepaid_is_locked_and_credit_moves_with_fx():
    trip, _ = agent1_schedule.run(user(buffer_krw=0), FEES, RATES)
    locked = agent3_scenario.run(Plan(pay={"travlog": 1000}), trip, FEES, RATES)
    credit = agent3_scenario.run(Plan(pay={"credit_kb_master": 1000}), trip, FEES, RATES)
    assert locked[-0.05] == locked[0.0] == locked[0.05]
    assert credit[0.05] / credit[0.0] == pytest.approx(1.05)
    assert credit[-0.05] / credit[0.0] == pytest.approx(0.95)


# ---- ⑤ 검증 에이전트 효과: 일부러 넣은 오류를 잡아내는가 ----

def _plan_faults():
    base = dict(pay={"travlog": 100}, exchange=50, atm={}, buffer={"credit_kb_master": 10})
    return {
        "CALC_MISMATCH": (base, {"card_fee": 5000}),
        "SUM": (base | {"pay": {"travlog": 90}}, {}),
        "BUFFER": (base | {"buffer": {}}, {}),
        "CASH_SHORT": (base | {"exchange": 10, "pay": {"travlog": 140}}, {}),
        "NEGATIVE": (base | {"pay": {"travlog": 110, "credit_kb_master": -10}}, {}),
        "NOT_OWNED": (base | {"pay": {"toss": 100}}, {}),
        "CAP": (base | {"pay": {"credit_kb_master": 100}}, {}),
        "UNKNOWN_FEE": (base | {"pay": {"travlog": 100}, "buffer": {"travelwallet": 10}}, {}),
        "ATM_LIMIT": (base | {"exchange": 0, "atm": {"travelwallet": 100000}}, {}),
    }


@pytest.mark.parametrize("code", list(_plan_faults()))
def test_verifier_catches_plan_fault(code):
    from travelpay.models import Trip
    kw, change = _plan_faults()[code]
    trip = Trip("JPY", 5, ["credit_kb_master", "travlog", "travelwallet", "cash"], 100, 50, 10,
                atm_operator_fee=0, caps={"credit_kb_master": 50})
    plan = Plan(**kw)
    cost = agent2_cost.run(plan, trip, FEES, RATES)
    for k, v in change.items():
        setattr(cost, k, getattr(cost, k) + v)
    assert code in [i.code for i in agent5_verifier.check_plan(plan, cost, trip, FEES, RATES)]


@pytest.mark.parametrize("code,field,value", [
    ("OLD_FEE", "checked_at", "2026-01-01"), ("FUTURE_DATE", "checked_at", "2027-01-01"),
    ("NO_SOURCE", "sources", []), ("FEE_RANGE", "brand_fee", 1.0)])
def test_verifier_catches_data_fault(code, field, value):
    fees = copy.deepcopy(FEES)
    fees["credit_kb_master"][field] = value
    trip, _ = agent1_schedule.run(user(), fees, RATES)
    assert code in [i.code for i in agent5_verifier.check_data(trip, fees, FX_INFO, TODAY)]


def test_verifier_catches_old_fx():
    trip, _ = agent1_schedule.run(user(), FEES, RATES)
    codes = [i.code for i in agent5_verifier.check_data(trip, FEES, FX_INFO | {"base_date": "2026-10-01"}, TODAY)]
    assert codes == ["OLD_FX"]


def test_good_plan_has_no_issue():
    r = pipeline.run(user(), today=TODAY)
    assert r["issues"] == []


# ---- 입력 오류 ----

@pytest.mark.parametrize("change", [
    {"currency": "CNY"}, {"methods": []}, {"methods": ["없는카드"]}, {"expenses": []},
    {"expenses": [{"name": "식비", "amount_krw": -1}]}, {"expenses": [{"name": "식비", "amount_krw": "십만원"}]},
    {"expenses": [{"name": "식비", "amount_krw": float("nan")}]}, {"cash_discount": 1.5},
    {"methods": ["credit_kb_master"]}])
def test_bad_input_is_rejected(change):
    with pytest.raises(InputError):
        pipeline.run(user(**change), today=TODAY)


# ---- LLM을 쓸 때의 안전장치 ----

def test_llm_answer_is_used_only_when_format_is_right(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "[true, false]")
    assert agent1_schedule.classify_by_llm(["a", "b"]) == [True, False]
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "[true]")
    assert agent1_schedule.classify_by_llm(["a", "b"]) is None
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "모르겠습니다")
    assert agent1_schedule.classify_by_llm(["a", "b"]) is None


def test_user_mark_beats_classifier():
    trip, _ = agent1_schedule.run(user(expenses=[{"name": "현금", "amount_krw": 1000, "cash_only": False}]), FEES, RATES)
    assert trip.cash_need == 0


def test_llm_text_with_invented_number_is_thrown_away(monkeypatch):
    r = pipeline.run(user(), today=TODAY)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "이 방법으로 99,999원을 아낍니다.")
    text, label, _ = agent6_writer.run(r["plan"], r["cost"], r["trip"], FEES)
    assert label == "규칙으로 작성한 설명" and "99,999" not in text


@pytest.mark.parametrize("said", ["남은 돈은 수수료 없이 돌려받습니다.", "새 카드를 발급받으세요.", "환율이 오를 테니 미리 바꾸세요."])
def test_llm_text_with_unsupported_claim_is_thrown_away(monkeypatch, said):
    r = pipeline.run(user(), today=TODAY)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: said)
    assert agent6_writer.run(r["plan"], r["cost"], r["trip"], FEES)[1] == "규칙으로 작성한 설명"


def test_disagreement_asks_the_user_and_user_mark_settles_it(monkeypatch):
    """2026-11-29 실제 호출에서 AI가 '식비'를 현금 전용으로 봐서 비용이 달라진 적이 있다."""
    monkeypatch.setattr(agent1_schedule, "classify_by_llm", lambda names: [True])
    r = pipeline.run(user(expenses=[{"name": "식비", "amount_krw": 100000}]), today=TODAY)
    assert [i.code for i in r["issues"]] == ["CONFIRM_CASH"]
    r = pipeline.run(user(expenses=[{"name": "식비", "amount_krw": 100000, "cash_only": False}]), today=TODAY)
    assert r["issues"] == [] and r["trip"].cash_need == 0


def test_text_with_odd_character_is_thrown_away():
    base = "토스뱅크 1,000원"
    assert [i.code for i in agent5_verifier.check_text("토ส뱅크 1,000원", base)] == ["ODD_CHARACTER"]
    assert agent5_verifier.check_text(base, base) == []


def test_cut_off_text_is_thrown_away(monkeypatch):
    """2026-11-29 실제 호출에서 '트래'로 끊긴 글이 통과한 적이 있다."""
    r = pipeline.run(user(), today=TODAY)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "트래")
    assert agent6_writer.run(r["plan"], r["cost"], r["trip"], FEES)[1] == "규칙으로 작성한 설명"


@pytest.mark.parametrize("finish,expected", [("STOP", "트래블월렛"), ("MAX_TOKENS", None)])
def test_answer_pieces_are_joined_and_unfinished_answer_is_dropped(monkeypatch, finish, expected):
    import io
    import json
    monkeypatch.undo()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    body = {"candidates": [{"finishReason": finish, "content": {"parts": [
        {"text": "생각", "thought": True}, {"text": "트래"}, {"text": "블월렛"}]}}]}
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(body).encode()))
    assert llm.ask("안녕") == expected


def test_no_key_means_no_call(monkeypatch):
    monkeypatch.undo()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert llm.ask("안녕") is None
