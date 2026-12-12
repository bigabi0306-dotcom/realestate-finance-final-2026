"""공공데이터 Open API 5종 조회: 부동산원, 주택금융공사, 서울, VWorld, DART.

인증키는 Streamlit Secrets에서 읽는다. 앞의 세 곳은 키가 없어도 5건까지 조회되고,
VWorld와 DART는 키가 있어야 한다. 요청 URL에는 키가 들어가므로 화면에 노출하지 않는다.
"""
import json
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from io import BytesIO
from urllib.parse import urlencode
from urllib.request import urlopen
from zipfile import ZipFile

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

REB_URL = "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do"
HF_URL = "https://houstat.hf.go.kr/research/openapi/SttsApiTblData.do"
SEOUL_URL = "http://openapi.seoul.go.kr:8088"  # 서울 API는 http만 제공한다.
VWORLD_URL = "https://api.vworld.kr/req"
DART_URL = "https://opendart.fss.or.kr/api"
DART_VIEWER = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="

REGIONS = {"전국": 500001, "서울": 500007}  # 부동산원 지가지수 지역 코드
DISTRICTS = {
    "종로구": "11110", "중구": "11140", "용산구": "11170", "성동구": "11200",
    "광진구": "11215", "동대문구": "11230", "중랑구": "11260", "성북구": "11290",
    "강북구": "11305", "도봉구": "11320", "노원구": "11350", "은평구": "11380",
    "서대문구": "11410", "마포구": "11440", "양천구": "11470", "강서구": "11500",
    "구로구": "11530", "금천구": "11545", "영등포구": "11560", "동작구": "11590",
    "관악구": "11620", "서초구": "11650", "강남구": "11680", "송파구": "11710",
    "강동구": "11740",
}
CACHE = 60 * 60 * 6


class ApiError(Exception):
    """인증키나 요청 URL을 담지 않은, 화면에 보여도 되는 오류."""


def secret(name):
    try:
        return st.secrets[name]
    except (KeyError, FileNotFoundError):
        return None


def get_bytes(url):
    try:
        with urlopen(url, timeout=10) as response:
            return response.read()
    except OSError as error:
        raise ApiError(f"서버에 연결하지 못했습니다 ({type(error).__name__}).") from None


def get_json(url):
    try:
        return json.loads(get_bytes(url))
    except ValueError:
        raise ApiError("응답 형식을 해석하지 못했습니다.") from None


def stat_rows(url, table, cycle, key, **filters):
    """부동산원과 주택금융공사는 같은 형식의 통계 API를 쓴다."""
    params = {"Type": "json", "pIndex": 1, "pSize": 100 if key else 5,
              "STATBL_ID": table, "DTACYCLE_CD": cycle, **filters}
    if key:
        params["KEY"] = key
    data = get_json(f"{url}?{urlencode(params)}")
    if "SttsApiTblData" not in data:
        raise ApiError(data.get("RESULT", {}).get("MESSAGE", "데이터가 없습니다."))
    return data["SttsApiTblData"][1]["row"]


def month_before(today, months):
    total = today.year * 12 + today.month - 1 - months
    return f"{total // 12}{total % 12 + 1:02d}"


@st.cache_data(ttl=CACHE, show_spinner="한국부동산원 지가지수를 불러오는 중…")
def land_price_index(region, key):
    today = date.today()
    months = 24 if key else 6  # 발표 시차 때문에 sample 5건을 넘지 않게 6개월을 요청한다.
    rows = stat_rows(REB_URL, "A_2024_00901", "MM", key, CLS_ID=REGIONS[region],
                     START_WRTTIME=month_before(today, months), END_WRTTIME=month_before(today, 0))
    rows = [r for r in rows if r["ITM_NM"] == "지수"]
    return pd.DataFrame({"월": [r["WRTTIME_DESC"] for r in rows],
                         "지가지수": [float(r["DTA_VAL"]) for r in rows]})


@st.cache_data(ttl=CACHE, show_spinner="주택금융공사 주택구입부담지수를 불러오는 중…")
def affordability_index(key):
    today = date.today()
    current = today.year * 4 + (today.month - 1) // 3
    records = []
    for offset in range(10, -1, -1):
        year, quarter = divmod(current - offset, 4)
        try:
            rows = stat_rows(HF_URL, "T186503126543136", "QY", key,
                             WRTTIME_IDTFR_ID=f"{year}{quarter + 1:02d}")
        except ApiError as error:
            if "데이터" in str(error):  # 아직 발표되지 않은 분기
                continue
            raise
        records += [{"분기": f"{year} Q{quarter + 1}", "지역": r["ITM_NM"],
                     "지수": float(r["DTA_VAL"])} for r in rows]
    if not records:
        raise ApiError("데이터가 없습니다.")
    return pd.DataFrame(records)


@st.cache_data(ttl=CACHE, show_spinner="서울시 실거래가를 불러오는 중…")
def seoul_deals(district_code, year, key):
    last = 1000 if key else 5
    url = f"{SEOUL_URL}/{key or 'sample'}/json/tbLnOpendataRtmsV/1/{last}/{year}/{district_code}"
    data = get_json(url)
    if "tbLnOpendataRtmsV" not in data:
        raise ApiError(data.get("RESULT", {}).get("MESSAGE", "데이터가 없습니다."))
    records = []
    for r in data["tbLnOpendataRtmsV"]["row"]:
        area = float(r["ARCH_AREA"] or 0)
        if r["RTRCN_DAY"] or not area:  # 해제된 거래는 제외
            continue
        amount = float(r["THING_AMT"])
        records.append({
            "계약일": r["CTRT_DAY"], "법정동": r["STDG_NM"], "건물명": r["BLDG_NM"],
            "용도": r["BLDG_USG"], "건물면적(㎡)": area, "거래금액(만원)": amount,
            "평당가(만원)": round(amount / (area / 3.305785)),
        })
    return pd.DataFrame(records)


@st.cache_data(ttl=CACHE, show_spinner="VWorld에서 토지정보를 불러오는 중…")
def land_info(address, key, domain):
    for kind in ("parcel", "road"):
        params = {"service": "address", "request": "getcoord", "type": kind,
                  "address": address, "format": "json", "key": key}
        response = get_json(f"{VWORLD_URL}/address?{urlencode(params)}")["response"]
        if response["status"] == "OK":
            break
        if response["status"] == "ERROR":
            raise ApiError(response["error"]["text"])
    else:
        raise ApiError("주소를 찾지 못했습니다. 지번 또는 도로명 주소를 입력하세요.")
    x, y = (float(response["result"]["point"][axis]) for axis in ("x", "y"))

    def features(layer):
        params = {"service": "data", "request": "GetFeature", "data": layer, "key": key,
                  "geomFilter": f"POINT({x} {y})", "geometry": "false", "format": "json"}
        if domain:
            params["domain"] = domain
        result = get_json(f"{VWORLD_URL}/data?{urlencode(params)}")["response"]
        if result["status"] == "ERROR":
            raise ApiError(result["error"]["text"])
        if result["status"] != "OK":
            return []
        return [f["properties"] for f in result["result"]["featureCollection"]["features"]]

    return {"x": x, "y": y, "zones": features("LT_C_UQ111"),
            "parcels": features("LP_PA_CBND_BUBUN")}


@st.cache_data(ttl=60 * 60 * 24, show_spinner="DART 기업 목록을 불러오는 중…")
def dart_companies(key):
    content = get_bytes(f"{DART_URL}/corpCode.xml?{urlencode({'crtfc_key': key})}")
    if not content.startswith(b"PK"):
        raise ApiError("기업 목록을 받지 못했습니다. 인증키를 확인하세요.")
    with ZipFile(BytesIO(content)) as archive:
        root = ET.fromstring(archive.read(archive.namelist()[0]))
    return [(item.findtext("corp_name"), item.findtext("corp_code"),
             (item.findtext("stock_code") or "").strip()) for item in root.iter("list")]


@st.cache_data(ttl=CACHE, show_spinner="DART 공시를 불러오는 중…")
def dart_filings(corp_code, key):
    today = date.today()
    params = {"crtfc_key": key, "corp_code": corp_code, "page_count": 20,
              "bgn_de": f"{today - timedelta(days=365):%Y%m%d}", "end_de": f"{today:%Y%m%d}"}
    data = get_json(f"{DART_URL}/list.json?{urlencode(params)}")
    if data["status"] != "000":
        raise ApiError(data["message"])
    return pd.DataFrame([{"접수일": r["rcept_dt"], "보고서": r["report_nm"],
                          "제출인": r["flr_nm"], "원문": DART_VIEWER + r["rcept_no"]}
                         for r in data["list"]])


def find_companies(companies, name, limit=20):
    """이름이 같은 회사, 상장사, 짧은 이름 순으로 보여준다."""
    matches = [c for c in companies if name in c[0]]
    return sorted(matches, key=lambda c: (c[0] != name, not c[2], len(c[0])))[:limit]


def reb_tab():
    key = secret("REB_API_KEY")
    st.caption("한국부동산원 (월) 지역별 지가지수. 토지가격의 흐름을 확인합니다.")
    figure = go.Figure()
    for region in REGIONS:
        frame = land_price_index(region, key)
        figure.add_scatter(x=frame["월"], y=frame["지가지수"], name=region, mode="lines+markers")
        first, last = frame["지가지수"].iloc[0], frame["지가지수"].iloc[-1]
        st.write(f"{region}: {frame['월'].iloc[0]} 대비 {frame['월'].iloc[-1]} "
                 f"**{last / first - 1:+.2%}**")
    figure.update_layout(yaxis_title="지수", xaxis_type="category", margin=dict(t=20))
    st.plotly_chart(figure, width="stretch")


def hf_tab():
    st.caption("한국주택금융공사 지역별 주택구입부담지수. 높을수록 주택구입 부담이 큽니다.")
    frame = affordability_index(secret("HF_API_KEY"))
    figure = go.Figure()
    for region, group in frame.groupby("지역", sort=False):
        figure.add_scatter(x=group["분기"], y=group["지수"], name=region, mode="lines+markers")
    figure.update_layout(yaxis_title="지수", xaxis_type="category", margin=dict(t=20))
    st.plotly_chart(figure, width="stretch")


def seoul_tab():
    key = secret("SEOUL_API_KEY")
    st.caption("서울열린데이터광장 부동산 실거래가. 주거용(아파트·단독·연립·오피스텔) 거래만 "
               "제공되므로 상가·공장 가격과 직접 비교할 수는 없습니다.")
    a, b = st.columns(2)
    district = a.selectbox("자치구", list(DISTRICTS), index=list(DISTRICTS).index("강남구"),
                           key="seoul_district")
    this_year = date.today().year
    year = b.selectbox("접수연도", [this_year, this_year - 1, this_year - 2], key="seoul_year")
    frame = seoul_deals(DISTRICTS[district], year, key)
    if frame.empty:
        st.info("표시할 거래가 없습니다.")
        return
    st.metric(f"조회된 {len(frame)}건의 평당가 중앙값", f"{frame['평당가(만원)'].median():,.0f}만원")
    st.dataframe(frame, hide_index=True)
    if not key:
        st.caption("sample 키는 최근 5건만 제공합니다.")


def vworld_tab(address):
    key = secret("VWORLD_API_KEY")
    st.caption("국토교통부 공간정보 오픈플랫폼(VWorld). 주소의 위치, 용도지역, 개별공시지가를 조회합니다.")
    query = st.text_input("조회할 주소", value=address, placeholder="예: 서울특별시 중구 태평로1가 31")
    if not query.strip():
        return
    info = land_info(query.strip(), key, secret("VWORLD_DOMAIN"))
    st.map(pd.DataFrame({"lat": [info["y"]], "lon": [info["x"]]}), zoom=15)
    zones = ", ".join(z.get("uname", "") for z in info["zones"])
    st.write(f"용도지역: **{zones or '확인되지 않음'}**")
    for parcel in info["parcels"][:1]:
        price = parcel.get("jiga")
        st.write(f"지번: {parcel.get('addr', '-')}")
        if price:
            st.write(f"개별공시지가: **{float(price):,.0f}원/㎡**")


def dart_tab():
    key = secret("DART_API_KEY")
    st.caption("금융감독원 전자공시(OpenDART). 임차인·시공사·리츠 등 거래 상대방의 최근 1년 공시를 확인합니다.")
    name = st.text_input("회사명", placeholder="예: 현대건설", key="dart_name").strip()
    if not name:
        return
    matches = find_companies(dart_companies(key), name)
    if not matches:
        st.info("일치하는 회사가 없습니다.")
        return
    index = st.selectbox("회사 선택", range(len(matches)), key="dart_pick",
                         format_func=lambda i: f"{matches[i][0]} ({matches[i][2] or '비상장'})")
    st.dataframe(dart_filings(matches[index][1], key), hide_index=True,
                 column_config={"원문": st.column_config.LinkColumn(display_text="열기")})


def render_public_data(asset_type):
    address_key = "land_address" if asset_type == "토지" else f"{asset_type}_address"
    views = {
        "지가지수 (부동산원)": reb_tab,
        "구입부담 (주택금융공사)": hf_tab,
        "실거래가 (서울)": seoul_tab,
    }
    # 인증키가 필요한 두 곳은 키를 설정했을 때만 탭을 만든다.
    if secret("VWORLD_API_KEY"):
        views["토지정보 (VWorld)"] = lambda: vworld_tab(st.session_state.get(address_key, ""))
    if secret("DART_API_KEY"):
        views["기업공시 (DART)"] = dart_tab
    with st.expander(f"🌐 공공데이터 조회 (Open API {len(views)}종)"):
        for tab, view in zip(st.tabs(list(views)), views.values()):
            with tab:
                try:
                    view()
                except ApiError as error:
                    st.warning(str(error))
                except (KeyError, IndexError, TypeError, ValueError, ET.ParseError):
                    st.warning("응답 형식이 예상과 달라 표시하지 못했습니다.")
