"""稳稳雷达 · 低风险收益雷达 —— 全部可调参数集中在这里。改阈值、改分组只动这一个文件。"""

# ----------------------------------------------------------------- 网络
REQUEST_TIMEOUT = 15
REQUEST_RETRIES = 2
REQUEST_PAUSE = (0.15, 0.4)      # 每次请求后随机停顿（秒），对数据源客气一点
WORKERS = 6                      # 逐只取估值时的并发数

# ----------------------------------------------------------------- 通用交易成本
STOCK_COMMISSION = 0.0003        # 场内买卖佣金（单边），按万三估；你的实际费率更低就改小
CASH_ANNUAL = 0.015              # 闲钱年化（逆回购/货基）参考值，取不到实时逆回购利率时用

# ----------------------------------------------------------------- ① LOF 折溢价
LOF_MIN_AMOUNT = 50e4            # 场内成交额低于 50 万的 LOF 不看（流动性太差，卖不出去）
LOF_SUB_FEE = 0.012              # 场内申购费（多数股票型 1.2%~1.5%，指数型常见 1.0%~1.2%）
LOF_REDEEM_FEE = 0.005           # 持有满 7 天赎回费（多数 0.5%；不满 7 天 1.5%）
LOF_BUFFER = {"qdii": 0.015, "other": 0.005}   # 没有足够历史误差样本时用的安全垫
LOF_ERR_MIN_SAMPLES = 10         # 估值误差样本达到 N 个，才用"该基金自己的历史误差"替代默认安全垫
LOF_ERR_QUANTILE = 0.9           # 安全垫 = 历史 |误差| 的 90 分位
LOF_UNLIMITED = 1e10             # 日累计限定金额大于它视为不限购

# ----------------------------------------------------------------- ② 油气 QDII 代理估值
# 方法：最新净值 ×（代理篮子自净值日以来的美元涨跌）×（汇率变化）。
# 代理篮子按基金合同的业绩基准/主要持仓选取，conf=代理贴合度（高/中/低），实际误差看页面上的"历史误差"。
OIL_FUNDS = [
    dict(code="162411", name="华宝油气", basket={"XOP": 1.0}, conf="高",
         note="基准为标普油气开采与生产精选行业指数，XOP 跟踪同一指数"),
    dict(code="162719", name="广发石油", basket={"IEO": 1.0}, conf="高",
         note="基准为道琼斯美国石油开发与生产指数，IEO 跟踪同一指数"),
    dict(code="160416", name="石油基金", basket={"IXC": 1.0}, conf="中",
         note="基准为标普全球石油指数，用全球能源股 IXC 近似"),
    dict(code="501018", name="南方原油", basket={"USO": 0.6, "BNO": 0.4}, conf="中",
         note="主要持有原油期货 ETF，用 WTI(USO)/布伦特(BNO) 6:4 近似"),
    dict(code="160723", name="嘉实原油", basket={"USO": 0.6, "BNO": 0.4}, conf="中",
         note="主要持有原油期货 ETF，用 WTI(USO)/布伦特(BNO) 6:4 近似"),
    dict(code="161129", name="易方达原油", basket={"USO": 0.5, "BNO": 0.5}, conf="中",
         note="主要持有原油期货 ETF，用 WTI(USO)/布伦特(BNO) 各半近似"),
]
FX_TICKER = "CNY=X"              # 美元兑人民币（Yahoo）

# ----------------------------------------------------------------- ③ 跨境 ETF 同指数价差轮动
# 名称命中 include 任一关键词、且不含 exclude 关键词，就归入该组。顺序有意义：先匹配先归组。
QDII_GROUPS = [
    dict(key="nasdaq_tech", name="纳指科技", include=["纳指科技", "纳斯达克科技"], exclude=[]),
    dict(key="nasdaq100", name="纳斯达克100", include=["纳指", "纳斯达克"], exclude=["科技", "生物", "医疗"]),
    dict(key="sp500", name="标普500", include=["标普500", "标普ETF"], exclude=["生物", "消费", "信息", "红利"]),
    dict(key="nikkei", name="日经225", include=["日经"], exclude=[]),
    dict(key="dax", name="德国DAX", include=["德国"], exclude=[]),
    dict(key="hstech", name="恒生科技", include=["恒生科技", "恒生互联网", "港股科技"], exclude=[]),
    dict(key="hsi", name="恒生指数", include=["恒生ETF", "恒生指数"], exclude=["科技", "医疗", "红利", "国企", "消费"]),
    dict(key="china_internet", name="中概互联", include=["中概互联", "中国互联"], exclude=[]),
    dict(key="saudi", name="沙特", include=["沙特"], exclude=[]),
    dict(key="france", name="法国CAC40", include=["法国"], exclude=[]),
]
QDII_EXTRA_KEYWORDS = ["美国", "道琼斯", "亚太", "东南亚", "东京", "英国", "印度", "巴西", "港股", "香港", "H股"]
QDII_MIN_AMOUNT = 2000e4         # 组内只比较成交额 ≥ 2000 万的 ETF（太小的换仓冲击成本高）
QDII_SWITCH_SPREAD = 0.010       # 组内溢价差 ≥ 1.0% 才提示换仓（已远大于双边佣金+价差）
QDII_Z_MIN_SAMPLES = 20          # 历史价差样本够 20 个才计算 z 分数

# ----------------------------------------------------------------- ④ 可转债
CB_MIN_PRICE = 50                # 低于它基本是数据异常
CB_TOP_N = 20                    # 双低候选展示数量
CB_EXCLUDE_ST = True
CB_REDEEM_DAYS = (15, 30)        # 常见强赎条款：30 个交易日中 15 日正股价 ≥ 转股价 130%
CB_REVISE_RATIO = 0.85           # 常见下修条款：正股价 < 转股价 85%（各债不同，仅作参考）
CB_CHECK_HIST_RATIO = (0.90, 1.20)  # 正股/转股价比值落在此区间之外的才去拉 30 日正股K线做计数
CB_MAX_HIST = 120                # 最多拉多少只正股的历史（控制请求数）

# ----------------------------------------------------------------- ⑤ 股指期货贴水
FUTURES = [
    dict(code="IF", name="沪深300", index_secid="1.000300", mult=300, opt="io"),
    dict(code="IH", name="上证50", index_secid="1.000016", mult=300, opt="ho"),
    dict(code="IC", name="中证500", index_secid="1.000905", mult=200, opt=None),
    dict(code="IM", name="中证1000", index_secid="1.000852", mult=200, opt="mo"),
]
DIVIDEND_SEASON = (5, 8)         # 5~8 月是 A 股分红高峰，IH/IF 期间到期合约的贴水大头是分红
# 可选：手工填各合约到期前的预期分红点数，例如 {"IH2606": 38.5}。填了就算"扣分红后的真实贴水"。
DIVIDEND_POINTS: dict[str, float] = {}

# ----------------------------------------------------------------- ⑥ 期权卖沽
OPT_MARGIN_RATE = 0.12           # 中金所股指期权保证金调整系数（随期货保证金调整，按 12% 估）
OPT_MIN_GUARANTEE = 0.5          # 最低保障系数
OPT_OTM_RANGE = (0.0, 0.12)      # 只看虚值 0%~12% 的看跌期权
OPT_MIN_DAYS = 3                 # 剩余天数少于 3 天的合约不看（gamma 风险太大）

# ----------------------------------------------------------------- 历史数据保留
HISTORY_KEEP_DAYS = 400
