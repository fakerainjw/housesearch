import os
import sys, types, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import common, sources, main
from config import Config

cfg = Config(data_go_kr_key="dummy")

SAMPLE = """<response><header><resultCode>00</resultCode><resultMsg>OK</resultMsg></header>
<body><items>
<item><aptNm>래미안테스트</aptNm><dealAmount> 103,500</dealAmount><excluUseAr>84.97</excluUseAr>
<dealYear>2026</dealYear><dealMonth>7</dealMonth><dealDay>3</dealDay><umdNm>역삼동</umdNm>
<jibun>736</jibun><floor>12</floor><buildYear>2004</buildYear><sggCd>11680</sggCd></item>
<item><아파트>구버전아파트</아파트><거래금액>95,000</거래금액><전용면적>59.94</전용면적>
<년>2026</년><월>6</월><일>21</일><법정동>대치동</법정동><지번>316</지번><층>5</층>
<건축년도>1999</건축년도><지역코드>11680</지역코드></item>
<item><aptNm>해제된거래</aptNm><dealAmount>200,000</dealAmount><excluUseAr>84.9</excluUseAr>
<dealYear>2026</dealYear><dealMonth>5</dealMonth><dealDay>1</dealDay><umdNm>삼성동</umdNm>
<jibun>1</jibun><cdealType>O</cdealType></item>
</items></body></response>"""

sources.http_get = lambda *a, **k: SAMPLE
rows = sources.fetch_apt_trades(cfg, "11680", "202607")
assert len(rows) == 2, rows
assert rows[0]["거래금액_만원"] == 103500
assert rows[1]["단지명"] == "구버전아파트" and rows[1]["전용면적"] == 59.94
assert rows[0]["거래일"] == "2026-07-03"
print("XML 파서 OK ->", rows[0])

d = common.haversine_m(37.4979, 127.0276, 37.5045, 127.0489)
print("강남역~삼성역 거리:", round(d), "m /", common.walk_minutes(d), "분")
assert 1800 < d < 2200

codes = common.load_lawd_codes()
print("지역 해석:", common.resolve_regions(["강남구", "11710", "성남시 분당구"], codes))
print("최근 3개월:", common.recent_months(3))
print("금액 표기:", main.won(103500), "/", main.won(100000))
assert main.won(100000) == "10억"

# --- 필드 매핑 불일치를 조용히 넘기지 않는지 (CLAUDE.md 5-6) ---
from common import ApiError

MISMATCH = """<response><header><resultCode>00</resultCode></header><body><items>
<item><apartmentName>미래아파트</apartmentName><tradeAmount>103,500</tradeAmount>
<exclusiveArea>84.97</exclusiveArea><contractYear>2026</contractYear></item>
</items></body></response>"""
sources.http_get = lambda *a, **k: MISMATCH
try:
    sources.fetch_apt_trades(cfg, "11680", "202607")
    raise AssertionError("필드명이 달라도 0건만 반환했다 - 침묵 실패 방지가 깨졌다")
except ApiError as exc:
    assert "apartmentName" in str(exc), exc   # 실제 태그를 알려줘야 고칠 수 있다
    print("필드 불일치 감지 OK")

# 해제건뿐인 정상 응답은 오류가 아니라 0건이어야 한다
ONLY_CANCELLED = """<response><header><resultCode>00</resultCode></header><body><items>
<item><aptNm>A</aptNm><dealAmount>103,500</dealAmount><cdealType>O</cdealType></item>
</items></body></response>"""
sources.http_get = lambda *a, **k: ONLY_CANCELLED
assert sources.fetch_apt_trades(cfg, "11680", "202607") == []
print("해제건만 있는 응답 -> 정상 0건 OK")

# 날짜 필드가 비정상이어도 크래시하지 않아야 한다
BAD_DATE = """<response><header><resultCode>00</resultCode></header><body><items>
<item><aptNm>A</aptNm><dealAmount>103,500</dealAmount><excluUseAr>84.9</excluUseAr>
<dealYear>2026</dealYear><dealMonth>-</dealMonth><dealDay>3</dealDay></item>
</items></body></response>"""
sources.http_get = lambda *a, **k: BAD_DATE
bad = sources.fetch_apt_trades(cfg, "11680", "202607")
assert len(bad) == 1 and bad[0]["거래일"] == "", bad
print("비정상 날짜 -> 크래시 없이 통과 OK")

# 청약홈 JSON 도 같은 보호가 걸려 있어야 한다
sources._fetch_applyhome = lambda *a, **k: [{"HOUSING_NAME": "미래자이"}]
try:
    sources.fetch_apt_offerings(cfg, "20260101")
    raise AssertionError("청약 필드명이 달라도 조용히 통과했다")
except ApiError as exc:
    assert "HOUSING_NAME" in str(exc), exc
    print("청약 필드 불일치 감지 OK")

print("\n전체 자체검증 통과")
