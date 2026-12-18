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
# 东财行情有多个节点，各自限流；境外服务器被某个节点拦了就换下一个
EM_HOSTS = ["https://push2.eastmoney.com", "https://82.push2.eastmoney.com", "https://17.push2.eastmoney.com",
            "https://push2delay.eastmoney.com", "https://5.push2.eastmoney.com"]
_host_i = 0


def em_get(path: str, params: dict):
    """依次尝试各个东财节点；成功的节点下次优先用。"""
    global _host_i
    last = None
    for k in range(len(EM_HOSTS)):
        i = (_host_i + k) % len(EM_HOSTS)
        try:
            r = get(EM_HOSTS[i] + path, params=params, retries=0)
            data = r.json()
            _host_i = i
            return data
        except (DataError, ValueError) as e:
            last = e
    raise DataError(f"东财各节点都失败 {path}: {str(last)[:160]}")


class DataError(Exception):
    pass


def now_bj() -> datetime:
    return datetime.now(BJ)


def get(url, params=None, headers=None, retries=None):
    import requests

    last = None
    for i in range((C.REQUEST_RETRIES if retries is None else retries) + 1):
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


PARTIAL: dict[str, str] = {}      # 本次运行中只取到部分数据的列表，写进 meta 提示


def em_clist(fs: str, fields: str, fid: str = "f12") -> list[dict]:
    """分页拉取东财行情列表（每页 100 条），每页之间停 1~2 秒；最终失败时返回已拿到的部分。"""
    out: list[dict] = []
    page, total = 1, None
    while page <= 80:
        try:
            rows, total = parse_em_list(em_get("/api/qt/clist/get", dict(
                pn=page, pz=100, po=1, np=1, ut=EM_UT, fltt=2, invt=2, fid=fid, fs=fs, fields=fields)))
        except DataError as e:
            if out:
                PARTIAL[fs] = f"只取到 {len(out)}/{total} 条"
                print(f"[warn] 东财列表 {fs} {PARTIAL[fs]}")
                return out
            raise DataError(f"东财列表取不到 fs={fs}: {e}")
        out.extend(rows)
        if not rows or (total and len(out) >= total):
            return out
        page += 1
        time.sleep(random.uniform(1.0, 2.0))
    return out


def em_ulist_many(secids: list[str], fields: str, batch: int = 80) -> list[dict]:
    """按代码批量取行情（ulist 接口在境外服务器上比翻页列表稳定得多），用作列表接口的兜底。"""
    out = []
    for i in range(0, len(secids), batch):
        try:
            out.extend(em_ulist(secids[i:i + batch], fields))
        except DataError as e:
            print(f"[warn] ulist 第 {i // batch + 1} 批失败：{e}")
        time.sleep(random.uniform(0.3, 0.8))
    return out


def em_ulist(secids: list[str], fields: str) -> list[dict]:
    rows, _ = parse_em_list(em_get("/api/qt/ulist.np/get",
                                   dict(fltt=2, invt=2, ut=EM_UT, fields=fields, secids=",".join(secids))))
    return rows


# ------------------------------------------------------------------ 腾讯行情（东财被限流时的备用）
def parse_tencent(text: str) -> dict[str, dict]:
    """v_sz161226="51~白银LOF~161226~1.234~1.230~...";  [3]现价 [32]涨跌% [37]成交额(万元) [30]时间"""
    out = {}
    for m in re.finditer(r'v_\w+="([^"]*)"', text):
        p = m.group(1).split("~")
        if len(p) < 38 or not p[2]:
            continue
        amt = num(p[37])
        out[p[2]] = dict(f12=p[2], f14=p[1], f2=num(p[3]), f3=num(p[32]),
                         f6=amt * 1e4 if amt is not None else None, date=(p[30] or "")[:8])
    return out


def tencent_quotes(secids: list[str], batch: int = 60) -> dict[str, dict]:
    out = {}
    syms = [("sh" if s.startswith("1.") else "sz") + s.split(".")[1] for s in secids]
    for i in range(0, len(syms), batch):
        try:
            r = get("https://qt.gtimg.cn/q=" + ",".join(syms[i:i + batch]))
            out.update(parse_tencent(r.content.decode("gbk", errors="ignore")))
        except DataError as e:
            print(f"[warn] 腾讯行情第 {i // batch + 1} 批失败：{e}")
        time.sleep(random.uniform(0.2, 0.5))
    return out


def parse_sina_fund(text: str) -> dict[str, dict]:
    """新浪基金估值：var hq_str_fu_161226="名称,估算时间,估算净值,昨日净值,累计净值,?,估算涨跌%,日期";"""
    out = {}
    for m in re.finditer(r'hq_str_fu_(\d{6})="([^"]*)"', text):
        p = m.group(2).split(",")
        if len(p) < 8:
            continue
        est = num(p[2])
        if est:
            out[m.group(1)] = dict(est=est, est_time=f"{p[7]} {p[1]}", nav=num(p[3]), nav_date=None)
    return out


def sina_fund_est(codes: list[str], batch: int = 60) -> dict[str, dict]:
    out, shown = {}, False
    for i in range(0, len(codes), batch):
        try:
            r = get("https://hq.sinajs.cn/list=" + ",".join("fu_" + c for c in codes[i:i + batch]),
                    headers={"Referer": "https://finance.sina.com.cn/"})
            text = r.content.decode("gbk", errors="ignore")
            if not shown:
                print("[info] 新浪基金估值样例：", text[:160].replace("\n", " "))
                shown = True
            out.update(parse_sina_fund(text))
        except DataError as e:
            print(f"[warn] 新浪基金估值失败：{e}")
    return out


def tencent_kline(code: str, days: int = 35) -> list[tuple[str, float]]:
    sym = ("sh" if secid(code).startswith("1.") else "sz") + code
    r = get("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get", params={"param": f"{sym},day,,,{days},qfq"})
    d = ((r.json().get("data") or {}).get(sym)) or {}
    rows = d.get("qfqday") or d.get("day") or []
    return [(x[0], float(x[2])) for x in rows if len(x) > 2]


def quotes_tencent_first(secids: list[str], fields: str = "f2,f3,f6,f12,f14") -> list[dict]:
    """只需要价格/涨跌/成交额时，腾讯优先（境外服务器上稳定），缺的再找东财。"""
    tq = tencent_quotes(secids)
    miss = [s for s in secids if s.split(".")[1] not in tq]
    rows = list(tq.values())
    if miss and len(tq) < len(secids) * 0.5:
        rows += em_ulist_many(miss, fields)
    return rows


def quotes(secids: list[str], fields: str) -> list[dict]:
    """先东财 ulist（字段全），覆盖不足的再用腾讯补价格/涨跌/成交额（没有 IOPV、转债比价等扩展字段）。"""
    rows = em_ulist_many(secids, fields)
    have = {str(r.get("f12")) for r in rows if num(r.get("f2"))}
    miss = [s for s in secids if s.split(".")[1] not in have]
    if miss and len(have) < len(secids) * 0.5:
        tq = tencent_quotes(miss)
        print(f"[info] 东财只拿到 {len(have)}/{len(secids)}，腾讯补了 {len(tq)} 只")
        rows = [r for r in rows if str(r.get("f12")) in have] + list(tq.values())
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
def full_date(s: str | None, today=None) -> str | None:
    """天天基金的净值日期常只给 "12-10"，补上年份（跨年时取上一年）。"""
    if not s:
        return None
    s = str(s).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", s)
    if not m:
        return None
    today = today or now_bj().date()
    d = f"{today.year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return d if d <= today.isoformat() else f"{today.year - 1}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"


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
            name=row[1], type=row[2], nav=num(row[3]), nav_date=full_date(row[4]),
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


def parse_fund_mobile(payload: dict) -> dict[str, dict]:
    out = {}
    for d in (payload or {}).get("Datas") or []:
        gsz = num(d.get("GSZ"))
        if d.get("FCODE") and gsz:
            out[str(d["FCODE"])] = dict(est=gsz, est_time=d.get("GZTIME"), nav=num(d.get("NAV")),
                                        nav_date=d.get("PDATE"))
    return out


def fund_estimates_batch(codes: list[str], batch: int = 50) -> dict[str, dict]:
    """天天基金 App 的批量估值接口：一次 50 只，比逐只请求快得多。"""
    out = {}
    for i in range(0, len(codes), batch):
        try:
            r = get("https://fundmobapi.eastmoney.com/FundMNewApi/FundMNFInfo", params=dict(
                pageIndex=1, pageSize=batch, plat="Android", appType="ttjj", product="EFund", Version="1",
                deviceid="wenwen-radar", Fcodes=",".join(codes[i:i + batch])))
            out.update(parse_fund_mobile(r.json()))
        except (DataError, ValueError) as e:
            print(f"[warn] 批量估值第 {i // batch + 1} 批失败：{e}")
    return out


def fundgz(code: str) -> dict | None:
    for scheme in ("http", "https"):          # 这个域名的证书长期有问题，http 更稳
        try:
            r = get(f"{scheme}://fundgz.1234567.com.cn/js/{code}.js",
                    params={"rt": int(time.time() * 1000)},
                    headers={"Referer": "https://fund.eastmoney.com/"})
            d = parse_fundgz(r.text)
            if d:
                return d
        except DataError:
            continue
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
    """返回 {ticker: {日期: 收盘价}}，日期为该市场本地交易日。
    用复权价：ETF 分红时价格会掉，但基金收到分红、净值不掉，不复权会算出假的大跌。"""
    import yfinance as yf

    out = {}
    for t in tickers:
        try:
            h = yf.Ticker(t).history(period=f"{days}d", interval="1d", auto_adjust=True)
            out[t] = {d.strftime("%Y-%m-%d"): float(v) for d, v in h["Close"].dropna().items()}
        except Exception as e:  # noqa: BLE001
            print(f"[warn] Yahoo {t} 取数失败: {e}")
    return out


# ------------------------------------------------------------------ 基金历史净值（油气基金仓位校准用）
def parse_em_lsjz(payload: dict) -> list[tuple[str, float]]:
    rows = ((payload or {}).get("Data") or {}).get("LSJZList") or []
    return [(r["FSRQ"], float(r["DWJZ"])) for r in rows if r.get("FSRQ") and num(r.get("DWJZ"))]


def parse_sina_nav(payload: dict) -> list[tuple[str, float]]:
    rows = (((payload or {}).get("result") or {}).get("data") or {}).get("data") or []
    return [(str(r["fbrq"])[:10], float(r["jjjz"])) for r in rows if r.get("fbrq") and num(r.get("jjjz"))]


def fund_nav_history(code: str, n: int = 80) -> list[tuple[str, float]]:
    """最近 n 个净值（日期升序）。先天天基金，再新浪。"""
    out: dict[str, float] = {}
    try:
        for page in range(1, n // 20 + 2):
            r = get("https://api.fund.eastmoney.com/f10/lsjz", params=dict(fundCode=code, pageIndex=page, pageSize=20),
                    headers={"Referer": "https://fundf10.eastmoney.com/"}, retries=1)
            rows = parse_em_lsjz(r.json())
            out.update(rows)
            if len(rows) < 20 or len(out) >= n:
                break
    except (DataError, ValueError) as e:
        print(f"[warn] 天天基金历史净值 {code} 失败：{e}")
    if len(out) < n // 2:
        try:
            for page in range(1, n // 20 + 2):
                r = get("https://stock.finance.sina.com.cn/fundInfo/api/openapi.php/CaihuiFundInfoService.getNav",
                        params=dict(symbol=code, page=page), headers={"Referer": "https://finance.sina.com.cn/"}, retries=1)
                rows = parse_sina_nav(r.json())
                out.update(rows)
                if len(rows) < 10 or len(out) >= n:
                    break
        except (DataError, ValueError) as e:
            print(f"[warn] 新浪历史净值 {code} 失败：{e}")
    return sorted(out.items())[-n:]
