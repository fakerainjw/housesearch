"""실행 설정. 환경변수로 API 키를 주입한다."""
from __future__ import annotations

import os
import urllib.parse
from dataclasses import dataclass


def _clean_key(raw: str) -> str:
    """공공데이터포털 인증키는 '디코딩 키'를 써야 한다.

    인코딩 키(%2B, %3D 등이 포함된 형태)를 그대로 넣으면 requests가
    한 번 더 인코딩해서 SERVICE_KEY_IS_NOT_REGISTERED_ERROR가 난다.
    """
    raw = (raw or "").strip()
    if "%" in raw:
        raw = urllib.parse.unquote(raw)
    return raw


@dataclass
class Config:
    # 공공데이터포털(data.go.kr) 일반 인증키 - 실거래가 / 청약홈 공통
    data_go_kr_key: str = ""
    # 카카오 REST API 키 - 주소 좌표변환, 지하철역 검색
    kakao_rest_key: str = ""
    # KOSIS 통계 API 키 (미분양 통계용, 선택)
    kosis_key: str = ""

    cache_dir: str = ".cache"
    cache_ttl: int = 60 * 60 * 24  # 응답 캐시 유지 시간(초)
    request_interval: float = 0.25  # 호스트별 최소 호출 간격(초)
    timeout: int = 20
    retries: int = 3

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            data_go_kr_key=_clean_key(os.getenv("DATA_GO_KR_KEY", "")),
            kakao_rest_key=os.getenv("KAKAO_REST_KEY", "").strip(),
            kosis_key=os.getenv("KOSIS_KEY", "").strip(),
            cache_dir=os.getenv("RE_CACHE_DIR", ".cache"),
        )

    def require(self, *fields: str) -> None:
        missing = [f for f in fields if not getattr(self, f)]
        if missing:
            names = ", ".join(m.upper() for m in missing)
            raise SystemExit(
                f"[설정 오류] 환경변수 {names} 가 비어 있습니다. README의 'API 키 발급'을 참고하세요."
            )
