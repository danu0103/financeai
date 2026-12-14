"""웹 화면이 실제로 열리고, 화면의 숫자가 pipeline 결과와 같은지 확인한다. (AI는 부르지 않는다)"""
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from travelpay import data_loader, llm, pipeline  # noqa: E402


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: None)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def calculate(app):
    return next(b for b in app.button if b.label == "계산하기").click().run()


def test_opens(app):
    assert not app.exception
    assert "result" not in app.session_state


@pytest.mark.parametrize("pid", data_loader.persona_ids())
def test_same_as_pipeline(app, pid):
    app.selectbox[0].select(pid).run()
    calculate(app)
    assert not app.exception
    r = pipeline.run(data_loader.load_persona(pid))
    s, t = r["saving"]["일반 신용카드 사용자"], r["saving"]["트래블카드 사용자"]
    assert app.metric[0].value == f"{abs(s['total']):,.0f}원"
    assert ("덜" if s["total"] >= 0 else "더") in app.metric[0].label
    # 둘째 줄: 트래블카드 사용자와 비교 (같으면 '같습니다')
    second = f"{abs(t['total']):,.0f}원" if abs(t["total"]) >= 1 else "내는 돈이 같습니다"
    assert any(m.value.startswith("트래블카드 사용자") and second in m.value for m in app.markdown)
    assert metric(app, "매매기준율") == f"{r['cost'].total:,.0f}원"
    assert len(todos(app)) == len(r["todo"])


def metric(app, start):
    return next(m.value for m in app.metric if m.label.startswith(start))


def todos(app):
    return [c for c in app.checkbox if c.key and c.key.startswith("todo_")]


def widget(app, kind, key):
    return next(w for w in getattr(app, kind) if w.key == key)


def test_input_error_is_shown_without_result(app):
    calculate(app)
    widget(app, "checkbox", "P1_cash").uncheck()
    widget(app, "multiselect", "P1_travel").set_value([])
    calculate(app)
    assert not app.exception
    assert app.error and "현금을 구할 수단" in app.error[0].value
    assert not app.metric


def test_methods_are_asked_by_kind(app):
    """신용카드·현금은 체크, 트래블카드는 목록에서 고른다. 예시(P1)의 결제수단이 그대로 들어간다."""
    assert widget(app, "checkbox", "P1_credit").value and widget(app, "checkbox", "P1_cash").value
    assert widget(app, "multiselect", "P1_travel").value == ["travlog"]
    calculate(app)
    assert app.session_state["user"]["methods"] == data_loader.load_persona("P1")["methods"]
    widget(app, "checkbox", "P1_credit").uncheck()
    calculate(app)
    assert app.session_state["user"]["methods"] == ["travlog", "cash"]


def test_result_stays_when_todo_is_checked(app):
    calculate(app)
    before = app.metric[0].value
    todos(app)[0].check().run()
    assert not app.exception and app.metric[0].value == before and todos(app)[0].value


def test_cap_is_used(app):
    app.selectbox[0].select("P3").run()
    next(n for n in app.number_input if n.key == "P3_cap_toss").set_value(100000)
    calculate(app)
    assert not app.exception
    plan = app.session_state["result"]["plan"]
    rate = data_loader.load_fx()[1]["EUR"].base
    used = plan.pay.get("toss", 0) + plan.buffer.get("toss", 0)
    assert used * rate <= 100000 + 1


def test_changing_example_clears_old_result(app):
    calculate(app)
    app.selectbox[0].select("P2").run()
    assert not app.exception and not app.metric


def test_stay_discount_is_shown(app):
    app.selectbox[0].select("P4").run()
    calculate(app)
    assert not app.exception
    r = pipeline.run(data_loader.load_persona("P4"))
    if r["stay"]["gain"]:  # 행사 예약 기간이 끝나면 이득이 0원이다
        assert metric(app, "할인 없이") == f"{r['stay']['gain']:,.0f}원"
    assert app.session_state["result"]["stay"]["gain"] == r["stay"]["gain"]


def test_stay_is_hidden_without_stays(app):
    calculate(app)
    assert app.session_state["result"]["stay"] is None and len(app.metric) == 2


def test_payment_method_is_not_asked(app):
    """입력 표는 결제 방법을 묻지 않고, AI(테스트에서는 규칙)가 정한 값을 결과에서 보여 준다."""
    calculate(app)
    assert all(e["cash_only"] is None for e in app.session_state["user"]["expenses"])
    r = app.session_state["result"]
    assert r["how"] == "규칙"
    assert [i["cash_only"] for i in r["trip"].items] == [False, False, True, False]  # P1: '교통 (현금 충전)'만
    assert any(b.label == "고친 내용으로 다시 계산" for b in app.button)


def test_fixed_payment_method_is_remembered(app):
    """결과 화면에서 고친 값(cash_fix)은 다시 계산할 때도 쓰고, AI보다 우선한다."""
    calculate(app)
    before = app.session_state["result"]["trip"].cash_need
    app.session_state["cash_fix"] = {"식비": True}
    calculate(app)
    r = app.session_state["result"]
    assert not app.exception
    assert [i["cash_only"] for i in r["trip"].items] == [False, True, True, False]
    assert r["trip"].cash_need > before


def test_example_change_forgets_fixes(app):
    calculate(app)
    app.session_state["cash_fix"] = {"식비": True}
    app.selectbox[0].select("P2").run()
    assert "cash_fix" not in app.session_state


def test_ai_guess_is_shown_until_fixed(app, monkeypatch):
    """AI가 규칙과 다르게 본 항목은 금액 아래에 알리고, 사용자가 정하면 사라진다."""
    monkeypatch.setattr(llm, "ask", lambda prompt, *a, **k: "[true, true, true, false]" if "true/false" in prompt else None)
    guessed = lambda: [h.proto.body for h in app.get("html") if 'class="guess"' in h.proto.body]
    calculate(app)
    assert not app.exception and len(guessed()) == 1
    assert "식비" in guessed()[0] and "현금이 필요하다고" in guessed()[0]
    app.session_state["cash_fix"] = {"숙박": False, "식비": False}
    calculate(app)
    assert not app.exception and not guessed()


def test_reason_is_shown_when_buffer_must_be_cash(app):
    """P2는 예비비 일부를 현금으로 가져가 트래블카드 사용자보다 더 낸다. 그 이유를 화면에 적는다."""
    app.selectbox[0].select("P2").run()
    calculate(app)
    assert not app.exception
    assert any("현지에서 더 내는 이유" in h.proto.body and "173.24 USD" in h.proto.body for h in app.get("html"))
    assert any(c.value.startswith("예비비를 나눠 담았어요") for c in app.caption)


def test_back_to_input_keeps_what_was_typed(app):
    """결과 화면에서 '다시 입력하기'를 누르면 입력 화면으로 가고, 고른 값은 그대로다."""
    calculate(app)
    widget(app, "checkbox", "P1_credit").uncheck()
    calculate(app)
    next(b for b in app.button if b.label == "← 다시 입력하기").click().run()
    assert not app.exception and not app.metric
    assert not widget(app, "checkbox", "P1_credit").value
