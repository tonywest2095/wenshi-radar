"""⑤ 股指期货贴水 & 移仓

贴水年化 = (指数 − 期货) / 指数 × 365 / 剩余天数。用期货替代 ETF 持有指数，到期收敛就能吃到这部分。
和常见贴水表的区别：
  · 分红季提示：5~8 月到期的 IH/IF 合约，贴水大头是成分股分红（ETF 持有人本来就能拿到），不是白捡；
    在 config.DIVIDEND_POINTS 填入预期分红点数，就会显示"扣分红后的真实贴水"；
  · 移仓助手：相邻合约之间的"远月额外年化"，告诉你换到更远的月份值不值。
"""
from __future__ import annotations

from datetime import date, timedelta

from . import config as C
from . import net


def third_friday(y: int, m: int) -> date:
    d = date(y, m, 15)
    return d + timedelta(days=(4 - d.weekday()) % 7)


def _add_month(y, m, k):
    m2 = m + k
    return y + (m2 - 1) // 12, (m2 - 1) % 12 + 1


def spans_dividend_season(start: date, end: date) -> bool:
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        if C.DIVIDEND_SEASON[0] <= m <= C.DIVIDEND_SEASON[1]:
            return True
        y, m = _add_month(y, m, 1)
    return False


def contract_months(today: date) -> list[tuple[str, date]]:
    """中金所股指期货：当月、下月、随后两个季月。到期日=第三个周五（遇节假日顺延，此处不处理）。"""
    y, m = today.year, today.month
    if today > third_friday(y, m):
        y, m = _add_month(y, m, 1)
    months = [(y, m), _add_month(y, m, 1)]
    yy, mm = months[-1]
    while len(months) < 4:
        yy, mm = _add_month(yy, mm, 1)
        if mm in (3, 6, 9, 12):
            months.append((yy, mm))
    return [(f"{yy % 100:02d}{mm:02d}", third_friday(yy, mm)) for yy, mm in months]


def fetch(today: date):
    months = contract_months(today)
    codes = [f["code"] + ym for f in C.FUTURES for ym, _ in months]
    quotes = net.sina_ff(codes)
    spots = {str(r["f12"]): net.num(r.get("f2")) for r in
             net.quotes_tencent_first([f["index_secid"] for f in C.FUTURES])}
    return months, quotes, spots


def build(months, quotes, spots, today: date) -> dict:
    products = []
    for f in C.FUTURES:
        spot = spots.get(f["index_secid"].split(".")[1])
        rows = []
        for ym, exp in months:
            code = f["code"] + ym
            q = quotes.get(code) or {}
            fp = q.get("price")
            if not spot or not fp:
                continue
            days = max((exp - today).days, 1)
            disc = (spot - fp) / spot
            row = dict(code=code, expiry=exp.isoformat(), days=days, price=fp, basis=fp - spot,
                       disc=disc, annual=disc * 365 / days, oi=q.get("oi"), lot_value=fp * f["mult"],
                       # 月化贴水点数：平均每 30 天能吃到多少点（滚期货的人更习惯看点数）
                       monthly_pts=(spot - fp) / days * 30,
                       status="升水" if fp > spot else "贴水")
            if fp > spot:
                row["status_note"] = "期货高于指数，持有它相当于倒贴；考虑换到下一个贴水合约"
            if f["code"] in ("IH", "IF") and spans_dividend_season(today, exp):
                row["div_note"] = "持有期跨分红季：贴水里有一部分是预期分红"
            if code in C.DIVIDEND_POINTS:
                adj = (spot - fp - C.DIVIDEND_POINTS[code]) / spot
                row["annual_ex_div"] = adj * 365 / days
            rows.append(row)
        for a, b in zip(rows, rows[1:]):
            gap = b["days"] - a["days"]
            if gap > 0:
                b["roll_points"] = a["price"] - b["price"]
                b["roll_annual"] = (a["price"] - b["price"]) / spot * 365 / gap
        usable = [r for r in rows if r["days"] >= 14]   # 太近的合约年化会被放大，不参与"最佳"
        best = max(usable, key=lambda r: r.get("annual_ex_div", r["annual"]), default=None)
        products.append(dict(code=f["code"], name=f["name"], spot=spot, mult=f["mult"], rows=rows,
                             best=best["code"] if best else None))
    return dict(products=products)
