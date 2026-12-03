"""나라장터 설계공모 공고를 모아 data.json으로 저장합니다."""
import json, os, sys, time, datetime as dt, urllib.parse, urllib.request

KEY = urllib.parse.unquote(os.environ.get("G2B_KEY", "").strip())
BASES = ["https://apis.data.go.kr/1230000/ad/BidPublicInfoService02",
         "http://apis.data.go.kr/1230000/ad/BidPublicInfoService02"]
OP = "getBidPblancListInfoServcPPSSrch02"
KEYWORDS = ["설계공모", "현상설계", "건축설계"]
LOOKBACK = int(os.environ.get("LOOKBACK_DAYS", "45"))   # 며칠 전 공고까지 볼지
WINDOW = int(os.environ.get("WINDOW_DAYS", "7"))        # 한 번에 조회할 기간
KEEP_DONE_DAYS = 14                                      # 마감 후 며칠까지 남길지
SEP = "・"

REGIONS = [("서울", "서울"), ("부산", "부산"), ("대구", "대구"), ("인천", "인천"), ("광주", "광주"),
           ("대전", "대전"), ("울산", "울산"), ("세종", "세종"), ("경기", "경기"), ("강원", "강원"),
           ("충청북도", "충북"), ("충북", "충북"), ("충청남도", "충남"), ("충남", "충남"),
           ("전라북도", "전북"), ("전북", "전북"), ("전라남도", "전남"), ("전남", "전남"),
           ("경상북도", "경북"), ("경북", "경북"), ("경상남도", "경남"), ("경남", "경남"), ("제주", "제주")]
CATS = [("문화", ["도서관", "문화", "박물관", "미술관", "공연", "전시", "예술"]),
        ("교육" + SEP + "연구", ["학교", "교육", "연구", "대학", "캠퍼스"]),
        ("체육", ["체육", "수영", "경기장", "운동장"]),
        ("주거", ["주택", "주거", "아파트", "임대", "기숙사"]),
        ("의료" + SEP + "복지", ["보건", "의료", "병원", "복지", "요양", "어린이집", "경로"]),
        ("안전", ["소방", "안전", "경찰", "119"]),
        ("행정" + SEP + "업무", ["청사", "사옥", "행정", "업무"]),
        ("관광" + SEP + "상업", ["관광", "상가", "시장", "호텔", "상업"]),
        ("도시" + SEP + "교통", ["광장", "역사", "도로", "공원", "교통", "정류장", "터미널"])]


class RangeError(Exception):
    pass


def call(params):
    q = urllib.parse.urlencode(params)
    last = None
    for base in list(BASES):
        for _ in range(2):
            try:
                with urllib.request.urlopen(f"{base}/{OP}?{q}", timeout=30) as r:
                    data = json.loads(r.read().decode("utf-8"))
                BASES.remove(base); BASES.insert(0, base)   # 되는 주소를 먼저 쓰기
                return data
            except Exception as e:
                last = e; time.sleep(2)
    raise RuntimeError(f"API에 연결하지 못했어요: {last}")


def header_of(d):
    if "response" in d:
        return d["response"].get("header", {})
    for v in d.values():
        if isinstance(v, dict) and "header" in v:
            return v["header"]
    return {}


def fetch_window(kw, a, b):
    out, page = [], 1
    while True:
        d = call({"serviceKey": KEY, "pageNo": page, "numOfRows": 100, "inqryDiv": 1,
                  "inqryBgnDt": a.strftime("%Y%m%d0000"), "inqryEndDt": b.strftime("%Y%m%d2359"),
                  "bidNtceNm": kw, "type": "json"})
        h = header_of(d); code = str(h.get("resultCode", ""))
        if code == "07":
            raise RangeError(h.get("resultMsg"))
        if code != "00":
            raise RuntimeError(f"API 오류 {code}: {h.get('resultMsg')}")
        body = d["response"].get("body", {})
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item", [])
        if isinstance(items, dict):
            items = [items]
        out += items
        if len(out) >= int(body.get("totalCount", 0) or 0) or not items:
            return out
        page += 1


def fetch_all(kw, today):
    out, start = [], today - dt.timedelta(days=LOOKBACK)
    while start <= today:
        end = min(start + dt.timedelta(days=WINDOW - 1), today)
        try:
            out += fetch_window(kw, start, end)
        except RangeError:                      # 기간이 너무 길면 하루씩 쪼개기
            d = start
            while d <= end:
                out += fetch_window(kw, d, d); d += dt.timedelta(days=1)
        start = end + dt.timedelta(days=1)
    return out


def pdt(s):
    try:
        return dt.datetime.strptime((s or "")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def region_of(org, name):
    for text in (org or "", name or ""):
        for key, short in REGIONS:
            if key in text:
                return short
    return "기타"


def category_of(name):
    for cat, words in CATS:
        if any(w in name for w in words):
            return cat
    return "기타"


def normalize(it, now):
    if "취소" in (it.get("ntceKindNm") or ""):
        return None
    close = pdt(it.get("bidClseDt"))
    if not close:
        return None
    begin = pdt(it.get("bidBeginDt")) or pdt(it.get("bidNtceDt"))
    if now < begin if begin else False:
        status = "예정"
    elif now <= close:
        status = "작품접수중"
    else:
        status = "완료"
    if status == "완료" and (now - close).days > KEEP_DONE_DAYS:
        return None
    name = (it.get("bidNtceNm") or "").strip()
    org = (it.get("dminsttNm") or it.get("ntceInsttNm") or "").strip()
    fee = None
    for k in ("presmptPrce", "asignBdgtAmt", "bdgtAmt"):
        try:
            v = float(it.get(k) or 0)
            if v:
                fee = round(v / 1e8, 1); break
        except ValueError:
            pass
    posted = (it.get("bidNtceDt") or "")[:10]
    return {"id": f'{it.get("bidNtceNo")}', "ord": int(it.get("bidNtceOrd") or 0), "name": name, "org": org,
            "region": region_of(org, name), "category": category_of(name), "status": status,
            "due": close.strftime("%Y-%m-%d"), "posted": posted, "fee": fee, "area": None,
            "desc": f"{org} 공고번호 {it.get('bidNtceNo')}-{it.get('bidNtceOrd')}",
            "url": it.get("bidNtceDtlUrl") or ""}


def main():
    if not KEY:
        sys.exit("G2B_KEY가 비어 있어요. GitHub Secrets에 인증키를 저장했는지 확인하세요.")
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).replace(tzinfo=None)
    today = now.date()
    best = {}
    for kw in KEYWORDS:
        for it in fetch_all(kw, today):
            n = normalize(it, now)
            if n and (n["id"] not in best or n["ord"] >= best[n["id"]]["ord"]):
                best[n["id"]] = n
    rows = sorted(best.values(), key=lambda r: r["due"])
    for r in rows:
        r.pop("id"); r.pop("ord")
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"{len(rows)}건 저장")


if __name__ == "__main__":
    main()
