"""Streamlit views for cash flow, scenario analysis and exports."""
from io import BytesIO
import json
import math
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from finance import development_schedule, metrics, rental_schedule, triangular_samples

ASSET = "자산 현금흐름"
EQUITY = "자기자본 현금흐름"
LAND_COLUMNS = ["월", "사업비 집행", "분양수입", "대출 실행", "원금 상환",
                "토지 이자", "공사 이자", "대출잔액", ASSET, EQUITY]
RENT_COLUMNS = ["연도", "NOI", "이자", "원금 상환", "매각가격", "매각비용",
                "보증금 정산", "대출잔액", ASSET, EQUITY]


def won(value):
    return f"{value / 1e8:,.2f}억 원" if value is not None and math.isfinite(value) else "산출 불가"


def percent(value):
    return f"{value:.2%}" if value is not None and math.isfinite(value) else "산출 불가"


def csv(frame):
    return frame.to_csv(index=False).encode("utf-8-sig")


def cash_table(frame, asset_rate, equity_rate, periods):
    data = {ASSET: metrics(frame[ASSET].to_list(), asset_rate, periods),
            EQUITY: metrics(frame[EQUITY].to_list(), equity_rate, periods)}
    result = []
    for label, measure in data.items():
        frame[f"{label} 현재가치"] = measure["discounted"]
        result.append({
            "기준": label, "NPV": won(measure["npv"]), "연 IRR": percent(measure["irr"]),
            "종료시점 FV": won(measure["fv"]),
            "회수기간": f"{measure['payback']:.2f}년" if measure["payback"] is not None else "해당 없음",
        })
    summary = pd.DataFrame(result)
    st.dataframe(summary, hide_index=True)
    st.dataframe(frame.round(0), hide_index=True)
    st.download_button("현금흐름표 CSV", csv(frame), "현금흐름표.csv", "text/csv")
    return data, summary


def rates():
    a, e = st.columns(2)
    asset = a.number_input("자산 할인율 (%)", 0.0, 100.0, 8.0)
    equity = e.number_input("자기자본 할인율 및 목표 IRR (%)", 0.0, 100.0, 12.0)
    return asset / 100, equity / 100


def risk_panel(specs, evaluate, target_default):
    st.caption("입력한 독립 삼각분포를 반복 추출합니다. 표시 확률은 이 가정 아래의 모의실험 비율입니다.")
    editor = pd.DataFrame(specs, columns=["변수", "최소", "최빈", "최대"]).set_index("변수")
    bounds = st.data_editor(editor, key="risk_bounds")
    a, b, c = st.columns(3)
    count = a.number_input("반복 횟수", 100, 50000, 10000, step=100)
    seed = b.number_input("난수 시드", 0, 2147483647, 42)
    target = c.number_input("목표 수익 (억 원)", value=float(target_default / 1e8))
    if not st.toggle("시뮬레이션 실행 및 표시"):
        return None, None, bounds, {"횟수": count, "시드": seed, "목표수익_억원": target}
    try:
        limits = {label: tuple(bounds.loc[label]) for label in bounds.index}
        for (label, low, _, high), values in zip(specs, limits.values()):
            floor = 0.01 if label == "Exit Cap Rate (%)" else (low if label == "사업기간 (개월)" else 0)
            ceiling = (100 if label in {"분양률 (%)", "공실률 (%)"} else
                       600 if label == "사업기간 (개월)" else math.inf)
            if not all(math.isfinite(x) and floor <= x <= ceiling for x in values):
                raise ValueError(f"{label}의 입력 범위를 확인하세요.")
        samples = triangular_samples(limits, count, seed)
        output = np.array([evaluate(*values) for values in zip(*samples.values())])
    except ValueError as exc:
        st.error(str(exc))
        return None, None, bounds, {"횟수": count, "시드": seed, "목표수익_억원": target}
    p5, p95 = np.percentile(output, [5, 95])
    summary = pd.DataFrame([{
        "평균 (억 원)": output.mean() / 1e8, "표준편차 (억 원)": output.std() / 1e8,
        "손실 비율 (%)": 100 * np.mean(output < 0),
        "목표 달성 비율 (%)": 100 * np.mean(output >= target * 1e8),
        "5백분위 (억 원)": p5 / 1e8, "95백분위 (억 원)": p95 / 1e8,
    }])
    st.dataframe(summary.round(3), hide_index=True)
    chart = go.Figure(go.Histogram(x=output / 1e8, nbinsx=40))
    chart.update_layout(xaxis_title="모의 수익 (억 원)", yaxis_title="횟수")
    st.plotly_chart(chart)
    frame = pd.DataFrame(samples)
    frame["수익 (원)"] = output
    variable = frame.loc[:, frame.nunique() > 1]
    if "수익 (원)" in variable:
        ranked = variable.corr()["수익 (원)"].drop("수익 (원)").dropna()
        if not ranked.empty:
            ranked = ranked.loc[ranked.abs().sort_values(ascending=False).index]
            st.caption("주요 위험요인과 수익의 상관계수 · " +
                       ", ".join(f"{name} {value:+.2f}" for name, value in ranked.items()))
    return frame, summary, bounds, {"횟수": count, "시드": seed, "목표수익_억원": target}


def export_panel(name, p, assumptions, review, frames):
    report = ["부동산 종합 사업성·수익성 분석보고서", str(name), "", *review, "",
              "금액 및 비율의 기준은 함께 제공되는 표와 입력조건을 참조하세요."]
    payload = "\n".join(report).encode("utf-8-sig")
    st.download_button("종합 분석보고서", payload, "종합_분석보고서.txt", "text/plain")
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr("종합_분석보고서.txt", payload)
        output.writestr("입력조건_및_가정.json",
                        json.dumps({"입력": p, "가정": assumptions}, ensure_ascii=False, indent=2).encode("utf-8-sig"))
        for label, frame in frames.items():
            if frame is not None:
                output.writestr(label + ".csv", csv(frame))
    st.download_button("분석자료 ZIP", archive.getvalue(), "분석자료.zip", "application/zip")


def render_development(p, r, calculate, name, sensitivity):
    cash, stress, risk, review, export = st.tabs(["PF 현금흐름", "복합위기·매입가", "위험 시뮬레이션", "종합 검토", "분석자료 저장"])
    build = p["construction_months"]
    months = p["project_months"]
    with cash:
        st.caption("월별 모형은 공사비·기타사업비를 균등 집행하고 차입금은 사업 종료 시 상환합니다. 기존 사업수지의 평균집행률 이자는 월별 이자로 대체하여 중복을 피합니다.")
        a, b, c = st.columns(3)
        start = a.number_input("공사 시작월", 1, months - build + 1, 1)
        receipt = b.number_input("분양대금 회수월", 1, months, months)
        sold = c.number_input("분양률 (%)", 0.0, 100.0, 100.0)
        asset_rate, equity_rate = rates()
        frame = pd.DataFrame(development_schedule(p, r, sold / 100, start, receipt), columns=LAND_COLUMNS)
        data, summary = cash_table(frame, asset_rate, equity_rate, 12)
        interest = frame["토지 이자"].sum() + frame["공사 이자"].sum()
        cost = frame["사업비 집행"].sum() + interest
        break_even = cost / r["sales_revenue"] if r["sales_revenue"] else None
        st.write(f"총 차입 실행 {won(frame['대출 실행'].sum())} · 월별 이자 {won(interest)} · 손익분기 분양률 {percent(break_even)}")
        peak = max(0, -frame[EQUITY].cumsum().min())
        st.write(f"최대 누적 자금부족 {won(peak)}")
    with stress:
        a, b, c, d, e = st.columns(5)
        cost_up = a.number_input("공사비 상승 (%)", 0.0, 100.0, 20.0)
        price_down = b.number_input("분양가 하락 (%)", 0.0, 100.0, 10.0)
        rate_up = c.number_input("금리 상승 (%p)", 0.0, 30.0, 2.0)
        delay = d.number_input("사업 연장 (개월)", 0, 120, 6)
        target_roi = e.number_input("목표 사업 ROI (%)", 0.0, 100.0, 12.0) / 100
        stressed = dict(p, construction_cost_per_py=p["construction_cost_per_py"] * (1 + cost_up / 100),
                        sale_price_per_py=p["sale_price_per_py"] * (1 - price_down / 100),
                        interest_rate=p["interest_rate"] + rate_up, project_months=months + delay)

        def scenario(inputs, result, sale_month):
            rows = development_schedule(inputs, result, sold / 100, start, sale_month)
            flows = [row[-1] for row in rows]
            total_cost = sum(row[1] + row[5] + row[6] for row in rows)
            revenue = sum(row[2] for row in rows)
            land_factor = (1 + inputs["acquisition_ratio"] / 100 +
                           inputs["debt_ratio"] / 100 * inputs["interest_rate"] / 1200 * inputs["project_months"])
            non_land = total_cost - inputs["land_price"] * land_factor
            target = (revenue * inputs["target_profit_ratio"] / 100
                      if inputs["target_profit_mode"] == "매출액 대비 목표이익률" else inputs["target_profit_fixed"])
            affordable = (revenue - target - non_land) / land_factor
            measures = metrics(flows, equity_rate, 12)
            return {"사업이익 (원)": revenue - total_cost, "사업 ROI (%)": 100 * (revenue / total_cost - 1) if total_cost else None,
                    "자기자본 NPV (원)": measures["npv"], "연 자기자본 IRR (%)": measures["irr"] * 100 if measures["irr"] is not None else None,
                    "목표이익 기준 적정가격 (원)": affordable,
                    "적정가격 - 매도희망가 (원)": affordable - inputs["land_price"],
                    "목표 ROI 기준 최대가격 (원)": (revenue / (1 + target_roi) - non_land) / land_factor,
                    "손익분기 매입가 (원)": (revenue - non_land) / land_factor}

        base = scenario(p, r, receipt)
        crisis = scenario(stressed, calculate(stressed), receipt + delay)
        comparison = pd.DataFrame({"정상": base, "위기": crisis}).rename_axis("지표").reset_index()
        st.dataframe(comparison.round(2), hide_index=True)
        st.caption("사업 연장 시 회수월과 상환월을 함께 미룹니다. 음수 적정가격은 무상 취득 시에도 기준을 충족하기 어렵다는 뜻입니다.")
    with risk:
        price, build_cost, rate = (p[k] for k in ("sale_price_per_py", "construction_cost_per_py", "interest_rate"))
        specifications = [("분양가 (원/평)", price * .9, price, price * 1.1),
                          ("분양률 (%)", max(0, sold - 10), sold, min(100, sold + 5)),
                          ("공사비 (원/평)", build_cost * .9, build_cost, build_cost * 1.2),
                          ("금리 (%)", max(0, rate - 1), rate, rate + 2),
                          ("사업기간 (개월)", start + build - 1, months, months + 6)]
        def evaluate(price, sold_share, construction, rate, duration):
            duration = round(duration)
            inputs = dict(p, sale_price_per_py=price, construction_cost_per_py=construction,
                          interest_rate=rate, project_months=duration)
            rows = development_schedule(inputs, calculate(inputs), sold_share / 100, start, min(duration, receipt))
            return sum(row[-1] for row in rows)
        simulation, risk_summary, bounds, risk_settings = risk_panel(specifications, evaluate, r["target_profit"])
    with review:
        hit = data[EQUITY]["irr"]
        comments = [
            f"정상 사업이익은 {won(base['사업이익 (원)'])}, 위기 사업이익은 {won(crisis['사업이익 (원)'])}입니다.",
            f"정상 적정 토지가격은 {won(base['목표이익 기준 적정가격 (원)'])}, 희망가와의 차이는 {won(base['적정가격 - 매도희망가 (원)'])}입니다.",
            f"최대 누적 자금부족은 {won(peak)}이며 연 자기자본 IRR은 {percent(hit)}입니다.",
            "자기자본 목표수익률을 충족합니다." if hit is not None and hit >= equity_rate else "자기자본 목표수익률 충족이 확인되지 않습니다.",
            f"만기 차입원금은 {won(frame['원금 상환'].sum())}입니다. 분양대금의 실제 수납 일정과 이자·원금 재원을 확인하세요.",
        ]
        if risk_summary is not None:
            comments.append(f"입력한 확률분포에서 손실로 나온 횟수의 비율은 {risk_summary.iloc[0]['손실 비율 (%)']:.1f}%입니다.")
        for line in comments:
            st.write(line)
    with export:
        assumptions = {"공사시작월": start, "회수월": receipt, "분양률": sold,
                       "자산할인율": asset_rate, "자기자본할인율": equity_rate, "목표ROI": target_roi,
                       "위기": [cost_up, price_down, rate_up, delay], "시뮬레이션": risk_settings,
                       "월별모형": "공사비 균등 집행, 기존 평균 집행률 이자는 월별 이자로 대체, 원금 만기 상환"}
        export_panel(name, p, assumptions, comments,
                     {"현금흐름": frame, "금융지표": summary, "복합위기": comparison, "민감도": sensitivity.reset_index(),
                      "삼각분포": bounds.reset_index(), "시뮬레이션": simulation, "모의결과요약": risk_summary})


def render_income(p, r, calculate, asset_type, name, sensitivity):
    cash, risk, review, export = st.tabs(["임대·매각 DCF", "위험 시뮬레이션", "종합 검토", "분석자료 저장"])
    with cash:
        st.caption("연도 말 현금흐름을 할인합니다. 임대 및 기타 수입과 운영비는 각각 입력한 상승률로 변동합니다. 매각가는 차년도 NOI를 환원하며 음의 환원가는 0원으로 제한합니다.")
        a, b, c, d, e = st.columns(5)
        years = a.number_input("보유기간 (년)", 1, 50, 5)
        rent_growth = b.number_input("수입 상승률 (%)", -99.0, 100.0, 2.0) / 100
        expense_growth = c.number_input("운영비 상승률 (%)", -99.0, 100.0, 2.0) / 100
        exit_cap = d.number_input("Exit Cap Rate (%)", .01, 100.0, float(max(.01, p["target_cap_rate"]))) / 100
        selling = e.number_input("매각비용률 (%)", 0.0, 100.0, 1.0) / 100
        deposit = st.radio("초기 자금원으로 반영한 보증금의 매각 처리", ["반환", "승계"], horizontal=True)
        st.caption("반환은 임차인 지급액, 승계는 총 매각가에서 차감되는 인수채무로 처리합니다.")
        asset_rate, equity_rate = rates()
        frame = pd.DataFrame(rental_schedule(p, r, years, rent_growth, expense_growth, exit_cap, selling), columns=RENT_COLUMNS)
        data, summary = cash_table(frame, asset_rate, equity_rate, 1)
    with risk:
        rent = r["monthly_base_rent"]
        vacancy, expense, rate = (p[k] for k in ("vacancy_rate", "operating_expense_ratio", "interest_rate"))
        operating = r["operating_expense"]
        specifications = [("월 임대료 (원)", rent * .85, rent, rent * 1.1),
                          ("공실률 (%)", max(0, vacancy - 5), vacancy, min(100, vacancy + 10)),
                          ("운영비 (원/년)", operating * .9, operating, operating * 1.2),
                          ("대출금리 (%)", max(0, rate - 1), rate, rate + 2),
                          ("Exit Cap Rate (%)", max(.01, 100 * exit_cap - 1), 100 * exit_cap, 100 * exit_cap + 1)]
        st.caption("보유기간 전체 자기자본 순현금흐름 합계 기준입니다. 모의 운영비는 1년차 총액이며 설정한 상승률을 적용합니다.")
        def evaluate(rent_value, vacancy_value, operating_value, rate_value, cap):
            inputs = dict(p, rent_input_mode="월 임대료 합계", monthly_total_rent=rent_value,
                          vacancy_rate=vacancy_value, interest_rate=rate_value)
            result = dict(calculate(inputs), operating_expense=operating_value)
            return sum(row[-1] for row in rental_schedule(inputs, result, years, rent_growth, expense_growth, cap / 100, selling))
        simulation, risk_summary, bounds, risk_settings = risk_panel(specifications, evaluate, 0)
    with review:
        irr = data[EQUITY]["irr"]
        dscr = r["dscr"]
        comments = [f"{asset_type}의 첫해 NOI는 {won(r['noi'])}, 자산 NPV는 {won(data[ASSET]['npv'])}입니다.",
                    f"목표 Cap Rate 기준 환원가치는 {won(r['estimated_value'])}, 매입희망가와의 차이는 {won(r['value_gap'])}입니다.",
                    f"초기 자기자본은 {won(r['initial_equity'])}, 차입금은 {won(r['loan_amount'])}입니다.",
                    f"첫해 DSCR은 {dscr:.2f}배입니다." if math.isfinite(dscr) else "첫해 예정 원리금이 없어 DSCR은 해당 없습니다.",
                    f"자기자본 IRR은 {percent(irr)}입니다. " +
                    ("목표수익률을 충족합니다." if irr is not None and irr >= equity_rate else "목표수익률 충족이 확인되지 않습니다."),
                    "임대차 계약의 공실 및 보증금 정산 조건, 대출 만기, 유사 거래의 매각 환원율을 확인하세요."]
        if math.isfinite(dscr) and dscr < 1:
            comments.append("첫해 NOI로 예정 원리금을 충당하기 어렵습니다.")
        if risk_summary is not None:
            comments.append(f"입력한 확률분포에서 손실로 나온 횟수의 비율은 {risk_summary.iloc[0]['손실 비율 (%)']:.1f}%입니다.")
        for line in comments:
            st.write(line)
    with export:
        assumptions = {"보유기간": years, "수입상승률": rent_growth, "운영비상승률": expense_growth,
                       "매각환원율": exit_cap, "매각비용률": selling, "보증금": deposit,
                       "자산할인율": asset_rate, "자기자본할인율": equity_rate, "시뮬레이션": risk_settings}
        export_panel(name, p, assumptions, comments,
                     {"현금흐름": frame, "금융지표": summary, "민감도": sensitivity.reset_index(),
                      "삼각분포": bounds.reset_index(), "시뮬레이션": simulation, "모의결과요약": risk_summary})
