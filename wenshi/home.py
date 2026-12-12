"""首页：闲钱收益雷达 —— 把各工具里最好的机会换算成同一口径（年化 + 锁定期 + 风险等级）放在一起。"""
from __future__ import annotations

from . import net

REPO_SECIDS = {"GC001": "1.204001", "GC007": "1.204007"}
RISK_ORDER = {"逆回购": 0, "期指贴水": 1, "卖沽": 2}


def fetch_repo() -> dict[str, float]:
    try:
        rows = net.em_ulist(list(REPO_SECIDS.values()), "f2,f12,f14")
        m = {str(r["f12"]): net.num(r.get("f2")) for r in rows}
        return {k: m.get(v.split(".")[1]) for k, v in REPO_SECIDS.items()}
    except net.DataError as e:
        print(f"[warn] 逆回购利率取不到：{e}")
        return {}


def build(repo, lof, qdii, cb, basis, opt) -> dict:
    board = []
    for k, rate in (repo or {}).items():
        if rate:
            board.append(dict(kind="逆回购", title=f"国债逆回购 {k}", annual=rate / 100,
                              lock="1 天" if k == "GC001" else "7 天", risk="极低", tab="home",
                              note="收益率按当前成交价；月末、季末、节前常冲高"))
    for p in (basis or {}).get("products", []):
        best = next((r for r in p["rows"] if r["code"] == p.get("best")), None)
        if best:
            a = best.get("annual_ex_div", best["annual"])
            board.append(dict(kind="期指贴水", title=f"{best['code']} 替代 {p['name']}ETF", annual=a,
                              lock=f"{best['days']} 天", risk="中（保证金、需1倍杠杆）", tab="basis",
                              note=best.get("div_note") or "年化为相对持有ETF的增强部分"))
    for o in (opt or []):
        # 剩余天数太短的合约，年化会被放大得很夸张，首页只拿 ≥14 天的合约比较
        for c in [c for c in o.get("contracts", []) if c["days"] >= 14][:1]:
            puts = [x for x in c["puts"] if x["otm"] >= 0.05]
            if puts:
                x = max(puts, key=lambda x: x["cash_annual"])
                board.append(dict(kind="卖沽", title=f"卖 {c['contract']}-P-{x['strike']:.0f}", annual=x["cash_annual"],
                                  lock=f"{c['days']} 天", risk="中高（大跌时亏损放大）", tab="option",
                                  note=f"虚值 {x['otm']:.1%}，现金担保口径"))
    # 先按风险从低到高，同风险内按年化从高到低 —— 不让高风险的高年化压过低风险的稳收益
    board.sort(key=lambda b: (RISK_ORDER.get(b["kind"], 9), -(b["annual"] or 0)))
    cards = dict(
        lof=dict(opps=len((lof or {}).get("opps", [])),
                 best=((lof or {}).get("opps") or [{}])[0].get("name")),
        qdii=dict(signals=sum(1 for g in (qdii or {}).get("groups", []) if g.get("signal")),
                  top=next((g for g in (qdii or {}).get("groups", []) if g.get("spread") is not None), None)),
        cb=dict(count=(cb or {}).get("stats", {}).get("count"),
                pick=((cb or {}).get("picks") or [{}])[0].get("name"),
                median_price=(cb or {}).get("stats", {}).get("median_price")),
    )
    if cards["qdii"]["top"]:
        t = cards["qdii"]["top"]
        cards["qdii"]["top"] = dict(name=t["name"], spread=t["spread"])
    return dict(board=board, cards=cards)
