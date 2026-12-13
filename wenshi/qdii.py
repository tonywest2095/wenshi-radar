"""③ 跨境 ETF 同指数价差轮动

关键想法：跨境 ETF 的 IOPV 在 A 股交易时段大多用的是海外上一个收盘价，"绝对溢价率"并不准；
但同一指数的几只 ETF 用的是同一套海外价格，它们之间的"相对溢价差"是准的。
所以本工具不提示"买折价的"，而是提示"持有 A 的可以换成 B"：指数敞口不变，白赚组内价差。
价差记录会累积下来，样本够了再给出 z 分数（当前价差偏离历史均值几个标准差）。
"""
from __future__ import annotations

from . import config as C
from . import net

ETF_FS = "b:MK0021,b:MK0022,b:MK0023,b:MK0024,b:MK0827"


FIELDS = "f2,f3,f6,f12,f14,f297,f441"
ETF_PREFIX = ("51", "52", "56", "58", "159")


def _parse(rows) -> list[dict]:
    return [dict(code=str(r["f12"]), name=r.get("f14") or "", price=net.num(r.get("f2")),
                 chg=net.num(r.get("f3")), amount=net.num(r.get("f6")) or 0,
                 iopv=net.num(r.get("f441")), data_date=str(r.get("f297") or ""))
            for r in rows]


def is_cross(name: str) -> bool:
    return bool(group_of(name)) or any(k in name for k in C.QDII_EXTRA_KEYWORDS)


def fetch(store=None, status=None) -> list[dict]:
    rows = []
    try:
        rows = net.em_clist(ETF_FS, FIELDS)
    except net.DataError as e:
        print(f"[warn] {e}")
    if rows and ETF_FS not in net.PARTIAL:
        etfs = _parse(rows)
        if store:
            store.save_universe("qdii", [e["code"] for e in etfs if is_cross(e["name"])])
        return etfs
    # 兜底：跨境 ETF 代码池（缓存 + 天天基金里类型为 QDII 的场内 ETF）按代码批量取
    codes = set(store.load_universe("qdii") if store else [])
    codes |= {c for c, s in (status or {}).items()
              if c.startswith(ETF_PREFIX) and ("QDII" in (s.get("type") or "") or is_cross(s.get("name") or ""))}
    codes |= {str(r["f12"]) for r in rows if is_cross(r.get("f14") or "")}
    print(f"[info] 跨境 ETF 改用 ulist 兜底，共 {len(codes)} 个代码")
    got = _parse(net.em_ulist_many([net.secid(c) for c in sorted(codes)], FIELDS))
    if store and got:
        store.save_universe("qdii", [e["code"] for e in got if e["price"] and is_cross(e["name"])])
    return got


def group_of(name: str) -> str | None:
    for g in C.QDII_GROUPS:
        if any(k in name for k in g["include"]) and not any(k in name for k in g["exclude"]):
            return g["key"]
    return None


def build(etfs: list[dict], spread_stats: dict, ts: str) -> tuple[dict, list[dict]]:
    """返回 (页面数据, 本次要记入历史的价差)。"""
    groups = {g["key"]: dict(key=g["key"], name=g["name"], members=[]) for g in C.QDII_GROUPS}
    others = []
    for e in etfs:
        if not e["price"] or not e["iopv"]:
            continue
        e = dict(e, premium=e["price"] / e["iopv"] - 1)
        g = group_of(e["name"])
        if g:
            groups[g]["members"].append(e)
        elif any(k in e["name"] for k in C.QDII_EXTRA_KEYWORDS):
            others.append(e)
    out, records = [], []
    for g in groups.values():
        m = sorted(g["members"], key=lambda x: x["premium"])
        if not m:
            continue
        liquid = [x for x in m if x["amount"] >= C.QDII_MIN_AMOUNT]
        g.update(members=m, liquid=len(liquid))
        if len(liquid) >= 2:
            lo, hi = liquid[0], liquid[-1]
            spread = hi["premium"] - lo["premium"]
            st = spread_stats.get(g["key"])
            z = None
            if st and st["n"] >= C.QDII_Z_MIN_SAMPLES and st["std"] > 1e-6:
                z = (spread - st["mean"]) / st["std"]
            g.update(spread=spread, hi=hi["code"], lo=lo["code"], hi_name=hi["name"], lo_name=lo["name"],
                     z=z, hist_n=st["n"] if st else 0, hist_mean=st["mean"] if st else None,
                     signal=spread >= C.QDII_SWITCH_SPREAD)
            records.append(dict(ts=ts, group=g["key"], spread=round(spread, 5), hi=hi["code"], lo=lo["code"]))
        out.append(g)
    out.sort(key=lambda g: -(g.get("spread") or 0))
    others.sort(key=lambda x: -abs(x["premium"]))
    return dict(groups=out, others=others[:40]), records
