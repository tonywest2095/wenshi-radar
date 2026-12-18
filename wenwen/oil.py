"""② 油气 QDII 代理估值

原油/油气 LOF 的净值晚 1~2 天公布，份额 T+3 才到账，盘中估值不准是这类套利最大的坑。
方法（全部公开透明，可在 config.OIL_FUNDS 调整）：
  收盘估值 = 最新净值 × (1 + 代理篮子自净值日以来的美元涨跌) × (1 + 美元兑人民币变化)
  盘中修正 = 收盘估值 × (1 + 原油期货自美股收盘以来的涨跌)   ← 仅原油期货类基金
每天记录"收盘估值"，净值公布后结算误差，页面同时展示该基金的历史误差，让你知道估值可信度。

仓位校准（每天一次）：
  基金不会 100% 满仓代理资产（要留现金、持仓有差异），所以用过去约 60 个净值日拟合
    净值日涨跌 ≈ 仓位 × 代理篮子人民币日涨跌        （最小二乘、过原点）
  估值改为：最新净值 × (1 + 仓位 × 篮子人民币涨跌)。
  只有校准后的拟合误差明显小于"按 100% 仓位"的误差时才启用，否则退回 100%。
"""
from __future__ import annotations

from . import config as C
from . import net

FUT_FOR = {"USO": "CL=F", "BNO": "BZ=F"}   # 原油期货 ETF → 对应期货（盘中修正用）


def _on_or_before(series: dict[str, float], day: str):
    ds = [d for d in series if d <= day]
    return series[max(ds)] if ds else None


def basket_cny_return(basket: dict, closes: dict, d0: str, d1: str) -> float | None:
    """代理篮子从 d0 到 d1（按"当天或之前最近一个交易日"取价）折成人民币的涨跌。"""
    ret = 0.0
    for t, w in basket.items():
        p0, p1 = _on_or_before(closes.get(t, {}), d0), _on_or_before(closes.get(t, {}), d1)
        if not p0 or not p1:
            return None
        ret += w * (p1 / p0 - 1)
    fx = closes.get(C.FX_TICKER) or {}
    f0, f1 = _on_or_before(fx, d0), _on_or_before(fx, d1)
    fx_ret = f1 / f0 - 1 if f0 and f1 else 0.0
    return (1 + ret) * (1 + fx_ret) - 1


def calibrate(basket: dict, navs: list[tuple[str, float]], closes: dict, min_n: int = 20) -> dict | None:
    """用历史净值拟合仓位。返回 {pos, n, err_fit, err_full, used}；err_* 为日误差的标准差。"""
    xs, ys = [], []
    for (d0, n0), (d1, n1) in zip(navs, navs[1:]):
        x = basket_cny_return(basket, closes, d0, d1)
        if x is None or not n0:
            continue
        y = n1 / n0 - 1
        if abs(y) > 0.25 or abs(x) > 0.25:          # 份额折算、分红等异常日不要
            continue
        xs.append(x)
        ys.append(y)
    if len(xs) < min_n:
        return None
    sxx = sum(x * x for x in xs)
    if sxx <= 0:
        return None
    pos = max(0.5, min(1.1, sum(x * y for x, y in zip(xs, ys)) / sxx))
    rms = lambda k: (sum((y - k * x) ** 2 for x, y in zip(xs, ys)) / len(xs)) ** 0.5  # noqa: E731
    err_fit, err_full = rms(pos), rms(1.0)
    used = err_fit < err_full * 0.95                 # 至少好 5% 才启用
    return dict(pos=round(pos, 4), n=len(xs), err_fit=err_fit, err_full=err_full, used=used)


def estimate(fund: dict, nav: float, nav_date: str, closes: dict[str, dict], pos: float = 1.0) -> dict | None:
    basket = fund["basket"]
    if not nav or not nav_date or any(t not in closes or not closes[t] for t in basket):
        return None
    latest = min(max(closes[t]) for t in basket)       # 篮子里所有代理都有数据的最新交易日
    ret = 0.0
    for t, w in basket.items():
        p0, p1 = _on_or_before(closes[t], nav_date), _on_or_before(closes[t], latest)
        if not p0 or not p1:
            return None
        ret += w * (p1 / p0 - 1)
    fx = closes.get(C.FX_TICKER) or {}
    f0, f1 = _on_or_before(fx, nav_date), _on_or_before(fx, latest)
    fx_ret = f1 / f0 - 1 if f0 and f1 else 0.0
    est_close = nav * (1 + pos * ((1 + ret) * (1 + fx_ret) - 1))
    # 盘中修正：期货在美股收盘后（也就是 A 股交易时段）仍在交易
    live_adj, fut_w = 0.0, 0.0
    for t, w in basket.items():
        fut = closes.get(FUT_FOR.get(t, ""), {})
        if fut and latest in fut:
            last_day = max(fut)
            if last_day > latest:
                live_adj += w * (fut[last_day] / fut[latest] - 1)
                fut_w += w
    return dict(est_close=est_close, target_date=latest, ret_usd=ret, fx_ret=fx_ret,
                est_live=est_close * (1 + pos * live_adj), live_adj=live_adj if fut_w else None, pos=pos)


def tickers() -> list[str]:
    ts = {C.FX_TICKER}
    for f in C.OIL_FUNDS:
        ts |= set(f["basket"])
        ts |= {FUT_FOR[t] for t in f["basket"] if t in FUT_FOR}
    return sorted(ts)


def fetch_prices() -> dict[str, dict]:
    rows = net.quotes_tencent_first([net.secid(f["code"]) for f in C.OIL_FUNDS])
    return {str(r["f12"]): dict(price=net.num(r.get("f2")), chg=net.num(r.get("f3")),
                               amount=net.num(r.get("f6"))) for r in rows}


def build(prices, status, closes, gz, errs_proxy, errs_gz, calib: dict | None = None) -> tuple[dict, dict]:
    """返回 (页面数据, 供 LOF 模块使用的估值 {code: {...}})."""
    items, est_for_lof = [], {}
    for f in C.OIL_FUNDS:
        st, px = status.get(f["code"], {}), prices.get(f["code"], {})
        cal = (calib or {}).get(f["code"])
        pos = cal["pos"] if cal and cal.get("used") else 1.0
        e = estimate(f, st.get("nav"), st.get("nav_date"), closes, pos)
        price = px.get("price")
        row = dict(code=f["code"], name=f["name"], conf=f["conf"], note=f["note"],
                   basket=" + ".join(f"{t}×{w:.0%}" for t, w in f["basket"].items()),
                   price=price, chg=px.get("chg"), amount=px.get("amount"),
                   nav=st.get("nav"), nav_date=st.get("nav_date"),
                   sub_status=st.get("sub_status"), limit=st.get("limit") if (st.get("limit") or 1e20) < C.LOF_UNLIMITED else None,
                   gz=(gz.get(f["code"]) or {}).get("est"),
                   err_proxy=errs_proxy.get(f["code"]), err_gz=errs_gz.get(f["code"]), calib=cal, pos=pos)
        if e:
            row.update(est_close=round(e["est_close"], 4), est_live=round(e["est_live"], 4),
                       target_date=e["target_date"], ret_usd=e["ret_usd"], fx_ret=e["fx_ret"],
                       live_adj=e["live_adj"])
            if price:
                row["premium"] = price / e["est_live"] - 1
            est_for_lof[f["code"]] = dict(est=e["est_live"], est_time=f"美股 {e['target_date']} 收盘+期货修正",
                                          method="proxy", est_close=e["est_close"], target_date=e["target_date"])
        items.append(row)
    return dict(items=items), est_for_lof
