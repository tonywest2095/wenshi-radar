"""② 油气 QDII 代理估值

原油/油气 LOF 的净值晚 1~2 天公布，份额 T+3 才到账，盘中估值不准是这类套利最大的坑。
方法（全部公开透明，可在 config.OIL_FUNDS 调整）：
  收盘估值 = 最新净值 × (1 + 代理篮子自净值日以来的美元涨跌) × (1 + 美元兑人民币变化)
  盘中修正 = 收盘估值 × (1 + 原油期货自美股收盘以来的涨跌)   ← 仅原油期货类基金
每天记录"收盘估值"，净值公布后结算误差，页面同时展示该基金的历史误差，让你知道估值可信度。
"""
from __future__ import annotations

from . import config as C
from . import net

FUT_FOR = {"USO": "CL=F", "BNO": "BZ=F"}   # 原油期货 ETF → 对应期货（盘中修正用）


def _on_or_before(series: dict[str, float], day: str):
    ds = [d for d in series if d <= day]
    return series[max(ds)] if ds else None


def estimate(fund: dict, nav: float, nav_date: str, closes: dict[str, dict]) -> dict | None:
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
    est_close = nav * (1 + ret) * (1 + fx_ret)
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
                est_live=est_close * (1 + live_adj), live_adj=live_adj if fut_w else None)


def tickers() -> list[str]:
    ts = {C.FX_TICKER}
    for f in C.OIL_FUNDS:
        ts |= set(f["basket"])
        ts |= {FUT_FOR[t] for t in f["basket"] if t in FUT_FOR}
    return sorted(ts)


def fetch_prices() -> dict[str, dict]:
    rows = net.em_ulist([net.secid(f["code"]) for f in C.OIL_FUNDS], "f2,f3,f6,f12,f14")
    return {str(r["f12"]): dict(price=net.num(r.get("f2")), chg=net.num(r.get("f3")),
                               amount=net.num(r.get("f6"))) for r in rows}


def build(prices, status, closes, gz, errs_proxy, errs_gz) -> tuple[dict, dict]:
    """返回 (页面数据, 供 LOF 模块使用的估值 {code: {...}})."""
    items, est_for_lof = [], {}
    for f in C.OIL_FUNDS:
        st, px = status.get(f["code"], {}), prices.get(f["code"], {})
        e = estimate(f, st.get("nav"), st.get("nav_date"), closes)
        price = px.get("price")
        row = dict(code=f["code"], name=f["name"], conf=f["conf"], note=f["note"],
                   basket=" + ".join(f"{t}×{w:.0%}" for t, w in f["basket"].items()),
                   price=price, chg=px.get("chg"), amount=px.get("amount"),
                   nav=st.get("nav"), nav_date=st.get("nav_date"),
                   sub_status=st.get("sub_status"), limit=st.get("limit") if (st.get("limit") or 1e20) < C.LOF_UNLIMITED else None,
                   gz=(gz.get(f["code"]) or {}).get("est"),
                   err_proxy=errs_proxy.get(f["code"]), err_gz=errs_gz.get(f["code"]))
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
