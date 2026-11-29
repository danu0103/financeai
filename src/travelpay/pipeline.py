"""여섯 에이전트를 순서대로 실행하고, 검증에서 걸리면 ② 또는 ④로 되돌린다."""
from datetime import date

from . import (agent1_schedule, agent2_cost, agent3_scenario, agent4_optimizer,
               agent5_verifier, agent6_writer, data_loader)

MAX_ROUNDS = 4
DCC_RANGE = (0.03, 0.08)  # 금융감독원 파인: 해외 원화결제 시 약 3~8% 추가


def run(user, today=None, fees=None, fx=None):
    today = today or date.today()
    fees = fees or data_loader.load_fees()
    fx_info, rates = fx or data_loader.load_fx()
    log = []

    trip, how = agent1_schedule.run(user, fees, rates)
    log.append(f"① 일정 분석({how}): 카드 {trip.card_need:,.2f}, 현금 {trip.cash_need:,.2f} {trip.currency}")

    issues = agent5_verifier.check_data(trip, fees, fx_info, today) + agent5_verifier.check_classification(trip)
    result = {"status": "실패", "trip": trip, "fx": fx_info, "log": log, "issues": issues}
    if any(i.level == "error" for i in issues):
        log.append("⑤ 검증: 데이터 오류로 중단")
        return result

    banned, plan, cost, plan_issues, start = set(), None, None, [], "optimize"
    for n in range(1, MAX_ROUNDS + 1):
        if start == "optimize":
            plan, cost, count = agent4_optimizer.run(trip, fees, rates, banned)
            log.append(f"②④ {n}회차: 후보 {count:,}개의 비용을 계산해 비교, 최저 {cost.total:,.0f}원")
        else:
            cost = agent2_cost.run(plan, trip, fees, rates)
            log.append(f"② {n}회차: 비용 다시 계산 {cost.total:,.0f}원")
        plan_issues = agent5_verifier.check_plan(plan, cost, trip, fees, rates)
        errors = [i for i in plan_issues if i.level == "error"]
        if not errors:
            log.append("⑤ 검증: 통과")
            break
        log.append("⑤ 검증: " + " / ".join(i.message for i in errors))
        banned |= {i.ban for i in errors if i.ban}
        start = "optimize" if any(i.retry_from == "optimize" for i in errors) else "cost"
        log.append("↩ ④ 배분 최적화로 되돌아감" if start == "optimize" else "↩ ② 비용 계산으로 되돌아감")
    else:
        result["issues"] = issues + plan_issues
        log.append("재시도 횟수를 넘어 결과를 내지 않음")
        return result

    table = {}
    for name, p in ({"추천 배분안": plan} | agent4_optimizer.baselines(trip, fees)).items():
        c = agent2_cost.run(p, trip, fees, rates)
        table[name] = {"plan": p, "cost": c,
                       "scenario": None if c.unknown else agent3_scenario.run(p, trip, fees, rates)}
    log.append("③ 환율 시나리오: 전략별 -5% / 0% / +5% 계산")
    credit = sum(a for m, a in plan.pay.items() if fees[m]["type"] == "credit") * rates[trip.currency].base
    text, label, todos = agent6_writer.run(plan, cost, trip, fees)
    log.append(f"⑥ 결과 작성: {label}")
    result.update(status="완료", plan=plan, cost=cost, table=table, explanation=text,
                  explanation_label=label, todo=todos, issues=issues + plan_issues,
                  dcc_exposure=tuple(credit * r for r in DCC_RANGE))
    return result
