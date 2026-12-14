"""웹 화면(Streamlit). 실행: python -m streamlit run app.py

화면은 입력을 받아 pipeline.run에 넘기고 결과를 보여주기만 한다. 금액 계산은 src/travelpay가 한다.
입력한 내용은 저장하지 않는다.
"""
import sys
from datetime import date
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))
from travelpay import agent2_cost, agent6_writer, data_loader, pipeline, stay_discount  # noqa: E402
from travelpay.agent4_optimizer import BASELINE, TRAVEL  # noqa: E402
from travelpay.models import InputError  # noqa: E402

BASELINE_NOTE = ("기본 비교는 숙소 할인을 모르고, 현금만 되는 곳은 은행에서 환전하고 나머지는 모두 일반 신용카드"
                 "(KB국민 마스터 수수료 기준)로 결제하는 사람입니다. 2025년 해외 카드 사용액의 68.5%가 신용카드였습니다"
                 "(한국은행 2026-02-25 발표). 둘째 줄은 같은 조건에서 신용카드 대신 수수료가 없는 트래블카드"
                 "(토스뱅크 외화통장 + 체크카드 기준)로 결제하는 사람입니다.")


def than(label, amount):
    """'○○보다 ○원 덜 냅니다' 문장. amount가 음수면 더 낸다."""
    if abs(amount) < 1:
        return f"{label}와 내는 돈이 같습니다"
    return f"{label}보다 {won(abs(amount))} {'덜' if amount > 0 else '더'} 냅니다"

CURRENCIES = {"EUR": "유럽 (유로)", "JPY": "일본 (엔)", "USD": "미국 (달러)"}
CASH_LABEL = {False: "카드 가능", True: "현금 필요"}
COUNTRIES = ["일본", "미국", "이탈리아", "프랑스", "스페인", "독일", "그리스", "몬테네그로", "기타"]
MAX_METHODS = 4  # 더 많으면 비교할 조합이 너무 많아진다 (신용카드 + 현금 + 트래블카드 2개)
CREDIT_NAME = "신용카드 (KB국민 마스터 기준)"  # 화면에서 쓰는 이름. 수수료는 KB국민 마스터로 계산한다
PARTS = {"card_fee": "카드 결제", "exchange_spread": "현금 환전", "atm_fee": "ATM", "refund_loss": "남은 돈 되바꾸기"}
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
DELETE_HELP = "행을 지우려면 그 행의 맨 왼쪽 칸을 눌러 체크한 뒤, 표 오른쪽 위의 휴지통 아이콘을 누르세요."


def esc(text):
    """화면에서 $가 수식 기호로, *나 [가 서식으로 바뀌지 않게 한다."""
    for c in "\\$*_[]`#<>~":
        text = text.replace(c, "\\" + c)
    return text


def won(x):
    return f"{x:,.0f}원"


# 화면 모양. 색과 글꼴의 기본값은 .streamlit/config.toml에 있다. 왼쪽은 짙은 초록 요약 칸, 오른쪽은 흰 본문이다.
STYLE = """<style>
h1, h2, h3, p, li, label { word-break: keep-all; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { padding: 0; max-width: 100%; }
[data-testid="stColumn"]:has(.st-key-side_in), [data-testid="stColumn"]:has(.st-key-side_out) {
  background: #14432f; min-height: 100vh; padding: 56px 44px; }
[data-testid="stColumn"]:has(.st-key-main_in), [data-testid="stColumn"]:has(.st-key-main_out) { padding: 56px 56px 48px; }
.st-key-main_in, .st-key-main_out { max-width: 820px; }
.st-key-side_in :is(h1, p, label), .st-key-side_out :is(p, label, button, [data-testid="stMetricValue"]) { color: #fff; }
.st-key-side_in h1 { font-size: 2.6rem; line-height: 1.4; }
.st-key-side_in [data-testid="stSelectbox"] :is(input, div[role="combobox"], [data-baseweb="select"] *) { color: #17181a; }
.st-key-side_out [data-testid="stMetricValue"] { font-size: clamp(2rem, 4.25vw, 3.4rem); font-weight: 700; line-height: 1.3; }
.st-key-side_out [data-testid="stMetricLabel"] p { font-size: 1.05rem; }
.st-key-side_out :is([data-testid="stMetricLabel"], [data-testid="stMetricValue"]) * { white-space: normal; }
[data-testid="stMain"] h3 { font-size: 1.3rem; border-bottom: 2px solid #17181a; padding-bottom: 10px; }
[data-testid="stMain"] [data-testid="stRadio"] [role="radiogroup"] { gap: 8px; }
[data-testid="stMain"] [data-testid="stRadio"] [role="radiogroup"] label {
  border: 1px solid #cfd3d7; border-radius: 6px; padding: 10px 22px; margin: 0; }
[data-testid="stMain"] [data-testid="stRadioOption"] > div > div:first-child { display: none; }
[data-testid="stMain"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) { background: #14432f; border-color: #14432f; }
[data-testid="stMain"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) p { color: #fff; }
.stFormSubmitButton button { min-height: 52px; font-weight: 700; }
.row { display: flex; align-items: center; gap: 20px; padding: 12px 0; border-bottom: 1px solid #e4e6e9; }
.row .name { width: 40%; }
.row .name small { display: block; color: #6b6f76; font-size: .82rem; }
.row .track { flex: 1; }
.row .track i { display: block; height: 12px; border-radius: 2px; background: #1f6f4a; }
.row b { white-space: nowrap; margin-left: auto; text-align: right; min-width: 7em; }
.row b.good { color: #1f6f4a; }
.row .dot { width: 13px; height: 13px; border-radius: 3px; flex: none; }
.row .grow { flex: 1; }
.row .grow small { color: #6b6f76; margin-left: 8px; }
.stack { display: flex; gap: 3px; height: 28px; margin: 4px 0; }
.guess { border: 1px solid rgba(255,255,255,.45); border-radius: 8px; padding: 12px 14px; color: #fff; word-break: keep-all; }
.sum { display: flex; justify-content: space-between; padding: 6px 0; color: #fff; }
.sum.first { border-top: 1px solid rgba(255,255,255,.3); padding-top: 16px; }
.todo { background: #fff; border-radius: 8px; padding: 18px 20px; color: #17181a; margin-top: 24px; }
.todo small { color: #6b6f76; }
.todo b { display: block; font-size: 1.25rem; margin: 4px 0; word-break: keep-all; }
@media (min-width: 641px) and (max-width: 1000px) {
  .st-key-side_out [data-testid="stMetricValue"] { font-size: 1.8rem; }
}
@media (max-width: 640px) {
  .st-key-side_out [data-testid="stMetricValue"] { font-size: 3rem; }
  [data-testid="stColumn"]:has(.st-key-side_in), [data-testid="stColumn"]:has(.st-key-side_out) { min-height: auto; padding: 32px 20px; }
  [data-testid="stColumn"]:has(.st-key-main_in), [data-testid="stColumn"]:has(.st-key-main_out) { padding: 28px 20px; }
}
</style>"""
HIDE_INPUT = "<style>.st-key-inputs { display: none; }</style>"  # 결과를 볼 때는 입력칸을 숨기기만 한다
MONEY_COLORS = ["#1f6f4a", "#17181a", "#b9c2bd", "#7fae96", "#5b6b63"]


def card(name):
    return st.container(key=f"card_{name}")


@st.cache_data
def load():
    ids = data_loader.persona_ids()
    # 신용카드는 '신용카드가 있어요'로 묻기 때문에, 결과에도 같은 이름으로 보여 준다.
    fees = {m: f | {"name": CREDIT_NAME} if f["type"] == "credit" else f for m, f in data_loader.load_fees().items()}
    return fees, {p["id"]: p for p in map(data_loader.load_persona, ids)}, data_loader.load_stays()


def stay_input(p, key, cards):
    """(예약에 쓸 카드, 숙소 목록)"""
    with st.expander("숙소 할인 찾기 (선택)", expanded=bool(p.get("stays"))):
        owned = st.multiselect("숙소 예약에 쓸 수 있는 카드", list(cards), p.get("stay_cards", []),
                               format_func=cards.get, key=key("stay_cards"), placeholder="가진 카드 고르기",
                               help="카드사와 브랜드가 모두 해당하면 둘 다 고르세요. 카드번호는 받지 않습니다.")
        day = lambda s, k: date.fromisoformat(s[k])
        rows = [{"숙소": s["name"], "나라": s["country"], "체크인": day(s, "checkin"), "체크아웃": day(s, "checkout"),
                 "객실 요금(원)": s["room_krw"], "세금·수수료(원)": s["tax_krw"]} for s in p.get("stays", [])]
        cols = ["숙소", "나라", "체크인", "체크아웃", "객실 요금(원)", "세금·수수료(원)"]
        money = st.column_config.NumberColumn(min_value=0, step=1000, format="localized")
        table = st.data_editor(
            pd.DataFrame(rows, columns=cols).astype({cols[2]: "datetime64[ns]", cols[3]: "datetime64[ns]",
                                                     cols[4]: "float", cols[5]: "float"}),
            num_rows="dynamic", hide_index=True, width="stretch", key=key("stays"),
            column_config={"숙소": st.column_config.TextColumn(max_chars=30),
                           "나라": st.column_config.SelectboxColumn(options=COUNTRIES),
                           "체크인": st.column_config.DateColumn(), "체크아웃": st.column_config.DateColumn(),
                           "객실 요금(원)": money, "세금·수수료(원)": money})
        st.caption(f"객실 1개 기준, {stay_discount.MAX_STAYS}곳까지. 객실 요금은 세금을 뺀 총액입니다. "
                   "여기에 적은 숙소비는 위의 '현지에서 쓸 돈'에서 빼 주세요. " + DELETE_HELP)
    stays = []
    for r in table.to_dict("records"):
        if all(pd.isna(v) for v in r.values()):
            continue
        text = lambda k: r[k] if isinstance(r[k], str) else ""
        num = lambda k: 0 if pd.isna(r[k]) else r[k]
        stays.append({"name": text("숙소").strip(), "country": text("나라") or "기타", "checkin": r["체크인"],
                      "checkout": r["체크아웃"], "room_krw": num("객실 요금(원)"), "tax_krw": num("세금·수수료(원)")})
    return owned, stays


def method_input(fees, p, key):
    """상품 이름을 몰라도 고를 수 있게 종류별로 묻는다. (신용카드, 트래블카드, 현금)"""
    kind = lambda t: [m for m, f in fees.items() if f["type"] == t]
    credit, prepaid, cash = kind("credit")[0], kind("prepaid"), kind("cash")[0]
    st.subheader("2. 가진 결제수단")
    has_credit = st.checkbox("신용카드가 있어요", credit in p["methods"], key=key("credit"),
                            help="카드사와 상관없이 신용카드면 체크하세요. 수수료는 KB국민 마스터카드 기준으로 계산합니다.")
    has_cash = st.checkbox("출국 전에 현금으로 바꿔 갈 수 있어요", cash in p["methods"], key=key("cash"),
                          help="은행이나 환전 앱에서 미리 외화 현금으로 바꿔 가는 것입니다.")
    travel = st.multiselect(
        "해외여행용으로 돈을 충전해서 쓰는 카드(트래블카드)가 있다면 골라 주세요", prepaid,
        [m for m in p["methods"] if m in prepaid], format_func=lambda m: fees[m]["name"],
        max_selections=MAX_METHODS - 2, key=key("travel"), placeholder="없으면 비워 두세요",
        help="미리 외화를 충전해 두고 쓰는 체크·선불카드입니다. 카드 앞면이나 돈을 충전할 때 쓰는 앱 이름을 보고 "
             "고르세요. 평소 쓰는 일반 체크카드는 고르지 마세요.")
    return ([credit] if has_credit else []) + travel + ([cash] if has_cash else [])


def input_form(fees, personas, cards, side, main_area):
    pick = side.selectbox("예시로 시작하기", list(personas), format_func=lambda i: personas[i]["title"],
                        on_change=lambda: [st.session_state.pop(k, None) for k in ("result", "cash_fix", "cash_changed")],
                        help="모두 가상 여행자입니다. 고른 뒤 내 여행에 맞게 바꾸세요.")
    p = personas[pick]
    key = lambda name: f"{pick}_{name}"  # 예시를 바꾸면 입력칸도 새로 채운다
    side.caption("이름, 카드번호, 계좌번호는 적지 마세요. 입력 내용은 저장하지 않습니다. AI 연결이 켜져 있으면 "
                 "항목 이름과 계산한 배분안이 Google Gemini로 전송됩니다.")
    with main_area:
        with st.form(f"form_{pick}", enter_to_submit=False, border=False):
            with card("trip"):
                st.subheader("1. 어디로 가나요?")
                currency = st.radio("어디로 가나요?", list(CURRENCIES), index=list(CURRENCIES).index(p["currency"]),
                                    format_func=CURRENCIES.get, key=key("cur"), horizontal=True,
                                    label_visibility="collapsed")
                a, b = st.columns(2)
                days = a.number_input("며칠 동안 가나요?", 1, 30, p["days"], key=key("days"))
                buffer = b.number_input("예비비 (원)", 0, None, p["buffer_krw"], 10000, key=key("buffer"),
                                        help="모자랄 때를 대비해 남겨 두는 돈입니다.")
            with card("methods"):
                methods = method_input(fees, p, key)
            with card("money"):
                st.subheader("3. 현지에서 쓸 돈")
                st.caption("항공권은 빼고 적어 주세요.")
                # 결제 방법(현금이 꼭 필요한지)은 묻지 않는다. AI가 판단하고 결과 화면에서 고친다.
                rows = pd.DataFrame([{"항목": e["name"], "금액(원)": e["amount_krw"]} for e in p["expenses"]])
                table = st.data_editor(
                    rows, num_rows="dynamic", hide_index=True, width="stretch", key=key("table"),
                    column_config={"항목": st.column_config.TextColumn(max_chars=30),
                                   "금액(원)": st.column_config.NumberColumn(min_value=0, step=10000, format="localized")})
                st.caption("카드로 낼지 현금이 필요할지는 AI가 판단합니다. 결과 화면에서 고칠 수 있습니다. "
                           + DELETE_HELP + " 금액을 비워 둔 행은 계산에서 빠집니다.")
            with card("stays"):
                st.subheader("4. 숙소 (선택)")
                stay_cards, stays = stay_input(p, key, cards)
                with st.expander("더 정확하게 계산하기 (선택)"):
                    fee0 = p["atm_operator_fee_local"]
                    fee0 = None if fee0 is None else float(fee0)
                    atm = st.number_input(f"현지 ATM 운영사 수수료 (1회, {currency})", 0.0, None, fee0,
                                          key=key("atm"), help="모르면 비워 두세요. 비우면 ATM을 쓰지 않는 것으로 계산합니다.")
                    disc = st.number_input("현금 환율 우대율 (%)", 0, 100, 0, key=key("disc"))
                    st.caption("결제수단별 한도(원). 없으면 비워 두세요.")
                    caps = {m: st.number_input(f["name"], 0, None, None, 10000, key=key(f"cap_{m}")) for m, f in fees.items()}
            submitted = st.form_submit_button("계산하기", type="primary", width="stretch")
    if not submitted:
        return None

    expenses = []
    fixed = st.session_state.get("cash_fix", {})  # 결과 화면에서 사용자가 정한 값. 없으면 None(AI 판단)
    for r in table.to_dict("records"):
        if pd.isna(r["금액(원)"]):
            continue
        name = r["항목"].strip() if isinstance(r["항목"], str) and r["항목"].strip() else "기타"
        expenses.append({"name": name, "amount_krw": float(r["금액(원)"]), "cash_only": fixed.get(name)})
    return {"currency": currency, "days": days, "methods": methods, "expenses": expenses, "buffer_krw": buffer,
            "stay_cards": stay_cards, "stays": stays, "atm_operator_fee_local": atm, "cash_discount": disc / 100,
            "caps_krw": {m: v for m, v in caps.items() if v is not None and m in methods}}


def plan_rows(plan, fees):
    """(결제수단, 쓰는 곳, 외화 금액)"""
    rows = [(fees[m]["name"], "카드 결제", a) for m, a in plan.pay.items()]
    rows += [("은행에서 미리 환전", "현금 환전", plan.exchange)] if plan.exchange else []
    rows += [(f"{fees[m]['name']} (현지 ATM)", "현금 인출", a) for m, a in plan.atm.items()]
    rows += [(fees[m]["name"], "예비비", a) for m, a in plan.buffer.items()]
    return [r for r in rows if r[2] > 0]


def show_costs(table):
    known = {n: t["cost"] for n, t in table.items() if not t["cost"].unknown}
    mine = known["추천 배분안"].total
    st.markdown(f"추천 배분안은 **{than(BASELINE, known[BASELINE].total - mine)}**.  \n"
                f"{than(TRAVEL, known[TRAVEL].total - mine)}.")
    st.caption(BASELINE_NOTE)
    data = pd.DataFrame([{"방법": n, "비용 종류": label, "비용(원)": round(getattr(c, k)), "순서": i}
                         for n, c in known.items() for i, (k, label) in enumerate(PARTS.items())])
    st.altair_chart(alt.Chart(data).mark_bar(height=22).encode(
        x=alt.X("비용(원):Q", title="매매기준율보다 더 드는 돈 (원)", axis=alt.Axis(format=",.0f", tickCount=4)),
        y=alt.Y("방법:N", title=None, sort=list(known), axis=alt.Axis(labelLimit=140)),
        color=alt.Color("비용 종류:N", scale=alt.Scale(domain=list(PARTS.values()), range=COLORS),
                        legend=alt.Legend(orient="top", title=None, columns=2)),
        order="순서:Q", tooltip=["방법", "비용 종류", alt.Tooltip("비용(원):Q", format=",.0f")],
    ).properties(height=44 * len(known) + 150), width="stretch")
    st.dataframe(pd.DataFrame([
        {"방법": n, "합계": "계산 불가" if t["cost"].unknown else won(t["cost"].total),
         **{label: "모름" if t["cost"].unknown and k == "refund_loss" else won(getattr(t["cost"], k))
                     for k, label in PARTS.items()}} for n, t in table.items()]),
        hide_index=True, width="stretch")
    if len(known) < len(table):
        st.caption("계산 불가: 남은 돈을 되바꿀 때의 수수료를 공식 자료에서 확인하지 못했습니다.")


def show_stays(stay):
    with card("stay"):
        st.subheader("숙소에서 아끼는 돈")
        picks = [x for x in stay["rows"] if x["pick"]]
        if picks:
            st.metric("할인 없이 일반 신용카드로 결제할 때보다 덜 내는 돈", won(stay["gain"]),
                      help="할인액에, 할인받은 만큼 줄어든 카드 수수료를 더한 값입니다.")
            st.caption(f"할인 없이 수수료 0원 트래블카드로 결제할 때보다는 {won(stay['gain_travel'])} 덜 냅니다 "
                       "(할인액 - 할인 행사 카드로 결제할 때의 수수료).")
        else:
            st.info("조건에 맞고 이득이 나는 할인을 찾지 못했습니다.")
        top = max((x["pick"]["gain"] for x in picks), default=0)
        html = ""
        for x in stay["rows"]:
            p, when = x["pick"], f"{x['stay']['checkin']:%Y.%m.%d} ~ {x['stay']['checkout']:%m.%d}"
            if p:
                o = p["offer"]
                code = f", 코드 {o['code']}" if o["code"] and o["code"] not in o["name"] else ""
                when += f", {o['name']}{code}, {o['book_end']}까지 예약"
            bar = f'<i style="width:{p["gain"] / top * 100:.1f}%"></i>' if p and top > 0 else ""
            html += (f'<div class="row"><div class="name">{escape(x["stay"]["name"])}<small>{escape(when)}</small></div>'
                     f'<div class="track">{bar}</div><b class="{"good" if p else ""}">'
                     f'{won(p["gain"]) if p else "할인 없음"}</b></div>')
        st.html(html)
        for o in {x["pick"]["offer"]["id"]: x["pick"]["offer"] for x in picks}.values():
            st.link_button(f"{o['name']} 공식 안내문 열기", o["url"], width="stretch")
    with st.expander("숙소 할인 표로 보기"):
        st.dataframe(pd.DataFrame([
            {"숙소": x["stay"]["name"], "쓸 할인": p["offer"]["name"] if p else "없음",
             "할인액": won(p["discount"]) if p else "-", "줄어든 카드 수수료": won(p["gain"] - p["discount"]) if p else "-",
             "이득": won(p["gain"]) if p else "-", "이득(트래블카드 사용자 대비)": won(p["gain_travel"]) if p else "-",
             "예약 마감": p["offer"]["book_end"] if p else "-", "안내문": p["offer"]["url"] if p else None}
            for x in stay["rows"] for p in [x["pick"]]]),
            hide_index=True, width="stretch",
            column_order=["숙소", "쓸 할인", "예약 마감", "안내문", "할인액", "줄어든 카드 수수료", "이득",
                          "이득(트래블카드 사용자 대비)"],
            column_config={"안내문": st.column_config.LinkColumn(display_text="열기")})
    for x in stay["rows"]:
        with st.expander(f"{esc(x['stay']['name'])}: 다른 할인과 근거"):
            for p in x["options"]:
                o = p["offer"]
                if p["gain"] is None:
                    money = f"할인 {won(p['discount'])}, 카드 비용은 확인 필요"
                else:
                    money = (f"할인 {won(p['discount'])} + 줄어든 카드 수수료 {won(p['gain'] - p['discount'])}"
                             f" = {won(p['gain'])} (트래블카드 사용자 대비 {won(p['gain_travel'])})")
                only = f" **{esc(o['only_hotels'])}에 묵을 때만.**" if o["only_hotels"] else ""
                mark = " ← 추천" if p is x["pick"] else ""
                st.markdown(f"- **{esc(o['name'])}**: {esc(money)}{mark}.{only} 예약 {o['book_end']}까지, "
                            f"숙박 {o['stay_end'] or '기한은 안내문에 없음'}{'까지' if o['stay_end'] else ''}. {esc(o['note'])}. "
                            f"근거: {esc(' / '.join(o['quotes']))} ([공식 안내문]({o['url']}), {o['checked_at']} 확인)")
            if not x["options"]:
                st.markdown("쓸 수 있는 행사가 없습니다.")
            st.caption("쓸 수 없는 행사: " + esc(", ".join(f"{q['offer']['name']}({q['why']})" for q in x["rejected"])))
    st.caption("저장한 공식 행사 11개에서만 찾으며 실시간 가격은 보지 않습니다. 사이트마다 숙소 가격이 같고, 그 숙소가 할인 "
               "대상이라고 봤습니다. 카드 비용은 KB국민 마스터 신용카드의 수수료로 어림한 값입니다. "
               "할인 조건은 사람 검토 전이니 예약 전에 공식 안내문을 확인하세요.")


def cash_review(r, fees):
    """AI가 정한 항목별 결제 방법을 보여 주고, 사용자가 고치면 다시 계산한다."""
    user, run_no = st.session_state.user, st.session_state.run_no
    fixed = st.session_state.get("cash_fix", {})
    changed = st.session_state.get("cash_changed", set())
    auto = "AI 판단" if r["how"] == "LLM" else "규칙으로 판단"
    st.subheader("항목별 결제 방법")
    st.caption("현금이 꼭 필요한 항목을 AI가 골랐습니다. 다르면 '결제 방법'을 바꾼 뒤 다시 계산하세요. "
               "잘 모르겠으면 그대로 두어도 됩니다.")
    rows = [{"항목": e["name"], "금액(원)": e["amount_krw"], "결제 방법": CASH_LABEL[i["cash_only"]],
             "누가 정했나": "직접 고침" if e["name"] in changed else "확인함" if e["name"] in fixed else auto}
            for e, i in zip(user["expenses"], r["trip"].items)]
    with st.form(f"cash_{run_no}", enter_to_submit=False):
        table = st.data_editor(
            pd.DataFrame(rows), hide_index=True, width="stretch", key=f"cash_table_{run_no}",
            disabled=["항목", "금액(원)", "누가 정했나"],
            column_config={"금액(원)": st.column_config.NumberColumn(format="localized"),
                           "결제 방법": st.column_config.SelectboxColumn(options=list(CASH_LABEL.values()),
                                                                     required=True)})
        if not st.form_submit_button("고친 내용으로 다시 계산"):
            return
    new = [x["결제 방법"] == CASH_LABEL[True] for x in table.to_dict("records")]
    before = [i["cash_only"] for i in r["trip"].items]
    expenses = [e | {"cash_only": n} for e, n in zip(user["expenses"], new)]
    st.session_state.cash_changed = changed | {e["name"] for e, n, b in zip(expenses, new, before) if n != b}
    st.session_state.cash_fix = fixed | {e["name"]: e["cash_only"] for e in expenses}
    user = user | {"expenses": expenses}
    try:
        result = pipeline.run(user, fees=fees)
    except InputError as e:
        st.error(esc(str(e)))
        return
    st.session_state.update(user=user, result=result, run_no=run_no + 1)
    st.rerun()


def next_step(r):
    """(큰 글, 작은 글): 지금 가장 먼저 할 일"""
    picks = [x["pick"] for x in r["stay"]["rows"] if x["pick"]] if r["stay"] else []
    if picks:
        end = date.fromisoformat(min(p["offer"]["book_end"] for p in picks))
        codes = sorted({p["offer"]["code"] for p in picks if p["offer"]["code"]})
        return (f"{end.month}월 {end.day}일까지 숙소 {len(picks)}곳 예약",
                f"할인 코드 {', '.join(codes)}" if codes else "")
    when, text = r["todo"][0]
    return text, when


def ai_guesses(trip):
    """AI 추정이 규칙과 다르고 사용자가 아직 정하지 않은 항목. 결과 금액 바로 아래에 알린다."""
    lines = []
    for cash, guess, check in ((True, "현금이 필요하다고", "카드가 되면"), (False, "카드로 낼 수 있다고", "현금이 필요하면")):
        names = ", ".join(f"'{i['name']}'" for i in trip.items if i["unsure"] and i["cash_only"] == cash)
        if names:
            lines.append(f"AI 추정: {names} 항목은 {guess} 보고 계산했어요. {check} '항목별 결제 방법 고치기'에서 바꿔 주세요.")
    return lines


def cash_buffer_note(r, fees):
    """비교 대상보다 더 내는데 예비비를 현금으로 가져가야 하면, 그 이유를 적는다."""
    trip, amount = r["trip"], r["plan"].buffer.get("cash", 0)
    dearer = [who for who, s in r["saving"].items() if s["local"] < -0.5]
    if not amount or not dearer:
        return None
    loss = amount * agent2_cost.cash_buffer_unit(trip, data_loader.load_fx()[1][trip.currency])
    return (f"{'·'.join(dearer)}보다 현지에서 더 내는 이유: 예비비 중 {agent6_writer.local(amount, trip.currency)}를 현금으로 가져가요. "
            f"안 쓰고 되팔면 {won(loss)}의 손해가 생겨요. 비교 대상은 예비비를 카드(계좌)에 둬서 "
            "안 쓰면 비용이 없다고 봤어요.")


def show_summary(r, fees):
    trip, user = r["trip"], st.session_state.user
    s, t = r["saving"][BASELINE], r["saving"][TRAVEL]
    st.button("← 다시 입력하기", on_click=back_to_input, type="tertiary")
    st.caption(f"{CURRENCIES[trip.currency]}, {user['days']}일 여행")
    st.metric(f"{BASELINE}보다 {'덜' if s['total'] >= 0 else '더'} 내는 돈", won(abs(s["total"])),
              help=f"현지 지출 {won(s['local'])} + 숙소 할인 {won(s['stay'])}. {BASELINE_NOTE}")
    note = cash_buffer_note(r, fees)
    for guess in ai_guesses(trip) + ([note] if note else []):
        st.html(f'<div class="guess">{escape(guess)}</div>')
    st.html(f'<div class="sum first"><span>숙소 할인</span><b>{won(s["stay"])}</b></div>'
            f'<div class="sum"><span>현지 결제에서 아끼는 돈</span><b>{won(s["local"])}</b></div>')
    st.markdown(f"{than(TRAVEL, t['total'])} (현지 지출 {won(t['local'])} + 숙소 할인 {won(t['stay'])}).")
    if r["todo"]:
        big, small = next_step(r)
        st.html(f'<div class="todo"><small>지금 할 일</small><b>{escape(big)}</b>{escape(small)}</div>')
    st.caption("참고용 계산이며 최종 결정은 사용자가 합니다. 실시간 가격과 숙소의 할인 대상 여부는 확인하지 않았습니다. "
               "새 카드 가입을 권하지 않습니다.")


def show_result(r, fees):
    for i in r["issues"]:
        if i.level == "error":
            st.error(esc(i.message))
    if r["status"] != "완료":
        st.error("검증을 통과하지 못해 결과를 보여주지 않습니다.")
        with st.expander("실행 기록", expanded=True):
            st.text("\n".join(r["log"]))
        return
    trip = r["trip"]
    notes = list(dict.fromkeys(i.message for i in r["issues"] if i.level != "error"))  # 같은 말은 한 번만
    if notes:
        with st.expander(f"예약·출국 전에 확인할 점 {len(notes)}개", icon=":material/warning:"):
            for m in notes:
                st.markdown(f"- {esc(m)}")
    if r["stay"]:
        show_stays(r["stay"])
    show_money(r, fees)
    with st.expander("항목별 결제 방법 고치기 (현금이 필요한지)"):
        cash_review(r, fees)
    with st.expander(f"할 일 목록 {len(r['todo'])}개"):
        show_todo(r)
    with st.expander("다른 방법과 비용 비교"):
        show_costs(r["table"])
    with st.expander("환율이 바뀌면 실제로 나가는 돈"):
        st.dataframe(pd.DataFrame([
            {"방법": n, **{f"{s:+.0%}" if s else "그대로": won(v) for s, v in t["scenario"].items()}} if t["scenario"]
            else {"방법": n, "-5%": "계산 불가", "그대로": "계산 불가", "+5%": "계산 불가"} for n, t in r["table"].items()]),
            hide_index=True, width="stretch")
        st.caption("예측이 아니라 출국 후 환율이 5% 내리거나 오른다고 가정한 값입니다.")
    with st.expander("계산 근거 보기"):
        fx = r["fx"]
        st.markdown(f"환율: [{fx['bank']} 고시]({fx['source_url']}), 기준일 {fx['base_date']}")
        for m in trip.methods:
            f = fees[m]
            links = ", ".join(f"[출처 {n}]({u})" for n, u in enumerate(f["sources"], 1))
            st.markdown(f"- **{f['name']}** ({f['checked_at']} 확인, {links}): {esc(f['notes'])}")
    with st.expander("에이전트 실행 기록"):
        st.text("\n".join(r["log"]))


def show_money(r, fees):
    plan, trip = r["plan"], r["trip"]
    rows = plan_rows(plan, fees)
    money = lambda x: agent6_writer.local(x, trip.currency)
    with card("money_result"):
        st.subheader(f"현지에서 쓸 돈 {money(sum(a for *_, a in rows))}")
        color = lambda i: MONEY_COLORS[i % len(MONEY_COLORS)]
        st.html('<div class="stack">'
                + "".join(f'<div style="flex:{a};background:{color(i)}"></div>' for i, (*_, a) in enumerate(rows))
                + "</div>"
                + "".join(f'<div class="row"><span class="dot" style="background:{color(i)}"></span>'
                          f'<div class="grow">{escape(n)}<small>{k}</small></div><b>{escape(money(a))}</b></div>'
                          for i, (n, k, a) in enumerate(rows)))
        st.metric("매매기준율보다 더 드는 비용", won(r["cost"].total),
                  help="매매기준율은 은행 수수료가 붙지 않은 기준 환율입니다.")
        ratio = [fees[m] for m in plan.buffer
                 if fees[m].get("refund", {}).get("kind") == "unknown_unless_used"]
        if ratio and len(plan.buffer) > 1:
            f = ratio[0]
            st.caption(f"예비비를 나눠 담았어요. {f['name']}은(는) 충전한 돈의 {f['refund']['min_used_ratio']:.0%} 이상을 "
                       f"써야 남은 돈을 수수료 없이 돌려받아요({f['checked_at']} 확인). 그보다 적게 쓰면 조건이 달라져요.")
        if any(fees[m]["type"] == "credit" for m in plan.buffer):
            st.caption("예비비를 쓰지 않았다고 보고 계산했습니다. 신용카드로 쓰면 카드 수수료가 더 듭니다.")
        st.markdown(esc(r["explanation"]))
        st.caption(r["explanation_label"])


def show_todo(r):
    for n, (when, text) in enumerate(r["todo"]):
        st.checkbox(f"({when}) {esc(text)}", key=f"todo_{st.session_state.run_no}_{n}")
    st.download_button("할 일 목록 내려받기", "\n".join(f"[ ] ({w}) {t}" for w, t in r["todo"]), "할일목록.txt",
                       width="stretch")
    lo, hi = r["dcc_exposure"]
    if hi:
        st.info(f"신용카드를 원화로 결제하면 약 {won(lo)}~{won(hi)}이 더 붙을 수 있습니다 (금융감독원 안내 3~8%).")


def back_to_input():
    st.session_state.view = "input"


def main():
    st.set_page_config(page_title="해외 결제 비용 최적화", page_icon="💱", layout="wide")
    st.html(STYLE)
    top = st.container()  # 결과 화면은 입력칸 위에 그린다
    fees, personas, (cards, _) = load()
    with st.container(key="inputs"):
        left, right = st.columns([1, 2], gap=None)
        with left:
            side = st.container(key="side_in")
        with right:
            main_area = st.container(key="main_in")
        side.title("이번 여행, 얼마나 아낄 수 있을까요?")
        side.markdown("가진 카드로 숙소 할인을 찾고, 여행에서 쓸 돈을 어디에 나눠 쓸지 계산합니다.")
        user = input_form(fees, personas, cards, side, main_area)
    fresh = False
    if user:
        st.session_state.pop("result", None)
        st.session_state.run_no = st.session_state.get("run_no", 0) + 1
        try:
            with top, st.spinner("여섯 에이전트가 계산하고 검증하는 중입니다."):
                st.session_state.result = pipeline.run(user, fees=fees)
                st.session_state.user = user
                st.session_state.view = "result"
                fresh = True
        except InputError as e:
            main_area.error(esc(str(e)))
    if "result" in st.session_state and st.session_state.get("view") == "result":
        st.html(HIDE_INPUT)
        with top:
            r = st.session_state.result
            left, right = st.columns([1, 2], gap=None)
            with left, st.container(key="side_out"):
                if r["status"] == "완료":
                    show_summary(r, fees)
                else:
                    st.button("← 다시 입력하기", on_click=back_to_input, type="tertiary")
            with right, st.container(key="main_out"):
                show_result(r, fees)
    if fresh:  # 계산 직후에는 결과 맨 위로 올라간다
        st.html(f"<script>/* {st.session_state.run_no} */"
                "document.querySelector('[data-testid=\"stMain\"]')?.scrollTo(0, 0);</script>",
                unsafe_allow_javascript=True)


main()
