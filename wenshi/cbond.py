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


def fetch_quotes() -> list[dict]:
    rows = net.em_clist("b:MK0354", CB_FIELDS, fid="f243")
    out = []
    for r in rows:
        price = net.num(r.get("f2"))
        if not price or price < C.CB_MIN_PRICE:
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


def fetch_info() -> dict[str, dict]:
    """评级、发行规模、到期日（东财数据中心）。拿不到就返回空，不影响主表。"""
    out = {}
    try:
        page, pages = 1, 1
        while page <= pages and page <= 10:
            r = net.get("https://datacenter-web.eastmoney.com/api/data/v1/get", params=dict(
                sortColumns="PUBLIC_START_DATE", sortTypes=-1, pageSize=500, pageNumber=page,
                reportName="RPT_BOND_CB_LIST", columns="ALL", source="WEB", client="WEB"))
            res = r.json().get("result") or {}
            pages = int(res.get("pages") or 1)
            for d in res.get("data") or []:
                code = str(d.get("SECURITY_CODE") or "")
                if code:
                    out[code] = dict(rating=d.get("RATING"), scale=net.num(d.get("ACTUAL_ISSUE_SCALE")),
                                     expire=(d.get("EXPIRE_DATE") or "")[:10] or None)
            page += 1
    except Exception as e:  # noqa: BLE001
        print(f"[warn] 转债评级/到期日取不到：{e}")
    return out


def need_history(b: dict) -> bool:
    if not b["stock_price"] or not b["conv_price"]:
        return False
    ratio = b["stock_price"] / b["conv_price"]
    return ratio <= C.CB_CHECK_HIST_RATIO[0] or ratio >= C.CB_CHECK_HIST_RATIO[1]


def fetch_histories(bonds: list[dict]) -> dict[str, list[float]]:
    cand = [b["stock_code"] for b in bonds if need_history(b) and b["stock_code"]][: C.CB_MAX_HIST]

    def one(code):
        try:
            return code, [c for _, c in net.em_kline(code, 35)]
        except net.DataError:
            return code, None

    with ThreadPoolExecutor(C.WORKERS) as ex:
        return {c: h for c, h in ex.map(one, cand) if h}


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
    b = dict(b, **(info or {}))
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
