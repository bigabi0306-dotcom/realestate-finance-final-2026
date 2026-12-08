"""Cash-flow calculations. Amounts are in KRW and rates are decimal."""
import math

import numpy as np
import numpy_financial as npf


def metrics(flows, annual_rate, periods=1):
    period_rate = math.expm1(math.log1p(annual_rate) / periods)
    discounted = [value / (1 + period_rate) ** t for t, value in enumerate(flows)]
    signs = [math.copysign(1, value) for value in flows if value]
    irr = None
    if sum(a != b for a, b in zip(signs, signs[1:])) == 1:
        periodic_irr = npf.irr(flows)
        if np.isfinite(periodic_irr) and periodic_irr > -1:
            irr = (1 + periodic_irr) ** periods - 1
    cumulative = flows[0]
    payback = None
    if cumulative < 0 and sum(flows) >= 0:
        balances = np.cumsum(flows)
        last_negative = max(i for i, value in enumerate(balances) if value < 0)
        payback = (last_negative - balances[last_negative] / flows[last_negative + 1]) / periods
    return {"npv": sum(discounted), "irr": irr, "payback": payback,
            "discounted": discounted,
            "fv": sum(discounted) * (1 + annual_rate) ** ((len(flows) - 1) / periods)}


def development_schedule(p, r, sold, start, receipt):
    months = p["project_months"]
    build = p["construction_months"]
    if not (1 <= start <= start + build - 1 <= months and 1 <= receipt <= months):
        raise ValueError("집행 또는 회수 시점이 사업기간을 벗어났습니다.")
    rate = p["interest_rate"] / 1200
    debt_ratio = p["debt_ratio"] / 100
    land = p["land_price"]
    build_cost = r["construction_cost"] + r["other_cost"]
    land_draw = land * debt_ratio
    land_balance, build_balance = land_draw, 0.0
    rows = [[0, land + r["acquisition_cost"], 0, land_draw, 0, 0, 0,
             land_draw, -(land + r["acquisition_cost"]), land_draw - land - r["acquisition_cost"]]]
    for month in range(1, months + 1):
        cost = build_cost / build if start <= month < start + build else 0.0
        draw = cost * debt_ratio
        land_interest = land_balance * rate
        build_interest = (build_balance + draw / 2) * rate
        build_balance += draw
        revenue = r["sales_revenue"] * sold if month == receipt else 0.0
        repayment = land_balance + build_balance if month == months else 0.0
        asset = revenue - cost
        equity = asset + draw - repayment - land_interest - build_interest
        rows.append([month, cost, revenue, draw, repayment, land_interest, build_interest,
                     land_balance + build_balance - repayment, asset, equity])
    return rows


def rental_schedule(p, r, years, rent_growth, expense_growth, exit_cap, selling_cost):
    principal = r["loan_amount"]
    balance = principal
    monthly_rate = p["interest_rate"] / 1200
    term = p["loan_term_years"] * 12
    interest_only = p["loan_type"] == "이자만 납부"
    payment = -npf.pmt(monthly_rate, term, principal) if principal and not interest_only else 0
    initial = -r["all_in_cost"]
    deposit = p["tenant_deposit"] if p["deposit_as_funding"] else 0
    rows = [[0, 0, 0, 0, 0, 0, 0, principal, initial, initial + principal + deposit]]

    def noi(year):
        income = r["effective_gross_income"] * (1 + rent_growth) ** (year - 1)
        expense = r["operating_expense"] * (1 + expense_growth) ** (year - 1)
        return income - expense

    for year in range(1, years + 1):
        interest_paid = scheduled_principal = 0.0
        for month in range((year - 1) * 12 + 1, year * 12 + 1):
            if month > term or not balance:
                break
            interest = balance * monthly_rate
            interest_paid += interest
            scheduled = balance if month == term else (0 if interest_only else min(balance, payment - interest))
            scheduled_principal += scheduled
            balance -= scheduled
        terminal = year == years
        sale = max(0, noi(year + 1) / exit_cap) if terminal else 0.0
        sale_expense = sale * selling_cost
        payoff = balance if terminal else 0.0
        asset = noi(year) + sale - sale_expense
        equity = asset - interest_paid - scheduled_principal - payoff - (deposit if terminal else 0)
        rows.append([year, noi(year), interest_paid, scheduled_principal + payoff, sale,
                     sale_expense, deposit if terminal else 0, balance - payoff, asset, equity])
    return rows


def triangular_samples(bounds, count, seed):
    rng = np.random.default_rng(seed)
    samples = {}
    for label, (low, mode, high) in bounds.items():
        if not low <= mode <= high:
            raise ValueError(f"{label}의 최소값 ≤ 최빈값 ≤ 최대값 조건을 확인하세요.")
        samples[label] = np.full(count, low) if low == high else rng.triangular(low, mode, high, count)
    return samples
