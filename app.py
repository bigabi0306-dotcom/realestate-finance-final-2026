# ============================================================
# 부동산 종합 사업성 · 수익성 분석 시스템
# 토지 / 상가 / 공장 / 창고 / 빌딩
# ============================================================

import math

import streamlit as st
from advanced import render_development, render_income
from ecos import render_rates
from openapi import render_public_data, render_time_adjustment
import pandas as pd
import plotly.graph_objects as go


# ============================================================
# 1. 페이지 설정
# ============================================================

st.set_page_config(
    page_title="부동산 종합 분석 시스템",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded"
)


# 간단한 화면 스타일
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 2rem;
        padding-bottom: 3rem;
    }

    [data-testid="stMetricValue"] {
        font-size: 1.7rem;
    }

    [data-testid="stSidebar"] {
        min-width: 310px;
    }
    </style>
    """,
    unsafe_allow_html=True
)


# ============================================================
# 2. 기본 상수
# ============================================================

SQM_PER_PYEONG = 3.305785


# ============================================================
# 3. 공통 함수
# ============================================================

def sqm_to_pyeong(value):
    """㎡ → 평"""
    return value / SQM_PER_PYEONG


def pyeong_to_sqm(value):
    """평 → ㎡"""
    return value * SQM_PER_PYEONG


def pct(value):
    """퍼센트 → 소수"""
    return value / 100


def safe_divide(a, b):
    """0으로 나누기 방지"""
    if b == 0:
        return math.nan
    return a / b


def show_number(value, spec, suffix=""):
    return f"{value:{spec}}{suffix}" if math.isfinite(value) else "산출 불가"


def format_eok(value):
    """억원 단위"""
    return show_number(value / 100_000_000, ",.1f", "억원")


def format_won(value):
    """원 + 억원"""
    if not math.isfinite(value):
        return "산출 불가"
    return (
        f"{value:,.0f}원 "
        f"({value / 100_000_000:,.1f}억원)"
    )


def format_area(value_m2):
    """㎡ + 평"""
    return (
        f"{value_m2:,.1f}㎡ / "
        f"{sqm_to_pyeong(value_m2):,.1f}평"
    )


def csv_bytes(df):
    """CSV 다운로드용"""
    return df.to_csv(
        index=False
    ).encode("utf-8-sig")


# ============================================================
# 4. 토지 개발사업 계산
# ============================================================

def calculate_land_project(p):

    bcr = pct(p["applied_bcr"])
    far = pct(p["applied_far"])

    excluded_ratio = pct(
        p["excluded_ratio"]
    )

    sale_area_ratio = pct(
        p["sale_area_ratio"]
    )

    acquisition_ratio = pct(
        p["acquisition_ratio"]
    )

    debt_ratio = pct(
        p["debt_ratio"]
    )

    interest_rate = pct(
        p["interest_rate"]
    )

    construction_draw_ratio = pct(
        p["construction_draw_ratio"]
    )

    project_years = (
        p["project_months"] / 12
    )

    construction_years = (
        p["construction_months"] / 12
    )


    # --------------------------------------------------------
    # 개발규모
    # --------------------------------------------------------

    building_area = (
        p["land_area"]
        * bcr
    )

    far_floor_area = (
        p["land_area"]
        * far
    )

    excluded_area = (
        far_floor_area
        * excluded_ratio
    )

    construction_area = (
        far_floor_area
        + excluded_area
    )

    construction_area_py = (
        sqm_to_pyeong(
            construction_area
        )
    )

    sale_area = (
        far_floor_area
        * sale_area_ratio
    )

    sale_area_py = (
        sqm_to_pyeong(
            sale_area
        )
    )

    theoretical_floors = (
        safe_divide(
            far_floor_area,
            building_area
        )
    )


    # --------------------------------------------------------
    # 분양매출
    # --------------------------------------------------------

    sales_revenue = (
        sale_area_py
        * p["sale_price_per_py"]
    )


    # --------------------------------------------------------
    # 직접공사비
    # --------------------------------------------------------

    construction_cost = (
        construction_area_py
        * p["construction_cost_per_py"]
    )


    # --------------------------------------------------------
    # 기타사업비
    # --------------------------------------------------------

    if p["other_cost_mode"] == "간편 비율":

        other_cost = (
            construction_cost
            * pct(
                p["other_cost_ratio"]
            )
        )

    else:

        other_cost = (
            p["demolition_cost"]
            + p["design_supervision_cost"]
            + p["permit_charge_cost"]
            + p["marketing_cost"]
            + p["trust_pf_fee"]
            + p["contingency_cost"]
            + p["other_fixed_cost"]
        )


    # --------------------------------------------------------
    # 토지 취득 부대비
    # --------------------------------------------------------

    acquisition_cost = (
        p["land_price"]
        * acquisition_ratio
    )


    # --------------------------------------------------------
    # 금융비용
    # --------------------------------------------------------

    land_finance_cost = (
        p["land_price"]
        * debt_ratio
        * interest_rate
        * project_years
    )

    construction_finance_cost = (
        (
            construction_cost
            + other_cost
        )
        * construction_draw_ratio
        * debt_ratio
        * interest_rate
        * construction_years
    )


    # --------------------------------------------------------
    # 총사업비
    # --------------------------------------------------------

    total_project_cost = (
        p["land_price"]
        + acquisition_cost
        + construction_cost
        + other_cost
        + land_finance_cost
        + construction_finance_cost
    )


    # --------------------------------------------------------
    # 수익
    # --------------------------------------------------------

    project_profit = (
        sales_revenue
        - total_project_cost
    )

    profit_margin = (
        safe_divide(
            project_profit,
            sales_revenue
        )
        * 100
    )

    project_roi = (
        safe_divide(
            project_profit,
            total_project_cost
        )
        * 100
    )


    # --------------------------------------------------------
    # 목표이익
    # --------------------------------------------------------

    if (
        p["target_profit_mode"]
        == "매출액 대비 목표이익률"
    ):

        target_profit = (
            sales_revenue
            * pct(
                p["target_profit_ratio"]
            )
        )

    else:

        target_profit = (
            p["target_profit_fixed"]
        )


    # --------------------------------------------------------
    # 적정 토지가격
    #
    # 적정토지가격 =
    #
    # (분양매출
    # - 목표이익
    # - 직접공사비
    # - 기타사업비
    # - 건설금융비)
    #
    # /
    #
    # (1
    # + 토지취득부대비율
    # + 차입비율 × 이자율 × 사업기간)
    # --------------------------------------------------------

    numerator = (
        sales_revenue
        - target_profit
        - construction_cost
        - other_cost
        - construction_finance_cost
    )

    denominator = (
        1
        + acquisition_ratio
        + (
            debt_ratio
            * interest_rate
            * project_years
        )
    )

    affordable_land_price = (
        safe_divide(
            numerator,
            denominator
        )
    )

    land_price_gap = (
        affordable_land_price
        - p["land_price"]
    )


    # --------------------------------------------------------
    # 기타 지표
    # --------------------------------------------------------

    break_even_sale_price = (
        safe_divide(
            total_project_cost,
            sale_area_py
        )
    )

    land_area_py = (
        sqm_to_pyeong(
            p["land_area"]
        )
    )

    current_land_price_py = (
        safe_divide(
            p["land_price"],
            land_area_py
        )
    )

    affordable_land_price_py = (
        safe_divide(
            affordable_land_price,
            land_area_py
        )
    )


    return {
        "building_area":
            building_area,

        "far_floor_area":
            far_floor_area,

        "excluded_area":
            excluded_area,

        "construction_area":
            construction_area,

        "construction_area_py":
            construction_area_py,

        "sale_area":
            sale_area,

        "sale_area_py":
            sale_area_py,

        "theoretical_floors":
            theoretical_floors,

        "sales_revenue":
            sales_revenue,

        "construction_cost":
            construction_cost,

        "other_cost":
            other_cost,

        "acquisition_cost":
            acquisition_cost,

        "land_finance_cost":
            land_finance_cost,

        "construction_finance_cost":
            construction_finance_cost,

        "total_project_cost":
            total_project_cost,

        "project_profit":
            project_profit,

        "profit_margin":
            profit_margin,

        "project_roi":
            project_roi,

        "target_profit":
            target_profit,

        "affordable_land_price":
            affordable_land_price,

        "land_price_gap":
            land_price_gap,

        "break_even_sale_price":
            break_even_sale_price,

        "current_land_price_py":
            current_land_price_py,

        "affordable_land_price_py":
            affordable_land_price_py
    }


# ============================================================
# 5. 수익형 부동산 계산
# 상가 / 공장 / 창고 / 빌딩
# ============================================================

def calculate_income_property(p):

    purchase_price = (
        p["purchase_price"]
    )

    acquisition_cost = (
        purchase_price
        * pct(
            p["acquisition_ratio"]
        )
    )

    capex = p["capex"]

    leasable_area_py = (
        sqm_to_pyeong(
            p["leasable_area"]
        )
    )


    # --------------------------------------------------------
    # 임대료
    # --------------------------------------------------------

    if p["rent_input_mode"] == "평당 월세":

        monthly_base_rent = (
            leasable_area_py
            * p["monthly_rent_per_py"]
        )

    else:

        monthly_base_rent = (
            p["monthly_total_rent"]
        )


    annual_base_rent = (
        monthly_base_rent
        * 12
    )

    annual_other_income = (
        p["monthly_other_income"]
        * 12
    )

    potential_gross_income = (
        annual_base_rent
        + annual_other_income
    )


    # --------------------------------------------------------
    # 공실
    # --------------------------------------------------------

    occupancy_rate = (
        1
        - pct(
            p["vacancy_rate"]
        )
    )

    effective_gross_income = (
        potential_gross_income
        * occupancy_rate
    )


    # --------------------------------------------------------
    # 운영비
    # --------------------------------------------------------

    variable_opex = (
        effective_gross_income
        * pct(
            p["operating_expense_ratio"]
        )
    )

    operating_expense = (
        variable_opex
        + p["annual_fixed_expense"]
    )


    # --------------------------------------------------------
    # NOI
    # --------------------------------------------------------

    noi = (
        effective_gross_income
        - operating_expense
    )


    # --------------------------------------------------------
    # 수익률
    # --------------------------------------------------------

    gross_yield = (
        safe_divide(
            potential_gross_income,
            purchase_price
        )
        * 100
    )

    cap_rate = (
        safe_divide(
            noi,
            purchase_price
        )
        * 100
    )

    all_in_cost = (
        purchase_price
        + acquisition_cost
        + capex
    )

    all_in_cap_rate = (
        safe_divide(
            noi,
            all_in_cost
        )
        * 100
    )


    # --------------------------------------------------------
    # 금융
    # --------------------------------------------------------

    loan_amount = (
        purchase_price
        * pct(
            p["debt_ratio"]
        )
    )

    annual_interest_rate = (
        pct(
            p["interest_rate"]
        )
    )


    if p["loan_type"] == "이자만 납부":

        annual_debt_service = (
            loan_amount
            * annual_interest_rate
        )

    else:

        loan_months = (
            p["loan_term_years"]
            * 12
        )

        monthly_rate = (
            annual_interest_rate
            / 12
        )

        if (
            monthly_rate > 0
            and loan_months > 0
        ):

            monthly_payment = (
                loan_amount
                * monthly_rate
                * (
                    1 + monthly_rate
                ) ** loan_months
                /
                (
                    (
                        1 + monthly_rate
                    ) ** loan_months
                    - 1
                )
            )

        elif loan_months > 0:

            monthly_payment = (
                loan_amount
                / loan_months
            )

        else:

            monthly_payment = 0


        annual_debt_service = (
            monthly_payment
            * 12
        )


    # --------------------------------------------------------
    # DSCR
    # --------------------------------------------------------

    dscr = (
        safe_divide(
            noi,
            annual_debt_service
        )
    )


    # --------------------------------------------------------
    # 자기자본
    # --------------------------------------------------------

    deposit_funding = 0

    if p["deposit_as_funding"]:

        deposit_funding = (
            p["tenant_deposit"]
        )


    initial_equity = (
        all_in_cost
        - loan_amount
        - deposit_funding
    )


    # --------------------------------------------------------
    # 세전 현금흐름
    # --------------------------------------------------------

    cash_flow_before_tax = (
        noi
        - annual_debt_service
    )

    cash_on_cash = (
        safe_divide(
            cash_flow_before_tax,
            initial_equity if initial_equity > 0 else 0
        )
        * 100
    )


    # --------------------------------------------------------
    # 목표 Cap Rate 가치
    # --------------------------------------------------------

    target_cap_rate = (
        pct(
            p["target_cap_rate"]
        )
    )

    estimated_value = (
        safe_divide(
            noi,
            target_cap_rate
        )
    )

    value_gap = (
        estimated_value
        - purchase_price
    )


    # --------------------------------------------------------
    # 평당 가격
    # --------------------------------------------------------

    land_area_py = (
        sqm_to_pyeong(
            p["land_area"]
        )
    )

    gross_floor_area_py = (
        sqm_to_pyeong(
            p["gross_floor_area"]
        )
    )

    land_price_per_py = (
        safe_divide(
            purchase_price,
            land_area_py
        )
    )

    gross_area_price_per_py = (
        safe_divide(
            purchase_price,
            gross_floor_area_py
        )
    )


    # --------------------------------------------------------
    # 손익분기 임대율
    # --------------------------------------------------------

    operating_ratio = (
        pct(
            p["operating_expense_ratio"]
        )
    )

    break_even_occupancy = (
        safe_divide(
            (
                p["annual_fixed_expense"]
                + annual_debt_service
            ),
            (
                potential_gross_income
                * (
                    1
                    - operating_ratio
                )
            )
        )
        * 100
    )


    # --------------------------------------------------------
    # 손익분기 평당 월세
    # --------------------------------------------------------

    current_occupancy = occupancy_rate

    required_effective_income = (
        safe_divide(
            (
                p["annual_fixed_expense"]
                + annual_debt_service
            ),
            (
                1
                - operating_ratio
            )
        )
    )

    required_potential_income = (
        safe_divide(
            required_effective_income,
            current_occupancy
        )
    )

    required_base_rent = max(
        required_potential_income
        - annual_other_income,
        0
    )

    break_even_rent_per_py_month = (
        safe_divide(
            required_base_rent,
            (
                leasable_area_py
                * 12
            )
        )
    )


    return {
        "monthly_base_rent":
            monthly_base_rent,

        "annual_base_rent":
            annual_base_rent,

        "potential_gross_income":
            potential_gross_income,

        "effective_gross_income":
            effective_gross_income,

        "operating_expense":
            operating_expense,

        "noi":
            noi,

        "gross_yield":
            gross_yield,

        "cap_rate":
            cap_rate,

        "all_in_cap_rate":
            all_in_cap_rate,

        "loan_amount":
            loan_amount,

        "annual_debt_service":
            annual_debt_service,

        "dscr":
            dscr,

        "all_in_cost":
            all_in_cost,

        "initial_equity":
            initial_equity,

        "cash_flow_before_tax":
            cash_flow_before_tax,

        "cash_on_cash":
            cash_on_cash,

        "estimated_value":
            estimated_value,

        "value_gap":
            value_gap,

        "acquisition_cost":
            acquisition_cost,

        "land_price_per_py":
            land_price_per_py,

        "gross_area_price_per_py":
            gross_area_price_per_py,

        "break_even_occupancy":
            break_even_occupancy,

        "break_even_rent_per_py_month":
            break_even_rent_per_py_month
    }


# ============================================================
# 6. 제목
# ============================================================

st.title(
    "부동산 종합 사업성·수익성 분석 시스템"
)

st.caption(
    "토지 · 상가 · 공장 · 창고 · 빌딩의 "
    "개발사업성과 임대수익성을 한 곳에서 검토합니다."
)


# ============================================================
# 7. 자산 선택
# ============================================================

st.sidebar.title(
    "🔎 분석 자산"
)

asset_type = st.sidebar.selectbox(
    "분석할 부동산을 선택하세요",
    [
        "토지",
        "상가",
        "공장",
        "창고",
        "빌딩"
    ]
)


if st.sidebar.button(
    "🔄 모든 입력값 초기화",
    width="stretch"
):

    st.session_state.clear()
    st.rerun()


render_rates(asset_type)
render_public_data(asset_type)


# ============================================================
# 8. 토지 개발사업 분석
# ============================================================

if asset_type == "토지":

    st.header(
        "🌍 토지 개발사업 분석"
    )

    st.caption(
        "개발용 토지를 매입하기 전에 "
        "법적 기준과 계획조건을 입력하여 "
        "개발규모·사업수지·적정 토지가격을 검토합니다."
    )


    # --------------------------------------------------------
    # 기본정보
    # --------------------------------------------------------

    with st.sidebar.expander(
        "📍 1. 토지 기본정보",
        expanded=True
    ):

        project_name = st.text_input(
            "사업명",
            value="토지 개발사업 검토",
            key="land_project_name"
        )

        address = st.text_input(
            "소재지",
            key="land_address"
        )

        zoning = st.text_input(
            "용도지역 / 지구",
            key="land_zoning"
        )

        planned_product = st.selectbox(
            "예정 개발상품",
            [
                "상가",
                "공장",
                "창고",
                "빌딩",
                "복합개발",
                "기타"
            ],
            key="land_product"
        )

        land_area = st.number_input(
            "토지면적 (㎡)",
            min_value=1.0,
            value=3000.0,
            step=10.0,
            key="land_area"
        )

        land_price_eok = st.number_input(
            "토지 매도희망가격 (억원)",
            min_value=0.0,
            value=100.0,
            step=1.0,
            key="land_price"
        )


    # --------------------------------------------------------
    # 법정 / 계획조건
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🏗️ 2. 법적 / 개발 조건",
        expanded=True
    ):

        legal_bcr = st.number_input(
            "확인된 법정 건폐율 (%)",
            min_value=0.0,
            max_value=100.0,
            value=60.0,
            step=1.0,
            key="legal_bcr"
        )

        legal_far = st.number_input(
            "확인된 법정 용적률 (%)",
            min_value=0.0,
            max_value=3000.0,
            value=300.0,
            step=10.0,
            key="legal_far"
        )

        applied_bcr = st.slider(
            "계획 건폐율 (%)",
            min_value=1,
            max_value=100,
            value=60,
            key="applied_bcr"
        )

        applied_far = st.slider(
            "계획 용적률 (%)",
            min_value=10,
            max_value=2000,
            value=300,
            step=10,
            key="applied_far"
        )

        excluded_ratio = st.slider(
            "용적률 제외면적 비율 (%)",
            min_value=0,
            max_value=100,
            value=20,
            help=(
                "지하주차장, 기계실 등 "
                "용적률에는 산입되지 않지만 "
                "공사비가 발생하는 면적을 개략 반영합니다."
            ),
            key="excluded_ratio"
        )

        sale_area_ratio = st.slider(
            "분양면적 환산비율 (%)",
            min_value=1,
            max_value=150,
            value=90,
            key="sale_area_ratio"
        )


    # --------------------------------------------------------
    # 분양 조건
    # --------------------------------------------------------

    with st.sidebar.expander(
        "💵 3. 분양 조건",
        expanded=True
    ):

        sale_price_unit = st.radio(
            "분양가 입력단위",
            [
                "만원/평",
                "만원/㎡"
            ],
            horizontal=True,
            key="sale_price_unit"
        )

        if sale_price_unit == "만원/평":

            sale_price_input = st.number_input(
                "평당 분양가 (만원/평)",
                min_value=0.0,
                value=2000.0,
                step=50.0,
                key="sale_price_py_input"
            )

            sale_price_per_py = (
                sale_price_input
                * 10_000
            )

        else:

            sale_price_input = st.number_input(
                "㎡당 분양가 (만원/㎡)",
                min_value=0.0,
                value=600.0,
                step=10.0,
                key="sale_price_m2_input"
            )

            sale_price_per_py = (
                sale_price_input
                * 10_000
                * SQM_PER_PYEONG
            )


    # --------------------------------------------------------
    # 공사비
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🏗️ 4. 공사비 / 사업비",
        expanded=True
    ):

        construction_cost_input = st.number_input(
            "평당 공사비 (만원/평)",
            min_value=0.0,
            value=800.0,
            step=10.0,
            key="construction_cost"
        )

        construction_cost_per_py = (
            construction_cost_input
            * 10_000
        )

        acquisition_ratio = st.number_input(
            "토지취득 부대비율 (%)",
            min_value=0.0,
            max_value=30.0,
            value=5.0,
            step=0.1,
            key="land_acquisition_ratio"
        )

        other_cost_mode = st.radio(
            "기타사업비 입력방식",
            [
                "간편 비율",
                "상세 입력"
            ],
            key="other_cost_mode"
        )

        other_cost_ratio = 0

        demolition_cost = 0
        design_supervision_cost = 0
        permit_charge_cost = 0
        marketing_cost = 0
        trust_pf_fee = 0
        contingency_cost = 0
        other_fixed_cost = 0


        if other_cost_mode == "간편 비율":

            other_cost_ratio = st.slider(
                "직접공사비 대비 기타사업비율 (%)",
                min_value=0,
                max_value=100,
                value=20,
                key="other_cost_ratio"
            )

        else:

            demolition_cost = (
                st.number_input(
                    "철거비 / 토목비 (억원)",
                    min_value=0.0,
                    value=0.0,
                    key="demolition_cost"
                )
                * 100_000_000
            )

            design_supervision_cost = (
                st.number_input(
                    "설계비 / 감리비 (억원)",
                    min_value=0.0,
                    value=5.0,
                    key="design_cost"
                )
                * 100_000_000
            )

            permit_charge_cost = (
                st.number_input(
                    "인허가 / 부담금 (억원)",
                    min_value=0.0,
                    value=3.0,
                    key="permit_cost"
                )
                * 100_000_000
            )

            marketing_cost = (
                st.number_input(
                    "광고 / 분양대행비 (억원)",
                    min_value=0.0,
                    value=3.0,
                    key="marketing_cost"
                )
                * 100_000_000
            )

            trust_pf_fee = (
                st.number_input(
                    "신탁 / PF 수수료 (억원)",
                    min_value=0.0,
                    value=2.0,
                    key="trust_cost"
                )
                * 100_000_000
            )

            contingency_cost = (
                st.number_input(
                    "예비비 (억원)",
                    min_value=0.0,
                    value=2.0,
                    key="contingency_cost"
                )
                * 100_000_000
            )

            other_fixed_cost = (
                st.number_input(
                    "기타 비용 (억원)",
                    min_value=0.0,
                    value=0.0,
                    key="other_fixed_cost"
                )
                * 100_000_000
            )


    # --------------------------------------------------------
    # PF 금융
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🏦 5. PF / 금융 조건",
        expanded=True
    ):

        debt_ratio = st.slider(
            "차입비율 (%)",
            min_value=0,
            max_value=100,
            value=60,
            key="land_debt_ratio"
        )

        interest_rate = st.number_input(
            "연 이자율 (%)",
            min_value=0.0,
            max_value=30.0,
            value=6.0,
            step=0.1,
            key="land_interest"
        )

        project_months = st.number_input(
            "전체 사업기간 (개월)",
            min_value=1,
            max_value=240,
            value=36,
            step=1,
            key="project_months"
        )

        construction_months = st.number_input(
            "공사기간 (개월)",
            min_value=1,
            max_value=180,
            value=24,
            step=1,
            key="construction_months"
        )

        construction_draw_ratio = st.slider(
            "공사비 평균 집행률 (%)",
            min_value=0,
            max_value=100,
            value=50,
            key="draw_ratio"
        )


    # --------------------------------------------------------
    # 목표수익
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🎯 6. 목표 수익",
        expanded=True
    ):

        target_profit_mode = st.radio(
            "목표이익 방식",
            [
                "매출액 대비 목표이익률",
                "목표이익 금액"
            ],
            key="target_profit_mode"
        )

        target_profit_ratio = 0
        target_profit_fixed = 0


        if (
            target_profit_mode
            == "매출액 대비 목표이익률"
        ):

            target_profit_ratio = st.slider(
                "목표 사업이익률 (%)",
                min_value=0.0,
                max_value=50.0,
                value=15.0,
                step=0.5,
                key="target_profit_ratio"
            )

        else:

            target_profit_fixed = (
                st.number_input(
                    "목표이익 (억원)",
                    min_value=0.0,
                    value=50.0,
                    key="target_profit_fixed"
                )
                * 100_000_000
            )


    # --------------------------------------------------------
    # 계산 입력
    # --------------------------------------------------------

    p = {
        "land_area":
            land_area,

        "land_price":
            land_price_eok
            * 100_000_000,

        "applied_bcr":
            applied_bcr,

        "applied_far":
            applied_far,

        "excluded_ratio":
            excluded_ratio,

        "sale_area_ratio":
            sale_area_ratio,

        "sale_price_per_py":
            sale_price_per_py,

        "construction_cost_per_py":
            construction_cost_per_py,

        "acquisition_ratio":
            acquisition_ratio,

        "other_cost_mode":
            other_cost_mode,

        "other_cost_ratio":
            other_cost_ratio,

        "demolition_cost":
            demolition_cost,

        "design_supervision_cost":
            design_supervision_cost,

        "permit_charge_cost":
            permit_charge_cost,

        "marketing_cost":
            marketing_cost,

        "trust_pf_fee":
            trust_pf_fee,

        "contingency_cost":
            contingency_cost,

        "other_fixed_cost":
            other_fixed_cost,

        "debt_ratio":
            debt_ratio,

        "interest_rate":
            interest_rate,

        "project_months":
            project_months,

        "construction_months":
            construction_months,

        "construction_draw_ratio":
            construction_draw_ratio,

        "target_profit_mode":
            target_profit_mode,

        "target_profit_ratio":
            target_profit_ratio,

        "target_profit_fixed":
            target_profit_fixed
    }


    if construction_months > project_months:
        st.error("공사기간은 전체 사업기간 이하여야 합니다.")
        st.stop()

    r = calculate_land_project(p)
    if r["affordable_land_price"] < 0:
        st.warning("토지를 무상으로 확보해도 현재 매출과 비용으로 목표이익을 달성하기 어렵습니다.")


    # --------------------------------------------------------
    # 사업정보
    # --------------------------------------------------------

    st.subheader(
        f"📌 {project_name}"
    )

    info_cols = st.columns(3)

    info_cols[0].write(
        f"**소재지:** {address or '-'}"
    )

    info_cols[1].write(
        f"**용도지역/지구:** {zoning or '-'}"
    )

    info_cols[2].write(
        f"**예정 개발상품:** {planned_product}"
    )


    # --------------------------------------------------------
    # 법적 기준 확인
    # --------------------------------------------------------

    if (
        applied_bcr <= legal_bcr
        and applied_far <= legal_far
    ):

        st.success(
            "계획 건폐율과 용적률은 입력한 법정 기준 범위 안에 있습니다."
        )

    else:

        st.error(
            "계획 건폐율 또는 용적률이 입력한 법정 기준을 초과합니다."
        )

    st.caption(
        "※ 실제 법정 건폐율·용적률과 건축 가능 여부는 "
        "토지이용계획, 지구단위계획, 조례, 도로, 높이, 주차, "
        "일조 및 개별 인허가 조건을 별도로 확인해야 합니다."
    )


    # --------------------------------------------------------
    # KPI
    # --------------------------------------------------------

    st.markdown(
        "### 💰 핵심 사업성"
    )

    k1, k2, k3, k4, k5 = st.columns(5)

    k1.metric(
        "현재 토지가격",
        format_eok(
            p["land_price"]
        )
    )

    k2.metric(
        "적정 토지가격",
        format_eok(
            r["affordable_land_price"]
        )
    )

    k3.metric(
        "적정가 - 현재가",
        format_eok(
            r["land_price_gap"]
        )
    )

    k4.metric(
        "예상 사업이익",
        format_eok(
            r["project_profit"]
        )
    )

    k5.metric(
        "사업 ROI",
        show_number(r['project_roi'], ",.1f", "%")
    )


    # --------------------------------------------------------
    # Tabs
    # --------------------------------------------------------

    render_time_adjustment(land_price_eok)


    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "📐 개발규모",
            "💰 사업수지",
            "📈 민감도 분석",
            "📥 결과 저장"
        ]
    )


    # 개발규모
    with tab1:

        development_rows = [
            [
                "토지면적",
                format_area(
                    land_area
                )
            ],
            [
                "건축면적",
                format_area(
                    r["building_area"]
                )
            ],
            [
                "용적률 산정 연면적",
                format_area(
                    r["far_floor_area"]
                )
            ],
            [
                "용적률 제외면적",
                format_area(
                    r["excluded_area"]
                )
            ],
            [
                "공사비 산정 연면적",
                format_area(
                    r["construction_area"]
                )
            ],
            [
                "예상 분양면적",
                format_area(
                    r["sale_area"]
                )
            ],
            [
                "이론상 평균 지상층수",
                show_number(r['theoretical_floors'], ",.2f", "층")
            ],
            [
                "현재 토지 평당가격",
                show_number(r['current_land_price_py'] / 10_000, ",.0f", "만원/평")
            ],
            [
                "적정 토지 평당가격",
                show_number(r['affordable_land_price_py'] / 10_000, ",.0f", "만원/평")
            ]
        ]

        st.dataframe(
            pd.DataFrame(
                development_rows,
                columns=[
                    "항목",
                    "계산결과"
                ]
            ),
            width="stretch",
            hide_index=True
        )


    # 사업수지
    with tab2:

        cost_rows = [
            [
                "매출",
                "총 분양매출",
                r["sales_revenue"]
            ],
            [
                "토지",
                "토지매입비",
                p["land_price"]
            ],
            [
                "토지",
                "토지취득 부대비",
                r["acquisition_cost"]
            ],
            [
                "공사",
                "직접공사비",
                r["construction_cost"]
            ],
            [
                "사업비",
                "기타사업비",
                r["other_cost"]
            ],
            [
                "금융",
                "토지금융비",
                r["land_finance_cost"]
            ],
            [
                "금융",
                "건설금융비",
                r["construction_finance_cost"]
            ],
            [
                "합계",
                "총사업비",
                r["total_project_cost"]
            ],
            [
                "수익",
                "예상 사업이익",
                r["project_profit"]
            ],
            [
                "목표",
                "목표이익",
                r["target_profit"]
            ],
            [
                "가격",
                "목표이익 기준 적정 토지가격",
                r["affordable_land_price"]
            ]
        ]

        cost_df = pd.DataFrame(
            cost_rows,
            columns=[
                "구분",
                "항목",
                "금액"
            ]
        )

        cost_df["억원"] = (
            cost_df["금액"]
            / 100_000_000
        ).round(2)

        st.dataframe(
            cost_df[
                [
                    "구분",
                    "항목",
                    "억원"
                ]
            ],
            width="stretch",
            hide_index=True
        )

        m1, m2, m3 = st.columns(3)

        m1.metric(
            "매출 대비 사업이익률",
            show_number(r['profit_margin'], ",.2f", "%")
        )

        m2.metric(
            "손익분기 분양가",
            show_number(r['break_even_sale_price'] / 10_000, ",.0f", "만원/평")
        )

        m3.metric(
            "목표이익",
            format_eok(
                r["target_profit"]
            )
        )


        # 사업비 그래프
        chart_df = cost_df[
            cost_df["구분"].isin(
                [
                    "토지",
                    "공사",
                    "사업비",
                    "금융"
                ]
            )
        ].copy()

        fig = go.Figure(
            go.Bar(
                x=(
                    chart_df["금액"]
                    / 100_000_000
                ),
                y=chart_df["항목"],
                orientation="h",
                text=(
                    chart_df["금액"]
                    / 100_000_000
                ).round(1)
            )
        )

        fig.update_layout(
            title="사업비 구성",
            xaxis_title="억원",
            yaxis_title="",
            height=430
        )

        st.plotly_chart(
            fig,
            width="stretch"
        )


    # 민감도
    with tab3:

        st.write(
            "분양가와 공사비 변화에 따른 "
            "**목표이익 기준 적정 토지가격(억원)** 입니다."
        )

        sale_changes = [
            -10,
            -5,
            0,
            5,
            10
        ]

        cost_changes = [
            -10,
            -5,
            0,
            5,
            10
        ]

        matrix = []

        for sale_change in sale_changes:

            row = []

            for cost_change in cost_changes:

                temp = p.copy()

                temp[
                    "sale_price_per_py"
                ] = (
                    p["sale_price_per_py"]
                    * (
                        1
                        + sale_change / 100
                    )
                )

                temp[
                    "construction_cost_per_py"
                ] = (
                    p[
                        "construction_cost_per_py"
                    ]
                    * (
                        1
                        + cost_change / 100
                    )
                )

                tr = calculate_land_project(
                    temp
                )

                row.append(
                    tr[
                        "affordable_land_price"
                    ]
                    / 100_000_000
                )

            matrix.append(row)


        sensitivity_df = pd.DataFrame(
            matrix,
            index=[
                f"분양가 {x:+d}%"
                for x in sale_changes
            ],
            columns=[
                f"공사비 {x:+d}%"
                for x in cost_changes
            ]
        )

        st.dataframe(
            sensitivity_df.round(1),
            width="stretch"
        )


        heat = go.Figure(
            go.Heatmap(
                z=matrix,
                x=[
                    f"{x:+d}%"
                    for x in cost_changes
                ],
                y=[
                    f"{x:+d}%"
                    for x in sale_changes
                ],
                text=[
                    [
                        f"{value:,.1f}억"
                        for value in row
                    ]
                    for row in matrix
                ],
                texttemplate="%{text}",
                colorscale="RdYlGn",
                colorbar=dict(
                    title="억원"
                )
            )
        )

        heat.update_layout(
            title=(
                "분양가 × 공사비 변화에 따른 "
                "적정 토지가격"
            ),
            xaxis_title="공사비 변화",
            yaxis_title="분양가 변화",
            height=500
        )

        st.plotly_chart(
            heat,
            width="stretch"
        )


    # 저장
    with tab4:

        export_rows = [
            ["사업명", project_name],
            ["소재지", address],
            ["용도지역/지구", zoning],
            ["예정개발상품", planned_product],
            ["토지면적㎡", land_area],
            ["현재토지가격", p["land_price"]],
            ["건축면적㎡", r["building_area"]],
            ["용적률산정연면적㎡", r["far_floor_area"]],
            ["공사비산정연면적㎡", r["construction_area"]],
            ["예상분양면적㎡", r["sale_area"]],
            ["총분양매출", r["sales_revenue"]],
            ["총사업비", r["total_project_cost"]],
            ["예상사업이익", r["project_profit"]],
            ["사업ROI%", r["project_roi"]],
            ["목표이익", r["target_profit"]],
            ["적정토지가격", r["affordable_land_price"]]
        ]

        export_df = pd.DataFrame(
            export_rows,
            columns=[
                "항목",
                "값"
            ]
        )

        st.dataframe(
            export_df.astype(str),
            width="stretch",
            hide_index=True
        )

        st.download_button(
            "📥 토지 분석결과 CSV 다운로드",
            data=csv_bytes(
                export_df
            ),
            file_name="토지_개발사업_분석결과.csv",
            mime="text/csv",
            width="stretch"
        )


# ============================================================
# 9. 상가 / 공장 / 창고 / 빌딩
# ============================================================

else:

    icon_map = {
        "상가": "🏪",
        "공장": "🏭",
        "창고": "📦",
        "빌딩": "🏢"
    }

    st.header(
        f"{icon_map[asset_type]} {asset_type} 수익성 분석"
    )

    st.caption(
        "매입가격·임대료·공실·운영비·대출조건을 기반으로 "
        "NOI, Cap Rate, DSCR, 현금수익률 및 수익환원가치를 분석합니다."
    )


    # 자산별 기본값
    defaults = {
        "상가": {
            "land_area": 500.0,
            "gross_area": 800.0,
            "leasable_area": 600.0,
            "purchase_price": 40.0,
            "rent": 10.0
        },
        "공장": {
            "land_area": 3300.0,
            "gross_area": 1500.0,
            "leasable_area": 1500.0,
            "purchase_price": 50.0,
            "rent": 3.0
        },
        "창고": {
            "land_area": 5000.0,
            "gross_area": 2500.0,
            "leasable_area": 2400.0,
            "purchase_price": 80.0,
            "rent": 4.0
        },
        "빌딩": {
            "land_area": 500.0,
            "gross_area": 2500.0,
            "leasable_area": 2000.0,
            "purchase_price": 100.0,
            "rent": 10.0
        }
    }

    d = defaults[
        asset_type
    ]

    prefix = asset_type


    # --------------------------------------------------------
    # 기본정보
    # --------------------------------------------------------

    with st.sidebar.expander(
        "📍 1. 물건 기본정보",
        expanded=True
    ):

        property_name = st.text_input(
            "물건명",
            value=f"{asset_type} 분석",
            key=f"{prefix}_name"
        )

        address = st.text_input(
            "소재지",
            key=f"{prefix}_address"
        )

        zoning = st.text_input(
            "용도지역 / 지구",
            key=f"{prefix}_zoning"
        )

        land_area = st.number_input(
            "토지면적 (㎡)",
            min_value=1.0,
            value=d["land_area"],
            step=10.0,
            key=f"{prefix}_land_area"
        )

        gross_floor_area = st.number_input(
            "건물 연면적 (㎡)",
            min_value=1.0,
            value=d["gross_area"],
            step=10.0,
            key=f"{prefix}_gross_area"
        )

        leasable_area = st.number_input(
            "임대 가능면적 (㎡)",
            min_value=1.0,
            value=d["leasable_area"],
            step=10.0,
            key=f"{prefix}_leasable_area"
        )

        purchase_price_eok = st.number_input(
            "매입가격 / 매도희망가격 (억원)",
            min_value=0.0,
            value=d["purchase_price"],
            step=1.0,
            key=f"{prefix}_purchase_price"
        )


    # --------------------------------------------------------
    # 임대
    # --------------------------------------------------------

    with st.sidebar.expander(
        "💵 2. 임대 조건",
        expanded=True
    ):

        rent_input_mode = st.radio(
            "임대료 입력방식",
            [
                "평당 월세",
                "월세 총액"
            ],
            key=f"{prefix}_rent_mode"
        )

        monthly_rent_per_py = 0
        monthly_total_rent = 0


        if rent_input_mode == "평당 월세":

            monthly_rent_per_py = (
                st.number_input(
                    "월 임대료 (만원/평)",
                    min_value=0.0,
                    value=d["rent"],
                    step=0.1,
                    key=f"{prefix}_rent_py"
                )
                * 10_000
            )

        else:

            monthly_total_rent = (
                st.number_input(
                    "월 임대료 총액 (만원)",
                    min_value=0.0,
                    value=1000.0,
                    step=100.0,
                    key=f"{prefix}_rent_total"
                )
                * 10_000
            )


        tenant_deposit = (
            st.number_input(
                "총 임대보증금 (억원)",
                min_value=0.0,
                value=2.0,
                step=0.5,
                key=f"{prefix}_deposit"
            )
            * 100_000_000
        )


        vacancy_rate = st.slider(
            "예상 공실률 (%)",
            min_value=0.0,
            max_value=100.0,
            value=5.0,
            step=0.5,
            key=f"{prefix}_vacancy"
        )


        monthly_other_income = (
            st.number_input(
                "기타 월수입 (만원)",
                min_value=0.0,
                value=0.0,
                step=10.0,
                key=f"{prefix}_other_income"
            )
            * 10_000
        )


    # --------------------------------------------------------
    # 운영비
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🧾 3. 운영비 / 투자비",
        expanded=True
    ):

        operating_expense_ratio = st.slider(
            "유효수입 대비 운영비율 (%)",
            min_value=0.0,
            max_value=100.0,
            value=15.0,
            step=0.5,
            key=f"{prefix}_opex_ratio"
        )

        annual_fixed_expense = (
            st.number_input(
                "연간 고정비용 (만원)",
                min_value=0.0,
                value=1000.0,
                step=100.0,
                key=f"{prefix}_fixed_cost"
            )
            * 10_000
        )

        acquisition_ratio = st.number_input(
            "취득 부대비율 (%)",
            min_value=0.0,
            max_value=30.0,
            value=5.0,
            step=0.1,
            key=f"{prefix}_acquisition"
        )

        capex = (
            st.number_input(
                "리모델링 / 추가투자비 (억원)",
                min_value=0.0,
                value=0.0,
                step=0.5,
                key=f"{prefix}_capex"
            )
            * 100_000_000
        )


    # --------------------------------------------------------
    # 금융
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🏦 4. 금융 조건",
        expanded=True
    ):

        debt_ratio = st.slider(
            "대출비율 / LTV (%)",
            min_value=0,
            max_value=100,
            value=60,
            key=f"{prefix}_debt_ratio"
        )

        interest_rate = st.number_input(
            "대출금리 (%)",
            min_value=0.0,
            max_value=30.0,
            value=5.5,
            step=0.1,
            key=f"{prefix}_interest"
        )

        loan_type = st.radio(
            "대출 상환방식",
            [
                "이자만 납부",
                "원리금 균등상환"
            ],
            key=f"{prefix}_loan_type"
        )

        loan_term_years = st.number_input(
            "대출기간 (년)",
            min_value=1,
            max_value=50,
            value=20,
            step=1,
            key=f"{prefix}_loan_term"
        )

        deposit_as_funding = st.checkbox(
            "임대보증금을 초기 자금원으로 반영",
            value=True,
            key=f"{prefix}_deposit_funding"
        )


    # --------------------------------------------------------
    # 가치평가
    # --------------------------------------------------------

    with st.sidebar.expander(
        "🎯 5. 가치평가",
        expanded=True
    ):

        target_cap_rate = st.number_input(
            "목표 Cap Rate (%)",
            min_value=0.1,
            max_value=30.0,
            value=5.0,
            step=0.1,
            key=f"{prefix}_target_cap"
        )


    # --------------------------------------------------------
    # 자산별 실무정보
    # --------------------------------------------------------

    special_info = []


    with st.sidebar.expander(
        f"🔍 6. {asset_type} 실무 확인사항",
        expanded=False
    ):

        if asset_type == "상가":

            store_count = st.number_input(
                "점포 수",
                min_value=1,
                value=1,
                key="retail_store_count"
            )

            parking = st.number_input(
                "주차대수",
                min_value=0,
                value=5,
                key="retail_parking"
            )

            main_floor = st.text_input(
                "주요 영업층",
                value="1층",
                key="retail_floor"
            )

            frontage = st.number_input(
                "전면폭 (m)",
                min_value=0.0,
                value=10.0,
                key="retail_frontage"
            )

            special_info = [
                ["점포 수", store_count],
                ["주차대수", parking],
                ["주요 영업층", main_floor],
                ["전면폭", f"{frontage:,.1f}m"]
            ]


        elif asset_type == "공장":

            factory_registration = st.selectbox(
                "공장등록",
                [
                    "확인 필요",
                    "가능 / 등록",
                    "불가 / 미등록"
                ],
                key="factory_registration"
            )

            power_kw = st.number_input(
                "전력용량 (kW)",
                min_value=0.0,
                value=300.0,
                key="factory_power"
            )

            ceiling_height = st.number_input(
                "유효층고 (m)",
                min_value=0.0,
                value=8.0,
                key="factory_height"
            )

            crane = st.selectbox(
                "호이스트 / 크레인",
                [
                    "없음",
                    "있음",
                    "확인 필요"
                ],
                key="factory_crane"
            )

            road_width = st.number_input(
                "진입도로 폭 (m)",
                min_value=0.0,
                value=8.0,
                key="factory_road"
            )

            special_info = [
                ["공장등록", factory_registration],
                ["전력용량", f"{power_kw:,.0f}kW"],
                ["유효층고", f"{ceiling_height:,.1f}m"],
                ["호이스트/크레인", crane],
                ["진입도로", f"{road_width:,.1f}m"]
            ]


        elif asset_type == "창고":

            storage_type = st.selectbox(
                "창고 유형",
                [
                    "상온",
                    "저온",
                    "냉장",
                    "냉동",
                    "복합"
                ],
                key="warehouse_type"
            )

            clear_height = st.number_input(
                "유효층고 (m)",
                min_value=0.0,
                value=10.0,
                key="warehouse_height"
            )

            dock_count = st.number_input(
                "Dock 수",
                min_value=0,
                value=4,
                key="warehouse_dock"
            )

            truck_access = st.selectbox(
                "대형차 진입",
                [
                    "가능",
                    "제한",
                    "확인 필요"
                ],
                key="warehouse_truck"
            )

            floor_load = st.number_input(
                "바닥하중 (톤/㎡)",
                min_value=0.0,
                value=1.5,
                step=0.1,
                key="warehouse_load"
            )

            special_info = [
                ["창고 유형", storage_type],
                ["유효층고", f"{clear_height:,.1f}m"],
                ["Dock 수", dock_count],
                ["대형차 진입", truck_access],
                ["바닥하중", f"{floor_load:,.1f}톤/㎡"]
            ]


        elif asset_type == "빌딩":

            above_floors = st.number_input(
                "지상층수",
                min_value=1,
                value=7,
                key="building_floors"
            )

            basement_floors = st.number_input(
                "지하층수",
                min_value=0,
                value=1,
                key="building_basement"
            )

            elevator_count = st.number_input(
                "승강기 수",
                min_value=0,
                value=1,
                key="building_elevator"
            )

            parking_count = st.number_input(
                "주차대수",
                min_value=0,
                value=10,
                key="building_parking"
            )

            completion_year = st.number_input(
                "준공연도",
                min_value=1900,
                max_value=2100,
                value=2015,
                key="building_year"
            )

            special_info = [
                ["지상층", f"{above_floors}층"],
                ["지하층", f"{basement_floors}층"],
                ["승강기", f"{elevator_count}대"],
                ["주차", f"{parking_count}대"],
                ["준공연도", completion_year]
            ]


    # --------------------------------------------------------
    # 계산
    # --------------------------------------------------------

    p = {
        "land_area":
            land_area,

        "gross_floor_area":
            gross_floor_area,

        "leasable_area":
            leasable_area,

        "purchase_price":
            purchase_price_eok
            * 100_000_000,

        "rent_input_mode":
            rent_input_mode,

        "monthly_rent_per_py":
            monthly_rent_per_py,

        "monthly_total_rent":
            monthly_total_rent,

        "tenant_deposit":
            tenant_deposit,

        "vacancy_rate":
            vacancy_rate,

        "monthly_other_income":
            monthly_other_income,

        "operating_expense_ratio":
            operating_expense_ratio,

        "annual_fixed_expense":
            annual_fixed_expense,

        "acquisition_ratio":
            acquisition_ratio,

        "capex":
            capex,

        "debt_ratio":
            debt_ratio,

        "interest_rate":
            interest_rate,

        "loan_type":
            loan_type,

        "loan_term_years":
            loan_term_years,

        "deposit_as_funding":
            deposit_as_funding,

        "target_cap_rate":
            target_cap_rate
    }


    if leasable_area > gross_floor_area:
        st.error("임대 가능면적은 건물 연면적 이하여야 합니다.")
        st.stop()

    r = calculate_income_property(p)
    if r["initial_equity"] <= 0:
        st.warning("초기 자기자본이 0원 이하입니다. CoC 산출이 불가하므로 대출과 보증금 조건을 확인하세요.")


    # --------------------------------------------------------
    # 기본정보
    # --------------------------------------------------------

    st.subheader(
        f"📌 {property_name}"
    )

    b1, b2, b3 = st.columns(3)

    b1.write(
        f"**소재지:** {address or '-'}"
    )

    b2.write(
        f"**용도지역/지구:** {zoning or '-'}"
    )

    b3.write(
        f"**자산유형:** {asset_type}"
    )


    # --------------------------------------------------------
    # KPI
    # --------------------------------------------------------

    st.markdown(
        "### 💰 핵심 수익성"
    )

    k1, k2, k3, k4, k5 = st.columns(5)

    k1.metric(
        "매입가격",
        format_eok(
            p["purchase_price"]
        )
    )

    k2.metric(
        "연간 NOI",
        format_eok(
            r["noi"]
        )
    )

    k3.metric(
        "Cap Rate",
        show_number(r['cap_rate'], ",.2f", "%")
    )

    k4.metric(
        "현금수익률",
        show_number(r['cash_on_cash'], ",.2f", "%")
    )

    k5.metric(
        "DSCR",
        show_number(r["dscr"], ",.2f") if math.isfinite(r["dscr"]) else "해당 없음"
    )


    st.markdown(
        "### 🎯 수익환원 가치"
    )

    v1, v2, v3, v4 = st.columns(4)

    v1.metric(
        "목표 Cap Rate 기준 가치",
        format_eok(
            r["estimated_value"]
        )
    )

    v2.metric(
        "가치 - 현재가격",
        format_eok(
            r["value_gap"]
        )
    )

    v3.metric(
        "손익분기 임대율",
        show_number(r['break_even_occupancy'], ",.1f", "%")
    )

    v4.metric(
        "손익분기 평당 월세",
        (
            show_number(r['break_even_rent_per_py_month'] / 10_000, ",.2f", "만원/평")
        )
    )


    if math.isfinite(r["dscr"]) and r["dscr"] < 1:

        st.warning(
            "현재 입력조건에서는 연간 NOI가 "
            "연간 대출상환액보다 작게 계산됩니다."
        )


    # --------------------------------------------------------
    # Tabs
    # --------------------------------------------------------

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "💵 임대수익",
            "🏢 물건분석",
            "🔍 실무정보",
            "📈 민감도",
            "📥 결과 저장"
        ]
    )


    # 임대수익
    with tab1:

        rows = [
            [
                "잠재 연간 총수입",
                r["potential_gross_income"]
            ],
            [
                "공실 반영 유효수입",
                r["effective_gross_income"]
            ],
            [
                "운영비",
                r["operating_expense"]
            ],
            [
                "NOI",
                r["noi"]
            ],
            [
                "대출금액",
                r["loan_amount"]
            ],
            [
                "연간 대출상환액",
                r["annual_debt_service"]
            ],
            [
                "세전 현금흐름",
                r["cash_flow_before_tax"]
            ],
            [
                "총 취득원가",
                r["all_in_cost"]
            ],
            [
                "초기 필요 자기자본",
                r["initial_equity"]
            ]
        ]

        income_df = pd.DataFrame(
            rows,
            columns=[
                "항목",
                "금액"
            ]
        )

        income_df["억원"] = (
            income_df["금액"]
            / 100_000_000
        ).round(2)

        st.dataframe(
            income_df[
                [
                    "항목",
                    "억원"
                ]
            ],
            width="stretch",
            hide_index=True
        )

        c1, c2, c3 = st.columns(3)

        c1.metric(
            "Gross Yield",
            show_number(r['gross_yield'], ",.2f", "%")
        )

        c2.metric(
            "Cap Rate",
            show_number(r['cap_rate'], ",.2f", "%")
        )

        c3.metric(
            "총 취득원가 기준 Cap Rate",
            show_number(r['all_in_cap_rate'], ",.2f", "%")
        )


    # 물건
    with tab2:

        property_rows = [
            [
                "토지면적",
                format_area(
                    land_area
                )
            ],
            [
                "건물 연면적",
                format_area(
                    gross_floor_area
                )
            ],
            [
                "임대 가능면적",
                format_area(
                    leasable_area
                )
            ],
            [
                "토지면적 기준 평당 매입가",
                (
                    show_number(r['land_price_per_py'] / 10_000, ",.0f", "만원/평")
                )
            ],
            [
                "연면적 기준 평당 매입가",
                (
                    show_number(r['gross_area_price_per_py'] / 10_000, ",.0f", "만원/평")
                )
            ],
            [
                "공실률",
                f"{vacancy_rate:,.1f}%"
            ],
            [
                "운영비율",
                f"{operating_expense_ratio:,.1f}%"
            ],
            [
                "대출비율",
                f"{debt_ratio:,.1f}%"
            ],
            [
                "DSCR",
                show_number(r["dscr"], ",.2f") if math.isfinite(r["dscr"]) else "해당 없음"
            ],
            [
                "현금수익률",
                show_number(r['cash_on_cash'], ",.2f", "%")
            ]
        ]

        st.dataframe(
            pd.DataFrame(
                property_rows,
                columns=[
                    "항목",
                    "결과"
                ]
            ),
            width="stretch",
            hide_index=True
        )


    # 자산별 정보
    with tab3:

        if special_info:

            st.dataframe(
                pd.DataFrame(
                    special_info,
                    columns=[
                        "확인항목",
                        "내용"
                    ]
                ),
                width="stretch",
                hide_index=True
            )

        st.info(
            f"{asset_type}의 물리적·법적 특성은 "
            "현장조사, 공부서류 및 관련 법령을 통해 별도로 확인해야 합니다."
        )


    # 민감도
    with tab4:

        st.write(
            "임대료와 목표 Cap Rate 변화에 따른 "
            "**수익환원가치(억원)** 입니다."
        )

        rent_changes = [
            -10,
            -5,
            0,
            5,
            10
        ]

        cap_changes = [
            -1.0,
            -0.5,
            0.0,
            0.5,
            1.0
        ]

        matrix = []


        for rent_change in rent_changes:

            row = []

            for cap_change in cap_changes:

                temp = p.copy()

                if (
                    temp["rent_input_mode"]
                    == "평당 월세"
                ):

                    temp[
                        "monthly_rent_per_py"
                    ] = (
                        p[
                            "monthly_rent_per_py"
                        ]
                        * (
                            1
                            + rent_change / 100
                        )
                    )

                else:

                    temp[
                        "monthly_total_rent"
                    ] = (
                        p[
                            "monthly_total_rent"
                        ]
                        * (
                            1
                            + rent_change / 100
                        )
                    )


                temp[
                    "target_cap_rate"
                ] = max(
                    0.1,
                    target_cap_rate
                    + cap_change
                )


                tr = calculate_income_property(
                    temp
                )

                row.append(
                    tr[
                        "estimated_value"
                    ]
                    / 100_000_000
                )

            matrix.append(row)


        sensitivity_df = pd.DataFrame(
            matrix,
            index=[
                f"임대료 {x:+d}%"
                for x in rent_changes
            ],
            columns=[
                f"Cap {x:+.1f}%p"
                for x in cap_changes
            ]
        )

        st.dataframe(
            sensitivity_df.round(1),
            width="stretch"
        )


        heat = go.Figure(
            go.Heatmap(
                z=matrix,
                x=[
                    f"{x:+.1f}%p"
                    for x in cap_changes
                ],
                y=[
                    f"{x:+d}%"
                    for x in rent_changes
                ],
                text=[
                    [
                        f"{value:,.1f}억"
                        for value in row
                    ]
                    for row in matrix
                ],
                texttemplate="%{text}",
                colorscale="RdYlGn",
                colorbar=dict(
                    title="억원"
                )
            )
        )

        heat.update_layout(
            title=(
                "임대료 × 목표 Cap Rate "
                "수익환원가치 민감도"
            ),
            xaxis_title="Cap Rate 변화",
            yaxis_title="임대료 변화",
            height=500
        )

        st.plotly_chart(
            heat,
            width="stretch"
        )


    # 결과 저장
    with tab5:

        export_rows = [
            ["자산유형", asset_type],
            ["물건명", property_name],
            ["소재지", address],
            ["용도지역/지구", zoning],
            ["토지면적㎡", land_area],
            ["건물연면적㎡", gross_floor_area],
            ["임대가능면적㎡", leasable_area],
            ["매입가격", p["purchase_price"]],
            ["잠재총수입", r["potential_gross_income"]],
            ["유효총수입", r["effective_gross_income"]],
            ["운영비", r["operating_expense"]],
            ["NOI", r["noi"]],
            ["Cap Rate%", r["cap_rate"]],
            ["총취득원가CapRate%", r["all_in_cap_rate"]],
            ["대출금액", r["loan_amount"]],
            ["연간대출상환액", r["annual_debt_service"]],
            ["DSCR", r["dscr"]],
            ["초기필요자기자본", r["initial_equity"]],
            ["세전현금흐름", r["cash_flow_before_tax"]],
            ["현금수익률%", r["cash_on_cash"]],
            ["목표CapRate기준가치", r["estimated_value"]],
            ["가치-현재가격", r["value_gap"]]
        ]

        export_df = pd.DataFrame(
            export_rows,
            columns=[
                "항목",
                "값"
            ]
        )

        st.dataframe(
            export_df.astype(str),
            width="stretch",
            hide_index=True
        )

        st.download_button(
            f"📥 {asset_type} 분석결과 CSV 다운로드",
            data=csv_bytes(
                export_df
            ),
            file_name=f"{asset_type}_분석결과.csv",
            mime="text/csv",
            width="stretch"
        )


if asset_type == "토지":
    render_development(p, r, calculate_land_project, project_name, sensitivity_df)
else:
    render_income(p, r, calculate_income_property, asset_type, property_name, sensitivity_df)


# ============================================================
# 10. 공통 안내
# ============================================================

st.divider()

st.info(
    """
### 계산 결과 활용 시 유의사항

본 프로그램은 부동산 개발 및 매입 전 단계에서
사업성과 수익성을 빠르게 검토하기 위한 실무 보조도구입니다.

**토지 분석**
- 입력된 법정 건폐율·용적률을 기준으로 계산합니다.
- 실제 건축 가능규모는 도로, 주차, 높이, 일조, 건축선,
  지구단위계획, 각종 심의 및 개별 인허가조건 등에 따라 달라질 수 있습니다.

**상가·공장·창고·빌딩 분석**
- NOI와 Cap Rate는 사용자가 입력한 임대료, 공실률,
  운영비 등을 기준으로 계산합니다.
- 실제 임대차계약, 관리비 구조, 보증금, 세금,
  시설상태 및 시장 수익률을 별도로 확인해야 합니다.

**금융 분석**
- 현재 모델의 금융비와 대출상환액은 단순화된 계산입니다.
- 실제 PF, 브릿지론, 담보대출에는 수수료, 대출조건,
  상환일정 및 추가 약정이 있을 수 있습니다.

실제 거래·개발 의사결정 전에는
건축·법률·세무·금융·현장 검토를 별도로 수행해야 합니다.
"""
)