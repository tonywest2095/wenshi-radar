"""⑥ 股指期权：卖沽收益 & 期权隐含贴水

两件事：
  1. 卖出看跌期权（卖沽）的收益表：每个虚值档位的权利金、安全垫、盈亏平衡点，
     以及两种年化口径 —— 现金担保年化（按行权价全额备足现金，相当于"打折挂单买指数"）
     和保证金年化（按中金所公式估算的保证金，杠杆更高、风险也更高）。
  2. 期权隐含贴水：用平价公式 F = K + C − P 从期权价格反推"合成期货"，和真实期货贴水对比。
     两者差得多时，说明用期权合成多头/卖沽替代期货可能更便宜（或更贵）。
"""
from __future__ import annotations

from statistics import median

from . import config as C
from . import net

OPT_MULT = 100   # IO/MO/HO 合约乘数均为每点 100 元


def mid(bid, ask, last):
    if bid and ask and ask >= bid > 0:
        return (bid + ask) / 2
    return last or bid or ask


def implied_forward(rows: list[dict], spot: float) -> float | None:
    near = sorted(rows, key=lambda r: abs(r["strike"] - spot))[:3]
    fs = []
    for r in near:
        c = mid(r["c_bid"], r["c_ask"], r["c_last"])
        p = mid(r["p_bid"], r["p_ask"], r["p_last"])
        if c and p:
            fs.append(r["strike"] + c - p)
    return median(fs) if fs else None


def put_margin_points(premium: float, spot: float, strike: float) -> float:
    """中金所看跌期权卖方保证金（点数）：权利金 + max(标的×系数 − 虚值额, 最低保障系数×行权价×系数)。"""
    otm = max(spot - strike, 0)
    return premium + max(spot * C.OPT_MARGIN_RATE - otm, C.OPT_MIN_GUARANTEE * strike * C.OPT_MARGIN_RATE)


def sell_put_rows(rows: list[dict], spot: float, days: int) -> list[dict]:
    out = []
    lo, hi = C.OPT_OTM_RANGE
    for r in rows:
        k = r["strike"]
        otm = (spot - k) / spot
        if not (lo <= otm <= hi):
            continue
        prem = r["p_bid"] or r["p_last"]
        if not prem or prem <= 0.2:
            continue
        m = put_margin_points(prem, spot, k)
        out.append(dict(strike=k, otm=otm, premium=prem, lot_income=prem * OPT_MULT,
                        breakeven=k - prem, cushion=(spot - (k - prem)) / spot,
                        cash_annual=prem / k * 365 / days, margin_lot=m * OPT_MULT,
                        margin_annual=prem / m * 365 / days, oi=r["p_oi"]))
    return sorted(out, key=lambda x: x["otm"])


def build(product: dict, spot: float, contracts: list[tuple[str, int]], chains: dict[str, list[dict]],
          fut_annual: dict[str, float]) -> dict:
    res = dict(code=product["opt"].upper(), name=product["name"], spot=spot, contracts=[])
    for ym, days in contracts:
        rows = chains.get(ym) or []
        if not rows or not spot:
            continue
        f_syn = implied_forward(rows, spot)
        item = dict(contract=f"{product['opt'].upper()}{ym}", days=days, puts=sell_put_rows(rows, spot, days))
        if f_syn:
            item.update(f_syn=f_syn, syn_annual=(spot - f_syn) / spot * 365 / days,
                        fut_annual=fut_annual.get(product["code"] + ym))
        res["contracts"].append(item)
    return res


def fetch_chain(opt: str, ym: str) -> list[dict]:
    try:
        return net.sina_option_t(opt, f"{opt}{ym}")
    except Exception as e:  # noqa: BLE001
        print(f"[warn] 期权 {opt}{ym} 取不到：{e}")
        return []
