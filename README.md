# 稳稳雷达 · 低风险收益一站看

这个工具箱专门找「同一资产两个价格之间的偏差」，把散落在各处的低风险收益放到一个页面上看。

**网页：<https://tonywest2095.github.io/wenwen-radar/>**

## 七个页面

| 页面 | 看什么 | 和一般工具的不同 |
|---|---|---|
| 总览 · 闲钱收益雷达 | 逆回购、期指贴水、卖沽换算成同一口径（年化、锁定期、风险） | 先按风险排序，再按年化排序，避免高风险的高年化排到前面 |
| LOF 折溢价 | 场内价格和估值的偏差 | 净空间 = 溢价 − 申购/赎回费 − 佣金 − 安全垫；**每天记录估值误差，自动学习每只基金的安全垫**；算出单户能赚多少 |
| 油气 QDII | 原油、油气 LOF 的估值 | 用代理篮子、汇率、原油期货盘中修正，公式公开；记录历史误差，用来判断估值可信度 |
| 跨境 ETF | 同一指数的几只 ETF 之间的溢价差 | 绝对溢价不准，就看**组内相对价差**，提示从高溢价那只换到低溢价那只；积累历史后计算 z 分数 |
| 可转债 | 双低排序 | 加了强赎计数、下修条件计数、回售提示；排除 ST、低评级、临近到期等有雷的标的 |
| 期指贴水 | IF / IH / IC / IM 的年化贴水 | **分红季提示**（可以填分红点数，算出扣除分红后的真实贴水）；计算远月额外年化，作为移仓助手 |
| 期权卖沽 | IO / MO / HO 卖出看跌期权的收益 | 给出现金担保和保证金两种年化口径；**用期权平价反推隐含贴水，再和期货对比** |

每个页面顶部都有「计算逻辑」，展开就能看到公式和假设。

## 运行方式

由 GitHub Actions 运行，结果写进 `docs/data/`，由 GitHub Pages 展示。

**定时由两套机制负责：**

1. **主力：外部定时器（cron-job.org）**，到点准时调用 GitHub 接口触发运行，设置方法见下一节。
2. **备用：GitHub 自带定时**。高峰期它常晚 1–2 小时甚至跳过，所以只当保险，时间错开整点、半点（:07、:37）。

程序会自动跳过 10 分钟内的重复运行，飞书摘要每天只推一次，两套同时存在也不会重复推送。

| 北京时间（交易日） | 做什么 |
|---|---|
| 9:45 – 14:50，约每 30 分钟 | 更新全部页面 |
| 15:10 | 收盘更新，并推送飞书摘要 |
| 22:30 | 用当天公布的净值结算估值误差（LOF 安全垫的学习数据） |

- 非交易日自动跳过。
- 修改 `wenwen/`、工作流或依赖后推送到 main，会自动跑一次。
- 手动运行：Actions → 稳稳雷达 → Run workflow。`force=yes` 表示非交易日也生成；`push=yes` 表示推送飞书。

## 外部定时器（cron-job.org）

**第 1 步：生成只能触发本仓库的令牌**

GitHub 头像 → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token：

- Repository access：Only select repositories → `wenwen-radar`
- Permissions → Repository permissions → **Actions：Read and write**（其余保持 No access）
- 有效期最长一年，到期前记得续期

**第 2 步：在 cron-job.org 建任务**

每个任务都按下面设置：

- URL：`https://api.github.com/repos/tonywest2095/wenwen-radar/actions/workflows/radar.yml/dispatches`
- 请求方法：`POST`
- 请求头：
  - `Authorization: Bearer <你的令牌>`
  - `Accept: application/vnd.github+json`
  - `Content-Type: application/json`
- 请求体：`{"ref":"main","inputs":{"push":"no","force":"no"}}`
- 时区：`Asia/Shanghai`，只选周一至周五

| 任务 | 时间 | 请求体里的 push |
|---|---|---|
| 盘中 | 10、11、13、14 点的 0 分和 30 分 | no |
| 开盘后 | 9:45 | no |
| 尾盘 | 14:50 | no |
| 收盘 | 15:10 | **yes** |
| 夜间结算 | 22:30 | no |

调用成功时，GitHub 返回 HTTP 204（没有内容）。

## 数据来源与容错

全部使用免费公开接口。东方财富会对境外服务器（GitHub Actions）严重限流，所以按「能用别的就不用东财」的原则安排：

| 数据 | 主来源 | 备用 |
|---|---|---|
| LOF、指数、逆回购、油气基金的场内价格 | 腾讯行情 | 东财 |
| 基金盘中估值 | 天天基金批量接口 | 新浪基金估值 → 天天逐只 |
| 基金净值、申购状态、限额 | 天天基金 | — |
| 跨境 ETF 的 IOPV | 东财（多个节点轮换） | — |
| 可转债比价（转股价、溢价率） | 东财 | 数据中心条款 + 实时价自行计算 |
| 可转债条款、评级、到期日 | 东财数据中心（缓存） | 上一次的缓存 |
| 正股日 K 线（强赎、下修计数） | 腾讯（每天只拉一次） | 东财 |
| 股指期货、股指期权 | 新浪 | — |
| 油气代理资产、汇率、原油期货 | Yahoo | — |

某个来源挂了，只影响对应页面：该页保留上一次的数据，页面右上角提示「N 个模块本次未更新」。

## 一次性设置（已完成）

1. Settings → Pages：分支选 `main`，目录选 `/docs`。
2. Settings → Secrets and variables → Actions → Repository secrets：添加 `FEISHU_WEBHOOK`；如果机器人开了签名校验，再加 `FEISHU_SECRET`。

## 目录结构

```
wenwen/            程序
  config.py        所有阈值、费率、分组、代理篮子 —— 调参只改这里
  net.py           数据接口（请求与解析分开，解析可单测）
  lof.py  oil.py  qdii.py  cbond.py  basis.py  options.py  home.py   七个页面的计算
  store.py         历史记账：估值误差、价差历史、代码池缓存
  demo.py          演示数据
docs/              网页（index.html / app.js / style.css）
docs/data/         每次运行生成的数据；hist/ 下是历史记账，请勿手动删除
tests/             单测
```

## 本地运行

```bash
pip install -r requirements.txt
python -m wenwen --demo --out /tmp/demo   # 演示数据，不联网，不要输出到 docs
python -m wenwen --out docs --force       # 真实数据
python -m pytest -q                       # 单测
```

## 已知限制

- 数据按批次定时抓取，不是逐笔实时行情。
- 股指期货、期权的到期日按每月第三个周五计算，遇到节假日顺延的情况没有处理。
- 油气基金的代理篮子是近似值，误差以页面上的「历史误差」为准。
- 可转债下修条件按常见的 85% 估算，各只转债以公告为准。
- LOF 的自学习安全垫，要每只基金积累 10 个误差样本（约两周）后才生效。

## 免责声明

本项目只是公式计算加统计提示，不构成投资建议。套利同样有风险：到账期间价格会变化，还可能遇到限购、停牌、估值偏差或保证金不足。
