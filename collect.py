"""나라장터 설계공모 공고를 모아 data.json으로 저장합니다."""
import json, os, re, sys, time, datetime as dt, urllib.parse, urllib.request
from html.parser import HTMLParser

KEY = urllib.parse.unquote(os.environ.get("G2B_KEY", "").strip())
BASES = ["https://apis.data.go.kr/1230000/ad/BidPublicInfoService02",
         "http://apis.data.go.kr/1230000/ad/BidPublicInfoService02"]
OP = "getBidPblancListInfoServcPPSSrch02"
KEYWORDS = ["설계공모", "설계 공모", "현상설계", "설계경기", "현상공모", "제안공모"]
EXCLUDE = ["운영 위탁", "운영위탁", "위탁 운영", "위탁운영", "심사위원", "인력풀", "컨설팅", "감리", "대행"]
KIRA = "https://www.kira.or.kr/jsp/main/03/01_01.jsp"   # 대한건축사협회 현상설계 공고 게시판
UA = {"User-Agent": "Mozilla/5.0 (compatible; personal-design-competition-list)"}
LOOKBACK = int(os.environ.get("LOOKBACK_DAYS", "45"))   # 며칠 전 공고까지 볼지
WINDOW = int(os.environ.get("WINDOW_DAYS", "7"))        # 한 번에 조회할 기간
KEEP_DONE_DAYS = 365                                     # 마감 후 며칠까지 남길지(지난 공모 보관)
SEP = "・"

REGIONS = [("서울", "서울"), ("부산", "부산"), ("대구", "대구"), ("인천", "인천"), ("광주", "광주"),
           ("대전", "대전"), ("울산", "울산"), ("세종", "세종"), ("경기", "경기"), ("강원", "강원"),
           ("충청북도", "충북"), ("충북", "충북"), ("충청남도", "충남"), ("충남", "충남"),
           ("전라북도", "전북"), ("전북", "전북"), ("전라남도", "전남"), ("전남", "전남"),
           ("경상북도", "경북"), ("경북", "경북"), ("경상남도", "경남"), ("경남", "경남"), ("제주", "제주"),
           ("강릉", "강원"), ("속초", "강원"), ("춘천", "강원"), ("원주", "강원"), ("천안", "충남"), ("아산", "충남"), ("당진", "충남"),
           ("서산", "충남"), ("청주", "충북"), ("충주", "충북"), ("전주", "전북"), ("군산", "전북"), ("익산", "전북"), ("목포", "전남"),
           ("여수", "전남"), ("순천", "전남"), ("포항", "경북"), ("경주", "경북"), ("안동", "경북"), ("구미", "경북"), ("창원", "경남"),
           ("진주", "경남"), ("김해", "경남"), ("양산", "경남"), ("수원", "경기"), ("성남", "경기"), ("화성", "경기"), ("용인", "경기"),
           ("고양", "경기"), ("파주", "경기"), ("울주", "울산")]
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
    if "취소" in (it.get("ntceKindNm") or "") or any(w in (it.get("bidNtceNm") or "") for w in EXCLUDE):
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


class RowParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows = []; self.cells = None; self.cur = None; self.href = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr": self.cells, self.href = [], None
        elif tag in ("td", "th") and self.cells is not None: self.cur = []
        elif tag == "a" and self.cells is not None and self.href is None: self.href = dict(attrs).get("href")
    def handle_data(self, data):
        if self.cur is not None: self.cur.append(data)
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cur is not None:
            self.cells.append(" ".join("".join(self.cur).split())); self.cur = None
        elif tag == "tr" and self.cells:
            self.rows.append((self.cells, self.href)); self.cells = None


def collect_kira(now, today):
    out, seen = [], set()
    for bid_type in ("BID_TYPE01", "BID_TYPE02"):
        for page in range(0, 15):
            url = f"{KIRA}?bidType={bid_type}&page={page}"
            try:
                req = urllib.request.Request(url, headers=UA)
                html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
            except Exception as e:
                print(f"[협회] {bid_type} {page}쪽을 못 불러왔어요: {e}"); break
            p = RowParser(); p.feed(html)
            found, stop = 0, False
            for cells, href in p.rows:
                if len(cells) < 5 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[3]) or not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", cells[4]):
                    continue
                found += 1
                org, name, due, posted = cells[1], cells[2], cells[3], cells[4].replace(".", "-")
                if (today - dt.date.fromisoformat(posted)).days > LOOKBACK + 45:
                    stop = True; continue
                if (bid_type == "BID_TYPE02" and "공모" not in name) or any(w in name for w in EXCLUDE):
                    continue
                if cells[0] in seen:
                    continue
                seen.add(cells[0])
                d = dt.date.fromisoformat(due)
                if d < today - dt.timedelta(days=KEEP_DONE_DAYS):
                    continue
                link = urllib.parse.urljoin(KIRA, href) if href and not href.startswith(("javascript", "#")) else f"{KIRA}?bidType={bid_type}"
                out.append({"name": name, "org": org, "region": region_of(org, name), "category": category_of(name),
                            "status": "작품접수중" if d >= today else "완료", "due": due, "posted": posted, "fee": None,
                            "area": None, "desc": f"{org} · 대한건축사협회 공고게시판 {posted} 등록", "url": link})
            print(f"[협회] {bid_type} {page}쪽: 표 줄 {found}개")
            if not found or stop:
                break
            time.sleep(1)
    return out


def collect_g2b(now, today):
    best = {}
    for kw in KEYWORDS:
        for it in fetch_all(kw, today):
            n = normalize(it, now)
            if n and (n["id"] not in best or n["ord"] >= best[n["id"]]["ord"]):
                best[n["id"]] = n
    rows = list(best.values())
    for r in rows:
        r.pop("id"); r.pop("ord")
    return rows


def load_old(today):
    """이전에 저장한 data.json을 읽어서 계속 쌓아 둡니다(마감 후 KEEP_DONE_DAYS일까지)."""
    try:
        with open("data.json", encoding="utf-8") as f:
            old = json.load(f)
    except Exception:
        return []
    keep = []
    for r in old:
        try:
            d = dt.date.fromisoformat(r["due"])
        except Exception:
            continue
        if (today - d).days > KEEP_DONE_DAYS:
            continue
        if d < today and r.get("status") in ("예정", "작품접수중", "참가등록중"):
            r["status"] = "완료"
        keep.append(r)
    return keep


def main():
    if not KEY:
        sys.exit("G2B_KEY가 비어 있어요. GitHub Secrets에 인증키를 저장했는지 확인하세요.")
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).replace(tzinfo=None)
    today = now.date()
    g2b = collect_g2b(now, today)
    print(f"[나라장터] {len(g2b)}건")
    try:
        kira = collect_kira(now, today)
    except Exception as e:
        print(f"[협회] 건너뜀: {e}"); kira = []
    print(f"[협회] {len(kira)}건")
    merged = {}
    old = load_old(today)
    print(f"[기존] {len(old)}건 이어받음")
    for r in kira + g2b + old:                # 새로 읽은 것을 우선, 이름이 같으면 중복 제거
        merged.setdefault(re.sub(r"[\W_]", "", r["name"])[:30], r)
    rows = sorted(merged.values(), key=lambda r: r["due"])
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"합계 {len(rows)}건 저장")


if __name__ == "__main__":
    main()
