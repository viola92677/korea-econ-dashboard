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

def http(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:
            if i == tries - 1:
                # 로그에 API 키가 남지 않도록 URL은 출력하지 않는다
                raise RuntimeError(f"요청 실패: {type(e).__name__}") from None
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
def kosis(org, tbl, match):
    """match(labels) 가 참인 행만 사용. 분류 차원 수는 표마다 달라 1~4를 차례로 시도."""
    pts, levels = {}, None
    for y in range(max(START_YEAR, 2011), TODAY.year + 1, 2):   # 4만 셀 제한 때문에 2년씩
        last = None
        for n in ([levels] if levels else [1, 2, 3, 4]):
            q = {"method": "getList", "apiKey": KOSIS_KEY, "orgId": org, "tblId": tbl, "itmId": "ALL",
                 "format": "json", "jsonVD": "Y", "prdSe": "M",
                 "startPrdDe": f"{y}01", "endPrdDe": f"{y + 1}12"}
            q.update({f"objL{i}": "ALL" for i in range(1, n + 1)})
            d = json.loads(http("https://kosis.kr/openapi/Param/statisticsParameterData.do?" + urllib.parse.urlencode(q)))
            if isinstance(d, list):
                levels = n
                break
            last = d
        else:
            if last and str(last.get("err")) == "30":   # 해당 기간 자료 없음
                continue
            raise RuntimeError(f"KOSIS {tbl}: {last.get('err')} {last.get('errMsg')}")
        for r in d:
            labels = [re.sub(r"\s", "", str(r.get(k, ""))) for k in ("C1_NM", "C2_NM", "C3_NM", "C4_NM", "ITM_NM")]
            if not match(labels):
                continue
            try:
                v = float(str(r["DT"]).replace(",", ""))
            except ValueError:
                continue
            k = iso(r["PRD_DE"])
            if k in pts and pts[k] != v:
                raise RuntimeError(f"KOSIS {tbl}: 같은 시점에 값이 둘 이상 — 필터 확인 필요")
            pts[k] = v
    if not pts:
        raise RuntimeError(f"KOSIS {tbl}: 조건에 맞는 자료 없음")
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

# id, 수집 함수, 주기, 뉴스 검색어
SERIES = [
 ("gdp",     lambda: ecos("200Y102", "Q", "10111"), "Q", "한국 GDP 성장률"),
 ("unemp",   lambda: ecos("901Y027", "M", "I61BC", "I28B"), "M", "실업률 고용동향"),
 ("youth",   lambda: kosis("101", "DT_1DA7102S", lambda l: "계" in l and "15-29세" in l), "M", "청년실업률"),
 ("jobs",    lambda: diff(12)(ecos("901Y027", "M", "I61BA", "I28A")), "M", "취업자 증가 고용동향"),
 ("cpi",     lambda: pct(12)(ecos("901Y009", "M", "0")), "M", "소비자물가"),
 ("corecpi", lambda: pct(12)(ecos("901Y010", "M", "DB")), "M", "근원물가"),
 ("ppi",     lambda: pct(12)(ecos("404Y014", "M", "*AA")), "M", "생산자물가"),
 ("baserate",lambda: ecos("722Y001", "D", "0101000"), "D", "한국은행 기준금리"),
 ("ktb3",    lambda: ecos("817Y002", "D", "010200000"), "D", "국고채 3년 금리"),
 ("ktb10",   lambda: ecos("817Y002", "D", "010210000"), "D", "국고채 10년 금리"),
 ("usdkrw",  lambda: ecos("731Y001", "D", "0000001"), "D", "원달러 환율"),
 ("iip",     lambda: pct(1)(ecos("901Y033", "M", "A00", "2")), "M", "산업활동동향 산업생산"),
 ("retail",  lambda: pct(1)(ecos("901Y100", "M", "G0", "T3")), "M", "소매판매 산업활동동향"),
 ("facility",lambda: pct(1)(ecos("901Y066", "M", "I15B")), "M", "설비투자 산업활동동향"),
 ("leading", lambda: ecos("901Y067", "M", "I16E"), "M", "경기선행지수"),
 ("exports", lambda: pct(12)(ecos("901Y118", "M", "T002")), "M", "수출 동향"),
 ("trade",   trade_balance, "M", "무역수지"),
 ("current", lambda: scale(100)(ecos("301Y013", "M", "000000")), "M", "경상수지"),
 ("housing", lambda: kosis("116", "DT_MLTM_5386", lambda l: l.count("총계") >= 1 and "전국" in l), "M", "주택 착공"),
 ("credit",  lambda: scale(1000)(ecos("151Y001", "Q", "1000000")), "Q", "가계신용 가계부채"),
 ("ccsi",    lambda: ecos("511Y002", "M", "FME", "99988"), "M", "소비자심리지수"),
 ("cbsi",    lambda: ecos("512Y013", "M", "99988", "AX"), "M", "기업심리지수"),
 ("kospi",   lambda: ecos("802Y001", "D", "0001000"), "D", "코스피 마감"),
 ("kosdaq",  lambda: ecos("802Y001", "D", "0089000"), "D", "코스닥 마감"),
]

def news(query):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query + " when:30d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    out = []
    for it in ET.fromstring(http(url)).iter("item"):
        link = it.findtext("link", "")
        if not link.startswith("https://"):
            continue
        try:
            date = parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST).date().isoformat()
        except Exception:
            date = ""
        out.append({"title": it.findtext("title", ""), "url": link, "date": date})
    return sorted(out[:10], key=lambda n: n["date"], reverse=True)[:3]

def main():
    if not ECOS_KEY:
        sys.exit("환경변수 ECOS_API_KEY 가 없습니다.")
    try:
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f).get("metrics", {})
    except (OSError, ValueError):
        old = {}
    metrics, errors, ok = {}, [], 0
    for sid, fetch, freq, query in SERIES:
        try:
            pts = fetch()
            if not pts:
                raise RuntimeError("빈 결과")
            metrics[sid] = {"freq": freq, "points": pts}
            ok += 1
        except Exception as e:
            errors.append(f"{sid}: {e}")
            if sid in old:                       # 실패하면 직전 값 유지
                metrics[sid] = {**old[sid], "stale": True}
        if sid in metrics:
            try:
                metrics[sid]["news"] = news(query)
            except Exception:
                metrics[sid]["news"] = old.get(sid, {}).get("news", [])
        print(sid, "OK" if sid in metrics and not metrics[sid].get("stale") else "FAIL", flush=True)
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
