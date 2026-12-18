"""入口：python -m wenwen [--out docs] [--demo] [--force] [--push]

每个工具独立取数、独立出错：一个数据源挂了，只影响那一页，其余照常更新。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import traceback
from datetime import date, datetime
from pathlib import Path

from . import basis, cbond, config as C, demo, home, lof, net, oil, options, qdii
from .store import Store


def clean(o):
    """NaN/inf → None，日期 → 字符串，保证写出的是合法 JSON。"""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else round(o, 6)
    if isinstance(o, date):
        return o.isoformat()
    if hasattr(o, "item"):
        return clean(o.item())
    return o


def notify(text: str):
    """推送到飞书群机器人（FEISHU_WEBHOOK 必填；开了签名校验再填 FEISHU_SECRET）。"""
    hook = os.environ.get("FEISHU_WEBHOOK", "").strip()
    if not hook:
        print("[info] 未设置 FEISHU_WEBHOOK，跳过飞书推送")
        return
    payload = {"msg_type": "text", "content": {"text": text}}
    secret = os.environ.get("FEISHU_SECRET", "").strip()
    if secret:
        import base64
        import hashlib
        import hmac
        import time
        ts = str(int(time.time()))
        sign = hmac.new(f"{ts}\n{secret}".encode(), digestmod=hashlib.sha256).digest()
        payload.update(timestamp=ts, sign=base64.b64encode(sign).decode())
    try:
        import requests
        r = requests.post(hook, json=payload, timeout=10)
        print(f"[info] 飞书推送 HTTP {r.status_code} {r.text[:120]}")
    except Exception as e:  # noqa: BLE001
        print(f"[warn] 飞书推送失败: {e}")


def summary_text(h, lf, qd, bs, url) -> str:
    lines = ["【稳稳雷达】收盘要点"]
    for b in (h or {}).get("board", [])[:4]:
        lines.append(f"· {b['kind']} {b['title']}：年化 {b['annual']:.2%}（{b['lock']}，风险{b['risk']}）")
    opps = (lf or {}).get("opps", [])
    if opps:
        lines.append("· LOF 套利：" + "；".join(f"{o['name']}{o['code']} 净空间{o['net']:.1%}" for o in opps[:3]))
    sig = [g for g in (qd or {}).get("groups", []) if g.get("signal")]
    if sig:
        lines.append("· 跨境ETF换仓：" + "；".join(
            f"{g['name']} {g['hi_name']}{g['hi']}→{g['lo_name']}{g['lo']} 价差{g['spread']:.1%}" for g in sig[:3]))
    if url:
        lines.append(url)
    lines.append("（工具数据，仅供研究，不构成投资建议）")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="稳稳雷达 · 低风险收益一站看")
    ap.add_argument("--out", default="docs")
    ap.add_argument("--demo", action="store_true", help="用演示数据生成页面（不联网）")
    ap.add_argument("--force", action="store_true", help="非交易日也生成")
    ap.add_argument("--push", action="store_true", help="生成后推送飞书摘要")
    a = ap.parse_args(argv)

    now = net.now_bj()
    today = now.date()
    out = Path(a.out)
    data_dir = out / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(out) if not a.demo else Store(Path("/tmp/wenwen-demo"))
    # 外部定时器 + GitHub 备用定时可能前后脚各跑一次：10 分钟内已更新过就跳过（推送任务除外）
    if not (a.demo or a.force or a.push):
        try:
            last = json.loads((data_dir / "meta.json").read_text(encoding="utf-8")).get("generated", "")
            mins = (now.replace(tzinfo=None) - datetime.strptime(last, "%Y-%m-%d %H:%M")).total_seconds() / 60
            if 0 <= mins < 10:
                print(f"[skip] {last} 刚更新过（{mins:.0f} 分钟前），本次跳过")
                return 0
        except (OSError, ValueError):
            pass
    meta = dict(generated=now.strftime("%Y-%m-%d %H:%M"), demo=a.demo, modules={})
    results = {}

    def run(name, fn):
        try:
            results[name] = fn()
            meta["modules"][name] = dict(ok=True, time=net.now_bj().strftime("%H:%M"))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            results[name] = None
            meta["modules"][name] = dict(ok=False, error=f"{type(e).__name__}: {str(e)[:160]}")

    # ---- 公共：全部基金净值/申购状态（LOF、油气共用），顺便结算估值误差
    if a.demo:
        lq, status, gz = demo.lof(today)
        oil_prices, oil_status, closes = demo.oil(today)
        status.update(oil_status)
    else:
        try:
            status = net.fund_status_all()
        except net.DataError as e:
            print(f"[warn] {e}")
            status = {}
        n = store.settle_errors({c: (s["nav"], s["nav_date"]) for c, s in status.items() if s.get("nav")})
        print(f"[info] 新结算估值误差样本 {n} 条")

    # ---- 交易日判断：用跨境ETF行情的数据日期
    live = False          # 今天是否真的有行情（决定要不要记入历史）
    etfs = demo.qdii(today) if a.demo else None
    if not a.demo:
        try:
            etfs = qdii.fetch(store, status)
        except net.DataError as e:
            print(f"[warn] {e}")
            etfs = []
        dates = {e["data_date"] for e in etfs if e["data_date"]}
        if not dates:      # 东财取不到时，用腾讯的沪深300 行情日期判断是否交易日
            tq = net.tencent_quotes(["1.000300"])
            dates = {v.get("date") for v in tq.values()}
        live = today.strftime("%Y%m%d") in dates
        if not live and not a.force:
            print(f"[skip] 今天 {today} 没有行情（非交易日），只做了误差结算。")
            return 0

    if not a.demo:
        try:   # 调试：看腾讯 ETF 行情里有没有 IOPV 字段，决定能否作为跨境 ETF 的备用源
            r = net.get("https://qt.gtimg.cn/q=sh513100")
            print("[info] 腾讯ETF样例：", r.content.decode("gbk", errors="ignore")[:900])
        except net.DataError:
            pass

    # ---- ② 油气 QDII（先跑，它的估值要给 LOF 用）
    oil_est = {}

    def do_oil():
        nonlocal oil_est
        if a.demo:
            px, cl, g = oil_prices, closes, gz
        else:
            px, cl = oil.fetch_prices(), net.yahoo_closes(oil.tickers(), days=130)
            g = {f["code"]: net.fundgz(f["code"]) for f in C.OIL_FUNDS}
            g = {k: v for k, v in g.items() if v}
        # 仓位校准：每天算一次，结果缓存在 hist/oil_calib.json
        cp = store.dir / "oil_calib.json"
        calib = {}
        if cp.exists():
            try:
                calib = json.loads(cp.read_text(encoding="utf-8"))
            except ValueError:
                calib = {}
        if calib.get("_date") != today.isoformat():
            fresh = {"_date": today.isoformat()}
            for f in C.OIL_FUNDS:
                navs = demo.nav_history(f, cl) if a.demo else net.fund_nav_history(f["code"], 80)
                c = oil.calibrate(f["basket"], navs, cl)
                fresh[f["code"]] = c or calib.get(f["code"])          # 这次没算出来就沿用上次的
                if c:
                    print(f"[info] {f['name']} 仓位校准 {c['pos']:.3f}（{c['n']} 天，日误差 {c['err_fit']:.3%} vs 满仓 {c['err_full']:.3%}，{'启用' if c['used'] else '不启用'}）")
            calib = fresh
            if not a.demo:
                cp.write_text(json.dumps(calib, ensure_ascii=False), encoding="utf-8")
        page, oil_est = oil.build(px, status, cl, g, store.error_stats("proxy"), store.error_stats("fundgz"), calib)
        store.record_estimates([dict(date=v["target_date"], code=c, est=round(v["est_close"], 4),
                                     est_time=v["est_time"], method="proxy") for c, v in oil_est.items()])
        return page

    run("oil", do_oil)

    # ---- ① LOF
    def do_lof():
        quotes = lq if a.demo else lof.fetch_quotes(store, status)
        est = gz if a.demo else lof.fetch_estimates([q["code"] for q in quotes])
        rec = [dict(date=str(v["est_time"])[:10], code=c, est=v["est"], est_time=v["est_time"], method="fundgz")
               for c, v in est.items() if str(v.get("est_time", ""))[:10] == today.isoformat()]
        store.record_estimates(rec)
        merged = {**est, **oil_est}
        errs = {**store.error_stats("fundgz"), **{c: s for c, s in store.error_stats("proxy").items() if c in oil_est}}
        return lof.build(quotes, status, merged, errs)

    run("lof", do_lof)

    # ---- ③ 跨境 ETF
    def do_qdii():
        if not etfs:
            raise net.DataError("跨境 ETF 行情为空，保留上一次的页面")
        page, rec = qdii.build(etfs or [], store.spread_stats(), now.strftime("%Y-%m-%d %H:%M"))
        hm = now.hour * 60 + now.minute
        if not a.demo and (9 * 60 + 30 <= hm <= 15 * 60 + 5):
            store.record_spreads(rec)          # 只记录盘中价差，避免收盘后重复样本
        return page

    run("qdii", do_qdii)

    # ---- ④ 可转债
    def do_cb():
        if a.demo:
            q, info, h = demo.cb(today)
        else:
            info = cbond.fetch_info()
            ip = store.dir / "cb_info.json"          # 条款数据变化慢：取到就缓存，取不到用缓存
            if info:
                ip.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
            elif ip.exists():
                info = json.loads(ip.read_text(encoding="utf-8"))
                print(f"[info] 转债条款用缓存 {len(info)} 只")
            q = cbond.fetch_quotes(info)
            h = cbond.fetch_histories(q, store)
        return cbond.build(q, info, h, today)

    run("cb", do_cb)

    # ---- ⑤ 期指贴水
    def do_basis():
        months, quotes, spots = demo.basis_data(today) if a.demo else basis.fetch(today)
        page = basis.build(months, quotes, spots, today)
        if live and not a.demo:
            ts = now.strftime("%Y-%m-%d %H:%M")
            store.record_basis([dict(ts=ts, date=today.isoformat(), product=p["code"], contract=r["code"],
                                     pts=round(-r["basis"], 2), annual=round(r["annual"], 5), days=r["days"])
                                for p in page["products"] for r in p["rows"]])
        page["history"] = store.basis_history()
        return page

    run("basis", do_basis)

    # ---- ⑥ 期权
    def do_opt():
        b = results.get("basis") or {}
        spot = {p["code"]: p["spot"] for p in b.get("products", [])}
        fut_annual = {r["code"]: r["annual"] for p in b.get("products", []) for r in p["rows"]}
        res = []
        for f in C.FUTURES:
            if not f["opt"] or not spot.get(f["code"]):
                continue
            cons = [(ym, (exp - today).days) for ym, exp in basis.contract_months(today)[:2]
                    if (exp - today).days >= C.OPT_MIN_DAYS]
            chains = {}
            for ym, d in cons:
                if a.demo:
                    disc = {"IF": 0.03, "IH": 0.015, "IM": 0.10}[f["code"]]
                    chains[ym] = demo.option_chain(spot[f["code"]], d, disc)
                else:
                    chains[ym] = options.fetch_chain(f["opt"], ym)
            res.append(options.build(f, spot[f["code"]], cons, chains, fut_annual))
        return res

    run("option", do_opt)

    # ---- 首页
    repo = {"GC001": 1.62, "GC007": 1.70} if a.demo else home.fetch_repo()
    run("home", lambda: home.build(repo, results.get("lof"), results.get("qdii"), results.get("cb"),
                                   results.get("basis"), results.get("option")))

    for name, val in results.items():
        if val is not None:
            (data_dir / f"{name}.json").write_text(
                json.dumps(clean(val), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (data_dir / "meta.json").write_text(json.dumps(clean(meta), ensure_ascii=False, indent=1), encoding="utf-8")
    if net.PARTIAL:
        meta["partial"] = dict(net.PARTIAL)
    bad = [k for k, v in meta["modules"].items() if not v["ok"]]
    print(f"[done] {meta['generated']} 成功 {len(meta['modules']) - len(bad)} 个模块" + (f"，失败：{bad}" if bad else ""))

    if a.push and not a.demo:
        flag = store.dir / "last_push.txt"           # 飞书摘要每天只推一次
        done = flag.read_text().strip() if flag.exists() else ""
        if done == today.isoformat():
            print("[info] 今天已推送过飞书摘要，跳过")
        else:
            notify(summary_text(results.get("home"), results.get("lof"), results.get("qdii"),
                                results.get("basis"), os.environ.get("REPORT_URL", "")))
            flag.write_text(today.isoformat())
    return 0 if len(bad) < len(meta["modules"]) else 2


if __name__ == "__main__":
    raise SystemExit(main())
