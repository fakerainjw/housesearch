"""부동산 정보 수집 CLI.

사용 예)
  python main.py trades --regions 강남구,송파구 --months 6 --min 90000 --max 110000
  python main.py offerings --since 20260101 --area 서울
  python main.py remainder --since 20260101
  python main.py unsold --org-id 116 --tbl-id DT_XXXX --from 202501 --to 202606
"""
from __future__ import annotations

import argparse
import csv
import unicodedata
import sys
from collections import defaultdict
from typing import Dict, List, Optional

import common
import geo
import sources
from config import Config


# --------------------------------------------------------------------------
# 출력 헬퍼
# --------------------------------------------------------------------------
def write_csv(rows: List[dict], path: str) -> None:
    if not rows:
        print("저장할 데이터가 없습니다.")
        return
    fields = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nCSV 저장 완료: {path} ({len(rows)}건)")


def _width(text: str) -> int:
    """한글/전각 문자는 2칸으로 계산."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, target: int) -> str:
    return text + " " * max(0, target - _width(text))


def print_table(rows: List[dict], columns: List[str], limit: int = 20) -> None:
    if not rows:
        print("조건에 맞는 결과가 없습니다.")
        return
    shown = rows[:limit]
    widths = {
        c: max([_width(c)] + [_width(str(r.get(c, ""))) for r in shown])
        for c in columns
    }
    header = " | ".join(_pad(c, widths[c]) for c in columns)
    print(header)
    print("-" * _width(header))
    for row in shown:
        print(" | ".join(_pad(str(row.get(c, "")), widths[c]) for c in columns))
    if len(rows) > limit:
        print(f"... 외 {len(rows) - limit}건")


def won(man: float) -> str:
    """만원 단위를 '10억 3,000' 형태로."""
    eok, rest = divmod(int(man), 10000)
    return f"{eok}억 {rest:,}" if rest else f"{eok}억"


# --------------------------------------------------------------------------
# trades: 지하철 인근 + 가격대 아파트 매매 검색
# --------------------------------------------------------------------------
def cmd_trades(cfg: Config, args: argparse.Namespace) -> None:
    codes = common.load_lawd_codes(args.lawd_file)
    regions = common.resolve_regions(args.regions.split(","), codes)
    months = common.recent_months(args.months)

    print(f"조회 지역 {len(regions)}곳 × {len(months)}개월 "
          f"({months[0]}~{months[-1]}) 실거래 수집 중...")

    raw_rows: List[dict] = []
    for code in regions:
        for ym in months:
            try:
                fetched = sources.fetch_apt_trades(cfg, code, ym)
            except common.ApiError:
                # 인증/한도/형식 오류는 나머지 요청도 전부 실패한다 → 즉시 중단
                raise
            except RuntimeError as exc:
                # 일시적 네트워크 오류 등은 해당 월만 건너뛴다
                print(f"  ! {codes.get(code, code)} {ym} 건너뜀: {exc}", file=sys.stderr)
                continue
            for row in fetched:
                row["지역"] = codes.get(code, code)
            raw_rows.extend(fetched)
        print(f"  - {codes.get(code, code)}: 누적 {len(raw_rows)}건")

    # 가격/면적/연식 필터
    filtered = [
        r for r in raw_rows
        if args.min <= r["거래금액_만원"] <= args.max
        and (r["전용면적"] or 0) >= args.area_min
        and (args.build_after == 0 or (r["건축년도"] or 0) >= args.build_after)
    ]
    print(f"\n가격 {won(args.min)}~{won(args.max)} 필터 후 {len(filtered)}건")

    # 단지 + 전용면적(평형) 단위로 집계.
    # 같은 단지라도 59㎡와 84㎡는 가격대가 완전히 다르므로 분리해야 한다.
    grouped: Dict[tuple, List[dict]] = defaultdict(list)
    for row in filtered:
        key = (row["지역"], row["단지명"], row["법정동"], row["지번"],
               round(row["전용면적"] or 0, 2))
        grouped[key].append(row)

    complexes: List[dict] = []
    for (region, name, dong, jibun, area), items in grouped.items():
        items.sort(key=lambda r: r["거래일"], reverse=True)
        prices = [r["거래금액_만원"] for r in items]
        complexes.append(
            {
                "지역": region,
                "단지명": name,
                "법정동": dong,
                "지번": jibun,
                "전용면적": area,
                "거래건수": len(items),
                "최근거래일": items[0]["거래일"],
                "최근거래가": won(items[0]["거래금액_만원"]),
                "평균가_만원": round(sum(prices) / len(prices)),
                "최저가_만원": min(prices),
                "최고가_만원": max(prices),
                "건축년도": items[0]["건축년도"],
            }
        )

    # 지오코딩은 '단지 주소' 단위라 평형별로 중복 호출할 필요가 없다
    addresses = {
        (c["지역"], c["법정동"], c["지번"]) for c in complexes
    }
    print(f"단지·평형 {len(complexes)}건 (주소 {len(addresses)}곳) → 지하철 접근성 확인 중...")

    location_cache: Dict[tuple, Optional[dict]] = {}
    geocode_failed = 0

    def lookup(item: dict) -> Optional[dict]:
        nonlocal geocode_failed
        key = (item["지역"], item["법정동"], item["지번"])
        if key in location_cache:
            return location_cache[key]

        info: Optional[dict] = None
        try:
            coord = geo.geocode(cfg, geo.build_address(item, item["지역"]))
            if coord:
                lat, lng = coord
                stations = geo.nearby_subway(cfg, lat, lng, args.subway_radius)
                info = {"lat": lat, "lng": lng, "stations": stations}
            else:
                geocode_failed += 1
        except common.ApiError as exc:
            # 인증 오류 등은 남은 건도 전부 실패하므로 즉시 중단
            raise SystemExit(f"[카카오 API 오류] {exc}")
        except Exception as exc:  # noqa: BLE001 - 개별 주소 실패는 건너뛴다
            geocode_failed += 1
            print(f"  ! 좌표 조회 실패({item['단지명']}): {exc}", file=sys.stderr)

        location_cache[key] = info
        return info

    results: List[dict] = []
    no_subway = 0
    for item in complexes:
        info = lookup(item)
        if not info:
            continue
        if not info["stations"]:
            no_subway += 1
            continue
        nearest = info["stations"][0]
        item.update(
            {
                "가까운역": nearest["역명"],
                "역거리_m": nearest["거리_m"],
                "도보_분": nearest["도보_분"],
                "인근역수": len(info["stations"]),
                "위도": round(info["lat"], 6),
                "경도": round(info["lng"], 6),
            }
        )
        results.append(item)

    if geocode_failed or no_subway:
        print(f"  (좌표 실패 {geocode_failed}건, 반경 "
              f"{args.subway_radius}m 내 역 없음 {no_subway}건 제외)")

    results.sort(key=lambda r: (r["역거리_m"], r["평균가_만원"]))

    print()
    print_table(
        results,
        ["지역", "단지명", "법정동", "전용면적", "최근거래가", "거래건수",
         "건축년도", "가까운역", "역거리_m", "도보_분"],
    )
    if args.out:
        write_csv(results, args.out)


# --------------------------------------------------------------------------
# offerings / remainder: 청약 · 무순위(미분양성 물량)
# --------------------------------------------------------------------------
def cmd_offerings(cfg: Config, args: argparse.Namespace) -> None:
    rows = sources.fetch_apt_offerings(cfg, args.since, args.area, args.max_rows)
    rows.sort(key=lambda r: r["모집공고일"], reverse=True)
    print_table(rows, ["주택명", "공급지역", "총공급세대", "모집공고일", "청약접수시작", "청약접수종료"])
    if args.out:
        write_csv(rows, args.out)


def cmd_remainder(cfg: Config, args: argparse.Namespace) -> None:
    rows = sources.fetch_remainder_offerings(cfg, args.since, args.area, args.max_rows)
    rows.sort(key=lambda r: r["모집공고일"], reverse=True)
    print_table(rows, ["주택명", "공급지역", "총공급세대", "모집공고일", "청약접수시작", "청약접수종료"])
    if args.out:
        write_csv(rows, args.out)


def cmd_unsold(cfg: Config, args: argparse.Namespace) -> None:
    rows = sources.fetch_unsold_stats(
        cfg, args.org_id, args.tbl_id, getattr(args, "from"), args.to
    )
    rows.sort(key=lambda r: (r["기준월"], r["지역"]), reverse=True)
    print_table(rows, ["기준월", "지역", "항목", "값", "단위"], limit=40)
    if args.out:
        write_csv(rows, args.out)


# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="부동산 공공데이터 수집기")
    sub = parser.add_subparsers(dest="command", required=True)

    t = sub.add_parser("trades", help="지하철 인근 + 특정 가격대 아파트 매매 검색")
    t.add_argument("--regions", default="강남구,송파구,마포구",
                   help="쉼표 구분. 구 이름 또는 법정동코드 5자리")
    t.add_argument("--months", type=int, default=6, help="최근 N개월 실거래 조회")
    t.add_argument("--min", type=int, default=90000, help="최소 거래가(만원). 9억=90000")
    t.add_argument("--max", type=int, default=110000, help="최대 거래가(만원). 11억=110000")
    t.add_argument("--area-min", type=float, default=0, help="최소 전용면적(㎡)")
    t.add_argument("--build-after", type=int, default=0, help="이 연도 이후 준공만")
    t.add_argument("--subway-radius", type=int, default=800, help="지하철역 반경(m)")
    t.add_argument("--lawd-file", help="법정동코드 전체자료 txt 경로")
    t.add_argument("--out", help="결과 CSV 경로")
    t.set_defaults(func=cmd_trades)

    o = sub.add_parser("offerings", help="신규 아파트 청약 공고")
    o.add_argument("--since", default="20260101", help="모집공고일 시작 YYYYMMDD")
    o.add_argument("--area", help="공급지역명 (예: 서울, 경기)")
    o.add_argument("--max-rows", type=int, default=500)
    o.add_argument("--out")
    o.set_defaults(func=cmd_offerings)

    r = sub.add_parser("remainder", help="무순위/잔여세대(미분양 물량) 공고")
    r.add_argument("--since", default="20260101", help="모집공고일 시작 YYYYMMDD")
    r.add_argument("--area", help="공급지역명 (예: 서울, 경기)")
    r.add_argument("--max-rows", type=int, default=500)
    r.add_argument("--out")
    r.set_defaults(func=cmd_remainder)

    u = sub.add_parser("unsold", help="미분양 주택 통계 (KOSIS)")
    u.add_argument("--org-id", required=True, help="KOSIS 기관코드")
    u.add_argument("--tbl-id", required=True, help="KOSIS 통계표 ID")
    u.add_argument("--from", dest="from", required=True, help="시작 YYYYMM")
    u.add_argument("--to", required=True, help="종료 YYYYMM")
    u.add_argument("--out")
    u.set_defaults(func=cmd_unsold)

    return parser


def main() -> None:
    args = build_parser().parse_args()
    cfg = Config.from_env()
    try:
        args.func(cfg, args)
    except common.ApiError as exc:
        raise SystemExit(f"\n[API 오류] {exc}")
    except KeyboardInterrupt:
        raise SystemExit("\n중단되었습니다. 받은 응답은 .cache/ 에 남아 있어 재실행이 빠릅니다.")


if __name__ == "__main__":
    main()
