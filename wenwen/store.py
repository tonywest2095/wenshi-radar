"""历史数据：存在 docs/data/hist/*.csv，随每次运行提交进仓库。

这是本项目和"只看当下一眼"的工具最大的区别 —— 每天自己记账：
  · 估值记录 est.csv    ：每只基金每天收盘前最后一次估值
  · 估值误差 err.csv    ：净值公布后，估值 vs 真实净值的误差（用来给每只基金定"安全垫"）
  · 价差记录 spread.csv ：跨境 ETF 各组每次运行时的组内溢价差（用来算 z 分数）
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import config as C

EST_COLS = ["date", "code", "est", "est_time", "method"]
ERR_COLS = ["date", "code", "est", "nav", "err", "method"]
SPREAD_COLS = ["ts", "group", "spread", "hi", "lo"]
BASIS_COLS = ["ts", "date", "product", "contract", "pts", "annual", "days"]


class Store:
    def __init__(self, root: Path):
        self.dir = Path(root) / "data" / "hist"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _read(self, name, cols) -> pd.DataFrame:
        p = self.dir / name
        if p.exists():
            try:
                df = pd.read_csv(p, dtype={"code": str, "group": str})
                return df[[c for c in cols if c in df.columns]]
            except Exception as e:  # noqa: BLE001
                print(f"[warn] 历史文件 {name} 读不了，重建：{e}")
        return pd.DataFrame(columns=cols)

    def _write(self, name, df, date_col):
        cutoff = (date.today() - timedelta(days=C.HISTORY_KEEP_DAYS)).isoformat()
        df = df[df[date_col].astype(str) >= cutoff]
        df.to_csv(self.dir / name, index=False)

    # ---------------------------------------------------------------- 估值与误差
    def record_estimates(self, rows: list[dict]):
        """rows: [{date, code, est, est_time, method}]；同一基金同一天只留最新一条。"""
        if not rows:
            return
        df = pd.concat([self._read("est.csv", EST_COLS), pd.DataFrame(rows, columns=EST_COLS)])
        df = df.drop_duplicates(["date", "code", "method"], keep="last")
        self._write("est.csv", df, "date")

    def settle_errors(self, navs: dict[str, tuple[float, str]]) -> int:
        """navs: {code: (净值, 净值日期)}。把已公布净值的估值记录结算成误差样本，返回新增条数。"""
        est = self._read("est.csv", EST_COLS)
        err = self._read("err.csv", ERR_COLS)
        done = set(zip(err["date"].astype(str), err["code"].astype(str), err["method"].astype(str)))
        new = []
        for r in est.itertuples(index=False):
            nv = navs.get(str(r.code))
            if not nv or not nv[0] or str(nv[1]) != str(r.date):
                continue
            key = (str(r.date), str(r.code), str(r.method))
            if key in done:
                continue
            new.append(dict(date=r.date, code=r.code, est=r.est, nav=nv[0],
                            err=float(r.est) / nv[0] - 1, method=r.method))
        if new:
            err = pd.concat([err, pd.DataFrame(new, columns=ERR_COLS)])
            self._write("err.csv", err, "date")
        return len(new)

    def error_stats(self, method: str) -> dict[str, dict]:
        """每只基金：样本数、平均误差（系统性偏差）、|误差| 的 90 分位（安全垫）。"""
        err = self._read("err.csv", ERR_COLS)
        err = err[err["method"].astype(str) == method]
        out = {}
        for code, g in err.groupby("code"):
            e = g["err"].astype(float).tail(60)
            out[str(code)] = dict(n=int(len(e)), bias=float(e.mean()),
                                  p90=float(e.abs().quantile(C.LOF_ERR_QUANTILE)))
        return out

    # ---------------------------------------------------------------- 代码池缓存（列表接口被限流时的兜底）
    def save_universe(self, name: str, codes: list[str]):
        import json
        if codes:
            (self.dir / f"universe_{name}.json").write_text(json.dumps(sorted(set(codes))), encoding="utf-8")

    def load_universe(self, name: str) -> list[str]:
        import json
        p = self.dir / f"universe_{name}.json"
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        except ValueError:
            return []

    # ---------------------------------------------------------------- 跨境 ETF 价差
    def record_spreads(self, rows: list[dict]):
        if not rows:
            return
        df = pd.concat([self._read("spread.csv", SPREAD_COLS), pd.DataFrame(rows, columns=SPREAD_COLS)])
        df = df.drop_duplicates(["ts", "group"], keep="last")
        self._write("spread.csv", df, "ts")

    def spread_stats(self) -> dict[str, dict]:
        df = self._read("spread.csv", SPREAD_COLS)
        out = {}
        for g, d in df.groupby("group"):
            s = d["spread"].astype(float).tail(200)
            out[str(g)] = dict(n=int(len(s)), mean=float(s.mean()), std=float(s.std(ddof=0)) if len(s) > 1 else 0.0)
        return out

    # ---------------------------------------------------------------- 期指贴水历史
    def record_basis(self, rows: list[dict]):
        """rows: [{ts, date, product, contract, pts(贴水点数, 正=贴水), annual, days}]"""
        if not rows:
            return
        df = pd.concat([self._read("basis.csv", BASIS_COLS), pd.DataFrame(rows, columns=BASIS_COLS)])
        df = df.drop_duplicates(["ts", "contract"], keep="last")
        self._write("basis.csv", df, "date")

    def basis_history(self, days: int = 120, min_days_left: int = 14) -> dict:
        """每个品种、每个合约每天最后一次采样的 (日期, 年化, 点数)。剩余天数太少的点不要（年化会被放大）。"""
        df = self._read("basis.csv", BASIS_COLS)
        if df.empty:
            return {}
        df = df[df["days"].astype(int) >= min_days_left].sort_values("ts")
        df = df.groupby(["product", "contract", "date"], as_index=False).last()
        out: dict = {}
        for (prod, con), g in df.groupby(["product", "contract"]):
            g = g.tail(days)
            out.setdefault(str(prod), {})[str(con)] = [
                [str(r.date), round(float(r.annual), 5), round(float(r.pts), 2)] for r in g.itertuples()]
        return out
