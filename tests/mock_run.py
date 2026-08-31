"""실제 API 응답 형식을 흉내낸 모의 서버로 CLI를 끝까지 실행한다."""
import json
import random
import os
import sys
import types
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import requests

APTS = [
    ("역삼동", "736", "래미안그레이튼", 2005, 84.97, 103500),
    ("역삼동", "736", "래미안그레이튼", 2005, 59.94, 91000),
    ("대치동", "316", "은마아파트", 1979, 76.79, 108000),
    ("삼성동", "72", "힐스테이트삼성", 2018, 84.92, 250000),   # 가격 범위 밖
    ("논현동", "12", "논현아이파크", 2011, 59.88, 97500),
    ("일원동", "670", "샘터마을", 1997, 84.51, 99000),
]


def _trades_xml(lawd, ymd):
    items = []
    for dong, jibun, name, byear, area, price in APTS:
        day = random.randint(1, 28)
        items.append(f"""<item>
    <aptNm>{name}</aptNm><dealAmount> {price:,}</dealAmount>
    <excluUseAr>{area}</excluUseAr><dealYear>{ymd[:4]}</dealYear>
    <dealMonth>{int(ymd[4:])}</dealMonth><dealDay>{day}</dealDay>
    <umdNm>{dong}</umdNm><jibun>{jibun}</jibun><floor>{random.randint(2,20)}</floor>
    <buildYear>{byear}</buildYear><sggCd>{lawd}</sggCd><roadNm>테헤란로</roadNm>
  </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<response><header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
<body><items>{''.join(items)}</items>
<numOfRows>1000</numOfRows><pageNo>1</pageNo><totalCount>{len(items)}</totalCount></body></response>"""


def _applyhome_json(endpoint, page):
    if page > 1:
        return json.dumps({"data": [], "currentCount": 0, "page": page, "totalCount": 2})
    if "Remndr" in endpoint:
        rows = [{
            "HOUSE_NM": "OO자이 무순위", "SUBSCRPT_AREA_CODE_NM": "서울",
            "HSSPLY_ADRES": "서울특별시 강동구 천호동 1", "TOT_SUPLY_HSHLDCO": "12",
            "RCRIT_PBLANC_DE": "2026-07-15", "SUBSCRPT_RCEPT_BGNDE": "2026-07-22",
            "SUBSCRPT_RCEPT_ENDDE": "2026-07-24", "PRZWNER_PRESNATN_DE": "2026-07-30",
            "MDHS_TELNO": "1600-0000", "PBLANC_URL": "https://www.applyhome.co.kr/x",
        }]
    else:
        rows = [{
            "HOUSE_NM": "XX푸르지오", "SUBSCRPT_AREA_CODE_NM": "서울",
            "HSSPLY_ADRES": "서울특별시 성동구 성수동1가 2", "TOT_SUPLY_HSHLDCO": "340",
            "RCRIT_PBLANC_DE": "2026-08-01", "RCEPT_BGNDE": "2026-08-11",
            "RCEPT_ENDDE": "2026-08-13", "PRZWNER_PRESNATN_DE": "2026-08-20",
            "SPECLT_RDN_EARTH_AT": "N", "MDHS_TELNO": "02-000-0000",
            "PBLANC_URL": "https://www.applyhome.co.kr/y",
        }]
    return json.dumps({"data": rows, "currentCount": len(rows), "page": 1,
                       "perPage": 100, "totalCount": len(rows)})


_COORDS = {}


def _kakao_address(query):
    # 주소마다 결정적으로 서울 근처 좌표를 생성
    if query not in _COORDS:
        h = abs(hash(query))
        _COORDS[query] = (37.48 + (h % 500) / 10000, 127.00 + (h % 700) / 10000)
    lat, lng = _COORDS[query]
    return json.dumps({"documents": [{"y": str(lat), "x": str(lng),
                                      "address_name": query}], "meta": {"total_count": 1}})


def _kakao_category(x, y, radius):
    docs = []
    for i, (nm, off) in enumerate([("강남역 2호선", 320), ("강남역 신분당선", 340),
                                   ("역삼역 2호선", 610), ("선릉역 2호선", 1180)]):
        if off <= int(radius):
            docs.append({"place_name": nm, "distance": str(off),
                         "x": str(float(x) + i * 0.001), "y": str(float(y) + i * 0.001)})
    return json.dumps({"documents": docs, "meta": {"total_count": len(docs)}})


class FakeResponse:
    def __init__(self, text, status=200):
        self.text = text
        self.status_code = status
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def fake_get(url, params=None, headers=None, timeout=None, **kw):
    params = params or {}
    host = urllib.parse.urlparse(url).netloc

    if host == "apis.data.go.kr":
        return FakeResponse(_trades_xml(params["LAWD_CD"], params["DEAL_YMD"]))
    if host == "api.odcloud.kr":
        return FakeResponse(_applyhome_json(url, int(params.get("page", 1))))
    if host == "dapi.kakao.com":
        if "address.json" in url:
            return FakeResponse(_kakao_address(params["query"]))
        if "category.json" in url:
            return FakeResponse(_kakao_category(params["x"], params["y"], params["radius"]))
        return FakeResponse(json.dumps({"documents": []}))
    return FakeResponse("", 404)


requests.get = fake_get

import main  # noqa: E402

if __name__ == "__main__":
    sys.argv = ["main.py"] + sys.argv[1:]
    main.main()
