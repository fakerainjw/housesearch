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
print("\n전체 자체검증 통과")
