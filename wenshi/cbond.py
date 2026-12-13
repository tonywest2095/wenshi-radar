"""④ 可转债 双低 + 条款雷达

双低值 = 转债价格 + 转股溢价率×100，越低越好（下有债底、上有弹性）。
本工具在双低之外加了三层"排雷/博弈"：
  · 强赎雷达：正股近 30 个交易日有几天 ≥ 强赎触发价（常见条款 15/30），快满足的提示别高位接盘；
  · 下修博弈：正股近 30 日低于转股价 85% 的天数，天数多说明满足下修条件、公司有动力下修；
  · 信用排雷：ST 正股、低评级、临近到期且价格低于到期赎回价的，单独标出。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date

from . import config as C
from . import net

CB_FIELDS = "f2,f3,f6,f12,f14,f26,f227,f229,f230,f232,f234,f235,f236,f237,f238,f239,f240,f241"


def _parse(rows) -> list[dict]:
    out = []
    for r in rows:
        price = net.num(r.get("f2"))
        if not price or price < C.CB_MIN_PRICE or not net.num(r.get("f235")):
            continue
        prem = net.num(r.get("f237"))
        out.append(dict(code=str(r["f12"]), name=r.get("f14"), price=price, chg=net.num(r.get("f3")),
                        amount=net.num(r.get("f6")), stock_code=str(r.get("f232") or ""),
                        stock_name=r.get("f234") or "", stock_price=net.num(r.get("f229")),
                        stock_chg=net.num(r.get("f230")), conv_price=net.num(r.get("f235")),
                        conv_value=net.num(r.get("f236")),
                        premium=prem / 100 if prem is not None else None,
                        bond_value=net.num(r.get("f227")), put_trigger=net.num(r.get("f239")),
                        redeem_trigger=net.num(r.get("f240")), maturity_price=net.num(r.get("f241"))))
    return out


def fetch_quotes(info: dict | None = None) -> list[dict]:
    """优先：数据中心拿到在市转债代码 → ulist 批量取"比价字段"（转股价、溢价率等都是东财实时算好的）。
    再不行：翻页比价表。最后：用数据中心转股价自己算（转股价可能未及时更新，仅兜底）。"""
    act = [c for c, i in (info or {}).items() if i.get("active")]
    if act:
        q = _parse(net.em_ulist_many([net.secid(c) for c in act], CB_FIELDS))
        if len(q) >= len(act) * 0.5:
            return q
        print(f"[warn] ulist 比价字段只拿到 {len(q)}/{len(act)} 只")
    try:
        q = _parse(net.em_clist("b:MK0354", CB_FIELDS, fid="f243"))
        if q:
            return q
    except net.DataError as e:
        print(f"[warn] {e}")
    print("[warn] 改用 数据中心转股价 + 实时行情 自行计算（转股价可能滞后）")
    return quotes_from_info(info or {})


def _pick(d: dict, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", "-"):
            return v
    return None


def fetch_info() -> dict[str, dict]:
    """转债条款与基本信息（东财数据中心）：评级、规模、到期日、转股价、正股、强赎/回售触发价。"""
    out = {}
    today = net.now_bj().date().isoformat()
    try:
        page, pages, shown = 1, 1, False
        while page <= pages and page <= 10:
            r = net.get("https://datacenter-web.eastmoney.com/api/data/v1/get", params=dict(
                sortColumns="PUBLIC_START_DATE", sortTypes=-1, pageSize=500, pageNumber=page,
                reportName="RPT_BOND_CB_LIST", columns="ALL", source="WEB", client="WEB"))
            res = r.json().get("result") or {}
            pages = int(res.get("pages") or 1)
            for d in res.get("data") or []:
                if not shown:
                    print("[info] 数据中心字段：", ",".join(sorted(d))[:900])
                    shown = True
                code = str(d.get("SECURITY_CODE") or "")
                if not code:
                    continue
                delist = (_pick(d, "DELIST_DATE") or "")[:10]
                listed = (_pick(d, "LISTING_DATE") or "")[:10]
                out[code] = dict(
                    rating=d.get("RATING"), scale=net.num(d.get("ACTUAL_ISSUE_SCALE")),
                    expire=(_pick(d, "EXPIRE_DATE") or "")[:10] or None,
                    active=bool(listed) and listed <= today and (not delist or delist > today),
                    name=_pick(d, "SECURITY_NAME_ABBR"), stock_code=str(_pick(d, "CONVERT_STOCK_CODE") or ""),
                    stock_name=_pick(d, "SECURITY_SHORT_NAME", "CORRECODE_NAME_ABBR") or "",
                    conv_price=net.num(_pick(d, "TRANSFER_PRICE", "CONVERT_PRICE")),   # 不用初始转股价：下修/除权后会错
                    put_trigger=net.num(_pick(d, "RESALE_TRIG_PRICE")),
                    redeem_trigger=net.num(_pick(d, "REDEEM_TRIG_PRICE")))
            page += 1
    except Exception as e:  # noqa: BLE001
        print(f"[warn] 转债数据中心取不到：{e}")
    return out


def quotes_from_info(info: dict) -> list[dict]:
    """比价表被限流时：用数据中心的转股价 + ulist 的转债/正股实时价，自己算转股价值和溢价率。"""
    act = {c: i for c, i in info.items() if i.get("active") and i.get("conv_price") and i.get("stock_code")}
    if not act:
        raise net.DataError("转债比价表和数据中心都取不到")
    b = {str(r["f12"]): r for r in net.em_ulist_many([net.secid(c) for c in act], "f2,f3,f6,f12,f14")}
    stocks = sorted({i["stock_code"] for i in act.values()})
    sq = {str(r["f12"]): r for r in net.em_ulist_many([net.secid(c) for c in stocks], "f2,f3,f12,f14")}
    out = []
    for code, i in act.items():
        r, s = b.get(code), sq.get(i["stock_code"])
        price = net.num(r.get("f2")) if r else None
        sp = net.num(s.get("f2")) if s else None
        if not price or price < C.CB_MIN_PRICE or not sp:
            continue
        cv = sp / i["conv_price"] * 100
        out.append(dict(code=code, name=r.get("f14") or i.get("name"), price=price, chg=net.num(r.get("f3")),
                        amount=net.num(r.get("f6")), stock_code=i["stock_code"],
                        stock_name=(s.get("f14") or i.get("stock_name") or ""), stock_price=sp,
                        stock_chg=net.num(s.get("f3")), conv_price=i["conv_price"], conv_value=cv,
                        premium=price / cv - 1, bond_value=None,
                        put_trigger=i.get("put_trigger") or i["conv_price"] * 0.7,
                        redeem_trigger=i.get("redeem_trigger") or i["conv_price"] * 1.3, maturity_price=None))
    print(f"[info] 转债兜底计算 {len(out)} 只")
    return out


def need_history(b: dict) -> bool:
    if not b["stock_price"] or not b["conv_price"]:
        return False
    ratio = b["stock_price"] / b["conv_price"]
    return ratio <= C.CB_CHECK_HIST_RATIO[0] or ratio >= C.CB_CHECK_HIST_RATIO[1]


def fetch_histories(bonds: list[dict], store=None) -> dict[str, list[float]]:
    """正股近 35 日收盘价。日线一天只拉一次（存在 hist/cb_kline.json），盘中各次运行复用。"""
    import json
    today = net.now_bj().date().isoformat()
    cache_p = store.dir / "cb_kline.json" if store else None
    cache = {}
    if cache_p and cache_p.exists():
        try:
            cache = json.loads(cache_p.read_text(encoding="utf-8"))
        except ValueError:
            cache = {}
    if cache.get("date") != today:
        cache = {"date": today, "data": {}}
    cand = [b["stock_code"] for b in bonds if need_history(b) and b["stock_code"]][: C.CB_MAX_HIST]
    todo = [c for c in cand if c not in cache["data"]]

    def one(code):
        for fn in (net.tencent_kline, net.em_kline):
            try:
                h = fn(code, 35)
                if h:
                    return code, [c for _, c in h]
            except Exception:  # noqa: BLE001
                continue
        return code, None

    with ThreadPoolExecutor(3) as ex:
        for c, h in ex.map(one, todo):
            if h:
                cache["data"][c] = h
    if cache_p:
        cache_p.write_text(json.dumps(cache), encoding="utf-8")
    return {c: cache["data"][c] for c in cand if c in cache["data"]}


def clause_counts(closes: list[float], conv_price: float) -> tuple[int, int]:
    """近 30 个交易日：≥130% 转股价的天数（强赎计数），< 85% 转股价的天数（下修计数）。"""
    last = closes[-C.CB_REDEEM_DAYS[1]:]
    up = sum(c >= conv_price * 1.3 for c in last)
    down = sum(c < conv_price * C.CB_REVISE_RATIO for c in last)
    return up, down


def years_left(expire: str | None, today: date) -> float | None:
    if not expire:
        return None
    try:
        return (date.fromisoformat(expire) - today).days / 365
    except ValueError:
        return None


def evaluate(b: dict, info: dict, hist: list[float] | None, today: date) -> dict:
    b = dict(b, **{k: (info or {}).get(k) for k in ("rating", "scale", "expire")})
    b["dl"] = b["price"] + b["premium"] * 100 if b["premium"] is not None else None
    b["years"] = years_left(b.get("expire"), today)
    tags, risk = [], []
    if hist and b["conv_price"]:
        up, down = clause_counts(hist, b["conv_price"])
        b.update(redeem_days=up, revise_days=down)
        if up >= C.CB_REDEEM_DAYS[0] - 5:
            risk.append(f"强赎计数 {up}/{C.CB_REDEEM_DAYS[0]}")
        elif up > 0:
            tags.append(f"强赎计数 {up}/{C.CB_REDEEM_DAYS[0]}")
        if down >= 10:
            tags.append(f"下修条件 {down}/30 天")
    if "ST" in (b["stock_name"] or "").upper():
        risk.append("ST 正股")
    rating = (b.get("rating") or "").strip()
    if rating and not (rating.startswith("AA") or rating == "A+"):
        risk.append(f"评级 {rating}")
    if b["years"] is not None and b["years"] < 1 and b["maturity_price"] and b["price"] < b["maturity_price"] * 0.95:
        risk.append("临近到期且价格远低于到期赎回价")
    if b["put_trigger"] and b["stock_price"] and b["years"] is not None and b["years"] <= 2 \
            and b["stock_price"] <= b["put_trigger"] * 1.05:
        tags.append("接近回售")
    b.update(tags=tags, risk=risk)
    return b


def build(quotes, info, hists, today: date) -> dict:
    items = [evaluate(b, info.get(b["code"], {}), hists.get(b["stock_code"]), today) for b in quotes]
    items = [i for i in items if i["dl"] is not None]
    items.sort(key=lambda i: i["dl"])
    picks = [i for i in items if not i["risk"] and (not C.CB_EXCLUDE_ST or "ST" not in i["stock_name"].upper())
             and (i["years"] is None or i["years"] > 0.5)][: C.CB_TOP_N]
    prices = sorted(i["price"] for i in items)
    prems = sorted(i["premium"] for i in items)
    mid = lambda xs: xs[len(xs) // 2] if xs else None  # noqa: E731
    return dict(items=items, picks=picks,
                stats=dict(count=len(items), median_price=mid(prices), median_premium=mid(prems),
                           redeem_watch=sum(any("强赎" in r for r in i["risk"]) for i in items),
                           revise_watch=sum(any("下修" in t for t in i["tags"]) for i in items)))
