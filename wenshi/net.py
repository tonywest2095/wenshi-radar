"""数据层：只用免费公开接口（东方财富、天天基金、新浪、Yahoo）。

每个接口拆成"请求"和"解析"两步，解析函数是纯函数，单测里用样例数据直接验证。
"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C

BJ = ZoneInfo("Asia/Shanghai")
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "*/*",
}
EM_UT = "bd1d9ddb04089700cf9c27f6f7426281"


class DataError(Exception):
    pass


def now_bj() -> datetime:
    return datetime.now(BJ)


def get(url, params=None, headers=None):
    import requests

    last = None
    for i in range(C.REQUEST_RETRIES + 1):
        try:
            r = requests.get(url, params=params, headers={**UA, **(headers or {})},
                             timeout=C.REQUEST_TIMEOUT)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.8 * (i + 1))
        finally:
            time.sleep(random.uniform(*C.REQUEST_PAUSE))
    raise DataError(f"请求失败 {url}: {last}")


def num(v):
    """东财的缺失值是 "-"，统一转成 None。"""
    if v is None or v == "-" or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


# ------------------------------------------------------------------ 东方财富 行情列表
def parse_em_list(payload: dict) -> tuple[list[dict], int]:
    data = (payload or {}).get("data") or {}
    diff = data.get("diff") or []
    if isinstance(diff, dict):
        diff = list(diff.values())
    return diff, int(data.get("total") or 0)


def em_clist(fs: str, fields: str, fid: str = "f12") -> list[dict]:
    """分页拉取东财行情列表（每页 100 条）。push2 失败时退到 push2delay（延时行情）。"""
    out: list[dict] = []
    for host in ("https://push2.eastmoney.com", "https://push2delay.eastmoney.com"):
        out, page = [], 1
        try:
            while True:
                r = get(f"{host}/api/qt/clist/get", params=dict(
                    pn=page, pz=100, po=1, np=1, ut=EM_UT, fltt=2, invt=2, fid=fid, fs=fs, fields=fields))
                rows, total = parse_em_list(r.json())
                out.extend(rows)
                if not rows or len(out) >= total or page > 80:
                    break
                page += 1
            if out:
                return out
        except DataError as e:
            print(f"[warn] {e}")
    raise DataError(f"东财列表取不到 fs={fs}")


def em_ulist(secids: list[str], fields: str) -> list[dict]:
    r = get("https://push2.eastmoney.com/api/qt/ulist.np/get",
            params=dict(fltt=2, invt=2, ut=EM_UT, fields=fields, secids=",".join(secids)))
    rows, _ = parse_em_list(r.json())
    return rows


def secid(code: str) -> str:
    """6 位代码 → 东财 secid。沪市：6/5/9 开头股票基金、11 开头转债；其余深市。"""
    return ("1." if code[0] in "659" or code.startswith("11") else "0.") + code


def parse_em_kline(payload: dict) -> list[tuple[str, float]]:
    kl = ((payload or {}).get("data") or {}).get("klines") or []
    out = []
    for line in kl:
        p = line.split(",")
        out.append((p[0], float(p[2])))     # 日期, 收盘
    return out


def em_kline(code: str, days: int = 40) -> list[tuple[str, float]]:
    r = get("https://push2his.eastmoney.com/api/qt/stock/kline/get", params=dict(
        secid=secid(code), klt=101, fqt=1, lmt=days, end="20500101", ut=EM_UT,
        fields1="f1,f2,f3", fields2="f51,f52,f53,f54,f55,f56,f57"))
    return parse_em_kline(r.json())


# ------------------------------------------------------------------ 天天基金
def parse_fund_status(text: str) -> dict[str, dict]:
    """全部基金的最新净值、净值日期、申购状态、日限额、费率（一次请求）。"""
    m = re.search(r"datas\s*:\s*(\[.*?\])\s*,\s*record", text, re.S)
    if not m:
        raise DataError("基金申购状态接口格式变了")
    out = {}
    for row in json.loads(m.group(1)):
        if len(row) < 13:
            continue
        fee = num(str(row[12]).strip("%"))
        out[row[0]] = dict(
            name=row[1], type=row[2], nav=num(row[3]), nav_date=row[4] or None,
            sub_status=row[5], red_status=row[6], limit=num(row[9]),
            fee=fee / 100 if fee is not None else None)
    return out


def fund_status_all() -> dict[str, dict]:
    r = get("https://fund.eastmoney.com/Data/Fund_JJJZ_Data.aspx",
            params=dict(t=8, page="1,50000", js="reData", sort="fcode,asc"),
            headers={"Referer": "https://fund.eastmoney.com/"})
    return parse_fund_status(r.text)


def parse_fundgz(text: str) -> dict | None:
    m = re.search(r"jsonpgz\((\{.*\})\)", text)
    if not m:
        return None
    d = json.loads(m.group(1))
    gsz = num(d.get("gsz"))
    if not gsz:
        return None
    return dict(est=gsz, est_time=d.get("gztime"), nav=num(d.get("dwjz")), nav_date=d.get("jzrq"))


def fundgz(code: str) -> dict | None:
    try:
        r = get(f"https://fundgz.1234567.com.cn/js/{code}.js",
                params={"rt": int(time.time() * 1000)},
                headers={"Referer": "https://fund.eastmoney.com/"})
        return parse_fundgz(r.text)
    except DataError:
        return None


# ------------------------------------------------------------------ 新浪 期货 / 期权
def parse_sina_ff(text: str) -> dict[str, dict]:
    """新浪金融期货行情：var hq_str_nf_IF2512="开,高,低,最新,成交量,成交额,持仓,...";"""
    out = {}
    for m in re.finditer(r'hq_str_nf_(\w+)="([^"]*)"', text):
        p = m.group(2).split(",")
        if len(p) < 7:
            continue
        last = num(p[3])
        out[m.group(1)] = dict(price=last if last else None, volume=num(p[4]), oi=num(p[6]))
    return out


def sina_ff(contracts: list[str]) -> dict[str, dict]:
    r = get("https://hq.sinajs.cn/list=" + ",".join("nf_" + c for c in contracts),
            headers={"Referer": "https://finance.sina.com.cn/"})
    return parse_sina_ff(r.text)


def parse_sina_option_t(text: str) -> list[dict]:
    """新浪中金所期权 T 型报价 → 每个行权价一行：call/put 的买价、卖价、最新价。"""
    d = json.loads(text[text.find("{"): text.rfind("}") + 1])
    data = ((d.get("result") or {}).get("data")) or {}
    ups, downs = data.get("up") or [], data.get("down") or []
    rows = []
    for u, dn in zip(ups, downs):
        k = num(u[7])
        if not k:
            continue
        rows.append(dict(strike=k,
                         c_bid=num(u[1]), c_last=num(u[2]), c_ask=num(u[3]), c_oi=num(u[5]),
                         p_bid=num(dn[1]), p_last=num(dn[2]), p_ask=num(dn[3]), p_oi=num(dn[5]),
                         p_id=dn[7] if len(dn) > 7 else None))
    return sorted(rows, key=lambda r: r["strike"])


def sina_option_t(product: str, contract: str) -> list[dict]:
    r = get("https://stock.finance.sina.com.cn/futures/api/openapi.php/OptionService.getOptionData",
            params=dict(type="futures", product=product, exchange="cffex", pinzhong=contract),
            headers={"Referer": "https://stock.finance.sina.com.cn/"})
    return parse_sina_option_t(r.text)


# ------------------------------------------------------------------ Yahoo（油气代理篮子、汇率）
def yahoo_closes(tickers: list[str], days: int = 15) -> dict[str, dict[str, float]]:
    """返回 {ticker: {日期: 收盘价}}，日期为该市场本地交易日。"""
    import yfinance as yf

    out = {}
    for t in tickers:
        try:
            h = yf.Ticker(t).history(period=f"{days}d", interval="1d", auto_adjust=False)
            out[t] = {d.strftime("%Y-%m-%d"): float(v) for d, v in h["Close"].dropna().items()}
        except Exception as e:  # noqa: BLE001
            print(f"[warn] Yahoo {t} 取数失败: {e}")
    return out
