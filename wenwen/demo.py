"""演示数据：不联网也能生成完整页面，用来调样式和做单测。数字是随机造的，没有任何参考价值。"""
from __future__ import annotations

import random
from datetime import date, timedelta

from . import basis, config as C

R = random.Random(42)


def _days(today: date, n: int) -> list[str]:
    out, d = [], today
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


def lof(today: date):
    names = ["白银LOF", "黄金LOF", "国投资源", "华宝油气", "中证500LOF", "沪深300LOF", "医药LOF", "券商LOF",
             "军工LOF", "有色LOF", "消费LOF", "红利LOF", "银华中证转债", "标普500LOF", "纳指LOF", "恒生LOF",
             "印度LOF", "德国LOF", "日经LOF", "创业板LOF"]
    quotes, status, est = [], {}, {}
    for i, n in enumerate(names):
        code = f"16{1000 + i * 37:04d}"
        qd = any(k in n for k in ("标普", "纳指", "恒生", "印度", "德国", "日经", "油气"))
        nav = round(R.uniform(0.8, 3.0), 4)
        e = nav * (1 + R.uniform(-0.01, 0.01))
        prem = R.choice([R.uniform(-0.01, 0.01)] * 4 + [R.uniform(0.02, 0.12), R.uniform(-0.04, -0.015)])
        quotes.append(dict(code=code, name=n, price=round(e * (1 + prem), 3), chg=R.uniform(-3, 3),
                           amount=R.uniform(60e4, 8e7)))
        status[code] = dict(name=n, type="QDII-指数" if qd else "指数型-股票", nav=nav,
                            nav_date=(today - timedelta(days=2 if qd else 1)).isoformat(),
                            sub_status=R.choice(["开放申购", "开放申购", "限大额"]), red_status="开放赎回",
                            limit=R.choice([1e11, 1e11, 1000, 10000, 100000]), fee=0.0012)
        if not qd or R.random() < 0.5:
            est[code] = dict(est=round(e, 4), est_time=f"{today} 14:58", nav=nav, nav_date=status[code]["nav_date"])
    return quotes, status, est


def oil(today: date):
    days = _days(today - timedelta(days=1), 60)
    closes = {}
    for t, p in dict(XOP=130, IEO=95, IXC=40, USO=75, BNO=28, **{"CNY=X": 7.1, "CL=F": 70, "BZ=F": 74}).items():
        series, v = {}, p
        for d in days:
            v *= 1 + R.uniform(-0.02, 0.02) * (0.05 if t == "CNY=X" else 1)
            series[d] = round(v, 4)
        if t.endswith("=F"):
            series[today.isoformat()] = round(v * (1 + R.uniform(-0.015, 0.015)), 4)
        closes[t] = series
    status, prices = {}, {}
    for f in C.OIL_FUNDS:
        nav = round(R.uniform(0.6, 2.2), 4)
        status[f["code"]] = dict(name=f["name"], type="QDII-商品", nav=nav, nav_date=days[-3],
                                 sub_status=R.choice(["开放申购", "限大额"]), red_status="开放赎回",
                                 limit=R.choice([1e11, 500, 1000]), fee=0.0015)
        prices[f["code"]] = dict(price=round(nav * R.uniform(0.98, 1.12), 3), chg=R.uniform(-2, 2),
                                 amount=R.uniform(1e6, 5e7))
    return prices, status, closes


def qdii(today: date):
    names = {"纳斯达克100": ["纳指ETF", "纳斯达克ETF", "纳指100ETF", "纳斯达克100ETF基金"],
             "标普500": ["标普500ETF", "标普500ETF基金"], "日经225": ["日经225ETF", "日经ETF"],
             "德国": ["德国ETF", "德国30ETF"], "恒生科技": ["恒生科技ETF", "恒生科技指数ETF", "港股科技ETF"],
             "中概": ["中概互联网ETF", "中国互联网ETF"], "其他": ["东南亚科技ETF", "亚太精选ETF", "美国50ETF"]}
    out, i = [], 0
    for g, ns in names.items():
        base = R.uniform(-0.002, 0.08) if g in ("纳斯达克100", "标普500", "日经225") else R.uniform(-0.003, 0.01)
        for n in ns:
            iopv = round(R.uniform(1, 3), 4)
            out.append(dict(code=f"51{3000 + i * 11:04d}", name=n, iopv=iopv,
                            price=round(iopv * (1 + base + R.uniform(-0.015, 0.02)), 3), chg=R.uniform(-2, 2),
                            amount=R.uniform(1e7, 2e9), data_date=today.strftime("%Y%m%d")))
            i += 1
    return out


def cb(today: date):
    quotes, info, hists = [], {}, {}
    for i in range(80):
        code = f"{'11' if i % 2 else '12'}{3000 + i * 7:04d}"
        stock = f"{'6' if i % 2 else '0'}{R.randint(10000, 99999):05d}"
        conv = round(R.uniform(5, 40), 2)
        sp = round(conv * R.uniform(0.6, 1.45), 2)
        cv = sp / conv * 100
        price = round(max(cv * (1 + R.uniform(0.02, 0.6)), R.uniform(98, 125)), 3)
        quotes.append(dict(code=code, name=f"演示转{i:02d}", price=price, chg=R.uniform(-2, 2), amount=R.uniform(1e6, 5e8),
                           stock_code=stock, stock_name=("*ST演示" if i == 7 else f"演示股{i:02d}"),
                           stock_price=sp, stock_chg=R.uniform(-4, 4), conv_price=conv, conv_value=cv,
                           premium=price / cv - 1, bond_value=R.uniform(85, 105), put_trigger=conv * 0.7,
                           redeem_trigger=conv * 1.3, maturity_price=R.choice([110, 112, 115])))
        info[code] = dict(rating=R.choice(["AA", "AA-", "AA+", "A+", "A", "AAA"]), scale=R.uniform(2, 30),
                          expire=(today + timedelta(days=R.randint(100, 2000))).isoformat())
        hists[stock] = [sp * (1 + R.uniform(-0.12, 0.12)) for _ in range(30)]
    return quotes, info, hists


def basis_data(today: date):
    months = basis.contract_months(today)
    spots = {"000300": 3950.0, "000016": 2700.0, "000905": 6100.0, "000852": 6500.0}
    secid = {f["code"]: f["index_secid"].split(".")[1] for f in C.FUTURES}
    quotes = {}
    for f in C.FUTURES:
        s = spots[secid[f["code"]]]
        rate = {"IF": 0.03, "IH": 0.015, "IC": 0.07, "IM": 0.10}[f["code"]]
        for ym, exp in months:
            d = max((exp - today).days, 1)
            quotes[f["code"] + ym] = dict(price=round(s * (1 - rate * d / 365 * R.uniform(0.8, 1.2)), 1),
                                          volume=R.uniform(1e4, 1e5), oi=R.uniform(2e4, 2e5))
    return months, quotes, spots


def option_chain(spot: float, days: int, fut_disc: float) -> list[dict]:
    rows, step = [], 50 if spot < 5000 else 100
    f = spot * (1 - fut_disc * days / 365)
    k0 = int(spot * 0.85 / step) * step
    vol = 0.2
    for k in range(k0, int(spot * 1.12), step):
        tv = spot * vol * (days / 365) ** 0.5 * 0.4 * 2.718 ** (-((k - f) / (spot * 0.08)) ** 2)
        c = max(f - k, 0) + tv
        p = max(k - f, 0) + tv
        rows.append(dict(strike=float(k), c_bid=round(c * 0.98, 1), c_ask=round(c * 1.02 + 0.2, 1), c_last=round(c, 1),
                         c_oi=R.uniform(100, 5000), p_bid=round(p * 0.98, 1), p_ask=round(p * 1.02 + 0.2, 1),
                         p_last=round(p, 1), p_oi=R.uniform(100, 5000), p_id=None))
    return rows


def nav_history(fund: dict, closes: dict, pos: float = 0.9) -> list[tuple[str, float]]:
    """演示：按 90% 仓位 + 小噪声，从代理篮子推出一段"历史净值"。"""
    from .oil import basket_cny_return
    days = sorted(closes[next(iter(fund["basket"]))])
    navs, v = [(days[0], 1.0)], 1.0
    for d0, d1 in zip(days, days[1:]):
        r = basket_cny_return(fund["basket"], closes, d0, d1) or 0.0
        v *= 1 + pos * r + R.uniform(-0.001, 0.001)
        navs.append((d1, round(v, 4)))
    return navs
