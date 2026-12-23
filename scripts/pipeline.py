#!/usr/bin/env python3
"""서울 10~15억 아파트 일일 브리핑 데이터 생성기.

출처 (모두 공공데이터포털 apis.data.go.kr, 인증키 1개로 사용):
  - 국토교통부_아파트 매매 실거래가 상세 자료 (RTMSDataSvcAptTradeDev)
  - 국토교통부_건축HUB_건축물대장정보 서비스 (BldRgstHubService) : 세대수·용적률·사용승인일

사용:  DATA_GO_KR_KEY=<디코딩 인증키> python3 scripts/pipeline.py --prev data.json --out data.json [--hoga hoga.csv]
인증키가 없으면 status=awaiting_key 인 data.json 을 만든다(가짜 데이터는 만들지 않음).
"""
import argparse, csv, datetime as dt, gzip, json, os, statistics, sys, time
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

GU = [("11110","종로구"),("11140","중구"),("11170","용산구"),("11200","성동구"),("11215","광진구"),
      ("11230","동대문구"),("11260","중랑구"),("11290","성북구"),("11305","강북구"),("11320","도봉구"),
      ("11350","노원구"),("11380","은평구"),("11410","서대문구"),("11440","마포구"),("11470","양천구"),
      ("11500","강서구"),("11530","구로구"),("11545","금천구"),("11560","영등포구"),("11590","동작구"),
      ("11620","관악구"),("11650","서초구"),("11680","강남구"),("11710","송파구"),("11740","강동구")]
LO, HI = 100_000, 150_000          # 만원 (10억 ~ 15억)
MONTHS_LONG = 36   # 단지별 3년 시세 그래프용 수집 기간
MONTHS_FRESH = 3   # 최근 N개월은 매일 새로 받고, 그 이전 달은 cache/YYYYMM.json.gz 를 재사용(신고·해제가 끝난 달)
CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache")


def cache_load(ym):
    """월별 압축 캐시 → 거래 dict 목록 (목록·추이·그래프에 필요한 필드만)."""
    f = os.path.join(CACHE_DIR, f"{ym}.json.gz")
    if not os.path.exists(f):
        return None
    out = []
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        for gu, rows in json.load(fh).items():
            for apt, jibun, area, day, price, floor, direct in rows:
                out.append(dict(gu=gu, apt=apt, jibun=jibun, area=area, price=price, floor=floor,
                                date=f"{ym[:4]}-{ym[4:]}-{day:02d}", gbn="직거래" if direct else "중개거래",
                                code="", umd="", umdCd="", land="1", bon="0", bu="0", year=None))
    return out


def cache_save(ym, trades):
    os.makedirs(CACHE_DIR, exist_ok=True)
    by = {}
    for t in trades:
        by.setdefault(t["gu"], []).append([t["apt"], t["jibun"], round(t["area"], 2), int(t["date"][8:10]),
                                           t["price"], t["floor"], 1 if t["gbn"] == "직거래" else 0])
    with gzip.open(os.path.join(CACHE_DIR, f"{ym}.json.gz"), "wt", encoding="utf-8") as fh:
        json.dump(by, fh, ensure_ascii=False, separators=(",", ":"))
WATCH_HI = 160000   # 15억 근접 관찰 상한(16억)
MONTHS_HISTORY = 12                 # 직전 최고가 판정·추이용
WORKERS = 8                         # 동시 요청 수
MONTHS_SHOW = 3                     # 표에 보여줄 최근 거래 범위
TRADE_URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
RECAP_URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrRecapTitleInfo"
TITLE_URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrTitleInfo"


def get(url, params, key, tries=6):
    q = urllib.parse.urlencode({"serviceKey": key, **params})
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
                root = ET.fromstring(r.read())
            code = (root.findtext(".//resultCode") or "").strip()
            if code not in ("", "00", "000"):
                raise RuntimeError(f"API {code}: {root.findtext('.//resultMsg')}")
            return root
        except Exception as e:  # noqa
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def items(root):
    return [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]


def months_back(n, today):
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def fetch_trades(key, lawd, ym):
    rows, page = [], 1
    while True:
        root = get(TRADE_URL, {"LAWD_CD": lawd, "DEAL_YMD": ym, "pageNo": page, "numOfRows": 1000}, key)
        batch = items(root)
        rows += batch
        total = int(root.findtext(".//totalCount") or 0)
        if page * 1000 >= total or not batch:
            return rows
        page += 1


def num(s, f=float):
    try:
        return f(str(s).replace(",", "").strip())
    except Exception:
        return None


def building_info(key, sgg, umd, land, bon, bu):
    """총괄표제부 → 없으면 표제부 합산. (세대수, 용적률, 사용승인연도, 건물명)"""
    p = {"sigunguCd": sgg, "bjdongCd": umd, "platGbCd": "1" if land == "2" else "0",
         "bun": bon.zfill(4), "ji": bu.zfill(4), "numOfRows": 100, "pageNo": 1}
    def far_of(r):
        """용적률: 대장 값 → 용적률산정연면적/대지면적 → 연면적/대지면적(지하 포함이라 실제보다 높게 나오는 보수적 추정)."""
        v, plat = num(r.get("vlRat")), num(r.get("platArea"))
        if v and v > 0:
            return round(v, 1), False
        for f in ("vlRatEstmTotArea", "totArea"):
            a = num(r.get(f))
            if a and plat and plat > 0:
                return round(a / plat * 100, 1), True
        return None, False

    rec = items(get(RECAP_URL, p, key))
    if rec:
        r = max(rec, key=lambda x: num(x.get("hhldCnt"), int) or 0)
        far, est = far_of(r)
        return dict(hhld=num(r.get("hhldCnt"), int), far=far, farEst=est,
                    apr=(r.get("useAprDay") or "").strip()[:4], src="총괄표제부")
    tit = items(get(TITLE_URL, p, key))
    if not tit:
        return None
    hh = sum(num(t.get("hhldCnt"), int) or 0 for t in tit)
    fars = [num(t.get("vlRat")) for t in tit if (num(t.get("vlRat")) or 0) > 0]
    yrs = [t.get("useAprDay", "").strip()[:4] for t in tit if (t.get("useAprDay") or "").strip()]
    return dict(hhld=hh or None, far=max(fars) if fars else None, farEst=False,
                apr=min(yrs) if yrs else "", src="표제부")


def size_of(area):
    """가장 큰 구분: 20평대 = 전용 59㎡ 타입(50~70㎡ 미만), 30평대 = 84㎡ 이하 타입(70~85㎡ 미만). 그 밖은 제외."""
    if area is None:
        return None
    if 50 <= area < 70:
        return "20평대"
    if 70 <= area < 85:
        return "30평대"
    return None


BANDS = [("신축", 0, 5), ("준신축", 6, 10), ("준구축", 11, 20), ("구축", 21, 29), ("재건축연한", 30, 999)]


def category(year, hhld, far, now_year):
    """시장 연식 구분(5·10·20·30년) + 세대수·용적률 조건.
    2010년 이후 준공: 300세대 이상(용적률 무관) / 2009년 이전: 500세대 이상·용적률 300% 이하
    재건축연한(30년 이상): 500세대 이상·용적률 210% 이하, 210% 초과면 구축으로."""
    if year is None or hhld is None:
        return None
    age = now_year - year
    band = next(n for n, lo, hi in BANDS if lo <= age <= hi) if age >= 0 else "신축"
    if year >= 2010:
        return band if hhld >= 300 else None
    if far is None or hhld < 500 or far > 300:
        return None
    if band == "재건축연한" and far > 210:
        return "구축"
    return band


def load_hoga(path):
    """사용자가 관리하는 호가 CSV (구,단지,전용,호가만원,확인일). 공식 호가 API는 없음."""
    out = {}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                k = (r["구"].strip(), r["단지"].strip(), round(num(r["전용"]) or 0))
                out[k] = {"price": num(r["호가만원"], int), "date": r.get("확인일", "").strip()}
    return out


def write_summary(base, path):
    """아침 알림이 data.json(수백 KB) 대신 읽는 수 KB 요약."""
    rows = base.get("rows", [])
    def med(v):
        return round(statistics.median(v)) if v else None
    groups = {}
    for size in ("20평대", "30평대"):
        for cat, *_ in BANDS:
            ps = [r["price"] for r in rows if r["size"] == size and r["cat"] == cat]
            groups.setdefault(size, {})[cat] = {"n": len(ps), "med": med(ps)}
    ent = sorted((r for r in rows if r.get("entry")), key=lambda r: r["date"], reverse=True)
    out = {"status": base.get("status"), "generatedAt": base.get("generatedAt"), "stats": base.get("stats", {}),
           "errors": len(base.get("errors", [])), "errorSamples": base.get("errors", [])[:2],
           "newCount": sum(1 for r in rows if r.get("isNew")), "groups": groups,
           "entries": [{"size": r["size"], "gu": r["gu"], "apt": r["apt"], "area": round(r["area"], 1), "price": r["price"],
                        "prevMed": r.get("prevMed"), "cat": r["cat"], "date": r["date"], "isNew": r.get("isNew"),
                        "direct": r.get("gbn") == "직거래"} for r in ent],
           "watch": [{"size": r["size"], "gu": r["gu"], "apt": r["apt"], "area": round(r["area"], 1), "price": r["price"],
                      "prevMed": r["prevMed"], "falling": r["falling"], "cat": r["cat"], "date": r["date"], "direct": r.get("gbn") == "직거래"}
                     for r in base.get("watch", [])]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prev", default="data.json")
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--hoga", default="hoga.csv")
    ap.add_argument("--summary", default="summary.json", help="아침 알림용 작은 요약 파일")
    ap.add_argument("--hist", default="hist.json", help="목록 단지의 3년 거래 내역 (3년 시세 탭에서 지연 로드)")
    a = ap.parse_args()
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    prev = {}
    if os.path.exists(a.prev):
        with open(a.prev, encoding="utf-8") as f:
            prev = json.load(f)
    cache = {k: v for k, v in prev.get("buildings", {}).items() if v and v.get("far") and "farEst" in v}
    base = {"generatedAt": now.isoformat(timespec="minutes"), "gu": [n for _, n in GU],
            "range": [LO, HI], "buildings": cache}
    if not key and prev.get("rows"):
        # 키가 없을 때 기존 데이터를 빈 값으로 덮어쓰지 않는다. 실패로 끝내 Actions 알림이 가게 한다.
        print("DATA_GO_KR_KEY 없음 → 기존 data.json 유지 (GitHub Secret DATA_GO_KR_KEY 를 등록하세요)", file=sys.stderr)
        sys.exit(1)
    if not key:
        base.update(status="awaiting_key", rows=[], trend={}, seen=prev.get("seen", []), stats={})
        json.dump(base, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
        write_summary(base, a.summary)
        print("DATA_GO_KR_KEY 없음 → awaiting_key 상태로 저장")
        return

    months = months_back(MONTHS_HISTORY, now.date())
    months_all = months_back(MONTHS_LONG, now.date())
    show_from = months[MONTHS_SHOW - 1]
    trades, errors = [], []
    def job(code, name, ym):
        out = []
        for t in fetch_trades(key, code, ym):
            if t.get("cdealType") == "O":          # 해제된 거래 제외
                continue
            price = num(t.get("dealAmount"), int)
            area = num(t.get("excluUseAr"))
            if not price or not area:
                continue
            out.append(dict(gu=name, code=code, apt=t.get("aptNm", ""), umd=t.get("umdNm", ""),
                jibun=t.get("jibun", ""), area=area, price=price, floor=t.get("floor", ""),
                date=f"{t.get('dealYear')}-{int(t.get('dealMonth')):02d}-{int(t.get('dealDay')):02d}",
                year=num(t.get("buildYear"), int), umdCd=t.get("umdCd", ""), land=t.get("landCd", "1"),
                bon=t.get("bonbun", "") or "0", bu=t.get("bubun", "") or "0",
                gbn=t.get("dealingGbn", "")))
        return out

    fresh = set(months_all[:MONTHS_FRESH])
    todo = []
    for ym in months_all:
        got = None if ym in fresh else cache_load(ym)
        if got is None:
            todo.append(ym)
        else:
            trades += got
    print("캐시 사용", len(months_all) - len(todo), "개월 · 새로 받기", len(todo), "개월", file=sys.stderr)
    per_month, failed = {}, set()
    with ThreadPoolExecutor(WORKERS) as ex:
        futs = {ex.submit(job, c, n, ym): (n, ym) for c, n in GU for ym in todo}
        for f in as_completed(futs):
            n, ym = futs[f]
            try:
                got = f.result()
                trades += got
                per_month.setdefault(ym, []).extend(got)
            except Exception as e:
                failed.add(ym)
                errors.append(f"{n} {ym}: {e}")
    # 보호장치: 최근 거래 월을 하나라도 못 받으면 목록이 비거나 틀리므로 기존 파일을 그대로 두고 실패 처리
    lost = sorted(failed & fresh)
    if lost:
        print(f"최근 월 수신 실패 {lost} (오류 {len(errors)}건) → 기존 data.json 유지", *errors[:5], sep="\n", file=sys.stderr)
        sys.exit(1)

    for ym in todo:   # 25개 구 모두 성공한 지난 달만 캐시로 저장
        if ym not in fresh and ym not in failed:
            cache_save(ym, per_month.get(ym, []))
    trades_all = trades
    trades = [t for t in trades_all if t["date"][:7].replace("-", "") >= months[-1]]
    print("거래(12개월)", len(trades), "· 3년", len(trades_all), file=sys.stderr)

    # 단지·평형(전용 ㎡ 반올림) 별 그룹
    groups = {}
    for t in trades:
        groups.setdefault((t["gu"], t["apt"], t["jibun"], round(t["area"])), []).append(t)

    def bkey(t):
        return f"{t['code']}-{t['umdCd']}-{t['land']}-{t['bon']}-{t['bu']}"
    need = {}
    for ts in groups.values():
        for t in ts:
            if LO <= t["price"] <= WATCH_HI and t["date"].replace("-", "")[:6] >= show_from and bkey(t) not in cache:
                need[bkey(t)] = t
    with ThreadPoolExecutor(WORKERS) as ex:
        futs = {ex.submit(building_info, key, t["code"], t["umdCd"], t["land"], t["bon"], t["bu"]): (k, t) for k, t in need.items()}
        for f in as_completed(futs):
            k, t = futs[f]
            try:
                cache[k] = f.result()
            except Exception as e:
                errors.append(f"건축물대장 {t['apt']}: {e}")
    print("건축물대장 신규 조회", len(need), file=sys.stderr)

    hoga = load_hoga(a.hoga)
    seen_prev = set(prev.get("seen", []))
    first_run = not seen_prev
    rows, seen = [], set()
    for (gu, apt, jibun, ar), ts in groups.items():
        ts.sort(key=lambda x: x["date"])
        # 기준은 항상 가장 최근 거래: 최근 3개월 마지막 거래가 10~15억인 단지·평형만 목록에 올린다.
        recent = [t for t in ts if t["date"].replace("-", "")[:6] >= show_from]
        if not recent or not (LO <= recent[-1]["price"] <= HI):
            continue
        last = recent[-1]
        size = size_of(last["area"])
        if not size:
            continue
        bk = f"{last['code']}-{last['umdCd']}-{last['land']}-{last['bon']}-{last['bu']}"
        b = cache.get(bk) or {}
        year = last["year"] or num(b.get("apr"), int)
        cat = category(year, b.get("hhld"), b.get("far"), now.year)
        if not cat:
            continue
        earlier = [t for t in ts if t["date"] < last["date"]]
        prev_high = max((t["price"] for t in earlier), default=None)
        tid = f"{gu}|{apt}|{ar}|{last['date']}|{last['price']}|{last['floor']}"
        seen.add(tid)
        is_new = tid not in seen_prev and not first_run
        # 강조: 직전 거래 3건(2건뿐이면 2건)의 중위값이 15억 초과였던 단지·평형이 15억 이하로 내려온 경우.
        # 고가 거래 한 건만으로 진입 판정되지 않게 한다.
        prev3 = [t["price"] for t in earlier[-3:]]
        prev_med = statistics.median(prev3) if len(prev3) >= 2 else None
        entry = bool(prev_med and prev_med > HI and last["price"] <= HI)
        h = hoga.get((gu, apt, ar))
        rows.append(dict(gu=gu, size=size, cat=cat, apt=apt, umd=last["umd"], area=last["area"], py=round(last["area"] / 3.3058 * 1.33),
            price=last["price"], date=last["date"], floor=last["floor"], gbn=last["gbn"], n=len(recent),
            prevHigh=prev_high, prevMed=prev_med, prev3=prev3, entry=entry, hk=f"{gu}|{apt}|{jibun}|{ar}",
            hist=[[t["date"], t["price"], t["floor"], 1 if t["gbn"] == "직거래" else 0] for t in ts], isNew=is_new, hoga=h, hhld=b.get("hhld"), far=b.get("far"), farEst=b.get("farEst", False), year=year))

    # 15억 근접 관찰: 최근 3개월 마지막 거래가 15억 초과~16억 이하인 단지·평형 (직전 3건 중위보다 낮으면 falling)
    watch = []
    for (gu, apt, jibun, ar), ts in groups.items():
        win = [t for t in ts if t["date"].replace("-", "")[:6] >= show_from]
        if not win:
            continue
        last = win[-1]
        if not (HI < last["price"] <= WATCH_HI):
            continue
        size = size_of(last["area"])
        if not size:
            continue
        b = cache.get(bkey(last)) or {}
        year = last["year"] or num(b.get("apr"), int)
        cat = category(year, b.get("hhld"), b.get("far"), now.year)
        if not cat:
            continue
        earlier = [t for t in ts if t["date"] < last["date"]]
        prev3 = [t["price"] for t in earlier[-3:]]
        prev_med = statistics.median(prev3) if len(prev3) >= 2 else None
        watch.append(dict(gu=gu, size=size, cat=cat, apt=apt, umd=last["umd"], area=last["area"],
            price=last["price"], date=last["date"], floor=last["floor"], gbn=last["gbn"],
            prevHigh=max((t["price"] for t in earlier), default=None), prevMed=prev_med, prev3=prev3,
            hk=f"{gu}|{apt}|{jibun}|{ar}", gap=last["price"] - HI, falling=bool(prev_med and last["price"] < prev_med), n15=sum(1 for t in ts if t["price"] <= HI),
            hist=[[t["date"], t["price"], t["floor"], 1 if t["gbn"] == "직거래" else 0] for t in ts],
            hoga=hoga.get((gu, apt, ar)), hhld=b.get("hhld"), far=b.get("far"), farEst=b.get("farEst", False), year=year))
    watch.sort(key=lambda r: (not r["falling"], r["gap"]))

    # 카테고리별 월별 중위 ㎡당 가격(만원) 추이 — 범위 무관 전체 거래 중 분류된 단지만
    cat_of = {(r["gu"], r["apt"]): r["cat"] for r in rows}
    trend = {}
    for t in trades:
        c, sz = cat_of.get((t["gu"], t["apt"])), size_of(t["area"])
        if c and sz:   # 키: "신축"(20·30평대 합) 과 "20평대|신축" 처럼 평형별
            for k in (c, f"{sz}|{c}"):
                trend.setdefault(k, {}).setdefault(t["date"][:7], []).append(t["price"] / t["area"])
    trend = {c: [{"m": m, "med": round(statistics.median(v)), "n": len(v)} for m, v in sorted(d.items())]
             for c, d in trend.items()}
    rows.sort(key=lambda r: (not r["entry"], r["gu"], r["cat"], -r["price"]))
    base.update(status="ok", rows=rows, watch=watch, trend=trend, seen=sorted(seen), errors=errors[:50],
                stats=dict(trades=len(trades), rows=len(rows), entries=sum(r["entry"] for r in rows),
                           newToday=sum(r["isNew"] for r in rows), months=[months[-1], months[0]], trades3y=len(trades_all)))
    # 보호장치: 목록이 직전보다 30% 넘게 줄면(서버 오류로 건축물대장·거래 누락) 덮어쓰지 않는다
    if prev.get("rows") and len(rows) < 0.7 * len(prev["rows"]):
        print(f"목록 {len(prev['rows'])} → {len(rows)} 급감 → 기존 data.json 유지 (오류 {len(errors)}건)", file=sys.stderr)
        sys.exit(1)
    json.dump(base, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    write_summary(base, a.summary)
    # 목록(10~15억 + 15~16억) 단지·평형의 3년 거래: [날짜, 가격, 층, 직거래?1:0]
    want = {r["hk"] for r in rows + watch}
    h3 = {}
    for t in sorted(trades_all, key=lambda t: t["date"]):
        k = f"{t['gu']}|{t['apt']}|{t['jibun']}|{round(t['area'])}"
        if k in want:
            h3.setdefault(k, []).append([t["date"], t["price"], t["floor"], 1 if t["gbn"] == "직거래" else 0])
    with open(a.hist, "w", encoding="utf-8") as f:
        json.dump({"generatedAt": base["generatedAt"], "from": months_all[-1], "h": h3}, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(base["stats"], ensure_ascii=False))


if __name__ == "__main__":
    main()
