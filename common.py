"""공통 유틸: 캐시 달린 HTTP, 거리 계산, 법정동코드."""
from __future__ import annotations

import hashlib
import math
import os
import time
import urllib.parse
from typing import Callable, Dict, Iterable, List, Optional

import requests

from config import Config

_last_call: Dict[str, float] = {}


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def _throttle(host: str, interval: float) -> None:
    wait = interval - (time.time() - _last_call.get(host, 0.0))
    if wait > 0:
        time.sleep(wait)
    _last_call[host] = time.time()


def _cache_file(cfg: Config, key: str) -> str:
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
    folder = os.path.join(cfg.cache_dir, digest[:2])
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, digest + ".txt")


class ApiError(RuntimeError):
    """API가 명확한 오류를 응답한 경우. 재시도해도 소용없는 종류."""


def http_get(
    cfg: Config,
    url: str,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    ttl: Optional[int] = None,
    cacheable: Optional[Callable[[str], bool]] = None,
) -> str:
    """GET 요청. 동일 요청은 디스크에 캐시하고, 일시적 오류만 재시도한다.

    cacheable: 응답 본문을 받아 캐시해도 되는지 판단하는 함수.
               오류 본문(HTTP 200으로 내려오는 인증 실패 등)을 캐시에
               남기면 키를 고쳐도 계속 실패하므로 반드시 걸러야 한다.
    """
    ttl = cfg.cache_ttl if ttl is None else ttl
    cache_key = url + "?" + urllib.parse.urlencode(sorted((params or {}).items()))
    path = _cache_file(cfg, cache_key)

    if ttl > 0 and os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path, encoding="utf-8") as fp:
            return fp.read()

    host = urllib.parse.urlparse(url).netloc
    last_error: Optional[Exception] = None

    for attempt in range(cfg.retries):
        _throttle(host, cfg.request_interval)
        try:
            res = requests.get(
                url, params=params, headers=headers, timeout=cfg.timeout
            )
        except requests.RequestException as exc:  # 연결/타임아웃 → 재시도
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
            continue

        # 429 / 5xx 는 일시적이므로 재시도
        if res.status_code == 429 or res.status_code >= 500:
            last_error = requests.HTTPError(f"HTTP {res.status_code}")
            time.sleep(1.5 * (attempt + 1))
            continue

        # 4xx 는 재시도해도 같은 결과 → 본문을 담아 즉시 중단
        if res.status_code >= 400:
            raise ApiError(
                f"HTTP {res.status_code} ({host}) - {res.text[:300]}"
            )

        if cacheable is None or cacheable(res.text):
            with open(path, "w", encoding="utf-8") as fp:
                fp.write(res.text)
        return res.text

    raise RuntimeError(f"요청 실패: {url} ({last_error})")


# --------------------------------------------------------------------------
# 거리
# --------------------------------------------------------------------------
def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """두 좌표 사이 직선거리(미터)."""
    radius = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def walk_minutes(distance_m: float) -> int:
    """도보 분(성인 평균 67m/분 기준, 보수적으로 반올림)."""
    return max(1, round(distance_m / 67))


# --------------------------------------------------------------------------
# 법정동코드 (실거래가 API의 LAWD_CD, 시군구 5자리)
# --------------------------------------------------------------------------
# 자주 쓰는 지역만 내장. 전국 코드는 code.go.kr의 '법정동코드 전체자료'를
# 내려받아 --lawd-file 로 지정하면 전부 사용할 수 있다.
BUILTIN_LAWD: Dict[str, str] = {
    "11110": "서울특별시 종로구",
    "11140": "서울특별시 중구",
    "11170": "서울특별시 용산구",
    "11200": "서울특별시 성동구",
    "11215": "서울특별시 광진구",
    "11230": "서울특별시 동대문구",
    "11260": "서울특별시 중랑구",
    "11290": "서울특별시 성북구",
    "11305": "서울특별시 강북구",
    "11320": "서울특별시 도봉구",
    "11350": "서울특별시 노원구",
    "11380": "서울특별시 은평구",
    "11410": "서울특별시 서대문구",
    "11440": "서울특별시 마포구",
    "11470": "서울특별시 양천구",
    "11500": "서울특별시 강서구",
    "11530": "서울특별시 구로구",
    "11545": "서울특별시 금천구",
    "11560": "서울특별시 영등포구",
    "11590": "서울특별시 동작구",
    "11620": "서울특별시 관악구",
    "11650": "서울특별시 서초구",
    "11680": "서울특별시 강남구",
    "11710": "서울특별시 송파구",
    "11740": "서울특별시 강동구",
    "41131": "경기도 성남시 수정구",
    "41133": "경기도 성남시 중원구",
    "41135": "경기도 성남시 분당구",
    "41171": "경기도 안양시 만안구",
    "41173": "경기도 안양시 동안구",
    "41190": "경기도 부천시",
    "41210": "경기도 광명시",
    "41290": "경기도 과천시",
    "41310": "경기도 구리시",
    "41390": "경기도 시흥시",
    "41450": "경기도 하남시",
    "41570": "경기도 김포시",
    "28185": "인천광역시 연수구",
}


def load_lawd_codes(path: Optional[str] = None) -> Dict[str, str]:
    """법정동코드 사전 반환. path가 있으면 공식 파일을 파싱해 병합한다.

    공식 파일 형식: 탭 구분, '법정동코드 / 법정동명 / 폐지여부', 인코딩 CP949.
    """
    codes = dict(BUILTIN_LAWD)
    if not path:
        return codes

    with open(path, encoding="cp949", errors="replace") as fp:
        for line_no, line in enumerate(fp):
            if line_no == 0:  # 헤더
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            code, name, status = parts[0].strip(), parts[1].strip(), parts[2].strip()
            if status != "존재" or len(code) != 10:
                continue
            # 시군구 단위(끝 5자리가 0)만 사용
            if code[5:] != "00000":
                continue
            codes[code[:5]] = name
    return codes


def resolve_regions(tokens: Iterable[str], codes: Dict[str, str]) -> List[str]:
    """'11680' 또는 '강남구' 같은 입력을 5자리 코드 목록으로 변환."""
    resolved: List[str] = []
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if token.isdigit() and len(token) >= 5:
            resolved.append(token[:5])
            continue
        hits = [code for code, name in codes.items() if token in name]
        if not hits:
            raise SystemExit(
                f"[지역 오류] '{token}' 에 해당하는 법정동코드를 찾지 못했습니다.\n"
                f"  내장 목록에 없는 지역이면 --lawd-file 로 법정동코드 전체자료를 지정하세요."
            )
        if len(hits) > 1:
            names = ", ".join(f"{c}({codes[c]})" for c in hits[:6])
            print(f"[안내] '{token}' 이(가) {len(hits)}곳과 일치합니다: {names}"
                  f"{' ...' if len(hits) > 6 else ''}")
        resolved.extend(hits)
    # 순서 유지 중복 제거
    return list(dict.fromkeys(resolved))


def recent_months(count: int) -> List[str]:
    """오늘 기준 최근 count개월의 YYYYMM 목록(과거→현재)."""
    now = time.localtime()
    year, month = now.tm_year, now.tm_mon
    out: List[str] = []
    for _ in range(count):
        out.append(f"{year:04d}{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(out))
