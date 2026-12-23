#!/usr/bin/env python3
"""ECOS(한국은행) + KOSIS(국가데이터처) 데이터를 받아 data.json 생성. 표준 라이브러리만 사용."""
import json, os, re, sys, time, datetime as dt, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

ECOS_KEY = os.environ.get("ECOS_API_KEY", "").strip()
KOSIS_KEY = os.environ.get("KOSIS_API_KEY", "").strip()
START_YEAR = 2000
KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.datetime.now(KST).date()
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")

def http(url, tries=3, timeout=60):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if i == tries - 1:
                # 로그에 API 키가 남지 않도록 URL은 출력하지 않는다
                raise RuntimeError(f"요청 실패: {type(e).__name__} {getattr(e, 'reason', '')}") from None
            time.sleep(2 * (i + 1))

def iso(t):
    """ECOS/KOSIS 시점 문자열 → YYYY-MM-DD"""
    if "Q" in t:
        return f"{t[:4]}-{(int(t[-1]) - 1) * 3 + 1:02d}-01"
    if len(t) == 6:
        return f"{t[:4]}-{t[4:]}-01"
    return f"{t[:4]}-{t[4:6]}-{t[6:]}"

# ---------- ECOS ----------
def ecos(stat, cycle, *items):
    start = {"Q": f"{START_YEAR}Q1", "M": f"{START_YEAR}01", "D": f"{START_YEAR}0101"}[cycle]
    end = {"Q": f"{TODAY.year}Q4", "M": f"{TODAY.year}12", "D": f"{TODAY:%Y%m%d}"}[cycle]
    rows, first, size = [], 1, 10000
    while True:
        path = "/".join(urllib.parse.quote(x, safe="*") for x in (stat, cycle, start, end, *items))
        url = f"https://ecos.bok.or.kr/api/StatisticSearch/{ECOS_KEY}/json/kr/{first}/{first + size - 1}/{path}"
        d = json.loads(http(url))
        if "StatisticSearch" not in d:
            r = d.get("RESULT", {})
            raise RuntimeError(f"ECOS {stat}: {r.get('CODE')} {r.get('MESSAGE')}")
        rows += d["StatisticSearch"]["row"]
        if first + size > d["StatisticSearch"]["list_total_count"]:
            break
        first += size
    pts = {iso(r["TIME"]): float(r["DATA_VALUE"]) for r in rows if r.get("DATA_VALUE") not in (None, "", "-")}
    return sorted(pts.items())

# ---------- KOSIS ----------
def kosis(org, tbl, item, *codes):
    """필요한 항목·분류 코드만 지정해 요청한다 (응답이 작고 빠르다)."""
    q = {"method": "getList", "apiKey": KOSIS_KEY, "orgId": org, "tblId": tbl, "itmId": item,
         "format": "json", "jsonVD": "Y", "prdSe": "M",
         "startPrdDe": f"{START_YEAR}01", "endPrdDe": f"{TODAY.year}12"}
    q.update({f"objL{i}": c for i, c in enumerate(codes, 1)})
    d = json.loads(http("https://kosis.kr/openapi/Param/statisticsParameterData.do?" + urllib.parse.urlencode(q),
                        tries=4, timeout=20))
    if not isinstance(d, list):
        raise RuntimeError(f"KOSIS {tbl}: {d.get('err')} {d.get('errMsg')}")
    pts = {}
    for r in d:
        try:
            v = float(str(r["DT"]).replace(",", ""))
        except (KeyError, ValueError):
            continue
        k = iso(r["PRD_DE"])
        if pts.get(k, v) != v:
            raise RuntimeError(f"KOSIS {tbl}: 같은 시점에 값이 둘 이상")
        pts[k] = v
    return sorted(pts.items())

# ---------- 변환 ----------
def shift(date, months):
    y, m = int(date[:4]), int(date[5:7]) - months
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{y}-{m:02d}-01"

def pct(months):
    def f(s):
        d = dict(s)
        return [(k, round((v / d[shift(k, months)] - 1) * 100, 1)) for k, v in s if d.get(shift(k, months))]
    return f

def diff(months):
    def f(s):
        d = dict(s)
        return [(k, round(v - d[shift(k, months)], 1)) for k, v in s if shift(k, months) in d]
    return f

def scale(div, nd=1):
    return lambda s: [(k, round(v / div, nd)) for k, v in s]

def trade_balance():
    x, m = dict(ecos("901Y118", "M", "T002")), dict(ecos("901Y118", "M", "T004"))
    return [(k, round((x[k] - m[k]) / 1e5, 1)) for k in sorted(x) if k in m]   # 천달러 → 억달러

# id, 수집 함수, 주기, 뉴스 검색어, 기사 제목에 있어야 할 말(정규식)
SERIES = [
 ("gdp",     lambda: ecos("200Y102", "Q", "10111"), "Q", "GDP 성장률", "성장률|GDP"),
 ("gdpyoy",  lambda: ecos("200Y102", "Q", "10211"), "Q", "전년동기대비 GDP 성장률", "성장률|GDP"),
 ("unemp",   lambda: ecos("901Y027", "M", "I61BC", "I28B"), "M", "실업률 고용동향", "실업|고용|취업"),
 ("youth",   lambda: kosis("101", "DT_1DA7102S", "T80", "0", "75"), "M", "청년 실업률 고용률", "청년"),
 ("jobs",    lambda: diff(12)(ecos("901Y027", "M", "I61BA", "I28A")), "M", "취업자 증가 고용동향", "취업자|고용"),
 ("coincident", lambda: ecos("901Y067", "M", "I16D"), "M", "동행지수 순환변동치", "동행지수|산업활동|산업생산|트리플|생산·|생산.*소비"),
 ("cpi",     lambda: pct(12)(ecos("901Y009", "M", "0")), "M", "소비자물가 상승률", "소비자물가|물가 ?상승률|밥상물가"),
 ("corecpi", lambda: pct(12)(ecos("901Y010", "M", "DB")), "M", "근원물가 소비자물가", "근원|소비자물가"),
 ("ppi",     lambda: pct(12)(ecos("404Y014", "M", "*AA")), "M", "생산자물가 한국은행", "생산자물가"),
 ("baserate",lambda: ecos("722Y001", "D", "0101000"), "D", "한국은행 기준금리", "기준금리|금통위|한은"),
 ("ktb3",    lambda: ecos("817Y002", "D", "010200000"), "D", "국고채 3년물 금리", "국고채|3년물"),
 ("ktb10",   lambda: ecos("817Y002", "D", "010210000"), "D", "국고채 10년물 금리", "국고채|10년물"),
 ("usdkrw",  lambda: ecos("731Y001", "D", "0000001"), "D", "원달러 환율", "환율|달러-원"),
 ("iip",     lambda: pct(1)(ecos("901Y033", "M", "A00", "2")), "M", "산업활동동향 산업생산", "산업활동|산업생산|트리플|생산·|생산.*소비"),
 ("retail",  lambda: pct(1)(ecos("901Y100", "M", "G0", "T3")), "M", "소매판매 산업활동동향", "소매판매|산업활동|산업생산|트리플|생산·|생산.*소비"),
 ("facility",lambda: pct(1)(ecos("901Y066", "M", "I15B")), "M", "설비투자 산업활동동향", "설비투자|산업활동|산업생산|트리플|생산·|생산.*소비"),
 ("leading", lambda: ecos("901Y067", "M", "I16E"), "M", "선행지수 순환변동치", "선행지수|산업활동|산업생산|트리플|생산·|생산.*소비"),
 ("exports", lambda: pct(12)(ecos("901Y118", "M", "T002")), "M", "수출 증가 억달러", "수출.*(달러|역대|최대|증가|감소|급증|%)"),
 ("trade",   trade_balance, "M", "무역수지", "무역수지|무역흑자|무역적자|수출"),
 ("current", lambda: scale(100)(ecos("301Y013", "M", "000000")), "M", "경상수지", "경상수지|경상흑자|경상적자"),
 ("housing", lambda: kosis("116", "DT_MLTM_5386", "13103766971T1",
                              "13102766971A.0001", "13102766971B.0001", "13102766971C.0001"), "M", "주택 착공", "착공|인허가|주택.*공급"),
 ("credit",  lambda: scale(1000)(ecos("151Y001", "Q", "1000000")), "Q", "가계부채 가계신용", "가계"),
 ("ccsi",    lambda: ecos("511Y002", "M", "FME", "99988"), "M", "소비자심리지수", "소비자?심리"),
 ("cbsi",    lambda: ecos("512Y013", "M", "99988", "AX"), "M", "기업 체감경기 기업심리지수", "기업.?심리|체감경기|기업.?경기|CBSI|BSI"),
 ("kospi",   lambda: ecos("802Y001", "D", "0001000"), "D", "코스피 마감", "코스피"),
 ("kosdaq",  lambda: ecos("802Y001", "D", "0089000"), "D", "코스닥 마감", "코스닥"),
]

# 뉴스는 아래 여섯 매체의 본지 기사만 쓴다 (자회사·외국어판 제외)
PRESS = {"연합뉴스": "www.yna.co.kr", "연합인포맥스": "news.einfomax.co.kr", "한겨레": "www.hani.co.kr",
         "조선일보": "www.chosun.com", "한국경제": "www.hankyung.com", "머니투데이": "www.mt.co.kr"}
SITES = "(" + " OR ".join("site:" + h.split(".", 1)[1] for h in PRESS.values()) + ")"
SKIP = re.compile(r"그래픽|포토|PRNewswire|부고|인사\]|표\]")
FOREIGN = re.compile(r"[美中日獨英北]|미국|중국|일본|독일|영국|유로존|대만|인도|베트남|북한|연준|뉴욕|미시간")

def news(query, must):
    """제목이 지표와 관련된 최근 기사 3건. 외국 지표 기사는 빼고, 모자라면 기간을 90일로 넓힌다."""
    found = {}
    for days in (30, 90):
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": f"{query} {SITES} when:{days}d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
        for it in ET.fromstring(http(url)).iter("item"):
            src, link = it.find("source"), it.findtext("link", "")
            name = (src.text or "").strip() if src is not None else ""
            host = urllib.parse.urlparse(src.get("url", "")).hostname if src is not None else ""
            title = it.findtext("title", "").removesuffix(" - " + name).strip()
            if PRESS.get(name) != host or not link.startswith("https://"):
                continue
            if not re.search(must, title) or SKIP.search(title) or FOREIGN.search(title) or title in found:
                continue
            try:
                date = parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST).date().isoformat()
            except (TypeError, ValueError):
                continue
            found[title] = {"title": f"{title} - {name}", "url": link, "date": date, "src": name}
        if len(found) >= 3:
            break
    return sorted(list(found.values())[:10], key=lambda n: n["date"], reverse=True)[:3]

def main():
    if not ECOS_KEY:
        sys.exit("환경변수 ECOS_API_KEY 가 없습니다.")
    try:
        with open(OUT, encoding="utf-8") as f:
            prev = json.load(f)
    except (OSError, ValueError):
        prev = {}
    old = prev.get("metrics", {})
    metrics, errors, ok = {}, [], 0
    for sid, fetch, freq, query, must in SERIES:
        try:
            pts = fetch()
            if not pts:
                raise RuntimeError("빈 결과")
            metrics[sid] = {"freq": freq, "points": pts, "fetched": TODAY.isoformat()}
            ok += 1
        except Exception as e:
            errors.append(f"{sid}: {e}")
            if sid in old:                       # 실패하면 직전 값 유지, 7일 넘게 못 받으면 경고 표시
                got = old[sid].get("fetched") or prev["updated"][:10]
                late = (TODAY - dt.date.fromisoformat(got)).days > 7
                metrics[sid] = {**old[sid], "fetched": got, "stale": late}
        if sid in metrics:
            try:
                metrics[sid]["news"] = news(query, must)
            except Exception:
                metrics[sid]["news"] = [n for n in old.get(sid, {}).get("news", []) if n.get("src") in PRESS]
        print(sid, "FAIL" if errors and errors[-1].startswith(sid + ":") else "OK", flush=True)
    for e in errors:
        print("  !", e)
    if not ok:
        sys.exit("모든 지표 수집 실패 — data.json 을 바꾸지 않습니다.")
    text = json.dumps({"updated": dt.datetime.now(KST).isoformat(timespec="minutes"),
                       "errors": errors, "metrics": metrics}, ensure_ascii=False, separators=(",", ":"))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    # 더블클릭으로 열 수 있도록 데이터를 넣은 단일 HTML도 만든다
    here, slot = os.path.dirname(OUT), '<script type="application/json" id="embedded">'
    with open(os.path.join(here, "index.html"), encoding="utf-8") as f:
        page = f.read()
    with open(os.path.join(here, "korea-dashboard.html"), "w", encoding="utf-8") as f:
        f.write(page.replace(slot, slot + text.replace("<", "\\u003c"), 1).replace("● 평일 매일 자동 갱신", "● 저장된 자료"))
    print(f"{ok}/{len(SERIES)} 지표 저장")

if __name__ == "__main__":
    main()
