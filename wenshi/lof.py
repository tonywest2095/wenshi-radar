"""① LOF 折溢价雷达

和常见 LOF 估值表的区别：
  1. 不是"看到溢价就提示"，而是 净空间 = 溢价 − 申购费 − 佣金 − 安全垫，净空间 > 0 才算机会；
  2. 安全垫因基金而异：程序每天记录"估值 vs 真实净值"的误差，样本够了就用该基金自己的
     误差 90 分位做安全垫，并扣除系统性偏差（某些基金估值长期偏高/偏低）；
  3. 按申购限额算出"单账户能赚多少钱"，金额太小的机会不值得折腾。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from . import config as C
from . import net

LOF_FS = "b:MK0404,b:MK0405,b:MK0406,b:MK0407"


FIELDS = "f2,f3,f6,f12,f14"


def _parse(rows) -> list[dict]:
    out = []
    for r in rows:
        price, amt = net.num(r.get("f2")), net.num(r.get("f6")) or 0
        if price and amt >= C.LOF_MIN_AMOUNT:
            out.append(dict(code=str(r["f12"]), name=r.get("f14"), price=price,
                            chg=net.num(r.get("f3")), amount=amt))
    return out


def seed_codes(status: dict) -> list[str]:
    """从天天基金全量列表里挑出场内 LOF 代码（深市 16 开头、沪市 501/502/506 开头）。"""
    return [c for c in status if c.startswith("16") or c[:3] in ("501", "502", "506")]


QDII_WORDS = ("QDII", "海外", "全球", "纳斯达克", "纳指", "标普", "恒生", "港股", "美国", "日经", "德国", "印度",
              "原油", "油气", "石油", "亚太", "中概")


def fetch_quotes(store=None, status=None) -> list[dict]:
    """东财的翻页列表接口对境外服务器限流严重，所以优先"代码池 + ulist 批量"，代码池为空时才翻页。"""
    cached = store.load_universe("lof") if store else []
    codes = set(cached) | set(seed_codes(status or {}))
    if not cached:
        try:
            rows = net.em_clist(LOF_FS, FIELDS)
            codes |= {str(r["f12"]) for r in rows}
        except net.DataError as e:
            print(f"[warn] {e}")
    got = net.quotes_tencent_first([net.secid(c) for c in sorted(codes)], FIELDS)
    if not got:
        raise net.DataError("LOF 行情取不到")
    if store:
        store.save_universe("lof", [str(r["f12"]) for r in got if net.num(r.get("f2"))])
    return _parse(got)


def fetch_estimates(codes: list[str]) -> dict[str, dict]:
    est = net.fund_estimates_batch(codes)
    if len(est) < len(codes) * 0.3:
        sina = net.sina_fund_est([c for c in codes if c not in est])
        print(f"[info] 新浪基金估值补了 {len(sina)} 只")
        est.update(sina)
    rest = [c for c in codes if c not in est]
    if len(rest) > len(codes) * 0.7:
        print("[info] 估值来源大面积失败，跳过逐只请求以免加重限流")
        return est
    print(f"[info] 批量估值拿到 {len(est)}/{len(codes)} 只，其余 {len(rest)} 只逐只尝试")
    with ThreadPoolExecutor(C.WORKERS) as ex:
        res = list(ex.map(net.fundgz, rest))
    est.update({c: r for c, r in zip(rest, res) if r})
    return est


def evaluate(q: dict, st: dict, est: dict | None, errs: dict) -> dict:
    """单只 LOF 的折溢价与套利净空间（纯函数，便于单测）。"""
    qdii = any(w in (st.get("type") or "") + (q.get("name") or "") for w in QDII_WORDS) or q.get("qdii", False)
    nav, nav_date = st.get("nav"), st.get("nav_date")
    e = errs.get(q["code"])
    learned = bool(e and e["n"] >= C.LOF_ERR_MIN_SAMPLES)
    if est:
        value, method, vtime = est["est"], est.get("method", "fundgz"), est.get("est_time")
        if learned:
            value = value / (1 + e["bias"])          # 扣掉该基金估值的系统性偏差
    else:
        value, method, vtime = nav, "nav", nav_date   # 没有实时估值：只能和最新净值比
    if not value:
        return dict(q, nav=nav, nav_date=nav_date, value=None)
    prem = q["price"] / value - 1
    buffer = e["p90"] if learned else C.LOF_BUFFER["qdii" if qdii else "other"]
    if method == "nav":
        buffer += 0.01                                 # 净值是旧的，再多留 1% 余量
    sub_ok = "暂停" not in (st.get("sub_status") or "暂停")
    red_ok = "暂停" not in (st.get("red_status") or "暂停")
    limit = st.get("limit")
    limited = limit is not None and limit < C.LOF_UNLIMITED
    prem_net = prem - C.LOF_SUB_FEE - C.STOCK_COMMISSION - buffer
    disc_net = -prem - C.LOF_REDEEM_FEE - C.STOCK_COMMISSION - buffer
    action, net_space, per_acct = None, None, None
    if prem_net > 0 and sub_ok:
        action, net_space = "溢价：场内申购→到账后卖出", prem_net
        per_acct = (limit if limited else 1e5) * prem_net
    elif disc_net > 0 and red_ok:
        action, net_space = "折价：场内买入→赎回", disc_net
        per_acct = 1e5 * disc_net
    return dict(q, qdii=qdii, nav=nav, nav_date=nav_date, value=round(value, 4), value_time=vtime,
                method=method, premium=prem, buffer=buffer, learned=learned,
                err_n=e["n"] if e else 0, sub_status=st.get("sub_status"), red_status=st.get("red_status"),
                limit=limit if limited else None, action=action, net=net_space,
                per_acct=round(per_acct) if per_acct else None,
                per_acct_basis="按单户限额" if limited else "按每 10 万元")


def build(quotes, status, estimates, errs) -> dict:
    items = [evaluate(q, status.get(q["code"], {}), estimates.get(q["code"]), errs) for q in quotes]
    items = [i for i in items if i.get("value")]
    items.sort(key=lambda i: -abs(i["premium"]))
    opps = sorted([i for i in items if i["action"]], key=lambda i: -(i["net"] or 0))
    return dict(items=items, opps=opps,
                stats=dict(total=len(items), live=sum(i["method"] != "nav" for i in items),
                           learned=sum(i["learned"] for i in items)))
