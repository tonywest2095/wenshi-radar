"""核心计算与解析器单测：python -m pytest -q"""
from datetime import date

import pytest

from wenwen import basis, cbond, config as C, lof, net, oil, options, qdii
from wenwen.store import Store


# ---------------------------------------------------------------- 解析器
def test_parse_fund_status():
    text = ('var reData={datas:[["161226","白银LOF","商品型","1.5998","2026-07-30","限大额","开放赎回",'
            '"","10","1000.00","","","0.12%"]],record:"1",pages:"1"};')
    d = net.parse_fund_status(text)["161226"]
    assert d["nav"] == 1.5998 and d["nav_date"] == "2026-07-30"
    assert d["limit"] == 1000 and d["fee"] == pytest.approx(0.0012)


def test_parse_fundgz():
    t = 'jsonpgz({"fundcode":"161725","name":"x","jzrq":"2026-12-10","dwjz":"0.5376","gsz":"0.5660","gszzl":"5.28","gztime":"2026-12-11 14:40"});'
    d = net.parse_fundgz(t)
    assert d["est"] == 0.566 and d["nav_date"] == "2026-12-10"
    assert net.parse_fundgz('jsonpgz();') is None


def test_parse_sina_ff():
    t = 'var hq_str_nf_IF2612="3900.0,3960.0,3890.0,3950.2,12345,1.2e10,150000,0,0";\nvar hq_str_nf_IH2612="";'
    d = net.parse_sina_ff(t)
    assert d["IF2612"]["price"] == 3950.2 and d["IF2612"]["oi"] == 150000
    assert "IH2612" not in d


def test_parse_option_t():
    t = ('x({"result":{"data":{"up":[["1","10.0","10.2","10.4","2","300","0.1","4000","io2612C4000"]],'
         '"down":[["3","50.0","50.4","50.8","4","500","-1","io2612P4000"]]}}})')
    r = net.parse_sina_option_t(t)[0]
    assert r["strike"] == 4000 and r["c_bid"] == 10 and r["p_ask"] == 50.8


def test_secid():
    assert net.secid("161226") == "0.161226"
    assert net.secid("501018") == "1.501018"
    assert net.secid("113050") == "1.113050"
    assert net.secid("123100") == "0.123100"
    assert net.secid("600000") == "1.600000"


# ---------------------------------------------------------------- ① LOF
def _st(**k):
    base = dict(type="指数型-股票", nav=1.0, nav_date="2026-12-10", sub_status="开放申购",
                red_status="开放赎回", limit=1e11)
    base.update(k)
    return base


def test_lof_premium_opportunity():
    q = dict(code="160001", name="A", price=1.05, amount=1e7)
    r = lof.evaluate(q, _st(), dict(est=1.0, est_time="2026-12-11 14:58"), {})
    # 5% 溢价 − 1.2% 申购费 − 0.03% 佣金 − 0.5% 安全垫
    assert r["premium"] == pytest.approx(0.05)
    assert r["net"] == pytest.approx(0.05 - C.LOF_SUB_FEE - C.STOCK_COMMISSION - 0.005)
    assert r["action"].startswith("溢价")


def test_lof_suspended_subscription_no_action():
    q = dict(code="160001", name="A", price=1.10, amount=1e7)
    r = lof.evaluate(q, _st(sub_status="暂停申购"), dict(est=1.0), {})
    assert r["action"] is None


def test_lof_learned_buffer_and_bias():
    q = dict(code="160001", name="A", price=1.03, amount=1e7)
    errs = {"160001": dict(n=30, bias=0.01, p90=0.004)}     # 估值长期偏高 1%
    r = lof.evaluate(q, _st(), dict(est=1.01), errs)
    assert r["learned"] and r["buffer"] == 0.004
    assert r["value"] == pytest.approx(1.0, abs=1e-4)          # 1.01 / 1.01
    assert r["premium"] == pytest.approx(0.03, abs=1e-3)


def test_lof_limit_per_account():
    q = dict(code="160001", name="A", price=1.10, amount=1e7)
    r = lof.evaluate(q, _st(limit=1000), dict(est=1.0), {})
    assert r["per_acct"] == round(1000 * r["net"]) and r["per_acct_basis"] == "按单户限额"


# ---------------------------------------------------------------- ② 油气
def test_oil_estimate():
    f = dict(basket={"XOP": 1.0})
    closes = {"XOP": {"2026-12-08": 100, "2026-12-09": 102, "2026-12-10": 110},
              "CNY=X": {"2026-12-08": 7.0, "2026-12-10": 7.07}}
    e = oil.estimate(f, 1.0, "2026-12-08", closes)
    assert e["target_date"] == "2026-12-10"
    assert e["est_close"] == pytest.approx(1.0 * 1.10 * 1.01)


def test_oil_live_adjust():
    f = dict(basket={"USO": 1.0})
    closes = {"USO": {"2026-12-09": 70, "2026-12-10": 70}, "CL=F": {"2026-12-10": 60, "2026-12-11": 61.2},
              "CNY=X": {"2026-12-09": 7.0, "2026-12-10": 7.0}}
    e = oil.estimate(f, 2.0, "2026-12-09", closes)
    assert e["est_close"] == pytest.approx(2.0)
    assert e["est_live"] == pytest.approx(2.0 * 1.02)


# ---------------------------------------------------------------- ③ 跨境 ETF
def test_qdii_groups_and_signal():
    assert qdii.group_of("纳指ETF") == "nasdaq100"
    assert qdii.group_of("纳指科技ETF") == "nasdaq_tech"
    assert qdii.group_of("恒生科技ETF") == "hstech"
    etfs = [dict(code="1", name="纳指ETF", price=1.10, iopv=1.0, amount=1e9, chg=0, data_date=""),
            dict(code="2", name="纳斯达克ETF", price=1.08, iopv=1.0, amount=1e9, chg=0, data_date=""),
            dict(code="3", name="纳指100ETF", price=1.20, iopv=1.0, amount=1e5, chg=0, data_date="")]   # 成交太小不参与
    page, rec = qdii.build(etfs, {}, "2026-12-11 10:00")
    g = page["groups"][0]
    assert g["hi"] == "1" and g["lo"] == "2" and g["spread"] == pytest.approx(0.02)
    assert g["signal"] and rec[0]["group"] == "nasdaq100"


# ---------------------------------------------------------------- ④ 可转债
def test_cb_counts_and_flags():
    up, down = cbond.clause_counts([13.5] * 16 + [12] * 14, 10.0)
    assert up == 16 and down == 0
    b = dict(code="113001", name="X转债", price=120.0, premium=0.05, stock_name="*ST某", stock_price=12,
             conv_price=10, put_trigger=7, maturity_price=110, stock_code="600001")
    r = cbond.evaluate(b, dict(rating="AA", expire="2029-01-01"), [13.5] * 30, date(2026, 12, 11))
    assert r["dl"] == pytest.approx(125.0)
    assert any("强赎" in x for x in r["risk"]) and "ST 正股" in r["risk"]


# ---------------------------------------------------------------- ⑤ 期指贴水
def test_third_friday_and_months():
    assert basis.third_friday(2026, 12) == date(2026, 12, 18)
    m = basis.contract_months(date(2026, 12, 11))
    assert [x[0] for x in m] == ["2612", "2701", "2703", "2706"]
    m2 = basis.contract_months(date(2026, 12, 21))           # 12 月合约已到期
    assert [x[0] for x in m2] == ["2701", "2702", "2703", "2706"]


def test_basis_annual_and_roll():
    months = [("2612", date(2026, 12, 18)), ("2701", date(2027, 1, 15))]
    quotes = {"IM2612": dict(price=6490.0, oi=1), "IM2701": dict(price=6440.0, oi=1)}
    spots = {"000852": 6500.0}
    page = basis.build(months, quotes, spots, date(2026, 12, 11))
    im = next(p for p in page["products"] if p["code"] == "IM")
    r0, r1 = im["rows"]
    assert r0["annual"] == pytest.approx(10 / 6500 * 365 / 7)
    assert r1["roll_points"] == 50 and r1["roll_annual"] == pytest.approx(50 / 6500 * 365 / 28)


def test_dividend_season():
    assert basis.spans_dividend_season(date(2027, 4, 1), date(2027, 6, 18))
    assert not basis.spans_dividend_season(date(2026, 12, 1), date(2027, 3, 19))


# ---------------------------------------------------------------- ⑥ 期权
def test_option_parity_and_margin():
    rows = [dict(strike=k, c_bid=c, c_ask=c, c_last=c, p_bid=p, p_ask=p, p_last=p, c_oi=1, p_oi=1)
            for k, c, p in [(3900, 120, 40), (4000, 60, 80), (4100, 25, 145)]]
    f = options.implied_forward(rows, 4000)
    assert f == pytest.approx(3980)                      # 三档 F 分别是 3980/3980/3980
    m = options.put_margin_points(40, 4000, 3900)        # 40 + max(480 − 100, 0.5×3900×0.12=234)
    assert m == pytest.approx(40 + 380)


# ---------------------------------------------------------------- 历史记账
def test_store_error_learning(tmp_path):
    s = Store(tmp_path)
    s.record_estimates([dict(date="2026-12-10", code="160001", est=1.01, est_time="x", method="fundgz")])
    assert s.settle_errors({"160001": (1.0, "2026-12-09")}) == 0       # 日期对不上不结算
    assert s.settle_errors({"160001": (1.0, "2026-12-10")}) == 1
    assert s.settle_errors({"160001": (1.0, "2026-12-10")}) == 0       # 不重复结算
    st = s.error_stats("fundgz")["160001"]
    assert st["n"] == 1 and st["bias"] == pytest.approx(0.01)


def test_demo_run(tmp_path):
    from wenwen.__main__ import main
    assert main(["--demo", "--out", str(tmp_path)]) == 0
    for n in ("home", "lof", "oil", "qdii", "cb", "basis", "option", "meta"):
        assert (tmp_path / "data" / f"{n}.json").exists()


def test_full_date():
    assert net.full_date("12-10", date(2026, 12, 13)) == "2026-12-10"
    assert net.full_date("12-31", date(2027, 1, 2)) == "2026-12-31"
    assert net.full_date("2026-12-10") == "2026-12-10"
    assert net.full_date("") is None


def test_cb_fallback(monkeypatch):
    info = {"113001": dict(active=True, conv_price=10.0, stock_code="600001", name="X转债", stock_name="X",
                           put_trigger=None, redeem_trigger=None)}

    def fake(secids, fields, batch=80):
        return [dict(f12="113001", f2=120.0, f3=1.0, f6=1e7, f14="X转债")] if "1.113001" in secids \
            else [dict(f12="600001", f2=11.0, f3=2.0, f14="X")]
    monkeypatch.setattr(net, "em_ulist_many", fake)
    q = cbond.quotes_from_info(info)[0]
    assert q["conv_value"] == pytest.approx(110) and q["premium"] == pytest.approx(120 / 110 - 1)
    assert q["redeem_trigger"] == pytest.approx(13.0)


def test_parse_fund_mobile():
    d = net.parse_fund_mobile({"Datas": [{"FCODE": "161725", "GSZ": "0.8812", "GZTIME": "2026-12-11 15:00",
                                          "NAV": "0.8700", "PDATE": "2026-12-10"}, {"FCODE": "161130", "GSZ": "--"}]})
    assert d["161725"]["est"] == 0.8812 and "161130" not in d


def test_parse_tencent():
    p = ["51", "白银LOF", "161226"] + ["0"] * 40
    p[3], p[32], p[37], p[30] = "1.234", "1.5", "2345.6", "20261211150003"
    d = net.parse_tencent('v_sz161226="' + "~".join(p) + '";')["161226"]
    assert d["f2"] == 1.234 and d["f6"] == 23456000 and d["date"] == "20261211"


def test_parse_sina_fund():
    t = 'var hq_str_fu_161226="白银基金,14:58:00,1.2345,1.2200,1.5000,0,1.19,2026-12-11";'
    d = net.parse_sina_fund(t)["161226"]
    assert d["est"] == 1.2345 and d["est_time"] == "2026-12-11 14:58:00"


def test_basis_monthly_and_contango():
    months = [("2612", date(2026, 12, 18)), ("2703", date(2027, 3, 19))]
    quotes = {"IC2612": dict(price=6487.8), "IC2703": dict(price=6302.0)}
    page = basis.build(months, quotes, {"000905": 6486.88}, date(2026, 12, 11))
    ic = next(p for p in page["products"] if p["code"] == "IC")
    near, far = ic["rows"]
    assert near["status"] == "升水" and "status_note" in near
    assert far["status"] == "贴水" and far["monthly_pts"] == pytest.approx(184.88 / 98 * 30)   # 与夜航船截图 56.60 一致


def test_basis_history(tmp_path):
    s = Store(tmp_path)
    s.record_basis([dict(ts="2026-12-14 10:00", date="2026-12-14", product="IC", contract="IC2703", pts=180, annual=0.11, days=95),
                    dict(ts="2026-12-14 15:00", date="2026-12-14", product="IC", contract="IC2703", pts=170, annual=0.10, days=95),
                    dict(ts="2026-12-14 15:00", date="2026-12-14", product="IC", contract="IC2612", pts=5, annual=0.3, days=4)])
    h = s.basis_history()
    assert h["IC"]["IC2703"] == [["2026-12-14", 0.1, 170.0]] and "IC2612" not in h["IC"]


def test_oil_calibration_recovers_position():
    import random
    rnd = random.Random(1)
    days = [f"2026-10-{d:02d}" for d in range(1, 31)] + [f"2026-11-{d:02d}" for d in range(1, 31)]
    xop, v = {}, 100.0
    for d in days:
        v *= 1 + rnd.uniform(-0.03, 0.03)
        xop[d] = v
    closes = {"XOP": xop, "CNY=X": {d: 7.0 for d in days}}
    navs, n = [(days[0], 1.0)], 1.0
    for d0, d1 in zip(days, days[1:]):
        n *= 1 + 0.9 * (xop[d1] / xop[d0] - 1) + rnd.uniform(-0.0005, 0.0005)
        navs.append((d1, n))
    c = oil.calibrate({"XOP": 1.0}, navs, closes)
    assert c["pos"] == pytest.approx(0.9, abs=0.01) and c["used"] and c["err_fit"] < c["err_full"]
    e = oil.estimate(dict(basket={"XOP": 1.0}), 1.0, days[-2], closes, pos=c["pos"])
    assert e["est_close"] == pytest.approx(1 + c["pos"] * (xop[days[-1]] / xop[days[-2]] - 1))


def test_oil_calibration_not_used_when_no_better():
    days = [f"2026-11-{d:02d}" for d in range(1, 31)]
    xop, v = {}, 100.0
    for i, d in enumerate(days):
        v *= 1.01 if i % 2 else 0.99
        xop[d] = v
    closes = {"XOP": xop, "CNY=X": {d: 7.0 for d in days}}
    navs = [(d, xop[d] / 100) for d in days]                  # 净值完全跟随 → 满仓
    c = oil.calibrate({"XOP": 1.0}, navs, closes)
    assert c["pos"] == pytest.approx(1.0, abs=1e-6) and not c["used"]


def test_parse_nav_history():
    assert net.parse_em_lsjz({"Data": {"LSJZList": [{"FSRQ": "2026-12-17", "DWJZ": "0.8680"}]}}) == [("2026-12-17", 0.868)]
    assert net.parse_sina_nav({"result": {"data": {"data": [{"fbrq": "2026-12-17 00:00:00", "jjjz": "0.868"}]}}}) == [("2026-12-17", 0.868)]
