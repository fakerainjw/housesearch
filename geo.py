"""주소 → 좌표 변환, 그리고 인근 지하철역 탐색 (카카오 로컬 API)."""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from common import http_get, haversine_m, walk_minutes
from config import Config

ADDRESS_URL = "https://dapi.kakao.com/v2/local/search/address.json"
KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
CATEGORY_URL = "https://dapi.kakao.com/v2/local/search/category.json"
SUBWAY_CATEGORY = "SW8"  # 카카오 카테고리 코드: 지하철역


def _headers(cfg: Config) -> Dict[str, str]:
    cfg.require("kakao_rest_key")
    return {"Authorization": f"KakaoAK {cfg.kakao_rest_key}"}


def geocode(cfg: Config, query: str) -> Optional[Tuple[float, float]]:
    """주소 문자열을 (위도, 경도)로 변환. 실패하면 키워드 검색으로 재시도."""
    query = (query or "").strip()
    if not query:
        return None

    raw = http_get(cfg, ADDRESS_URL, params={"query": query, "size": 1},
                   headers=_headers(cfg), ttl=60 * 60 * 24 * 30)
    docs = json.loads(raw).get("documents") or []
    if docs:
        return float(docs[0]["y"]), float(docs[0]["x"])

    raw = http_get(cfg, KEYWORD_URL, params={"query": query, "size": 1},
                   headers=_headers(cfg), ttl=60 * 60 * 24 * 30)
    docs = json.loads(raw).get("documents") or []
    if docs:
        return float(docs[0]["y"]), float(docs[0]["x"])

    return None


def nearby_subway(cfg: Config, lat: float, lng: float,
                  radius_m: int = 1500) -> List[dict]:
    """좌표 반경 내 지하철역을 가까운 순으로 반환."""
    raw = http_get(
        cfg,
        CATEGORY_URL,
        params={
            "category_group_code": SUBWAY_CATEGORY,
            "x": f"{lng:.7f}",
            "y": f"{lat:.7f}",
            "radius": min(radius_m, 20000),
            "sort": "distance",
            "size": 15,
        },
        headers=_headers(cfg),
        ttl=60 * 60 * 24 * 30,
    )
    docs = json.loads(raw).get("documents") or []

    stations: List[dict] = []
    seen = set()
    for doc in docs:
        name = doc.get("place_name", "")
        # '강남역 2호선' 처럼 노선별로 중복 등록되므로 역명 기준으로 묶는다
        base = name.split()[0] if name else name
        distance = float(doc.get("distance") or 0) or haversine_m(
            lat, lng, float(doc["y"]), float(doc["x"])
        )
        if base in seen:
            continue
        seen.add(base)
        stations.append(
            {
                "역명": name,
                "거리_m": round(distance),
                "도보_분": walk_minutes(distance),
                "위도": float(doc["y"]),
                "경도": float(doc["x"]),
            }
        )
    return stations


def build_address(row: dict, region_name: str) -> str:
    """실거래 레코드에서 지오코딩용 주소 문자열을 만든다."""
    # region_name 예: '서울특별시 강남구'
    parts = [region_name, row.get("법정동", ""), row.get("지번", "")]
    return " ".join(p for p in parts if p).strip()
