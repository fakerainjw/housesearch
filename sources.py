"""공공 API에서 부동산 데이터를 가져오는 수집기들."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

from common import ApiError, http_get
from config import Config

TRADE_URL = (
    "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev"
    "/getRTMSDataSvcAptTradeDev"
)
APPLY_BASE = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1"
KOSIS_URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"

# 실거래가 API는 버전에 따라 태그명이 영문/국문으로 다르다. 둘 다 받는다.
_TRADE_FIELDS = {
    "apt_name": ("aptNm", "아파트"),
    "deal_amount": ("dealAmount", "거래금액"),
    "area": ("excluUseAr", "전용면적"),
    "year": ("dealYear", "년"),
    "month": ("dealMonth", "월"),
    "day": ("dealDay", "일"),
    "dong": ("umdNm", "법정동"),
    "jibun": ("jibun", "지번"),
    "floor": ("floor", "층"),
    "build_year": ("buildYear", "건축년도"),
    "road_name": ("roadNm", "도로명"),
    "sgg_code": ("sggCd", "지역코드"),
    "cancel_type": ("cdealType", "해제여부"),
}


def _pick(item: ET.Element, names: tuple) -> str:
    for name in names:
        node = item.find(name)
        if node is not None and node.text is not None:
            return node.text.strip()
    return ""


def _to_int(text: str) -> Optional[int]:
    text = text.replace(",", "").strip()
    try:
        return int(text)
    except ValueError:
        return None


def _to_float(text: str) -> Optional[float]:
    try:
        return float(text.strip())
    except ValueError:
        return None


def _observed_tags(items: List[ET.Element], limit: int = 5) -> List[str]:
    """실제 응답에 들어 있던 태그명(순서 유지). 필드 매핑 불일치 진단용."""
    tags: List[str] = []
    for item in items[:limit]:
        for child in item:
            if child.tag not in tags:
                tags.append(child.tag)
    return tags


def _deal_date(row: Dict[str, str]) -> str:
    """'2026-07-03' 형태로. 숫자가 아니면 빈 문자열(크래시 금지)."""
    year, month, day = _to_int(row["year"]), _to_int(row["month"]), _to_int(row["day"])
    if year is None or month is None or day is None:
        return ""
    return f"{year:04d}-{month:02d}-{day:02d}"


# --------------------------------------------------------------------------
# 1) 아파트 매매 실거래가 (국토교통부)
# --------------------------------------------------------------------------
# 공공데이터포털 인증 오류는 HTTP 200으로 내려오면서 봉투 형식이 완전히 다르다.
_AUTH_HINTS = {
    "SERVICE_KEY_IS_NOT_REGISTERED_ERROR":
        "인증키가 등록되지 않았습니다. ① 해당 API에 '활용신청'을 했는지 "
        "② 승인 후 최대 1시간 반영을 기다렸는지 ③ 인코딩키가 아닌 '디코딩키'를 "
        "넣었는지 확인하세요.",
    "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR":
        "일일 호출 한도를 초과했습니다. 내일 다시 시도하거나 포털에서 "
        "트래픽 증가를 신청하세요.",
    "DEADLINE_HAS_EXPIRED_ERROR": "인증키 활용기간이 만료되었습니다. 연장 신청이 필요합니다.",
    "UNREGISTERED_IP_ERROR": "등록되지 않은 IP입니다. 포털의 마이페이지에서 IP를 등록하세요.",
}


def _check_data_go_kr_error(raw: str) -> Optional[str]:
    """오류 응답이면 사람이 읽을 메시지를 반환, 정상이면 None."""
    if "<OpenAPI_ServiceResponse" not in raw and "cmmMsgHeader" not in raw:
        return None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return f"알 수 없는 오류 응답: {raw[:200]}"

    auth = root.find(".//returnAuthMsg")
    reason = root.find(".//returnReasonCode")
    code = auth.text.strip() if auth is not None and auth.text else "UNKNOWN"
    hint = _AUTH_HINTS.get(code, "공공데이터포털 오류 코드 문서를 확인하세요.")
    num = f" (코드 {reason.text})" if reason is not None and reason.text else ""
    return f"{code}{num}\n  → {hint}"


def _trades_cacheable(raw: str) -> bool:
    return _check_data_go_kr_error(raw) is None


def fetch_apt_trades(cfg: Config, lawd_cd: str, deal_ymd: str) -> List[dict]:
    """한 시군구(5자리) × 한 달(YYYYMM)의 아파트 매매 실거래 목록."""
    cfg.require("data_go_kr_key")
    params = {
        "serviceKey": cfg.data_go_kr_key,
        "LAWD_CD": lawd_cd,
        "DEAL_YMD": deal_ymd,
        "pageNo": 1,
        "numOfRows": 1000,
    }
    raw = http_get(cfg, TRADE_URL, params=params, cacheable=_trades_cacheable)

    error = _check_data_go_kr_error(raw)
    if error:
        raise ApiError(f"실거래가 API 인증/한도 오류: {error}")

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise RuntimeError(f"실거래가 응답 파싱 실패({lawd_cd}/{deal_ymd}): {raw[:200]}") from exc

    code_node = root.find(".//resultCode")
    if code_node is not None and code_node.text not in (None, "00", "000"):
        msg_node = root.find(".//resultMsg")
        msg = msg_node.text if msg_node is not None else "알 수 없는 오류"
        raise ApiError(f"실거래가 API 오류 {code_node.text}: {msg}")

    # 정상 응답이라면 헤더나 items 컨테이너가 반드시 있다.
    # 점검 페이지 HTML 등이 200으로 내려오는 경우를 걸러낸다.
    if code_node is None and root.find(".//items") is None:
        raise ApiError(
            "실거래가 API가 예상과 다른 형식을 응답했습니다 "
            "(점검 중이거나 엔드포인트가 변경되었을 수 있습니다).\n"
            f"  응답 일부: {raw[:200]}"
        )

    items = list(root.iter("item"))
    rows: List[dict] = []
    cancelled = 0
    no_amount = 0

    for item in items:
        row = {key: _pick(item, names) for key, names in _TRADE_FIELDS.items()}
        # 계약 해제 건은 제외
        if row["cancel_type"].strip() in ("O", "o"):
            cancelled += 1
            continue

        amount = _to_int(row["deal_amount"])
        if amount is None:
            no_amount += 1
            continue

        area = _to_float(row["area"])
        rows.append(
            {
                "단지명": row["apt_name"],
                "법정동": row["dong"],
                "지번": row["jibun"],
                "도로명": row["road_name"],
                "전용면적": area,
                "층": _to_int(row["floor"]),
                "건축년도": _to_int(row["build_year"]),
                "거래금액_만원": amount,
                "거래일": _deal_date(row),
                "지역코드": row["sgg_code"] or lawd_cd,
            }
        )

    # 거래건은 있는데 금액을 하나도 못 읽었다 = API 필드명이 코드 매핑과 다르다.
    # 그냥 0건을 돌려주면 사용자는 '매물이 없다'고 오해한다(CLAUDE.md 5-1과 같은 실패 모드).
    if items and not rows and no_amount:
        raise ApiError(
            f"실거래 응답에서 거래금액을 하나도 읽지 못했습니다 (item {len(items)}건, "
            f"해제 {cancelled}건).\n"
            "  API 필드명이 코드의 매핑과 다를 가능성이 높습니다.\n"
            f"  응답에 실제로 있는 태그: {', '.join(_observed_tags(items)) or '(없음)'}\n"
            f"  코드가 찾는 태그: {', '.join(_TRADE_FIELDS['deal_amount'])}\n"
            "  → sources.py 의 _TRADE_FIELDS 를 실제 응답에 맞게 고치세요."
        )

    # 금액은 읽혔는데 단지명이 전부 비었다면 일부 매핑만 어긋난 것 → 실행은 계속하되 경고.
    if rows and not any(r["단지명"] for r in rows):
        print(
            "  ! 경고: 단지명을 하나도 읽지 못했습니다. "
            f"응답 태그: {', '.join(_observed_tags(items))}\n"
            f"    코드가 찾는 태그: {', '.join(_TRADE_FIELDS['apt_name'])} "
            "(sources._TRADE_FIELDS 확인 필요)",
            file=sys.stderr,
        )

    return rows


# --------------------------------------------------------------------------
# 2) 청약홈 분양정보 (신규 아파트 청약)
# --------------------------------------------------------------------------
def _fetch_applyhome(cfg: Config, endpoint: str, conditions: Dict[str, str],
                     max_rows: int = 500) -> List[dict]:
    cfg.require("data_go_kr_key")
    url = f"{APPLY_BASE}/{endpoint}"
    collected: List[dict] = []
    page = 1
    per_page = 100

    while len(collected) < max_rows:
        params = {
            "page": page,
            "perPage": per_page,
            "serviceKey": cfg.data_go_kr_key,
            **conditions,
        }
        raw = http_get(cfg, url, params=params,
                       cacheable=lambda t: t.lstrip().startswith("{"))
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ApiError(
                "청약홈 응답이 JSON이 아닙니다. 인증키 또는 활용신청 상태를 확인하세요.\n"
                f"  응답 일부: {raw[:200]}"
            ) from exc

        if isinstance(payload, dict) and payload.get("code") not in (None, 200):
            raise ApiError(f"청약홈 API 오류: {payload.get('msg') or payload}")

        data = payload.get("data") or []
        collected.extend(data)
        if len(data) < per_page:
            break
        page += 1

    return collected[:max_rows]


def _check_applyhome_fields(rows: List[dict], required: str, label: str) -> None:
    """행은 왔는데 우리가 아는 키가 하나도 없으면 필드명이 바뀐 것이다.

    조용히 빈 값으로 채운 표를 보여주면 사용자가 '공고가 없다'고 오해한다.
    """
    if not rows or any(r.get(required) for r in rows):
        return
    observed: List[str] = []
    for row in rows[:3]:
        for key in row:
            if key not in observed:
                observed.append(key)
    raise ApiError(
        f"{label} 응답에서 '{required}' 값을 찾지 못했습니다 ({len(rows)}건 수신).\n"
        f"  응답에 실제로 있는 키: {', '.join(observed[:25]) or '(없음)'}\n"
        f"  → sources.py 의 {label} 필드 매핑을 실제 응답에 맞게 고치세요."
    )


def fetch_apt_offerings(cfg: Config, since: str, area: Optional[str] = None,
                        max_rows: int = 500) -> List[dict]:
    """APT 분양 공고 (일반 청약). since는 모집공고일 YYYYMMDD 이상."""
    conditions = {"cond[RCRIT_PBLANC_DE::GTE]": since}
    if area:
        conditions["cond[SUBSCRPT_AREA_CODE_NM::EQ]"] = area

    rows = _fetch_applyhome(cfg, "getAPTLttotPblancDetail", conditions, max_rows)
    _check_applyhome_fields(rows, "HOUSE_NM", "청약 분양공고")
    return [
        {
            "구분": "일반분양",
            "주택명": r.get("HOUSE_NM", ""),
            "공급지역": r.get("SUBSCRPT_AREA_CODE_NM", ""),
            "공급위치": r.get("HSSPLY_ADRES", ""),
            "총공급세대": r.get("TOT_SUPLY_HSHLDCO", ""),
            "모집공고일": r.get("RCRIT_PBLANC_DE", ""),
            "청약접수시작": r.get("RCEPT_BGNDE", ""),
            "청약접수종료": r.get("RCEPT_ENDDE", ""),
            "당첨자발표": r.get("PRZWNER_PRESNATN_DE", ""),
            "투기과열/조정": r.get("SPECLT_RDN_EARTH_AT", ""),
            "문의처": r.get("MDHS_TELNO", ""),
            "공고URL": r.get("PBLANC_URL", ""),
        }
        for r in rows
    ]


def fetch_remainder_offerings(cfg: Config, since: str, area: Optional[str] = None,
                              max_rows: int = 500) -> List[dict]:
    """무순위/잔여세대 공고 = 사실상 '미분양·미계약 물량'이 나오는 창구."""
    conditions = {"cond[RCRIT_PBLANC_DE::GTE]": since}
    if area:
        conditions["cond[SUBSCRPT_AREA_CODE_NM::EQ]"] = area

    rows = _fetch_applyhome(cfg, "getRemndrLttotPblancDetail", conditions, max_rows)
    _check_applyhome_fields(rows, "HOUSE_NM", "무순위/잔여세대 공고")
    return [
        {
            "구분": "무순위/잔여세대",
            "주택명": r.get("HOUSE_NM", ""),
            "공급지역": r.get("SUBSCRPT_AREA_CODE_NM", ""),
            "공급위치": r.get("HSSPLY_ADRES", ""),
            "총공급세대": r.get("TOT_SUPLY_HSHLDCO", ""),
            "모집공고일": r.get("RCRIT_PBLANC_DE", ""),
            "청약접수시작": r.get("SUBSCRPT_RCEPT_BGNDE", "") or r.get("RCEPT_BGNDE", ""),
            "청약접수종료": r.get("SUBSCRPT_RCEPT_ENDDE", "") or r.get("RCEPT_ENDDE", ""),
            "당첨자발표": r.get("PRZWNER_PRESNATN_DE", ""),
            "투기과열/조정": r.get("SPECLT_RDN_EARTH_AT", ""),
            "문의처": r.get("MDHS_TELNO", ""),
            "공고URL": r.get("PBLANC_URL", ""),
        }
        for r in rows
    ]


# --------------------------------------------------------------------------
# 3) 미분양 주택 통계 (KOSIS)
# --------------------------------------------------------------------------
def fetch_unsold_stats(cfg: Config, org_id: str, tbl_id: str,
                       start_ym: str, end_ym: str,
                       obj_l1: str = "ALL", item_id: str = "ALL") -> List[dict]:
    """KOSIS 통계표에서 미분양 주택 현황을 가져온다.

    미분양은 '개별 단지 목록'이 아니라 시군구별 호수 통계로 공표된다.
    KOSIS에서 '미분양주택현황보고' 통계표를 찾아 orgId/tblId를 넘겨야 한다.
    (예: 국토교통부 미분양주택현황 → 통계표 URL의 orgId, tblId 파라미터 확인)
    """
    cfg.require("kosis_key")
    params = {
        "method": "getList",
        "apiKey": cfg.kosis_key,
        "format": "json",
        "jsonVD": "Y",
        "orgId": org_id,
        "tblId": tbl_id,
        "itmId": item_id,
        "objL1": obj_l1,
        "prdSe": "M",
        "startPrdDe": start_ym,
        "endPrdDe": end_ym,
    }
    raw = http_get(cfg, KOSIS_URL, params=params)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"KOSIS 응답 파싱 실패: {raw[:200]}") from exc

    if isinstance(payload, dict) and payload.get("err"):
        raise RuntimeError(f"KOSIS 오류: {payload.get('errMsg')}")

    return [
        {
            "지역": row.get("C1_NM", ""),
            "항목": row.get("ITM_NM", ""),
            "기준월": row.get("PRD_DE", ""),
            "값": row.get("DT", ""),
            "단위": row.get("UNIT_NM", ""),
        }
        for row in payload
    ]
