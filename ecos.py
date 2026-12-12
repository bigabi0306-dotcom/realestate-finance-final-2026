"""한국은행 ECOS Open API에서 금리를 불러와 금융조건에 반영한다."""
import json
from datetime import date
from urllib.request import urlopen

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# 화면 표시 이름: (통계표코드, 항목코드)
SERIES = {
    "한국은행 기준금리": ("722Y001", "0101000"),
    "국고채(3년)": ("721Y001", "5020000"),
    "기업대출 평균금리": ("121Y006", "BECBLA02"),
}
URL = ("https://ecos.bok.or.kr/api/StatisticSearch/"
       "{key}/json/kr/1/{rows}/{stat}/M/{start}/{end}/{item}")


def api_key():
    """Streamlit Secrets의 인증키. 없으면 건수가 10건으로 제한되는 sample 키."""
    try:
        return st.secrets["ECOS_API_KEY"]
    except (KeyError, FileNotFoundError):
        return "sample"


def month_before(today, months):
    total = today.year * 12 + today.month - 1 - months
    return f"{total // 12}{total % 12 + 1:02d}"


@st.cache_data(ttl=60 * 60 * 6, show_spinner="한국은행 ECOS에서 금리를 불러오는 중…")
def fetch_series(stat, item, key):
    rows = 10 if key == "sample" else 36
    today = date.today()
    url = URL.format(key=key, rows=rows, stat=stat, item=item,
                     start=month_before(today, rows - 1), end=month_before(today, 0))
    with urlopen(url, timeout=10) as response:
        payload = json.load(response)
    if "StatisticSearch" not in payload:
        # ECOS는 오류도 HTTP 200에 RESULT 객체로 돌려준다.
        raise ValueError(payload.get("RESULT", {}).get("MESSAGE", "알 수 없는 응답"))
    data = payload["StatisticSearch"]["row"]
    return pd.DataFrame({
        "월": [f"{r['TIME'][:4]}-{r['TIME'][4:]}" for r in data],
        "금리": [float(r["DATA_VALUE"]) for r in data],
    })


def load_rates():
    key = api_key()
    frames, errors = {}, []
    for name, (stat, item) in SERIES.items():
        try:
            frames[name] = fetch_series(stat, item, key)
        except Exception as error:  # 통신 실패 시에도 수동 입력은 계속 쓸 수 있어야 한다.
            # 요청 URL에는 인증키가 들어 있으므로 예외 종류만 알린다.
            detail = str(error) if isinstance(error, ValueError) else type(error).__name__
            errors.append(f"{name}: {detail}")
    return frames, errors, key == "sample"


def _apply(widget_key, rate):
    st.session_state[widget_key] = rate


def render_rates(asset_type):
    """사이드바에 금리 적용 버튼, 본문에 금리 추이를 그린다."""
    frames, errors, is_sample = load_rates()
    widget_key = "land_interest" if asset_type == "토지" else f"{asset_type}_interest"

    with st.sidebar.expander("🏛️ 한국은행 금리 자동 반영", expanded=True):
        if not frames:
            st.warning("ECOS 금리를 불러오지 못했습니다. 금리를 직접 입력하세요.")
        else:
            name = st.selectbox("기준으로 삼을 금리", list(frames), key="ecos_series")
            latest = frames[name].iloc[-1]
            st.metric(f"{name} ({latest['월']})", f"{latest['금리']:.2f}%")
            spread = st.number_input("가산금리 (%p)", 0.0, 20.0, 2.0, 0.1, key="ecos_spread")
            rate = round(min(float(latest["금리"]) + spread, 30.0), 2)
            st.button(f"대출금리 {rate:.2f}% 적용", on_click=_apply,
                      args=(widget_key, rate), width="stretch")

    with st.expander("📡 시장금리 동향 (한국은행 ECOS Open API)"):
        for message in errors:
            st.warning(message)
        if frames:
            figure = go.Figure()
            for name, frame in frames.items():
                figure.add_scatter(x=frame["월"], y=frame["금리"], name=name,
                                   mode="lines+markers")
            figure.update_layout(yaxis_title="연 %", xaxis_type="category",
                                 legend_orientation="h", margin=dict(t=20))
            st.plotly_chart(figure, width="stretch")
        st.caption("출처: 한국은행 경제통계시스템(ECOS). 월별 통계는 발표 시차가 있습니다.")
        if is_sample:
            st.caption("현재 sample 키를 사용 중이라 최근 10개월 범위만 조회합니다.")
