/* 稳稳雷达 · 低风险收益雷达 —— 纯前端渲染，数据来自 data/*.json（由 GitHub Actions 定时生成） */
const $ = (s, el = document) => el.querySelector(s);
const cache = {};
async function load(name) {
  if (!cache[name]) {
    cache[name] = fetch(`data/${name}.json?t=${Date.now() / 6e4 | 0}`).then(r => r.ok ? r.json() : null).catch(() => null);
  }
  return cache[name];
}

/* ---------- 格式化 ---------- */
const isNum = v => typeof v === 'number' && isFinite(v);
const pct = (v, nd = 2, color = true) => {
  if (!isNum(v)) return '<span class="muted">—</span>';
  const s = (v * 100).toFixed(nd) + '%';
  const c = !color ? '' : v > 0 ? 'up' : v < 0 ? 'down' : '';
  return `<span class="num ${c}">${v > 0 && color ? '+' : ''}${s}</span>`;
};
const pctPlain = (v, nd = 2) => isNum(v) ? `<span class="num">${(v * 100).toFixed(nd)}%</span>` : '<span class="muted">—</span>';
const num = (v, nd = 3) => isNum(v) ? `<span class="num">${v.toFixed(nd)}</span>` : '<span class="muted">—</span>';
const chg = v => isNum(v) ? pct(v / 100, 2) : '<span class="muted">—</span>';   // 东财涨跌幅单位是 %
const money = v => {
  if (!isNum(v)) return '<span class="muted">—</span>';
  if (Math.abs(v) >= 1e8) return `<span class="num">${(v / 1e8).toFixed(2)}亿</span>`;
  if (Math.abs(v) >= 1e4) return `<span class="num">${(v / 1e4).toFixed(0)}万</span>`;
  return `<span class="num">${v.toFixed(0)}</span>`;
};
const yuan = v => isNum(v) ? `<span class="num">¥${Math.round(v).toLocaleString()}</span>` : '<span class="muted">—</span>';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const nm = (name, code) => `<span class="nm">${esc(name)}</span><span class="cd">${esc(code)}</span>`;
const tag = (t, cls = '') => `<span class="tag ${cls}">${esc(t)}</span>`;
const h = html => { const d = document.createElement('div'); d.innerHTML = html; return d; };

function logic(title, items) {
  return `<details class="logic"><summary>${title}</summary><ul>${items.map(i => `<li>${i}</li>`).join('')}</ul></details>`;
}

/* ---------- 可排序表格 ---------- */
function table(cols, rows, { sortKey, desc = true, hl } = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'tw';
  let key = sortKey, dsc = desc;
  const val = (c, r) => c.sort ? c.sort(r) : r[c.k];
  function render() {
    const c = cols.find(c => c.k === key);
    const data = c ? [...rows].sort((a, b) => {
      const x = val(c, a), y = val(c, b);
      if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
      return (x > y ? 1 : x < y ? -1 : 0) * (dsc ? -1 : 1);
    }) : rows;
    wrap.innerHTML = `<table><thead><tr>${cols.map(c =>
      `<th data-k="${c.k}" class="${c.k === key ? 'sorted' + (dsc ? '' : ' asc') : ''} ${c.cls || ''}">${c.label}</th>`).join('')}</tr></thead>
      <tbody>${data.length ? data.map(r => `<tr class="${hl && hl(r) ? 'hl' : ''}">${cols.map(c =>
        `<td class="${c.cls || ''}">${c.f ? c.f(r) : esc(r[c.k])}</td>`).join('')}</tr>`).join('')
        : `<tr><td colspan="${cols.length}" class="empty">暂无数据</td></tr>`}</tbody></table>`;
    wrap.querySelectorAll('th').forEach(th => th.onclick = () => {
      const k = th.dataset.k; if (k === key) dsc = !dsc; else { key = k; dsc = true; } render();
    });
  }
  render();
  return wrap;
}

function searchBar(onInput, extra = '') {
  const d = h(`<div class="bar"><input placeholder="搜索名称或代码" type="search">${extra}</div>`).firstChild;
  d.querySelector('input').oninput = e => onInput(e.target.value.trim());
  return d;
}

function failCard(name) {
  const m = (window.META?.modules || {})[name];
  return h(`<div class="card err">这一页的数据本次没有更新成功${m?.error ? '：' + esc(m.error) : ''}。会在下一次定时运行时自动重试。</div>`);
}

/* ---------- 页面：总览 ---------- */
async function pageHome(v) {
  const [hm, lof, qd, cb] = await Promise.all([load('home'), load('lof'), load('qdii'), load('cb')]);
  if (!hm) return v.append(failCard('home'));
  v.append(h(`<h2>闲钱收益雷达<small>按风险从低到高，同风险内按年化排序</small></h2>`));
  const b = h(`<div class="card board">${hm.board.map(x => `
    <a class="row" href="#${x.tab}">
      <span class="tag k">${esc(x.kind)}</span>
      <span><b>${esc(x.title)}</b><div class="meta">锁定 ${esc(x.lock)} · 风险 ${esc(x.risk)} · ${esc(x.note)}</div></span>
      <span class="ann">${pctPlain(x.annual)}</span>
    </a>`).join('') || '<div class="empty">暂无数据</div>'}</div>`);
  v.append(b);
  const c = hm.cards;
  v.append(h(`<h2>各工具速览</h2><div class="grid">
    <a class="card kpi" href="#lof"><span class="t">LOF 扣成本后仍有空间</span><span class="v">${c.lof.opps} 只</span>
      <span class="d">${c.lof.best ? '最佳：' + esc(c.lof.best) : '暂无净空间 > 0 的机会'}</span></a>
    <a class="card kpi" href="#qdii"><span class="t">跨境 ETF 换仓信号</span><span class="v">${c.qdii.signals} 组</span>
      <span class="d">${c.qdii.top ? `价差最大：${esc(c.qdii.top.name)} ${(c.qdii.top.spread * 100).toFixed(2)}%` : '—'}</span></a>
    <a class="card kpi" href="#cb"><span class="t">可转债中位价</span><span class="v">${isNum(c.cb.median_price) ? c.cb.median_price.toFixed(1) : '—'}</span>
      <span class="d">共 ${c.cb.count ?? '—'} 只 · 双低第一：${esc(c.cb.pick || '—')}</span></a>
  </div>`));
  v.append(h(logic('这个页面在做什么？', [
    '把"闲钱放哪"的几种低风险选择换算成同一口径比较：年化收益、资金锁定期、风险等级。',
    '期指贴水按"用期货替代持有 ETF"计算，是相对 ETF 的增强收益；卖沽按"全额现金担保"计算。',
    '风险不同的收益不能只比数字：页面先按风险排序，再按年化排序。',
  ])));
}

/* ---------- 页面：LOF ---------- */
async function pageLof(v) {
  const d = await load('lof');
  if (!d) return v.append(failCard('lof'));
  v.append(h(`<h2>LOF 折溢价雷达<small>${d.stats.total} 只 · 实时估值 ${d.stats.live} 只 · 已学习误差 ${d.stats.learned} 只</small></h2>`));
  v.append(h(logic('计算逻辑', [
    '溢价率 = 场内现价 ÷ 估值 − 1。估值来自天天基金盘中估算；油气类用本站"代理估值"（见油气 QDII 页）；都没有时退回最新净值。',
    '<b>净空间</b> = 溢价 − 场内申购费(1.2%) − 佣金 − 安全垫；折价方向 = −溢价 − 赎回费(0.5%) − 佣金 − 安全垫。净空间 > 0 才算机会。',
    '<b>安全垫</b>：程序每天记录"估值 vs 真实净值"的误差。某只基金攒够 10 个样本后，用它自己误差的 90 分位作安全垫，并扣掉系统性偏差；样本不够时，QDII 用 1.5%、其他用 0.5%。',
    '<b>单户可赚</b>：限购的按单户日限额估算，不限购的按每 10 万元估算。申购到账需 T+2（QDII 常 T+3），期间价格会变，净空间是"预期"不是"锁定"。',
  ])));
  if (d.opps.length) {
    v.append(h(`<h2>扣完成本仍有空间<small>${d.opps.length} 只</small></h2>`));
    v.append(table([
      { k: 'name', label: '基金', f: r => nm(r.name, r.code) },
      { k: 'net', label: '净空间', f: r => pct(r.net) },
      { k: 'premium', label: '溢价率', f: r => pct(r.premium) },
      { k: 'per_acct', label: '单户可赚', f: r => `${yuan(r.per_acct)}<span class="cd">${esc(r.per_acct_basis)}</span>` },
      { k: 'action', label: '操作方向', cls: 'tl', f: r => esc(r.action) },
      { k: 'buffer', label: '安全垫', f: r => pctPlain(r.buffer) + (r.learned ? tag('自学习', 'g') : '') },
    ], d.opps, { sortKey: 'net' }));
  }
  v.append(h(`<h2>全部 LOF</h2>`));
  const holder = document.createElement('div');
  let q = '';
  const draw = () => {
    const rows = d.items.filter(r => !q || r.name.includes(q) || r.code.includes(q));
    holder.replaceChildren(table([
      { k: 'name', label: '基金', f: r => nm(r.name, r.code) + (r.qdii ? tag('QDII') : '') },
      { k: 'premium', label: '溢价率', f: r => pct(r.premium) },
      { k: 'price', label: '现价', f: r => num(r.price) },
      { k: 'value', label: '估值', f: r => num(r.value, 4) + (r.method === 'nav' ? tag('仅净值') : r.method === 'proxy' ? tag('代理估值', 'k') : '') },
      { k: 'chg', label: '涨跌', f: r => chg(r.chg) },
      { k: 'amount', label: '成交额', f: r => money(r.amount) },
      { k: 'nav', label: '净值/日期', f: r => `${num(r.nav, 4)}<span class="cd">${esc(r.nav_date || '')}</span>` },
      { k: 'limit', label: '申购', f: r => `${esc(r.sub_status || '—')}<span class="cd">${r.limit ? '限 ' + r.limit.toLocaleString() + ' 元' : ''}</span>` },
      { k: 'err_n', label: '误差样本', f: r => `<span class="num">${r.err_n}</span>` },
    ], rows, { sortKey: 'premium', hl: r => !!r.action }));
  };
  v.append(searchBar(s => { q = s; draw(); }), holder);
  draw();
}

/* ---------- 页面：油气 QDII ---------- */
async function pageOil(v) {
  const d = await load('oil');
  if (!d) return v.append(failCard('oil'));
  v.append(h(`<h2>油气 QDII 代理估值<small>净值滞后 1~2 天，用海外代理资产把估值"推"到今天</small></h2>`));
  v.append(h(logic('计算逻辑', [
    '收盘估值 = 最新净值 × (1 + 代理篮子自净值日以来的美元涨跌) × (1 + 美元兑人民币变化)。',
    '盘中修正：A 股交易时美股已收盘，但原油期货还在交易，原油类基金再乘上 WTI / 布伦特期货自美股收盘以来的涨跌。',
    '代理篮子按基金合同的业绩基准选取（贴合度"高"的是跟踪同一指数的美国 ETF）。每天记录收盘估值，净值公布后自动算误差，下方"历史误差"告诉你这个估值有多可信。',
    '<b>仓位校准</b>：基金不会 100% 满仓代理资产（要留现金应付赎回、持仓也不完全一样）。程序每天用过去约 60 个净值日拟合"净值涨跌 ≈ 仓位 × 代理篮子人民币涨跌"，估值改按拟合出的仓位计算。',
    '<b>启用条件</b>：校准后的日误差要比"按满仓算"小 5% 以上才启用，否则退回满仓。两种误差都写在表里，效果一目了然。',
    '原油 LOF 申购份额 T+3 才到账，期间油价波动大，这类套利需要比普通 LOF 留更多安全垫。',
  ])));
  const errTxt = e => e && e.n ? `<span class="num">${(e.p90 * 100).toFixed(2)}%</span><span class="cd">${e.n} 个样本 · 偏差 ${(e.bias * 100).toFixed(2)}%</span>` : '<span class="muted">积累中</span>';
  v.append(table([
    { k: 'name', label: '基金', f: r => nm(r.name, r.code) + tag('贴合度' + r.conf, r.conf === '高' ? 'g' : '') },
    { k: 'premium', label: '溢价(修正后)', f: r => pct(r.premium) },
    { k: 'price', label: '现价', f: r => num(r.price) },
    { k: 'est_live', label: '估值(修正后)', f: r => num(r.est_live, 4) },
    { k: 'est_close', label: '收盘估值', f: r => `${num(r.est_close, 4)}<span class="cd">美股 ${esc(r.target_date || '')}</span>` },
    { k: 'gz', label: '天天估值', f: r => num(r.gz, 4) },
    { k: 'nav', label: '净值/日期', f: r => `${num(r.nav, 4)}<span class="cd">${esc(r.nav_date || '')}</span>` },
    { k: 'pos', label: '仓位(校准)', sort: r => r.calib?.pos, f: r => {
        const c = r.calib;
        if (!c) return '<span class="muted">积累中</span>';
        return `<span class="num">${(c.pos * 100).toFixed(1)}%</span>${c.used ? tag('已启用', 'g') : tag('未启用')}`
          + `<span class="cd">日误差 ${(c.err_fit * 100).toFixed(2)}% · 满仓 ${(c.err_full * 100).toFixed(2)}% · ${c.n} 天</span>`;
      } },
    { k: 'ret_usd', label: '代理涨跌', f: r => pct(r.ret_usd) },
    { k: 'live_adj', label: '期货修正', f: r => pct(r.live_adj) },
    { k: 'err', label: '历史误差(90分位)', sort: r => r.err_proxy?.p90, f: r => errTxt(r.err_proxy) },
    { k: 'sub_status', label: '申购', f: r => `${esc(r.sub_status || '—')}<span class="cd">${r.limit ? '限 ' + r.limit.toLocaleString() + ' 元' : ''}</span>` },
  ], d.items, { sortKey: 'premium' }));
  v.append(h(`<h2>代理篮子</h2><div class="card">${d.items.map(r =>
    `<div style="margin:6px 0"><b>${esc(r.name)}</b> <span class="muted">${esc(r.basket)}</span><div class="muted" style="font-size:12px">${esc(r.note)}</div></div>`).join('')}</div>`));
}

/* ---------- 页面：跨境 ETF ---------- */
async function pageQdii(v) {
  const d = await load('qdii');
  if (!d) return v.append(failCard('qdii'));
  v.append(h(`<h2>跨境 ETF 同指数价差轮动<small>不看绝对溢价，看同组相对价差</small></h2>`));
  v.append(h(logic('计算逻辑', [
    '跨境 ETF 的 IOPV 在 A 股交易时段多用海外上一个收盘价，<b>绝对溢价率并不准</b>；但同一指数的几只 ETF 用的是同一套海外价格，<b>组内相对溢价差是准的</b>。',
    '信号：组内成交额 ≥ 2000 万的 ETF 里，最高溢价 − 最低溢价 ≥ 1.0%，提示"持有高溢价那只的，可以换成低溢价那只"。指数敞口不变，多拿这段价差。',
    '跨境 ETF 支持 T+0，卖出和买入可以在同一天完成。注意买卖价差和冲击成本，大资金要分批。',
    '每次运行都会记录各组价差，样本满 20 个后显示 z 分数（当前价差偏离历史均值几个标准差）：z 越大，价差越"异常"，回归的可能越大。',
  ])));
  for (const g of d.groups) {
    const sig = g.signal;
    const head = isNum(g.spread)
      ? `<div class="split"><div><b>${esc(g.name)}</b> ${sig ? tag('换仓信号', 'k') : ''}</div>
         <div class="muted">组内价差 <span class="big ${sig ? 'up' : ''}">${(g.spread * 100).toFixed(2)}%</span>
         ${isNum(g.z) ? ` · z ${g.z.toFixed(1)}` : ` · 历史样本 ${g.hist_n}/20`}</div></div>
         ${sig ? `<div style="margin:6px 0">持有 <b>${esc(g.hi_name)} ${esc(g.hi)}</b> 的，可换成 <b>${esc(g.lo_name)} ${esc(g.lo)}</b></div>` : ''}`
      : `<div><b>${esc(g.name)}</b> <span class="muted">流动性达标的不足 2 只，不比较</span></div>`;
    const card = h(`<div class="card ${sig ? 'sig' : ''}">${head}</div>`).firstChild;
    card.append(table([
      { k: 'name', label: 'ETF', f: r => nm(r.name, r.code) },
      { k: 'premium', label: '溢价率', f: r => pct(r.premium) },
      { k: 'price', label: '现价', f: r => num(r.price) },
      { k: 'iopv', label: 'IOPV', f: r => num(r.iopv, 4) },
      { k: 'chg', label: '涨跌', f: r => chg(r.chg) },
      { k: 'amount', label: '成交额', f: r => money(r.amount) },
    ], g.members, { sortKey: 'premium', desc: false, hl: r => r.code === g.lo }));
    v.append(card);
  }
  if (d.others.length) {
    v.append(h(`<h2>其他跨境 ETF<small>暂未分组，按溢价绝对值排序</small></h2>`));
    v.append(table([
      { k: 'name', label: 'ETF', f: r => nm(r.name, r.code) },
      { k: 'premium', label: '溢价率', f: r => pct(r.premium) },
      { k: 'price', label: '现价', f: r => num(r.price) },
      { k: 'iopv', label: 'IOPV', f: r => num(r.iopv, 4) },
      { k: 'amount', label: '成交额', f: r => money(r.amount) },
    ], d.others, { sortKey: 'premium' }));
  }
}

/* ---------- 页面：可转债 ---------- */
async function pageCb(v) {
  const d = await load('cb');
  if (!d) return v.append(failCard('cb'));
  const s = d.stats;
  v.append(h(`<h2>可转债 双低 + 条款雷达<small>共 ${s.count} 只 · 中位价 ${isNum(s.median_price) ? s.median_price.toFixed(1) : '—'} · 中位溢价 ${isNum(s.median_premium) ? (s.median_premium * 100).toFixed(1) + '%' : '—'}</small></h2>`));
  v.append(h(logic('计算逻辑', [
    '双低值 = 转债价格 + 转股溢价率 × 100，越低越"进可攻退可守"。双低候选已剔除下面的风险项。',
    '<b>强赎计数</b>：正股近 30 个交易日里收盘 ≥ 转股价 130% 的天数（常见条款 15/30）。计数接近 15 天时公司可能宣布强赎，转债会被迫向转股价值收敛，高溢价的会亏。',
    '<b>下修条件</b>：正股近 30 日低于转股价 85% 的天数。天数多说明满足下修条件，下修能大幅提升转股价值，是低价债的博弈点（各债条款不同，以公告为准）。',
    '<b>排雷</b>：ST 正股、评级低于 A+、一年内到期且价格远低于到期赎回价的，标红并排除出候选。',
    '强赎/下修计数只对正股/转股价比值 ≥ 1.2 或 ≤ 0.9 的转债计算（其余离条款还远）。',
  ])));
  const cols = [
    { k: 'name', label: '转债', f: r => nm(r.name, r.code) },
    { k: 'dl', label: '双低', f: r => num(r.dl, 1) },
    { k: 'price', label: '价格', f: r => num(r.price, 2) },
    { k: 'premium', label: '溢价率', f: r => pctPlain(r.premium, 1) },
    { k: 'chg', label: '涨跌', f: r => chg(r.chg) },
    { k: 'conv_value', label: '转股价值', f: r => num(r.conv_value, 1) },
    { k: 'stock_name', label: '正股', f: r => nm(r.stock_name, r.stock_code) },
    { k: 'rating', label: '评级', f: r => esc(r.rating || '—') },
    { k: 'years', label: '剩余年', f: r => num(r.years, 1) },
    { k: 'amount', label: '成交额', f: r => money(r.amount) },
    { k: 'tags', label: '条款 / 风险', cls: 'tl', sort: r => r.risk.length * 10 + r.tags.length,
      f: r => r.risk.map(t => tag(t, 'r')).join('') + r.tags.map(t => tag(t, 'k')).join('') },
  ];
  v.append(h(`<h2>双低候选 Top ${d.picks.length}<small>已排雷</small></h2>`));
  v.append(table(cols, d.picks, { sortKey: 'dl', desc: false }));
  v.append(h(`<h2>全部转债</h2>`));
  const holder = document.createElement('div');
  let q = '', only = '';
  const draw = () => {
    let rows = d.items.filter(r => !q || r.name.includes(q) || r.code.includes(q) || (r.stock_name || '').includes(q));
    if (only === 'redeem') rows = rows.filter(r => r.risk.some(t => t.includes('强赎')) || r.tags.some(t => t.includes('强赎')));
    if (only === 'revise') rows = rows.filter(r => r.tags.some(t => t.includes('下修') || t.includes('回售')));
    holder.replaceChildren(table(cols, rows, { sortKey: 'dl', desc: false }));
  };
  const bar = searchBar(x => { q = x; draw(); },
    `<label><select id="cbf"><option value="">全部</option><option value="redeem">强赎计数中</option><option value="revise">下修 / 回售</option></select></label>`);
  bar.querySelector('#cbf').onchange = e => { only = e.target.value; draw(); };
  v.append(bar, holder);
  draw();
}

/* ---------- 简易折线图（SVG，无依赖） ---------- */
const PALETTE = ['#2f6fd0', '#c8702a', '#2e9d6b', '#9b59b6', '#c0392b'];
function lineChart(series, { fmt = v => (v * 100).toFixed(1) + '%' } = {}) {
  const names = Object.keys(series);
  const dates = [...new Set(names.flatMap(n => series[n].map(p => p[0])))].sort();
  if (dates.length < 2) return '<div class="empty">数据积累中：至少需要两个交易日</div>';
  const vals = names.flatMap(n => series[n].map(p => p[1]));
  let lo = Math.min(...vals), hi = Math.max(...vals);   // 不强制从 0 开始，变化看得更清楚；有负值时会画 0 线
  const pad = (hi - lo) * 0.12 || 0.01; lo -= pad; hi += pad;
  const W = 640, H = 220, L = 46, R = 24, T = 12, B = 26;
  const x = i => L + (W - L - R) * (dates.length === 1 ? 0.5 : i / (dates.length - 1));
  const y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const ticks = 4, grid = [];
  for (let k = 0; k <= ticks; k++) {
    const v = lo + (hi - lo) * k / ticks;
    grid.push(`<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="g"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`);
  }
  if (lo < 0 && hi > 0) grid.push(`<line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" class="z"/>`);
  const step = Math.max(1, Math.ceil(dates.length / 6));
  const xl = dates.map((d, i) => i % step === 0 || i === dates.length - 1
    ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${d.slice(5)}</text>` : '').join('');
  const lines = names.map((n, k) => {
    const c = PALETTE[k % PALETTE.length];
    const pts = series[n].map(p => [x(dates.indexOf(p[0])), y(p[1]), p]);
    const path = pts.map((q, i) => (i ? 'L' : 'M') + q[0].toFixed(1) + ',' + q[1].toFixed(1)).join('');
    const dots = pts.map(q => `<circle cx="${q[0]}" cy="${q[1]}" r="3" fill="${c}"><title>${n} ${q[2][0]}：年化 ${fmt(q[2][1])}，贴水 ${q[2][2]} 点</title></circle>`).join('');
    return `<path d="${path}" fill="none" stroke="${c}" stroke-width="2"/>${dots}`;
  }).join('');
  const legend = names.map((n, k) => `<span class="lg"><i style="background:${PALETTE[k % PALETTE.length]}"></i>${esc(n)} <b class="num">${fmt(series[n].at(-1)[1])}</b></span>`).join('');
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${grid.join('')}${xl}${lines}</svg><div class="legend">${legend}</div></div>`;
}

/* ---------- 页面：期指贴水 ---------- */
async function pageBasis(v) {
  const d = await load('basis');
  if (!d) return v.append(failCard('basis'));
  v.append(h(`<h2>股指期货贴水 & 移仓</h2>`));
  v.append(h(logic('计算逻辑', [
    '贴水年化 = (指数 − 期货) ÷ 指数 × 365 ÷ 剩余天数。期货到期必然收敛到指数，用期货替代 ETF 持有指数，就能多拿这部分（必须 1 倍杠杆：期货名义价值的现金全额留着，保证金以外的钱放逆回购/货基）。',
    '<b>分红陷阱</b>：期货跟踪的是价格指数，ETF 持有人能拿分红。持有期跨 5~8 月分红季的 IH/IF 合约，贴水里很大一块是预期分红，不是白捡。可在 config.py 的 DIVIDEND_POINTS 填入分红点数，自动显示扣分红后的年化。',
    '<b>移仓</b>："远月额外年化"= 相邻两个合约的价差 ÷ 指数 × 365 ÷ 两者到期日相差天数。它比近月年化高，说明换到远月更划算；反之留在近月。',
    '<b>月化贴水(点)</b> = (指数 − 期货) ÷ 剩余天数 × 30：平均每个月能吃到多少点，滚期货时比年化更直观。',
    '<b>升水</b>：期货价格高于指数，持有它到期反而要倒贴，适合换到下一个仍有贴水的合约。',
    '<b>走势图</b>：每次运行都会记录各合约的贴水，看贴水在变深还是收窄。贴水变深时换到远月更划算，快速收窄往往对应市场情绪回暖。',
    '到期日按每月第三个周五计算，遇节假日顺延的情况未处理。',
  ])));
  for (const p of d.products) {
    const card = h(`<div class="card"><div class="split"><div><b>${esc(p.code)} · ${esc(p.name)}</b></div>
      <div class="muted">指数 <span class="num">${isNum(p.spot) ? p.spot.toFixed(2) : '—'}</span> · 每点 ${p.mult} 元</div></div></div>`).firstChild;
    card.append(table([
      { k: 'code', label: '合约', f: r => nm(r.code, '到期 ' + r.expiry) + (r.code === p.best ? tag('年化最高', 'k') : '')
          + (r.status === '升水' ? tag('升水', 'r') : '') },
      { k: 'monthly_pts', label: '月化贴水(点)', f: r => num(r.monthly_pts, 1) },
      { k: 'annual', label: '贴水年化', f: r => pct(r.annual) + (isNum(r.annual_ex_div) ? `<span class="cd">扣分红 ${(r.annual_ex_div * 100).toFixed(2)}%</span>` : '') },
      { k: 'basis', label: '基差(点)', f: r => num(r.basis, 1) },
      { k: 'days', label: '剩余天数', f: r => `<span class="num">${r.days}</span>` },
      { k: 'roll_annual', label: '远月额外年化', f: r => pct(r.roll_annual) },
      { k: 'price', label: '期货价', f: r => num(r.price, 1) },
      { k: 'lot_value', label: '一手名义价值', f: r => money(r.lot_value) },
      { k: 'div_note', label: '提示', cls: 'tl', f: r => (r.status_note ? tag(r.status_note, 'r') : '') + (r.div_note ? tag(r.div_note, 'r') : '') },
    ], p.rows, { sortKey: 'days', desc: false, hl: r => r.code === p.best }));
    const hist = (d.history || {})[p.code] || {};
    const live = new Set(p.rows.map(r => r.code));
    const series = Object.fromEntries(Object.entries(hist).filter(([c]) => live.has(c)));
    card.append(h(`<div class="chart-title">贴水年化走势<span class="muted">（每天最后一次采样；剩余不足 14 天的合约年化会被放大，不画）</span></div>`));
    card.append(h(lineChart(series)));
    v.append(card);
  }
}

/* ---------- 页面：期权 ---------- */
async function pageOption(v) {
  const d = await load('option');
  if (!d) return v.append(failCard('option'));
  v.append(h(`<h2>股指期权：卖沽收益 & 隐含贴水</h2>`));
  v.append(h(logic('计算逻辑', [
    '<b>现金担保年化</b> = 权利金 ÷ 行权价 × 365 ÷ 剩余天数：按行权价全额备好现金，相当于"在行权价挂单买指数，等待期间先收一笔钱"。',
    '<b>保证金年化</b>：按中金所公式估算保证金（权利金 + max(指数×12% − 虚值额, 0.5×行权价×12%)），杠杆高、风险高，仅供参考。',
    '<b>盈亏平衡点</b> = 行权价 − 权利金；"安全垫"= 指数跌到盈亏平衡点要跌多少。',
    '<b>期权隐含贴水</b>：用平价公式 F = K + C − P，取最接近平值的 3 档求中位数，反推"合成期货"价格，再算年化贴水，和真实期货对比。两者差距大时，用期权合成多头可能比买期货更便宜（或更贵）。',
    '剩余天数很短的合约年化会被放大，看绝对金额和安全垫更有意义。大跌时卖沽亏损会迅速放大，务必控制仓位。',
  ])));
  for (const p of d) {
    for (const c of p.contracts) {
      const synth = isNum(c.syn_annual)
        ? `期权隐含贴水年化 <b>${(c.syn_annual * 100).toFixed(2)}%</b>${isNum(c.fut_annual) ? ` · 期货 ${(c.fut_annual * 100).toFixed(2)}% · 差 ${((c.syn_annual - c.fut_annual) * 100).toFixed(2)}%` : ''}`
        : '隐含贴水：数据不足';
      const card = h(`<div class="card"><div class="split"><div><b>${esc(c.contract)}</b> <span class="muted">${esc(p.name)} · 剩 ${c.days} 天</span></div>
        <div class="muted">指数 <span class="num">${isNum(p.spot) ? p.spot.toFixed(2) : '—'}</span></div></div>
        <div class="muted" style="margin:6px 0">${synth}</div></div>`).firstChild;
      card.append(table([
        { k: 'strike', label: '行权价', f: r => num(r.strike, 0) },
        { k: 'otm', label: '虚值', f: r => pctPlain(r.otm, 1) },
        { k: 'premium', label: '权利金(买一)', f: r => num(r.premium, 1) },
        { k: 'cash_annual', label: '现金担保年化', f: r => pctPlain(r.cash_annual) },
        { k: 'cushion', label: '安全垫', f: r => pctPlain(r.cushion, 1) },
        { k: 'breakeven', label: '盈亏平衡点', f: r => num(r.breakeven, 0) },
        { k: 'lot_income', label: '一手收入', f: r => yuan(r.lot_income) },
        { k: 'margin_annual', label: '保证金年化(估)', f: r => pctPlain(r.margin_annual, 1) },
        { k: 'oi', label: '持仓量', f: r => num(r.oi, 0) },
      ], c.puts, { sortKey: 'otm', desc: false }));
      v.append(card);
    }
  }
  if (!d.length) v.append(h('<div class="card empty">暂无期权数据</div>'));
}

/* ---------- 页面：说明 ---------- */
function pageAbout(v) {
  v.append(h(`<h2>关于稳稳雷达</h2><div class="card">
  <p><b>稳稳雷达</b>：把散落在各处的低风险收益，稳稳地找出来。六个工具都在找"同一资产两个价格之间的偏差"：</p>
  <ul>
    <li><b>LOF</b>：场内价格 vs 基金净值</li>
    <li><b>油气 QDII</b>：场内价格 vs 用海外资产推算的今日净值</li>
    <li><b>跨境 ETF</b>：同一指数的几只 ETF 之间的溢价差</li>
    <li><b>可转债</b>：转债价格 vs 转股价值 / 债底，加上条款博弈</li>
    <li><b>期指贴水</b>：期货价格 vs 指数现货</li>
    <li><b>期权</b>：权利金收入，以及期权合成期货 vs 真实期货</li>
  </ul>
  <p><b>和一般工具的不同</b>：每天自己记账——估值误差、价差历史都存下来，信号的门槛随历史数据自动校准，而不是拍脑袋定一个阈值。</p>
  <p><b>更新频率</b>：交易日 9:45~15:00 每 30 分钟一次，收盘后一次，晚上 22:30 结算当天净值。GitHub 定时任务高峰期可能晚 5~20 分钟。</p>
  <p class="muted">所有数据来自公开免费接口，可能延迟或出错；所有"机会"都是基于公式的统计提示，不是投资建议。套利也有风险：到账期间价格变化、限购、停牌、估值偏差都可能让预期收益变成亏损。</p>
  </div>`));
}

/* ---------- 深色 / 亮色切换 ---------- */
const ICON_SUN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
const ICON_MOON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>';
const darkMQ = window.matchMedia('(prefers-color-scheme: dark)');
const isDark = () => (document.documentElement.dataset.theme || (darkMQ.matches ? 'dark' : 'light')) === 'dark';
function paintThemeBtn() {
  const b = $('#theme');
  // 显示"点了会切到哪个"：现在是深色就显示太阳
  b.innerHTML = isDark() ? ICON_SUN : ICON_MOON;
  b.title = b.ariaLabel = isDark() ? '切换到亮色模式' : '切换到深色模式';
}
$('#theme').onclick = () => {
  const next = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('theme', next); } catch (e) { /* 无痕模式等存不了就算了 */ }
  paintThemeBtn();
};
darkMQ.addEventListener?.('change', paintThemeBtn);
paintThemeBtn();

/* ---------- 路由 ---------- */
const PAGES = { home: pageHome, lof: pageLof, oil: pageOil, qdii: pageQdii, cb: pageCb, basis: pageBasis, option: pageOption, about: pageAbout };
async function route() {
  const t = (location.hash || '#home').slice(1);
  const page = PAGES[t] || pageHome;
  document.querySelectorAll('#tabs a').forEach(a => a.classList.toggle('on', a.dataset.t === (PAGES[t] ? t : 'home')));
  const v = $('#view');
  v.replaceChildren();
  await page(v);
  $('#tabs a.on')?.scrollIntoView({ inline: 'center', block: 'nearest' });
}
(async () => {
  window.META = await load('meta');
  const m = window.META;
  if (m) {
    const bad = Object.entries(m.modules || {}).filter(([, x]) => !x.ok).map(([k]) => k);
    $('#stamp').innerHTML = `更新于 ${esc(m.generated)}${bad.length ? `<br><span class="up">${bad.length} 个模块本次未更新</span>` : ''}${m.partial ? '<br><span class="muted">部分列表被限流，已用兜底接口补齐</span>' : ''}`;
    if (m.demo) document.body.prepend(h('<div class="demo">演示数据：数字是随机生成的，仅用于预览页面</div>').firstChild);
  } else {
    $('#stamp').textContent = '尚无数据';
  }
  window.addEventListener('hashchange', route);
  route();
})();
