/* 客户洞察分析系统 · 本地 MVP 前端（原生 JS，无构建依赖） */
'use strict';

/* ================================================================
   一、工具函数
================================================================ */
const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const TZ = 8 * 3600;

const PALETTE = ['#4C6FFF', '#7A5AF8', '#0E9F8E', '#E8871E', '#3B5BDB', '#2BA49A', '#D9534F', '#5B34D6', '#0A7F7C', '#B45309'];
function hashCode(str) { let h = 0; for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) | 0; return Math.abs(h); }
function avaColor(key) { return PALETTE[hashCode(String(key)) % PALETTE.length]; }
const CITY_RE = /^(深圳市|广州市|杭州市|义乌市|上海市|北京市|东莞市|佛山市|宁波市|泉州市|厦门市|苏州市|南京市|温州市|中山市|惠州市|成都市|武汉市|长沙市|郑州市|青岛市|天津市|重庆市|珠海市|江门市|汕头市|嘉兴市|金华市|绍兴市|台州市|无锡市|常州市|南通市|合肥市|福州市|南昌市|昆明市|西安市|沈阳市|大连市|哈尔滨市|石家庄市|太原市|贵阳市|南宁市|海口市)/;
function shortName(name) {
  const s = String(name || '').replace(CITY_RE, '').replace(/^[\s·\-_]+/, '');
  return (s || name || '?').slice(0, 2);
}
function pad(n) { return String(n).padStart(2, '0'); }
function dateParts(ts) { const d = new Date((Number(ts) + TZ) * 1000); return { y: d.getUTCFullYear(), m: pad(d.getUTCMonth() + 1), d: pad(d.getUTCDate()), hh: pad(d.getUTCHours()), mm: pad(d.getUTCMinutes()) }; }
function fmtTime(ts) {
  if (!ts) return '—';
  const p = dateParts(ts);
  const nowY = new Date((Date.now() / 1000 + TZ) * 1000).getUTCFullYear();
  return (p.y !== nowY ? p.y + '-' : '') + `${p.m}-${p.d} ${p.hh}:${p.mm}`;
}
function fmtDay(ts) { if (!ts) return '—'; const p = dateParts(ts); return `${p.y}-${p.m}-${p.d}`; }
function fmtClock(ts) { const p = dateParts(ts); return `${p.hh}:${p.mm}`; }
function ago(ts) {
  if (!ts) return '从未';
  const s = Math.floor(Date.now() / 1000) - Number(ts);
  if (s < 0) return '刚刚';
  if (s < 60) return '刚刚';
  if (s < 3600) return Math.floor(s / 60) + ' 分钟前';
  if (s < 86400) return Math.floor(s / 3600) + ' 小时前';
  if (s < 86400 * 30) return Math.floor(s / 86400) + ' 天前';
  return fmtTime(ts);
}

function toast(msg, type) {
  const root = document.getElementById('toastRoot');
  if (!root) return;
  const el = document.createElement('div');
  el.className = 'toast ' + (type || '');
  el.textContent = msg;
  root.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .4s'; }, 3600);
  setTimeout(() => { el.remove(); }, 4200);
}

async function quitApp() {
  if (!confirm('退出后将关闭本地服务，下次使用需要重新双击「客户洞察分析系统」启动程序。\n确定退出吗？')) return;
  try { await api('/api/shutdown', { method: 'POST', body: {} }); } catch (e) { /* 服务可能已经先退出了 */ }
  document.body.innerHTML = `<div style="position:fixed;inset:0;display:flex;align-items:center;justify-content:center;background:#f3f5fa;z-index:9999;font-family:system-ui,-apple-system,'PingFang SC','Microsoft YaHei',sans-serif"><div style="text-align:center;color:#334155"><div style="font-size:40px;margin-bottom:12px">👋</div><div style="font-size:18px;font-weight:700;margin-bottom:6px">客户洞察分析系统已退出</div><div style="font-size:13px;color:#64748b;line-height:1.7">本地服务已关闭，可以直接关闭这个窗口。<br>下次使用请重新双击「客户洞察分析系统」启动程序。</div></div></div>`;
  setTimeout(() => { try { window.close(); } catch (e) { /* ignore */ } }, 800);
}

async function api(path, opts) {
  opts = opts || {};
  const init = { method: opts.method || 'GET', headers: {} };
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let res;
  try { res = await fetch(path, init); } catch (e) { throw new Error('无法连接本地服务，请确认 python3 app/server.py 正在运行'); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* ignore */ }
  if (!res.ok) throw new Error((data && data.error) || ('请求失败 HTTP ' + res.status));
  return data || {};
}

function copyText(t) {
  const done = () => toast('已复制到剪贴板', 'ok');
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(t).then(done).catch(() => fallbackCopy(t, done));
  } else fallbackCopy(t, done);
}
function fallbackCopy(t, done) {
  try {
    const ta = document.createElement('textarea');
    ta.value = t; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); done();
  } catch (e) { toast('复制失败，请手动选择文本', 'err'); }
}

/* ================================================================
   二、显示小部件
================================================================ */
function healthColor(v) { return v >= 80 ? '#12B76A' : v >= 65 ? '#F59E0B' : v >= 50 ? '#F97316' : '#E5484D'; }
function healthBar(v) {
  if (v === null || v === undefined) return '<span class="muted">—</span>';
  return `<div class="health"><div class="h-track"><div class="h-fill" style="width:${v}%;background:${healthColor(v)}"></div></div><b class="num">${v}</b></div>`;
}
function healthBadge(c) {
  if (!c.analyzed) return '<span class="badge gray">未分析</span>';
  const cls = c.status === '健康' ? 'green' : c.status === '需关注' ? 'gold' : c.status === '风险' ? 'amber' : 'red';
  return `<span class="badge ${cls}">${esc(c.status || '—')} · ${c.health}</span>`;
}
function stageBadge(st) {
  if (st === '已验收') return '<span class="badge green">已验收</span>';
  return '<span class="badge indigo">实施中</span>';
}
function gradeHtml(g) { return g ? `<span class="grade ${esc(g)}">${esc(g)}</span>` : '<span class="badge gray">未赋级</span>'; }
function compBadge(t) {
  if (!t) return '<span class="muted">—</span>';
  const cls = t.indexOf('L4') >= 0 ? 'red' : t.indexOf('L3') >= 0 ? 'amber' : t.indexOf('L2') >= 0 ? 'indigo' : 'gray';
  return `<span class="badge ${cls}">${esc(t)}</span>`;
}
function levelBadge(lv) {
  const map = { 4: ['red', 'L4 流失风险'], 3: ['amber', 'L3 已切部分'], 2: ['indigo', 'L2 在做对比'], 1: ['gray', 'L1 随口提及'] };
  const m = map[lv] || map[1];
  return `<span class="badge ${m[0]}">${m[1]}</span>`;
}
const REQ_STATUSES = ['待确认', '已确认', '已提单', '已解决', '已忽略'];
function reqStatusBadge(st) {
  const cls = { '待确认': 'gray', '已确认': 'indigo', '已提单': 'amber', '已解决': 'green', '已忽略': 'gray' }[st] || 'gray';
  return `<span class="badge ${cls}">${esc(st || '待确认')}</span>`;
}
function priChip(p) {
  if (p === 'P0') return '<span class="chip red">P0 · 立即</span>';
  if (p === 'P1') return '<span class="chip blue">P1 · 今天</span>';
  return '<span class="chip">P2 · 本周</span>';
}
const IMPL_CAT_CLS = { '基础配置': 'blue', '数据初始化': 'violet', '流程搭建': 'teal', '培训赋能': 'amber', '系统对接': 'green', '权限报表': 'gray' };
function catChip(kind, cat) {
  if (!cat) return '';
  if (kind === 'optimization') return `<span class="chip violet">${esc(cat)}</span>`;
  return `<span class="chip ${IMPL_CAT_CLS[cat] || ''}">${esc(cat)}</span>`;
}
function chips(arr, cls) { return (arr || []).map((x) => `<span class="chip ${cls || ''}">${esc(x)}</span>`).join(''); }

function donutSVG(segs, size, stroke, center, sub) {
  size = size || 156; stroke = stroke || 20;
  const total = segs.reduce((a, b) => a + b.v, 0);
  const r = (size - stroke) / 2, c = 2 * Math.PI * r;
  let off = 0;
  let circles = '';
  if (total > 0) {
    segs.forEach((s) => {
      if (!s.v) return;
      const len = (s.v / total) * c;
      circles += `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${s.c}" stroke-width="${stroke}" stroke-dasharray="${len} ${c - len}" stroke-dashoffset="${-off}" transform="rotate(-90 ${size / 2} ${size / 2})"/>`;
      off += len;
    });
  } else {
    circles = `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="#EDF0F7" stroke-width="${stroke}"/>`;
  }
  return `<div style="position:relative;width:${size}px;height:${size}px;flex:none">
    <svg width="${size}" height="${size}">${circles}</svg>
    <div style="position:absolute;inset:0;display:grid;place-items:center;text-align:center;line-height:1.25">
      <div><div style="font-size:22px;font-weight:800;font-family:'DM Sans','Noto Sans SC',sans-serif">${esc(center === undefined || center === null ? '' : center)}</div><div style="font-size:10.5px;color:var(--ink3)">${esc(sub || '')}</div></div>
    </div></div>`;
}
function hbar(label, val, max, color) {
  const pct = max > 0 ? Math.round((val * 100) / max) : 0;
  return `<div style="display:flex;align-items:center;gap:8px;font-size:12px;margin:7px 0">
    <span title="${esc(label)}" style="width:72px;color:var(--ink2);flex:none;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(label)}</span>
    <div style="flex:1;height:8px;border-radius:8px;background:#EEF1F8"><div style="width:${pct}%;height:100%;border-radius:8px;background:${color}"></div></div>
    <b class="num" style="width:24px;text-align:right;font-size:12px">${val}</b></div>`;
}
function factorBar(name, score, note, color) {
  const v = Math.max(0, Math.min(100, Number(score) || 0));
  return `<div style="display:flex;align-items:center;gap:8px;font-size:12px;margin:8px 0">
    <span style="width:70px;color:var(--ink2);flex:none">${esc(name)}</span>
    <div style="flex:1;height:7px;border-radius:7px;background:#EEF1F8"><div style="width:${v}%;height:100%;border-radius:7px;background:${color}"></div></div>
    <b class="num" style="width:26px;text-align:right">${v}</b>
    <span style="width:44px;text-align:right;color:var(--ink3);font-size:11px">${esc(note || '')}</span>
  </div>`;
}
function emptyBox(icon, title, desc, btnHtml) {
  return `<div class="empty"><div class="big">${icon || '—'}</div><b>${esc(title)}</b><div>${desc || ''}</div>${btnHtml || ''}</div>`;
}

/* ================================================================
   三、全局状态 & 路由
================================================================ */
const CUST_PAGE_SIZES = [20, 50, 100, 200];
const CUST_COL_DEFS = [
  { key: 'customer', label: '客户', fixed: true },
  { key: 'grade', label: '等级' },
  { key: 'biz', label: '客户业务' },
  { key: 'kp', label: '主要 KP' },
  { key: 'stage', label: '实施状态' },
  { key: 'health', label: '健康分' },
  { key: 'req', label: '需求' },
  { key: 'comp', label: '竞品信号' },
  { key: 'active', label: '最近活跃' },
  { key: 'ops', label: '操作', fixed: true },
];
function custDefaultCols() {
  const o = {};
  CUST_COL_DEFS.forEach((d) => { o[d.key] = true; });
  return o;
}
function loadCustCols() {
  const out = custDefaultCols();
  try {
    const saved = JSON.parse(localStorage.getItem('ci_cust_cols') || 'null');
    if (saved && typeof saved === 'object') {
      CUST_COL_DEFS.forEach((d) => { if (!d.fixed && Object.prototype.hasOwnProperty.call(saved, d.key)) out[d.key] = !!saved[d.key]; });
    }
  } catch (e) { /* ignore */ }
  return out;
}
function loadCustPageSize() {
  try {
    const n = parseInt(localStorage.getItem('ci_cust_page_size') || '', 10);
    if (CUST_PAGE_SIZES.indexOf(n) >= 0) return n;
  } catch (e) { /* ignore */ }
  return 20;
}
const S = {
  route: { name: 'dashboard' },
  status: null,
  dash: null,
  custFilter: { q: '', grade: '', stage: '', module: '', biz: '', status: '' },
  customers: null,
  custTotal: 0,
  custPage: 1,
  custPageSize: loadCustPageSize(),
  custCols: loadCustCols(),
  colPanel: false,
  detail: null,
  detailId: null,
  detailTab: '概览',
  detailMsgs: null,
  msgConv: '',
  msgLimit: 200,
  reqData: null,
  reqPri: '',
  settings: null,
  setDraft: null,
  testResult: null,
  wecomTest: null,
  jobTimer: null,
};

function parseHash() {
  const h = location.hash.replace(/^#\/?/, '');
  const segs = h.split('?')[0].split('/').filter(Boolean).map((x) => { try { return decodeURIComponent(x); } catch (e) { return x; } });
  if (segs[0] === 'customers') return { name: 'customers' };
  if (segs[0] === 'customer') return { name: 'customer', id: segs[1] || '' };
  if (segs[0] === 'requirements') return { name: 'requirements' };
  if (segs[0] === 'settings') return { name: 'settings' };
  return { name: 'dashboard' };
}

function highlightNav(name) {
  const map = { dashboard: '/dashboard', customers: '/customers', customer: '/customer', requirements: '/requirements', settings: '/settings' };
  const target = map[name] || '/dashboard';
  $$('.nav-item').forEach((el) => el.classList.toggle('active', el.getAttribute('data-route') === target));
}
function setCrumb(group, name) {
  const g = $('#crumbGroup'), n = $('#crumbName');
  if (g) g.textContent = group;
  if (n) n.textContent = name;
}
function goCustomer(id) {
  try { localStorage.setItem('ci_last_customer', String(id)); } catch (e) {}
  location.hash = '#/customer/' + encodeURIComponent(id);
}
function focusCustomerSearch() {
  if (location.hash.indexOf('#/customers') !== 0) location.hash = '#/customers';
  setTimeout(() => { const el = $('#custSearch'); if (el) { el.focus(); el.scrollIntoView({ block: 'center' }); } }, 120);
}

let renderSeq = 0;
async function render(force) {
  const seq = ++renderSeq;
  S.route = parseHash();
  const r = S.route;
  highlightNav(r.name);
  const view = $('#view');
  try {
    if (r.name === 'dashboard') {
      setCrumb('工作区', '工作台总览');
      if (!S.dash || force) S.dash = await api('/api/dashboard');
      if (seq !== renderSeq) return;
      view.innerHTML = vDashboard();
    } else if (r.name === 'customers') {
      setCrumb('工作区', '客户列表');
      if (!S.customers || force) await loadCustomers();
      if (seq !== renderSeq) return;
      view.innerHTML = vCustomers();
      restoreSearchFocus();
    } else if (r.name === 'customer') {
      setCrumb('工作区', '客户 360');
      if (!r.id) {
        let lastCid = '';
        try { lastCid = localStorage.getItem('ci_last_customer') || ''; } catch (e) {}
        if (lastCid) { location.hash = '#/customer/' + encodeURIComponent(lastCid); return; }
        view.innerHTML = `
          <div class="page-head"><div><div class="eyebrow">客户 360</div><h1>客户 360</h1>
          <p class="sub">一屏看清客户画像、实施需求、产品优化需求、竞品信号与情绪变化。</p></div>
          <div class="head-actions"><a class="btn primary" href="#/customers">去客户列表选择客户 →</a></div></div>
          <div class="card">${emptyBox('🔍', '还没有选择客户', '从客户列表点击任意客户，即可进入客户 360 查看完整档案。', '<a class="btn primary sm" href="#/customers">去客户列表 →</a>')}</div>`;
        return;
      }
      try { localStorage.setItem('ci_last_customer', String(r.id)); } catch (e) {}
      if (S.detailId !== r.id) { S.detailId = r.id; S.detail = null; S.detailMsgs = null; S.msgConv = ''; S.detailTab = '概览'; S.msgLimit = 200; }
      if (!S.detail || force) S.detail = await api('/api/customers/' + encodeURIComponent(r.id));
      if (seq !== renderSeq) return;
      view.innerHTML = vCustomer360();
      setCrumb('工作区', S.detail.customer.name);
      if (S.detailTab === '会话纪要' && !S.detailMsgs) await loadMessages(seq);
    } else if (r.name === 'requirements') {
      setCrumb('工作区', '需求中心');
      if (!S.reqData || force) await loadReqs();
      if (seq !== renderSeq) return;
      view.innerHTML = vRequirements();
    } else if (r.name === 'settings') {
      setCrumb('系统', '数据接入与设置');
      if (!S.settings || force) await loadSettings();
      if (seq !== renderSeq) return;
      view.innerHTML = vSettings();
    }
  } catch (e) {
    if (seq !== renderSeq) return;
    view.innerHTML = `<div class="card">${emptyBox('⚠️', '加载失败', esc(e.message), '<button class="btn sm" onclick="render(true)">重试</button>')}</div>`;
  }
}

/* ================================================================
   四、状态 & 任务轮询
================================================================ */
async function refreshStatus() {
  try { S.status = await api('/api/status'); } catch (e) { return; }
  const s = S.status;
  const w = s.wecom || {};
  const sideW = $('#sideWecom'), pulse = $('#sidePulse'), sideSync = $('#sideSync');
  if (sideW) sideW.textContent = w.ok ? '企微数据源已连接' : '企微数据源未就绪';
  if (pulse) { pulse.style.background = w.ok ? '#34D399' : '#F59E0B'; pulse.style.boxShadow = w.ok ? '0 0 0 3px rgba(52,211,153,.16)' : 'none'; pulse.style.animation = w.ok ? '' : 'none'; }
  if (sideSync) sideSync.textContent = s.last_sync ? `上次同步 ${ago(s.last_sync.finished_at || s.last_sync.started_at)} · ${s.counts.customers} 家客户` : `共 ${s.counts.customers} 家客户 · 尚未同步`;
}

function jobBannerShow(j) {
  const el = $('#jobBanner');
  if (!el) return;
  if (!j) { el.classList.remove('show'); el.innerHTML = ''; return; }
  const label = j.type === 'sync' ? '同步企微数据' : 'AI 分析客户';
  const running = j.status === 'running';
  const pct = j.total ? Math.min(100, Math.round(((j.done || 0) * 100) / j.total)) : (running ? 6 : 100);
  const stateIcon = running ? '<span class="spin" style="color:#4C6FFF"></span>' : (j.status === 'done' ? '✅' : '⚠️');
  const stateText = label + (running ? '进行中' : (j.status === 'done' ? ' · 完成' : ' · 失败'));
  const count = j.total ? `${j.done || 0} / ${j.total}${j.failed ? ' · 失败 ' + j.failed : ''} · ${pct}%` : `${pct}%`;
  let html = `<div class="jb-inner">
    <div class="jb-top">${stateIcon}<span>${stateText}</span></div>
    <div class="jb-detail">${esc(j.detail || '')}</div>
    <div class="jb-bar"><i style="width:${pct}%"></i></div>
    <div class="jb-count">${count}</div>`;
  if (j.error) html += `<div class="jb-err">${esc(j.error)}</div>`;
  html += '</div>';
  el.innerHTML = html;
  el.classList.add('show');
}

function startPolling(jobId, kind) {
  if (S.jobTimer) clearTimeout(S.jobTimer);
  const tick = async () => {
    let j;
    try { j = await api('/api/jobs/' + encodeURIComponent(jobId)); } catch (e) { jobBannerShow(null); return; }
    jobBannerShow(j);
    if (j.status === 'running') { S.jobTimer = setTimeout(tick, 1000); return; }
    S.jobTimer = null;
    if (j.status === 'done') {
      const r = j.result || {};
      if (j.type === 'sync') {
        toast('同步完成：' + (r.detail || ''), 'ok');
        if (r.analyze_job_id) {
          toast(`同步完成 → 开始 AI 分析 ${r.analyze_total || 0} 家客户…`, 'ok');
          S.dash = null; S.customers = null; S.detail = null; S.reqData = null;
          await refreshStatus();
          startPolling(r.analyze_job_id, 'analyze');
          return;
        }
        if (r.analyze_note) toast(r.analyze_note);
      } else {
        toast(`分析完成：成功 ${r.ok || 0} · 跳过 ${r.skipped || 0} · 失败 ${r.failed || 0}（${r.dur || 0}s）`, r.failed ? '' : 'ok');
      }
    } else {
      toast((j.type === 'analyze' ? '分析失败：' : '同步失败：') + (j.error || '未知错误'), 'err');
    }
    S.dash = null; S.customers = null; S.detail = null; S.reqData = null;
    await refreshStatus();
    setTimeout(() => jobBannerShow(null), 6000);
    render(true);
  };
  tick();
}

async function startSync(scope, analyzeAfter, days) {
  try {
    const body = { scope: scope || 'today', analyze: !!analyzeAfter };
    if (days) body.days = days;
    const r = await api('/api/sync', { method: 'POST', body });
    if (r.running) { toast('已有同步任务在进行中，继续显示进度'); }
    startPolling(r.job_id, 'sync');
  } catch (e) { toast(e.message, 'err'); }
}

/* ---------------- 同步范围弹窗：今日 / 近 7 天 / 近 30 天 / 近 90 天 / 全部历史 / 自定义天数 ---------------- */
const SYNC_PRESETS = [['today', '今日'], ['7d', '近 7 天'], ['30d', '近 30 天'], ['90d', '近 90 天'], ['all', '全部历史'], ['custom', '自定义天数']];
let SYNC_SEL = { open: false, scope: 'custom', days: '30', analyze: true, msg: '' };

function syncRangeLabel(scope, days) {
  if (scope === 'today') return '今日 00:00 至今';
  if (scope === 'all') return '全部历史聊天记录（不限时间，逐群翻到最早一条）';
  if (scope === 'custom') {
    const n = parseInt(days, 10);
    if (!(n >= 1 && n <= 36500)) return '请输入 1 ~ 36500 之间的天数';
    const approx = n >= 365 ? `约 ${(n / 365).toFixed(n % 365 ? 1 : 0)} 年` : `约 ${(n / 30).toFixed(n % 30 ? 1 : 0)} 个月`;
    return `近 ${n} 天（${approx}）`;
  }
  const n = parseInt(scope, 10);
  return isNaN(n) ? scope : `近 ${n} 天`;
}
function syncTip(scope) {
  if (scope === 'all') return '会逐群<b>翻页拉取每个群的全部历史聊天记录</b>（不再受页数 / 7 天上限限制）。群多、消息多时耗时较长，进度条在页面顶部实时显示，期间可继续使用其它页面。';
  if (scope === 'custom') return '按<b>自定义天数</b>拉取，例如填 60 即拉取近 60 天；已同步且无新消息的群会自动跳过（增量同步）。';
  return '只拉取所选时间窗内的消息；<b>已同步且无新消息的群会自动跳过</b>（增量同步），只有新消息的群才会逐页拉取。';
}
function syncModalHtml() {
  const s = SYNC_SEL;
  return `<div class="modal-mask" onclick="if(event.target===this) closeSyncModal()">
    <div class="modal" style="width:600px">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <span class="badge indigo">同步范围</span>
        <span style="font-size:11.5px;color:var(--ink3)">今日 / 近 7 天 / 近 30 天 / 近 90 天 / 全部历史 / 自定义天数</span>
      </div>
      <h3>选择拉取时长</h3>
      <p>选择要从企业微信拉取多长时间的客户群聊天记录。勾选「自动分析」后，同步完成会对有新消息的客户自动跑一遍 AI 分析。</p>
      <div class="chips" style="margin:12px 0 6px">
        ${SYNC_PRESETS.map(([v, l]) => `<span class="chip fchip ${s.scope === v ? 'on' : ''}" onclick="setSyncScope('${v}')">${l}</span>`).join('')}
      </div>
      ${s.scope === 'custom' ? `<div style="display:flex;align-items:center;gap:8px;margin:10px 0 4px;font-size:13px;flex-wrap:wrap">
        <span>拉取近</span>
        <input class="inp" id="syncDaysInput" style="width:110px" type="number" min="1" max="36500" step="1" value="${esc(s.days)}" oninput="setSyncDays(this.value)">
        <span>天的聊天记录</span>
        <span style="font-size:11.5px;color:var(--ink3)">1 ~ 36500 天（填 3650 ≈ 10 年，基本等同全部历史）</span>
      </div>` : ''}
      <div class="modal-kv" style="margin-top:10px">
        <div class="kv"><span>本次范围</span><b id="syncRangeText">${esc(syncRangeLabel(s.scope, s.days))}</b></div>
        <div class="kv"><span>同步后</span><b><label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer"><input type="checkbox" id="syncAnalyzeChk" ${s.analyze ? 'checked' : ''} onchange="setSyncAnalyze(this.checked)">自动分析有新增消息的客户</label></b></div>
      </div>
      <div class="note" style="margin-top:10px;font-size:12px;line-height:1.7">${syncTip(s.scope)}</div>
      ${s.msg ? `<div class="note" style="margin-top:8px;color:#C4320A">${esc(s.msg)}</div>` : ''}
      <div class="modal-actions">
        <button class="btn" onclick="closeSyncModal()">取消</button>
        <button class="btn primary" id="syncGoBtn" onclick="startSyncFromModal()">${s.analyze ? '开始同步并分析' : '开始同步'}</button>
      </div>
    </div>
  </div>`;
}
function refreshSyncModal() { const m = $('#modalRoot'); if (m) m.innerHTML = SYNC_SEL.open ? syncModalHtml() : ''; }
function openSyncModal(preset) { SYNC_SEL = { open: true, scope: preset || 'custom', days: '30', analyze: true, msg: '' }; refreshSyncModal(); }
function closeSyncModal() { SYNC_SEL.open = false; refreshSyncModal(); }
function setSyncScope(v) { SYNC_SEL.scope = v; SYNC_SEL.msg = ''; refreshSyncModal(); }
function setSyncDays(v) {
  SYNC_SEL.days = String(v || '').replace(/[^\d]/g, '');
  SYNC_SEL.msg = '';
  const el = $('#syncRangeText'); if (el) el.textContent = syncRangeLabel('custom', SYNC_SEL.days);
}
function setSyncAnalyze(checked) {
  SYNC_SEL.analyze = !!checked;
  const b = $('#syncGoBtn'); if (b) b.textContent = SYNC_SEL.analyze ? '开始同步并分析' : '开始同步';
}
function startSyncFromModal() {
  const s = SYNC_SEL;
  let scope = s.scope, days = 0;
  if (scope === 'custom') {
    days = parseInt(s.days, 10);
    if (!(days >= 1 && days <= 36500)) { SYNC_SEL.msg = '请输入 1 ~ 36500 之间的正整数天数'; refreshSyncModal(); return; }
    scope = 'days:' + days;
  }
  const analyze = !!s.analyze;
  closeSyncModal();
  startSync(scope, analyze, days);
}
async function startAnalyze(opts) {
  try {
    const r = await api('/api/analyze', { method: 'POST', body: opts || {} });
    if (r.running) toast('已有分析任务在进行中，继续显示进度');
    else toast(`已开始分析 ${r.total} 家客户（后台并发调用模型）`);
    startPolling(r.job_id, 'analyze');
  } catch (e) { toast(e.message, 'err'); }
}
function startAnalyzeAll() {
  const n = (S.status && S.status.counts && S.status.counts.with_messages) || 0;
  if (!n) { toast('还没有聊天记录可分析：请先同步聊天记录', 'err'); return; }
  if (!confirm(`将批量分析所有有聊天记录的客户（共 ${n} 家），按当前并发设置可能需要几分钟，期间可继续使用其它页面。确定开始？`)) return;
  startAnalyze({ all: true });
}

/* ================================================================
   五、工作台总览
================================================================ */
const ICO = {
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  alert: '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  check: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
  radar: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  smile: '<circle cx="12" cy="12" r="9"/><path d="M8 14s1.5 2 4 2 4-2 4-2"/><path d="M9 9h.01M15 9h.01"/>',
};

function kpiCard(label, ico, bg, col, num, unit, foot) {
  return `<div class="card kpi">
    <div class="k-top"><span>${esc(label)}</span><span class="k-ico" style="background:${bg};color:${col}"><svg viewBox="0 0 24 24">${ico}</svg></span></div>
    <div class="k-num num">${esc(num)}${unit ? `<small>${esc(unit)}</small>` : ''}</div>
    <div class="k-foot">${foot || ''}</div>
  </div>`;
}

function vDashboard() {
  const d = S.dash;
  if (!d) return '';
  const c = d.counts, w = d.wecom || {}, m = d.model || {};
  const isWin = !!(S.status && S.status.platform === 'win32');
  const srcName = isWin ? 'wecom-agent' : 'wecom-local';
  const head = `
  <div class="page-head">
    <div>
      <div class="eyebrow">工作台总览</div>
      <h1>客户洞察工作台</h1>
      <p class="sub">数据来自本机企业微信服务群 · 共 ${c.customers} 家客户 · 已分析 ${c.analyzed} 家 · 今日消息 ${c.messages_today} 条</p>
    </div>
    <div class="head-actions">
      <button class="btn" onclick="startSync('scan')">⟳ 仅扫描群名</button>
      <button class="btn" onclick="startSync('today')">⟳ 同步今日聊天记录</button>
      <button class="btn primary" onclick="startSync('today', true)">⟳ 同步今日并分析</button>
      <button class="btn" onclick="openSyncModal('custom')">⏱ 自定义拉取范围</button>
      <button class="btn soft" onclick="startAnalyze({limit:20})">✦ 分析 Top 20 活跃客户</button>
      <button class="btn soft" onclick="startAnalyzeAll()">✦ 分析全部客户</button>
    </div>
  </div>`;

  if (!c.customers) {
    return head + `
    <div class="card" style="padding:26px 28px">
      <div class="eyebrow">开始使用 · 三步</div>
      <h2 style="margin:4px 0 10px;font-size:20px;letter-spacing:-.01em">把本机企微里的客户群，变成你的客户洞察工作台</h2>
      <p class="sub" style="margin:0 0 18px;color:var(--ink2);font-size:13px">系统会自动扫描你企业微信里的「领星」客户群，按群名里的客户 ID 识别公司名称并合并同一客户的多个群（财务群 / 供应链群等），无需手工建客户。</p>
      <div class="steps-num">
        <div class="step-row"><div class="no">1</div><div><b>企业微信数据源（${srcName}）</b><span>${w.ok ? '已就绪：检测到本机企业微信进程 ✅' : '未就绪：请先打开企业微信桌面端并确认已安装 ' + srcName + '（' + esc(w.text || '') + '）'}</span></div></div>
        <div class="step-row"><div class="no">2</div><div><b>扫描企微群并同步聊天记录</b><span>先点「仅扫描群名」秒级生成客户列表；再按需拉取群消息——支持今日 / 近 7 天 / 近 30 天 / 近 90 天 / <b>全部历史</b> / <b>自定义天数</b>（${isWin ? 'Windows 走 wecom-agent，每次调用会重新取密钥较慢' : 'wecom-local 需串行调用，每个群约 2~3 秒'}；已同步且无新消息的群会自动跳过，只有新消息的群才会重新拉取）。</span>
          <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm primary" onclick="startSync('scan')">⟳ 仅扫描群名</button><button class="btn sm" onclick="startSync('today')">⟳ 同步今日聊天记录</button><button class="btn sm" onclick="startSync('today', true)">⟳ 同步今日并分析</button><button class="btn sm" onclick="openSyncModal('custom')">⏱ 自定义拉取范围</button></div></div></div>
        <div class="step-row"><div class="no">3</div><div><b>配置模型 API 并开始分析</b><span>${m.configured ? '模型已配置：' + esc(m.provider_name + ' · ' + m.model) + ' ✅' : '尚未配置模型：到「数据接入与设置」里填豆包 / DeepSeek / OpenAI / 通义千问的 API Key，或先用「演示模型」体验。'}</span>
          <div style="margin-top:8px"><a class="btn sm" href="#/settings">前往数据接入与设置 →</a></div></div></div>
      </div>
    </div>`;
  }

  const kpis = `<div class="kpis">
    ${kpiCard('服务中客户', ICO.users, '#EEF1FF', '#3B5BDB', c.customers, '家', `<span class="muted">企微群 ${c.conversations} 个 · 已验收 ${d.verified || 0} 家</span>`)}
    ${kpiCard('风险 / 流失预警', ICO.alert, '#FEECEB', '#E5484D', c.risk, '家', `<span class="muted">已分析 ${c.analyzed} 家</span>`)}
    ${kpiCard('待跟进需求', ICO.check, '#E6F7F5', '#0E9F8E', c.impl_needs + c.opt_needs, '条', `<span class="muted">实施 ${c.impl_needs} · 优化 ${c.opt_needs}${c.p0_needs ? ' · P0 ' + c.p0_needs : ''}</span>`)}
    ${kpiCard('竞品高风险客户', ICO.radar, '#FFF3E0', '#B45309', c.comp_high, '家', `<span class="muted">出现 L3+ 竞品信号</span>`)}
    ${kpiCard('平均情绪指数', ICO.smile, '#F2EEFF', '#5B34D6', d.avg_sentiment === null || d.avg_sentiment === undefined ? '—' : d.avg_sentiment, '', `<span class="muted">已分析客户均值 · 0–100</span>`)}
  </div>`;

  // 健康分布
  const sd = d.status_dist || [];
  const colorOf = { '健康': '#12B76A', '需关注': '#F59E0B', '风险': '#F97316', '流失预警': '#E5484D', '未分析': '#CBD5E1' };
  const segs = sd.filter((x) => x.n > 0).map((x) => ({ v: x.n, c: colorOf[x.status] || '#CBD5E1' }));
  const healthCard = `<div class="card c5">
    <div class="card-h"><h3>客户健康分布</h3><span class="cap">${c.customers} 家客户</span></div>
    <div style="display:flex;align-items:center;gap:22px;flex-wrap:wrap;justify-content:center;padding-top:6px">
      ${donutSVG(segs, 168, 22, c.analyzed, '已分析 / 总数')}
      <div class="legend" style="flex:1;min-width:128px">
        ${sd.map((x) => `<div class="lg"><i class="sw" style="background:${colorOf[x.status] || '#CBD5E1'}"></i>${esc(x.status)} <b>${x.n}</b></div>`).join('')}
      </div>
    </div>
    ${c.analyzed < c.customers ? `<div class="note" style="margin-top:12px">还有 ${c.customers - c.analyzed} 家客户未分析。点右上角「分析 Top 20 活跃客户」先跑一批、「分析全部客户」批量跑完，或在客户 360 里单客户分析。</div>` : ''}
  </div>`;

  // 需求分类分布
  const implCats = d.req_cats ? d.req_cats.implementation : [];
  const optCats = d.req_cats ? d.req_cats.optimization : [];
  const maxImpl = Math.max(1, ...implCats.map((x) => x.n));
  const maxOpt = Math.max(1, ...optCats.map((x) => x.n));
  const reqDistCard = `<div class="card c7">
    <div class="card-h"><h3>需求分布</h3><span class="cap">来自已分析客户 · <a class="more" href="#/requirements">需求中心 →</a></span></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:18px">
      <div>
        <div class="subh" style="margin-bottom:4px">实施需求 <span class="badge teal">${c.impl_needs}</span></div>
        ${implCats.length ? implCats.map((x) => hbar(x.category, x.n, maxImpl, '#4C6FFF')).join('') : '<div class="muted" style="font-size:12px;padding:10px 0">暂无数据，同步并分析后生成</div>'}
      </div>
      <div>
        <div class="subh" style="margin-bottom:4px">产品优化需求 <span class="badge violet">${c.opt_needs}</span></div>
        ${optCats.length ? optCats.map((x) => hbar(x.category, x.n, maxOpt, '#7A5AF8')).join('') : '<div class="muted" style="font-size:12px;padding:10px 0">暂无数据，同步并分析后生成</div>'}
      </div>
    </div>
  </div>`;

  // 风险客户
  const riskRows = (d.risk_list || []).map((r) => `<tr class="link" onclick="goCustomer('${esc(r.id)}')">
      <td><div class="cust"><div class="c-ava" style="background:${avaColor(r.id)}">${esc(shortName(r.name))}</div><div><div class="c-name">${esc(r.name)}</div><div class="c-id">${esc(r.id)}</div></div></div></td>
      <td>${gradeHtml(r.grade)}</td>
      <td>${healthBar(r.health)}</td>
      <td><span class="badge ${r.status === '流失预警' ? 'red' : 'amber'}">${esc(r.status)}</span></td>
      <td style="font-size:12px;color:var(--ink2)">${esc(r.comp || r.summary || '')}</td>
    </tr>`).join('');
  const riskCard = `<div class="card c7">
    <div class="card-h"><h3>风险客户 · 需优先跟进</h3><a class="more" href="#/customers">全部客户 →</a></div>
    ${riskRows ? `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>客户</th><th>等级</th><th>健康分</th><th>状态</th><th>主要信号</th></tr></thead><tbody>${riskRows}</tbody></table></div>`
      : emptyBox('🌤', '暂无风险客户', '识别到「风险 / 流失预警」的客户会出现在这里。')}
  </div>`;

  // 最新需求
  const recent = (d.recent_needs || []).map((r) => `<div class="insight-li" style="cursor:pointer" onclick="goCustomer('${esc(r.customer_id)}')">
      <i class="dot" style="background:${r.kind === 'optimization' ? '#7A5AF8' : '#4C6FFF'}"></i>
      <div style="flex:1;min-width:0"><b>${esc(r.title)}</b>
        <div style="font-size:11.5px;color:var(--ink3);margin-top:2px">${esc(r.customer_name || r.customer_id)} · ${r.kind === 'optimization' ? '产品优化' : '实施'} · ${esc(r.priority)} · ${fmtTime(r.quote_time || r.created_at)}</div></div>
      <span style="flex:none">${priChip(r.priority)}</span>
    </div>`).join('');
  const recentCard = `<div class="card c5">
    <div class="card-h"><h3>最新识别需求</h3><a class="more" href="#/requirements">需求中心 →</a></div>
    ${recent || emptyBox('📭', '还没有需求', '同步聊天记录并分析客户后，识别的需求会出现在这里。')}
  </div>`;

  // 竞品
  const comps = (d.recent_comps || []).map((k) => `<div class="insight-li" style="cursor:pointer" onclick="goCustomer('${esc(k.customer_id)}')">
      <i class="dot" style="background:#F59E0B"></i>
      <div style="flex:1;min-width:0"><b>${esc(k.competitor)}</b> <span style="font-size:11.5px;color:var(--ink3)">· ${esc(k.customer_name || '')} · ${fmtTime(k.occurred_at)}</span>
      <div style="font-size:12px;color:var(--ink2);margin-top:2px">“${esc((k.quote || '').slice(0, 60))}”</div></div>
      <span style="flex:none">${levelBadge(k.level)}</span></div>`).join('');
  const compCard = `<div class="card c6">
    <div class="card-h"><h3>最近竞品信号</h3><span class="cap">${(d.counts && d.counts.comp_high) ? 'L3+ 客户 ' + d.counts.comp_high + ' 家' : ''}</span></div>
    ${comps || emptyBox('📡', '暂无竞品信号', '聊天记录里提到竞品（店小秘、马帮、易仓…）时会被识别出来。')}
  </div>`;

  // 同步与模型状态
  const ls = d.last_sync;
  const syncCard = `<div class="card c6">
    <div class="card-h"><h3>数据源与模型</h3><span class="cap">本地运行</span></div>
    <div class="kv"><span>企微数据源（${srcName}）</span><b>${w.ok ? '<span class="badge green">已连接</span>' : '<span class="badge amber">未就绪</span>'}</b></div>
    <div class="kv"><span>上次同步</span><b>${ls ? esc(fmtTime(ls.finished_at || ls.started_at)) + ' · ' + (ls.status === 'done' ? '成功' : '失败') : '尚未同步'}</b></div>
    ${ls ? `<div class="note" style="margin:10px 0 4px">${esc(ls.detail || '')}</div>` : ''}
    <div class="kv"><span>分析模型</span><b>${m.configured ? esc(m.provider_name + ' · ' + m.model) : '<span class="badge amber">未配置</span>'}</b></div>
    <div class="kv"><span>消息 / 客户</span><b>${c.messages} 条 / ${c.customers} 家</b></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">
      <button class="btn sm" onclick="startSync('today')">⟳ 同步今日</button>
      <button class="btn sm" onclick="startSync('today', true)">⟳ 同步并分析</button>
      <button class="btn sm" onclick="startSync('7d')">⟳ 同步近 7 天</button>
      <button class="btn sm" onclick="openSyncModal('custom')">⏱ 自定义范围</button>
      <button class="btn sm" onclick="startAnalyze({limit:20})">✦ 分析 Top 20</button>
      <button class="btn sm" onclick="startAnalyzeAll()">✦ 分析全部</button>
      <a class="btn sm" href="#/settings">模型设置 →</a>
    </div>
  </div>`;

  return head + kpis + `<div class="grid g12">${healthCard}${reqDistCard}</div>
  <div class="grid g12" style="margin-top:16px">${riskCard}${recentCard}</div>
  <div class="grid g12" style="margin-top:16px">${compCard}${syncCard}</div>`;
}

/* ================================================================
   六、客户列表
================================================================ */
const MODULE_OPTS = ['订单', '采购', '库存', 'FBA', '广告', '财务', '报表'];
const BIZ_OPTS = ['Amazon', 'Walmart', 'TikTok Shop', 'Temu', 'Shopee', '独立站', 'Wayfair', 'eBay', 'FBA', 'FBM', '海外仓', '自发货'];
const GRADE_OPTS = [['', '全部'], ['S', 'S'], ['A', 'A'], ['B', 'B'], ['C', 'C'], ['__none__', '未赋级']];
const STAGE_OPTS = ['', '实施中', '已验收'];
const HEALTH_OPTS = ['', '健康', '需关注', '风险', '流失预警', '未分析'];

function custFilterQuery() {
  const f = S.custFilter;
  const qs = new URLSearchParams();
  if (f.q.trim()) qs.set('q', f.q.trim());
  if (f.grade) qs.set('grade', f.grade);
  if (f.stage) qs.set('stage', f.stage);
  if (f.module) qs.set('module', f.module);
  if (f.biz) qs.set('biz', f.biz);
  if (f.status) qs.set('status', f.status);
  return qs.toString();
}

async function loadCustomers() {
  const qs = new URLSearchParams(custFilterQuery());
  qs.set('page', String(S.custPage || 1));
  qs.set('page_size', String(S.custPageSize || 20));
  const r = await api('/api/customers?' + qs.toString());
  S.customers = r.items || [];
  S.custTotal = r.total || 0;
  if (r.page) S.custPage = r.page;
}

function exportCustomers() {
  const qs = custFilterQuery();
  const url = '/api/customers/export' + (qs ? '?' + qs : '');
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.appendChild(a); a.click(); a.remove();
  toast(`正在导出${custFilterActive() ? '当前筛选的 ' : ''}${S.custTotal} 条客户为 CSV`, 'ok');
}

function setCustFilter(k, v) {
  S.custFilter[k] = v;
  S.custPage = 1;
  if (k === 'q') {
    S._focusSearch = true;
    clearTimeout(S._qTimer);
    S._qTimer = setTimeout(async () => { try { await loadCustomers(); render(); } catch (e) { toast(e.message, 'err'); } }, 260);
    return;
  }
  loadCustomers().then(() => render()).catch((e) => toast(e.message, 'err'));
}
function resetCustFilter() {
  S.custFilter = { q: '', grade: '', stage: '', module: '', biz: '', status: '' };
  S.custPage = 1;
  loadCustomers().then(() => render()).catch((e) => toast(e.message, 'err'));
}
function custFilterActive() {
  const f = S.custFilter;
  return !!(f.q.trim() || f.grade || f.stage || f.module || f.biz || f.status);
}
function restoreSearchFocus() {
  if (!S._focusSearch) return;
  S._focusSearch = false;
  const el = $('#custSearch');
  if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* ignore */ } }
}
function refreshCustomersView() { const v = $('#view'); if (v) v.innerHTML = vCustomers(); }
function gotoCustPage(p) {
  const pages = Math.max(1, Math.ceil((S.custTotal || 0) / (S.custPageSize || 20)));
  p = Math.min(Math.max(1, parseInt(p, 10) || 1), pages);
  if (p === S.custPage) return;
  S.custPage = p;
  loadCustomers().then(() => { refreshCustomersView(); window.scrollTo({ top: 0, behavior: 'smooth' }); }).catch((e) => toast(e.message, 'err'));
}
function setCustPageSize(v) {
  const n = parseInt(v, 10);
  if (CUST_PAGE_SIZES.indexOf(n) < 0) return;
  S.custPageSize = n;
  S.custPage = 1;
  try { localStorage.setItem('ci_cust_page_size', String(n)); } catch (e) { /* ignore */ }
  loadCustomers().then(() => refreshCustomersView()).catch((e) => toast(e.message, 'err'));
}
function toggleCustColPanel() { S.colPanel = !S.colPanel; refreshCustomersView(); }
function saveCustCols() { try { localStorage.setItem('ci_cust_cols', JSON.stringify(S.custCols)); } catch (e) { /* ignore */ } }
function toggleCustCol(key, checked) {
  const def = CUST_COL_DEFS.find((d) => d.key === key);
  if (!def || def.fixed) return;
  if (!S.custCols) S.custCols = custDefaultCols();
  S.custCols[key] = !!checked;
  saveCustCols();
  refreshCustomersView();
}
function resetCustCols() {
  S.custCols = custDefaultCols();
  saveCustCols();
  refreshCustomersView();
}
function pagerItems(page, pages) {
  if (pages <= 7) { const a = []; for (let i = 1; i <= pages; i++) a.push(i); return a; }
  const set = new Set([1, pages, page - 1, page, page + 1]);
  if (page <= 3) { set.add(2); set.add(3); set.add(4); }
  if (page >= pages - 2) { set.add(pages - 1); set.add(pages - 2); set.add(pages - 3); }
  const nums = Array.from(set).filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const out = [];
  for (let i = 0; i < nums.length; i++) {
    if (i > 0 && nums[i] - nums[i - 1] > 1) out.push('…');
    out.push(nums[i]);
  }
  return out;
}
function customersPagerHtml(total, page, pages) {
  const size = S.custPageSize || 20;
  const nums = pagerItems(page, pages).map((n) => (n === '…'
    ? '<span class="pg-dots">…</span>'
    : `<button class="btn sm pg ${n === page ? 'on' : ''}" onclick="gotoCustPage(${n})">${n}</button>`)).join('');
  return `<div class="pager-wrap">
    <div>第 ${total ? (page - 1) * size + 1 : 0}–${Math.min(page * size, total)} 条 / 共 ${total} 条${custFilterActive() ? ' · 筛选后' : ''} · 第 ${page} / ${pages} 页</div>
    <div class="pager">
      <label class="pager-size">每页
        <select class="inp sm" onchange="setCustPageSize(this.value)">${CUST_PAGE_SIZES.map((n) => `<option value="${n}" ${n === size ? 'selected' : ''}>${n} 条</option>`).join('')}</select>
      </label>
      <button class="btn sm" ${page <= 1 ? 'disabled' : ''} onclick="gotoCustPage(1)">« 首页</button>
      <button class="btn sm" ${page <= 1 ? 'disabled' : ''} onclick="gotoCustPage(${page - 1})">‹ 上一页</button>
      ${nums}
      <button class="btn sm" ${page >= pages ? 'disabled' : ''} onclick="gotoCustPage(${page + 1})">下一页 ›</button>
      <button class="btn sm" ${page >= pages ? 'disabled' : ''} onclick="gotoCustPage(${pages})">末页 »</button>
    </div>
  </div>`;
}

function fchip(label, active, onclick) {
  return `<span class="chip fchip ${active ? 'on' : ''}" onclick="${onclick}">${esc(label)}</span>`;
}

let IMPORT = { open: false, msg: '', busy: false };

function vCustomers() {
  const f = S.custFilter;
  const rows = S.customers || [];
  const total = S.custTotal;
  const pageSize = S.custPageSize || 20;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.min(Math.max(1, S.custPage || 1), pages);
  if (S.custPage !== page) S.custPage = page;

  const fbar = (label, key, opts) => `<div class="fbar"><span class="flab">${esc(label)}</span>${opts.map(([v, l]) => fchip(l, f[key] === v, `setCustFilter('${key}','${v}')`)).join('')}</div>`;

  const cellMap = {
    customer: (c) => `<td><div class="cust"><div class="c-ava" style="background:${avaColor(c.id)}">${esc(shortName(c.name))}</div><div><div class="c-name">${esc(c.name)}</div><div class="c-id">${esc(c.id)}${c.conv_count > 1 ? ' · ' + c.conv_count + ' 个群' : ''}</div></div></div></td>`,
    grade: (c) => `<td>${gradeHtml(c.grade)}</td>`,
    biz: (c) => {
      const biz = (c.platforms || []).map((p) => `<span class="chip blue">${esc(p)}</span>`).join('') + (c.logistics || []).map((l) => `<span class="chip teal">${esc(l)}</span>`).join('');
      const mods = (c.modules || []).length ? '板块：' + c.modules.join(' · ') : '';
      return `<td>${biz || mods ? `<div class="chips">${biz || '<span class="muted">未识别</span>'}</div>${mods ? `<div class="sub" title="${esc(mods)}" style="max-width:190px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(mods)}</div>` : ''}` : '<span class="muted">待分析</span>'}</td>`;
    },
    kp: (c) => {
      const kp = (c.kp || []).slice(0, 2).map((p) => p.name + (p.role && p.role !== '成员' ? '（' + p.role + '）' : '')).join('、');
      return `<td style="font-size:12px;color:var(--ink2);max-width:140px">${kp ? esc(kp) : '<span class="muted">—</span>'}</td>`;
    },
    stage: (c) => `<td>${stageBadge(c.stage)}</td>`,
    health: (c) => `<td>${healthBar(c.health)}</td>`,
    req: (c) => {
      const reqs = (c.impl_cnt || c.opt_cnt)
        ? `${c.impl_cnt ? `<span class="badge teal">实施 ${c.impl_cnt}</span> ` : ''}${c.opt_cnt ? `<span class="badge violet">优化 ${c.opt_cnt}</span>` : ''}`
        : '<span class="muted">—</span>';
      return `<td>${reqs}</td>`;
    },
    comp: (c) => `<td>${compBadge(c.comp)}</td>`,
    active: (c) => `<td style="font-size:11.5px;color:var(--ink3);white-space:nowrap">${c.last_active ? ago(c.last_active) : '—'}</td>`,
    ops: (c) => `<td style="white-space:nowrap"><span class="link-btn" onclick="event.stopPropagation();goCustomer('${esc(c.id)}')">查看客户详情 →</span></td>`,
  };

  const colOn = S.custCols || custDefaultCols();
  const activeCols = CUST_COL_DEFS.filter((d) => d.fixed || colOn[d.key]);
  const theadHtml = activeCols.map((d) => `<th>${esc(d.label)}</th>`).join('');
  const body = rows.map((c) => `<tr class="link" onclick="goCustomer('${esc(c.id)}')">${activeCols.map((d) => cellMap[d.key](c)).join('')}</tr>`).join('');

  const colPanelHtml = S.colPanel ? `<div class="col-panel">
    <div class="col-panel-h"><b>显示列</b><span>勾选要在表格中显示的字段；「客户」「操作」固定显示，设置保存在本机。</span><button class="btn sm" onclick="resetCustCols()">恢复默认</button></div>
    <div class="col-chks">${CUST_COL_DEFS.map((d) => `<label class="col-chk ${d.fixed ? 'disabled' : ''}"><input type="checkbox" ${colOn[d.key] ? 'checked' : ''} ${d.fixed ? 'disabled' : ''} onchange="toggleCustCol('${d.key}', this.checked)"><span>${esc(d.label)}${d.fixed ? '（固定）' : ''}</span></label>`).join('')}</div>
  </div>` : '';

  const tableHtml = rows.length ? `<div class="tbl-wrap"><table class="tbl">
    <thead><tr>${theadHtml}</tr></thead>
    <tbody>${body}</tbody></table></div>
    ${customersPagerHtml(total, page, pages)}`
    : `<div class="empty"><div class="big">🔍</div><b>没有匹配的客户</b>试试放宽筛选条件，或 <span class="link-btn" onclick="resetCustFilter()">重置筛选</span></div>`;

  return `
  <div class="page-head">
    <div>
      <div class="eyebrow">客户列表</div>
      <h1>客户列表</h1>
      <p class="sub">来自本机企微群名自动识别：命中领星客户群按客户 ID 合并（同 ID 多个群自动合并为一个客户）。</p>
    </div>
    <div class="head-actions">
      <button class="btn" onclick="exportCustomers()">⇩ 导出 CSV</button>
      <button class="btn" onclick="openImportModal()">⇪ 批量导入客户信息</button>
      <button class="btn" onclick="startSync('scan')">⟳ 重新扫描群名</button>
      <button class="btn" onclick="startSync('today')">⟳ 同步今日聊天记录</button>
      <button class="btn primary" onclick="startSync('today', true)">⟳ 同步今日并分析</button>
      <button class="btn" onclick="openSyncModal('custom')">⏱ 自定义拉取范围</button>
    </div>
  </div>

  <div class="card tight" style="margin-bottom:14px">
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
      <div style="width:260px"><input class="inp" id="custSearch" placeholder="搜索客户名称 / 客户ID / 别名" value="${esc(f.q)}" oninput="setCustFilter('q', this.value)"></div>
      <div class="seg">
        ${GRADE_OPTS.map(([v, l]) => `<button class="${f.grade === v ? 'on' : ''}" onclick="setCustFilter('grade','${v}')">${l === 'S' || l === 'A' || l === 'B' || l === 'C' ? l + ' 级' : l}</button>`).join('')}
      </div>
      <div style="margin-left:auto;display:flex;align-items:center;gap:8px;font-size:12px;color:var(--ink3)">
        <span>筛选出 <b class="num" style="color:var(--ink)">${total}</b> 条${custFilterActive() ? ' · <span class="link-btn" onclick="resetCustFilter()">重置筛选</span>' : ''}</span>
        <button class="btn sm" onclick="toggleCustColPanel()">⚙ 列设置${S.colPanel ? ' ▴' : ' ▾'}</button>
      </div>
    </div>
    ${fbar('实施状态', 'stage', STAGE_OPTS.map((v) => [v, v || '全部']))}
    ${fbar('使用板块', 'module', [['', '全部']].concat(MODULE_OPTS.map((m) => [m, m])).concat([['__none__', '未识别']]))}
    ${fbar('业务情况', 'biz', [['', '全部']].concat(BIZ_OPTS.map((m) => [m, m])).concat([['__none__', '未识别']]))}
    ${fbar('健康状态', 'status', HEALTH_OPTS.map((v) => [v, v || '全部']))}
    ${colPanelHtml}
  </div>

  <div class="card" style="padding:8px 18px 10px">${tableHtml}</div>
  ${IMPORT.open ? importModalHtml() : ''}`;
}

/* ---------------- 客户信息 CSV 导入 / 导出（以客户ID为准） ---------------- */
function openImportModal() { IMPORT = { open: true, msg: '', busy: false }; const m = $('#modalRoot'); if (m) m.innerHTML = importModalHtml(); }
function closeImportModal() { IMPORT.open = false; const m = $('#modalRoot'); if (m) m.innerHTML = ''; render(); }
function importModalHtml() {
  return `<div class="modal-mask" onclick="if(event.target===this) closeImportModal()">
    <div class="modal" style="width:600px">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <span class="badge indigo">表格导入</span>
        <span style="font-size:11.5px;color:var(--ink3)">CSV（Excel 可另存为 CSV）· 以客户ID为准匹配</span>
      </div>
      <h3>批量导入客户信息</h3>
      <p>一次可更新 <b>客户名称、客户等级、实施状态、负责人</b>：以<b>客户ID</b>为唯一匹配依据，留空的单元格保持原值，表格里没列出的客户不受影响。</p>
      <div class="modal-kv">
        <div class="kv"><span>识别列名</span><b>客户ID / 客户名称 / 客户等级 / 实施状态 / 负责人</b></div>
        <div class="kv"><span>客户等级</span><b>S · A · B · C（填「未赋级」或「无」可清空）</b></div>
        <div class="kv"><span>实施状态</span><b>实施中 · 已验收（「验收」「已上线」自动归为已验收）</b></div>
        <div class="kv"><span>负责人</span><b>直接填姓名；填「无」或「-」可清空</b></div>
        <div class="kv"><span>匹配规则</span><b>只认客户ID，ID 不存在则计入「未匹配」，不会按名称猜测</b></div>
      </div>
      <div class="dropzone" style="margin-top:12px">
        <b>选择表格文件（CSV）</b>
        推荐流程：先点「导出 CSV」→ 在 Excel 里修改 → 另存为 CSV 再导入
        <div class="dz-btn" style="display:flex;justify-content:center;gap:6px;margin-top:10px">
          <label class="btn sm primary" style="cursor:pointer">选择 CSV 文件<input type="file" accept=".csv,text/csv" style="display:none" onchange="importCustomerFile(this)"></label>
          <button class="btn sm" onclick="downloadImportTemplate()">下载模板</button>
        </div>
      </div>
      ${IMPORT.msg ? `<div class="note" style="margin-top:10px;color:${IMPORT.busy ? 'var(--ink3)' : '#0A7F7C'};white-space:pre-wrap">${esc(IMPORT.msg)}</div>` : ''}
      <div class="modal-actions"><button class="btn primary" onclick="closeImportModal()">完成</button></div>
    </div>
  </div>`;
}

function parseCSV(text) {
  text = text.replace(/^\uFEFF/, '');
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== '');
  return lines.map((l) => {
    const out = []; let cur = '', inQ = false;
    for (let i = 0; i < l.length; i++) {
      const ch = l[i];
      if (inQ) {
        if (ch === '"') { if (l[i + 1] === '"') { cur += '"'; i++; } else inQ = false; } else cur += ch;
      } else {
        if (ch === '"') inQ = true;
        else if (ch === ',' || ch === '\t' || ch === '，') { out.push(cur.trim()); cur = ''; }
        else cur += ch;
      }
    }
    out.push(cur.trim());
    return out;
  });
}

function findImportCol(header, exactNames, fuzzyNames) {
  for (let i = 0; i < header.length; i++) {
    if (exactNames.indexOf(String(header[i]).trim()) >= 0) return i;
  }
  if (fuzzyNames && fuzzyNames.length) {
    for (let i = 0; i < header.length; i++) {
      const h = String(header[i]).trim();
      if (h && fuzzyNames.some((k) => h.indexOf(k) >= 0)) return i;
    }
  }
  return -1;
}

async function importCustomerFile(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  input.value = '';
  let text = '';
  try { text = await file.text(); } catch (e) { IMPORT.msg = '读取文件失败：' + e.message; refreshImportModal(); return; }
  const rows = parseCSV(text);
  if (rows.length < 2) { IMPORT.msg = '文件是空的（至少需要一行表头 + 一行数据）'; refreshImportModal(); return; }
  const header = rows[0];
  const ci = findImportCol(header, ['客户ID', '客户id', '客户编号', '企业ID', 'ID'], ['客户ID', '客户id', '企业ID', '客户编号']);
  if (ci < 0) { IMPORT.msg = '没有找到「客户ID」列：请用「导出 CSV」或模板作为表头（至少包含 客户ID 列）'; refreshImportModal(); return; }
  const ni = findImportCol(header, ['客户名称', '公司名称', '客户全称', '名称'], ['客户名称', '公司名称']);
  const gi = findImportCol(header, ['客户等级', '等级', '客户级别'], ['等级']);
  const si = findImportCol(header, ['实施状态', '状态'], ['实施状态']);
  const oi = findImportCol(header, ['负责人', '实施负责人', '顾问'], ['负责人']);
  if (ni < 0 && gi < 0 && si < 0 && oi < 0) {
    IMPORT.msg = '只有客户ID列，没有可更新的列（客户名称 / 客户等级 / 实施状态 / 负责人）'; refreshImportModal(); return;
  }
  const payload = [];
  for (let i = 1; i < rows.length; i++) {
    const r = rows[i];
    if (!r || !r.length) continue;
    const item = { id: String(r[ci] || '').trim() };
    if (ni >= 0) item.name = String(r[ni] || '').trim();
    if (gi >= 0) item.grade = String(r[gi] || '').trim();
    if (si >= 0) item.stage = String(r[si] || '').trim();
    if (oi >= 0) item.owner = String(r[oi] || '').trim();
    if (!item.id && !item.name && !item.grade && !item.stage && !item.owner) continue;
    payload.push(item);
  }
  if (!payload.length) { IMPORT.msg = '没有可导入的数据行'; refreshImportModal(); return; }
  if (payload.length > 2000) { IMPORT.msg = `一次最多导入 2000 行（当前 ${payload.length} 行），请拆分后再试`; refreshImportModal(); return; }
  IMPORT.busy = true; IMPORT.msg = `正在导入 ${payload.length} 行…`; refreshImportModal();
  try {
    const r = await api('/api/customers/import', { method: 'POST', body: { rows: payload } });
    let m = `导入完成：共 ${r.total} 行，更新 ${r.updated} 条`;
    if (r.unchanged) m += `，无变化 ${r.unchanged} 条`;
    if (r.no_id) m += `，缺少客户ID ${r.no_id} 行`;
    if (r.unmatched) m += `\n未匹配到客户ID ${r.unmatched} 条` + (r.unmatched_sample && r.unmatched_sample.length ? '：' + r.unmatched_sample.join('、') + (r.unmatched > r.unmatched_sample.length ? ' 等' : '') : '');
    if (r.invalid) m += `\n字段无法识别 ${r.invalid} 条：` + (r.invalid_sample || []).join('；');
    IMPORT.msg = m;
    IMPORT.busy = false;
    toast(`导入完成：更新 ${r.updated} 条`, 'ok');
    await loadCustomers();
  } catch (e) {
    IMPORT.busy = false;
    IMPORT.msg = '导入失败：' + e.message;
    toast(IMPORT.msg, 'err');
  }
  refreshImportModal();
  render();
}
function refreshImportModal() { const m = $('#modalRoot'); if (m) m.innerHTML = importModalHtml(); }
function downloadImportTemplate() {
  const q = (s) => '"' + String(s == null ? '' : s).replace(/"/g, '""') + '"';
  const sample = (S.customers || []).slice(0, 5).map((c) => [q(c.id), q(c.name || ''), q(c.grade || ''), q(c.stage || '实施中'), q(c.owner || '')].join(',')).join('\n');
  const csv = '\uFEFF客户ID,客户名称,客户等级,实施状态,负责人\n' + (sample || '10023881,示例客户,S,实施中,张三') + '\n';
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = '客户信息导入模板.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/* ================================================================
   七、客户 360
================================================================ */
async function loadMessages(seq) {
  const id = S.detailId;
  const qs = new URLSearchParams();
  qs.set('limit', String(S.msgLimit || 200));
  if (S.msgConv) qs.set('conv', S.msgConv);
  try {
    const r = await api('/api/customers/' + encodeURIComponent(id) + '/messages?' + qs.toString());
    if (S.detailId !== id) return;
    S.detailMsgs = r;
  } catch (e) {
    S.detailMsgs = { total: 0, items: [], error: e.message };
  }
  if (S.route.name === 'customer' && S.detailTab === '会话纪要') {
    const v = $('#view'); if (v) v.innerHTML = vCustomer360();
  }
}

function setDetailTab(tab) {
  S.detailTab = tab;
  if (tab === '会话纪要' && S.detailMsgs && S.detailMsgs.error) S.detailMsgs = null;
  if (tab !== '会话纪要') { /* keep cached msgs */ }
  render();
}
function refreshMessages() { S.detailMsgs = null; render(); }
function setMsgConv(cid) { S.msgConv = cid; S.detailMsgs = null; S.msgLimit = 200; render(); }
function loadMoreMsgs() { S.msgLimit = (S.msgLimit || 200) + 300; S.detailMsgs = null; render(); }

async function patchCustomer(k, v) {
  try {
    const r = await api('/api/customers/' + encodeURIComponent(S.detailId), { method: 'PATCH', body: { [k]: v } });
    if (S.detail) S.detail.customer = Object.assign(S.detail.customer, r);
    S.customers = null; S.dash = null;
    toast(k === 'grade' ? '客户等级已更新' : '实施状态已更新', 'ok');
    render();
  } catch (e) { toast(e.message, 'err'); }
}

async function syncCustomer() {
  try {
    toast('正在同步该客户的群消息…');
    const r = await api('/api/customers/' + encodeURIComponent(S.detailId) + '/sync', { method: 'POST', body: { days: 14 } });
    toast(`已同步 ${r.groups} 个群，写入 ${r.saved} 条消息`, 'ok');
    S.detail = null; S.detailMsgs = null; S.dash = null; S.customers = null;
    render(true);
  } catch (e) { toast(e.message, 'err'); }
}

async function analyzeCustomer() {
  const id = S.detailId;
  const btn = $('#btnAnalyzeOne');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 分析中…'; }
  try {
    const r = await api('/api/customers/' + encodeURIComponent(id) + '/analyze', { method: 'POST', body: {} });
    if (r.status === 'skipped') toast('已跳过：' + (r.reason || ''), 'err');
    else toast(`分析完成：识别 ${r.needs || 0} 条需求 · ${r.comps || 0} 条竞品信号 · KP ${r.kp_count || 0} 人 · 健康分 ${r.health}`, 'ok');
    S.detail = await api('/api/customers/' + encodeURIComponent(id));
    S.customers = null; S.dash = null; S.reqData = null;
    await refreshStatus();
    render();
  } catch (e) {
    toast(e.message, 'err');
    if (btn) { btn.disabled = false; btn.innerHTML = '✦ 立即分析'; }
  }
}

async function refreshKp() {
  const btn = $('#btnRefreshKp');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 拉取中…'; }
  try {
    const r = await api('/api/customers/' + encodeURIComponent(S.detailId) + '/members', { method: 'POST', body: { force: false } });
    toast(`已识别 ${r.kp.length} 位关键人（客户侧成员 ${r.member_count} 人）`, 'ok');
    if (S.detail) { S.detail.customer.kp = r.kp; S.detail.members = { internal: r.internal, external: r.external }; }
    S.customers = null;
    render();
  } catch (e) {
    toast(e.message, 'err');
    if (btn) { btn.disabled = false; btn.textContent = '⟳ 识别群成员 / KP'; }
  }
}

async function setReqStatus(id, status) {
  try {
    await api('/api/requirements/' + id, { method: 'PATCH', body: { status: status } });
    let hit = null;
    if (S.detail) hit = (S.detail.requirements || []).find((r) => r.id === id);
    if (!hit && S.reqData) hit = (S.reqData.items || []).find((r) => r.id === id);
    if (hit) hit.status = status;
    toast('需求状态已更新为「' + status + '」', 'ok');
    render();
  } catch (e) { toast(e.message, 'err'); }
}

function copyReq(id) {
  let r = null;
  if (S.detail) r = (S.detail.requirements || []).find((x) => x.id === id);
  if (!r && S.reqData) r = (S.reqData.items || []).find((x) => x.id === id);
  if (!r) return;
  const t = `【${r.kind === 'optimization' ? '产品优化需求' : '实施需求'}】${r.title}\n${r.detail || ''}\n原话：${r.quote || ''}（${r.quote_sender || ''} ${r.quote_time ? fmtTime(r.quote_time) : ''}）`;
  copyText(t);
}

/* ---------------- 飞书需求单预填（产品优化需求） ---------------- */
const FEISHU_FIELD_IDS = {
  '企业ID': 'fs-company', '模块-落地页': 'fs-page', '反馈描述': 'fs-desc',
  '反馈角色': 'fs-role', '已支持的竞品': 'fs-comp', '反馈平台': 'fs-platform',
  '区域': 'fs-region', '快速需求类型': 'fs-quick', '提交人': 'fs-submitter',
};
const FEISHU_REQUIRED = ['企业ID', '模块-落地页', '反馈描述', '反馈角色', '已支持的竞品', '反馈平台', '区域', '提交人'];

function feishuMissing() {
  if (!S.feishu) return [];
  const v = S.feishu.values;
  return FEISHU_REQUIRED.filter((k) => !String(v[k] || '').trim());
}
function feishuCountLabel() {
  return '必填项已填 ' + (FEISHU_REQUIRED.length - feishuMissing().length) + ' / ' + FEISHU_REQUIRED.length;
}
function feishuSet(k, v) {
  if (!S.feishu) return;
  S.feishu.values[k] = v;
  const tag = document.querySelector('[data-fs-tag="' + k + '"]');
  if (tag) {
    const ok = !!String(v || '').trim();
    tag.className = 'badge ' + (ok ? 'green' : 'amber');
    tag.textContent = ok ? '已预填' : '需手选';
  }
  const el = $('#fs-count');
  if (el) el.textContent = feishuCountLabel();
}
function feishuSelectHtml(name, blankLabel) {
  const d = S.feishu.data, v = S.feishu.values[name] || '';
  const opts = d.options[name] || [];
  let html = `<option value="">${esc(blankLabel || '请选择')}</option>`;
  if (v && opts.indexOf(v) < 0) html += `<option value="${esc(v)}" selected>${esc(v)}</option>`;
  html += opts.map((o) => `<option value="${esc(o)}" ${o === v ? 'selected' : ''}>${esc(o)}</option>`).join('');
  return html;
}
function feishuModalHtml() {
  const d = S.feishu.data, v = S.feishu.values;
  const tag = (name) => {
    const ok = !!String(v[name] || '').trim();
    return `<span class="badge ${ok ? 'green' : 'amber'}" data-fs-tag="${esc(name)}" style="font-size:10px;padding:1px 6px;margin-left:4px">${ok ? '已预填' : '需手选'}</span>`;
  };
  const hint = (name) => `<span class="hint">${esc((d.hints || {})[name] || '')}</span>`;
  const pageOpts = (d.options['模块-落地页'] || []).map((o) => `<option value="${esc(o)}"></option>`).join('');
  return `<div class="modal-mask" onclick="if(event.target===this) closeFeishuModal()">
    <div class="modal" style="width:680px;max-height:90vh;overflow:auto">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">
        <span class="badge indigo">飞书需求单</span>
        <span style="font-size:11.5px;color:var(--ink3)">提交用户反馈 · 自动预填</span>
        <span id="fs-count" style="margin-left:auto;font-size:11.5px;color:var(--ink3)">${feishuCountLabel()}</span>
      </div>
      <h3>${esc(d.requirement.title)}</h3>
      <p>客户：<span class="link-btn" onclick="viewFeishuCustomer()">${esc(d.customer.name || '未命名客户')}（${esc(d.customer.id || '')}）· 查看客户 360 →</span></p>
      ${d.requirement.quote ? `<blockquote class="quote" style="margin:10px 0 0">“${esc(d.requirement.quote)}”${d.requirement.quote_sender ? ' —— ' + esc(d.requirement.quote_sender) : ''}</blockquote>` : ''}
      <div class="note" style="margin:10px 0 12px;line-height:1.7">已按飞书需求单字段自动生成预填内容，可直接修改。点「打开飞书需求单」会带上预填值，核对后点提交即可；<b>售前客户编号、反馈附件</b>不支持预填，<b>模块-落地页</b>等关联记录如果未命中，需要在飞书表单里手动选择。</div>
      <div class="form-grid">
        <div class="field"><label>企业ID${tag('企业ID')}</label><input class="inp" id="fs-company" value="${esc(v['企业ID'] || '')}" placeholder="如 100048" oninput="feishuSet('企业ID', this.value)">${hint('企业ID')}</div>
        <div class="field"><label>模块-落地页${tag('模块-落地页')}</label><input class="inp" id="fs-page" list="fs-page-list" value="${esc(v['模块-落地页'] || '')}" placeholder="如 财务-利润报表" oninput="feishuSet('模块-落地页', this.value)"><datalist id="fs-page-list">${pageOpts}</datalist>${hint('模块-落地页')}</div>
        <div class="field"><label>反馈角色${tag('反馈角色')}</label><select class="inp" id="fs-role" onchange="feishuSet('反馈角色', this.value)">${feishuSelectHtml('反馈角色', '请选择')}</select>${hint('反馈角色')}</div>
        <div class="field"><label>已支持的竞品${tag('已支持的竞品')}</label><select class="inp" id="fs-comp" onchange="feishuSet('已支持的竞品', this.value)">${feishuSelectHtml('已支持的竞品', '请选择')}</select>${hint('已支持的竞品')}</div>
        <div class="field"><label>反馈平台${tag('反馈平台')}</label><select class="inp" id="fs-platform" onchange="feishuSet('反馈平台', this.value)">${feishuSelectHtml('反馈平台', '请选择（未识别，需手选）')}</select>${hint('反馈平台')}</div>
        <div class="field"><label>区域${tag('区域')}</label><select class="inp" id="fs-region" onchange="feishuSet('区域', this.value)">${feishuSelectHtml('区域', '请选择（未识别，需手选）')}</select>${hint('区域')}</div>
        <div class="field"><label>快速需求类型 <span class="muted" style="font-size:10.5px">选填</span></label><select class="inp" id="fs-quick" onchange="feishuSet('快速需求类型', this.value)">${feishuSelectHtml('快速需求类型', '不预填（选填）')}</select>${hint('快速需求类型')}</div>
        <div class="field"><label>提交人${tag('提交人')}</label><input class="inp" id="fs-submitter" value="${esc(v['提交人'] || '')}" oninput="feishuSet('提交人', this.value)">${hint('提交人')}</div>
        <div class="field full"><label>反馈描述${tag('反馈描述')}</label><textarea class="inp" id="fs-desc" rows="5" style="height:auto;padding:9px 11px;line-height:1.65" oninput="feishuSet('反馈描述', this.value)">${esc(v['反馈描述'] || '')}</textarea>${hint('反馈描述')}</div>
      </div>
      <div class="modal-actions">
        <button class="btn" onclick="closeFeishuModal()">取消</button>
        <button class="btn" onclick="copyFeishuFields()">复制预填内容</button>
        <button class="btn primary" onclick="feishuOpen()">↗ 打开飞书需求单（已预填）</button>
      </div>
    </div>
  </div>`;
}
async function openFeishuModal(rid) {
  try {
    const d = await api('/api/requirements/' + rid + '/feishu-prefill');
    S.feishu = { data: d, values: Object.assign({}, d.fields) };
    const m = $('#modalRoot'); if (m) m.innerHTML = feishuModalHtml();
  } catch (e) { toast(e.message, 'err'); }
}
function closeFeishuModal() {
  S.feishu = null;
  const m = $('#modalRoot'); if (m) m.innerHTML = '';
}
function viewFeishuCustomer() {
  if (!S.feishu) return;
  const cid = S.feishu.data.customer.id;
  closeFeishuModal();
  if (cid) goCustomer(cid);
}
function feishuUrl() {
  const v = S.feishu.values, parts = [];
  Object.keys(v).forEach((k) => {
    const val = String(v[k] || '').trim();
    if (val) parts.push('prefill_' + encodeURIComponent(k) + '=' + encodeURIComponent(val));
  });
  return S.feishu.data.form_url + (parts.length ? '?' + parts.join('&') : '');
}
function feishuOpen() {
  if (!S.feishu) return;
  const missing = feishuMissing();
  const url = feishuUrl();
  const w = window.open(url, '_blank');
  if (!w) { toast('浏览器拦截了新窗口，请允许弹窗后重试', 'err'); return; }
  if (missing.length) toast('已打开飞书需求单；还有 ' + missing.length + ' 项未预填，请在飞书表单里手动选择：' + missing.join('、'), '');
  else toast('已打开飞书需求单（已自动预填），核对后点提交', 'ok');
  closeFeishuModal();
}
function copyFeishuFields() {
  if (!S.feishu) return;
  const v = S.feishu.values;
  const lines = Object.keys(v).filter((k) => String(v[k] || '').trim()).map((k) => k + '：' + String(v[k]).trim());
  copyText('【飞书需求单 · 预填内容】\n' + lines.join('\n') + '\n表单：' + S.feishu.data.form_url);
}

function reqCard(r, opts) {
  opts = opts || {};
  const kind = r.kind;
  const custLine = opts.showCustomer && r.customer_name
    ? `<div style="font-size:11.5px;color:var(--ink3);margin-bottom:4px"><span class="link-btn" onclick="event.stopPropagation();goCustomer('${esc(r.customer_id)}')">${esc(r.customer_name)} · 查看客户详情 →</span>${r.grade ? ' · ' + esc(r.grade) + ' 级' : ''}</div>` : '';
  return `<div class="kcard ${kind === 'optimization' ? 'comp-card' : ''}">
    ${custLine}
    <div class="k-top">${priChip(r.priority)}${catChip(kind, r.category)}${reqStatusBadge(r.status)}
      <span style="margin-left:auto;font-size:11px;color:var(--ink3);white-space:nowrap">置信度 ${Math.round((r.confidence || 0) * 100)}%</span></div>
    <h4>${esc(r.title)}</h4>
    ${r.detail ? `<div class="k-detail">${esc(r.detail)}</div>` : ''}
    ${r.quote ? `<blockquote class="quote">“${esc(r.quote)}”</blockquote>` : ''}
    <div class="k-meta">
      <span style="min-width:0;overflow:hidden;text-overflow:ellipsis">${esc(r.quote_sender || '—')}${r.quote_time ? ' · ' + fmtTime(r.quote_time) : ''}</span>
      <span class="chips" style="flex:none">
        <select class="inp sm" style="width:auto;height:26px" onchange="setReqStatus(${r.id}, this.value)">${REQ_STATUSES.map((s) => `<option ${((r.status || '待确认') === s) ? 'selected' : ''}>${s}</option>`).join('')}</select>
        ${kind === 'optimization' ? `<button class="btn sm primary" onclick="openFeishuModal(${r.id})" title="自动预填并跳转飞书需求单">↗ 飞书需求单</button>` : ''}
        <button class="btn sm" onclick="copyReq(${r.id})">复制</button>
      </span>
    </div>
  </div>`;
}

function vCustomer360() {
  const d = S.detail;
  if (!d) return '';
  const c = d.customer;
  const reqs = d.requirements || [];
  const implReqs = reqs.filter((r) => r.kind === 'implementation');
  const optReqs = reqs.filter((r) => r.kind === 'optimization');
  const comps = d.competitors || [];
  const sents = d.sentiment || [];
  const latest = sents[0] || null;
  const st = d.message_stats || { count: 0 };

  // ---- 头部
  const headCard = `<div class="card" style="margin-bottom:16px">
    <div class="c-head">
      <div class="c-head-l">
        <div class="c-ava" style="background:${avaColor(c.id)}">${esc(shortName(c.name))}</div>
        <div>
          <h1>${esc(c.name)}</h1>
          <div class="c-meta">
            <span class="mono">${esc(c.id)}</span>
            ${gradeHtml(c.grade)}
            ${stageBadge(c.stage)}
            ${healthBadge(c)}
            <span>· ${(d.conversations || []).length} 个群 · ${st.count} 条消息${st.last ? ' · 最近 ' + fmtTime(st.last) : ''}</span>
          </div>
        </div>
      </div>
      <div class="c-actions">
        <button class="btn sm" onclick="syncCustomer()">⟳ 同步该客户</button>
        <button class="btn sm primary" id="btnAnalyzeOne" onclick="analyzeCustomer()">✦ 立即分析</button>
        <a class="btn sm" href="#/customers">← 客户列表</a>
      </div>
    </div>
    <div class="c-edit">
      <span>客户等级</span>
      <select class="inp" onchange="patchCustomer('grade', this.value)">
        ${[['', '未赋级'], ['S', 'S 级'], ['A', 'A 级'], ['B', 'B 级'], ['C', 'C 级']].map(([v, l]) => `<option value="${v}" ${(c.grade || '') === v ? 'selected' : ''}>${l}</option>`).join('')}
      </select>
      <span style="margin-left:10px">实施状态</span>
      <select class="inp" onchange="patchCustomer('stage', this.value)">
        ${['实施中', '已验收'].map((s) => `<option ${c.stage === s ? 'selected' : ''}>${s}</option>`).join('')}
      </select>
      ${c.analyzed ? `<span style="margin-left:12px">上次分析 ${fmtTime(c.analyzed_at)}${c.model ? ' · ' + esc(c.model) : ''}</span>` : '<span style="margin-left:12px">尚未分析</span>'}
    </div>
  </div>`;

  // ---- 页签
  const tabsDef = [
    ['概览', ''],
    ['实施需求', implReqs.length ? `<span class="cnt">${implReqs.length}</span>` : ''],
    ['产品优化需求', optReqs.length ? `<span class="cnt">${optReqs.length}</span>` : ''],
    ['竞品', comps.length ? `<span class="cnt">${comps.length}</span>` : ''],
    ['情绪', ''],
    ['会话纪要', st.count ? `<span class="cnt">${st.count}</span>` : ''],
  ];
  const tabsHtml = `<div class="tabs">${tabsDef.map(([name, cnt]) => `<div class="tab ${S.detailTab === name ? 'active' : ''}" onclick="setDetailTab('${name}')">${name}${cnt}</div>`).join('')}</div>`;

  let body = '';
  if (S.detailTab === '概览') body = custOverview(d);
  else if (S.detailTab === '实施需求') body = custReqTab(implReqs, 'implementation');
  else if (S.detailTab === '产品优化需求') body = custOptTab(optReqs);
  else if (S.detailTab === '竞品') body = custCompTab(comps);
  else if (S.detailTab === '情绪') body = custSentiTab(sents, c);
  else if (S.detailTab === '会话纪要') body = custChatTab(d);

  return headCard + tabsHtml + body;
}

function custOverview(d) {
  const c = d.customer;
  const reqs = d.requirements || [];
  const implReqs = reqs.filter((r) => r.kind === 'implementation');
  const optReqs = reqs.filter((r) => r.kind === 'optimization');
  const comps = d.competitors || [];
  const latest = (d.sentiment || [])[0] || null;
  const convs = d.conversations || [];
  const kp = c.kp || [];
  const members = d.members || { internal: [], external: [] };

  // 摘要卡
  let summaryBody;
  if (!c.analyzed) {
    summaryBody = emptyBox('✨', '该客户还没有 AI 分析结果', '先点「同步该客户」拉近 14 天群聊，再点「立即分析」识别实施需求 / 产品优化需求 / 竞品信号 / 情绪。<div style="margin-top:8px"><button class="btn primary sm" onclick="analyzeCustomer()">✦ 立即分析</button></div>');
  } else {
    const p0 = reqs.filter((r) => r.priority === 'P0').length;
    const negTopic = latest && latest.neg_topic ? `负面话题：${esc(latest.neg_topic)}` : '';
    summaryBody = `<div style="font-size:13.5px;line-height:1.85">${esc(c.summary || '模型未返回摘要')}</div>
    <div class="divider"></div>
    <div class="insight-li"><i class="dot" style="background:#4C6FFF"></i><div><b>需求：</b>实施需求 ${implReqs.length} 条${p0 ? `（含 P0 ${p0} 条）` : ''} · 产品优化需求 ${optReqs.length} 条</div></div>
    <div class="insight-li"><i class="dot" style="background:#F59E0B"></i><div><b>竞品：</b>${comps.length ? compatSummary(comps) : '未发现竞品信号'}</div></div>
    <div class="insight-li"><i class="dot" style="background:${latest ? healthColor(latest.idx) : '#94A3B8'}"></i><div><b>情绪：</b>${latest ? `指数 ${latest.idx}（负面占比 ${Math.round((latest.neg || 0) * 100)}%）${negTopic ? ' · ' + negTopic : ''}` : '暂无情绪数据'}</div></div>`;
  }

  // 健康分拆解
  const needCount = reqs.length;
  const maxLevel = comps.reduce((m, x) => Math.max(m, x.level || 0), 0);
  const negRatio = latest ? (latest.neg || 0) : 0;
  const healthPanel = c.analyzed ? `
    ${factorBar('情绪指数', latest ? latest.idx : 70, '基础分', latest ? healthColor(latest.idx) : '#94A3B8')}
    ${factorBar('负面占比', Math.round((1 - negRatio) * 100), '扣 ' + Math.round(negRatio * 20), '#7A5AF8')}
    ${factorBar('需求负荷', Math.max(0, 100 - needCount * 12), needCount + ' 条需求', '#0E9F8E')}
    ${factorBar('竞品安全', [100, 90, 75, 55, 30][maxLevel] || 100, maxLevel ? 'L' + maxLevel : '无信号', '#F59E0B')}
    <div class="divider"></div>
    <div style="font-size:11.5px;color:var(--ink3);line-height:1.7">综合健康分 = 情绪指数 − 需求负荷扣分（每条 −1.5，封顶 10）− 竞品扣分（L4 −30 / L3 −20 / L2 −10 / L1 −2）− 负面占比扣分（×20）<br>当前：<b class="num" style="color:var(--ink)">${c.health}</b> · ${esc(c.status)}</div>`
    : `<div class="empty" style="padding:18px">分析后展示健康分拆解</div>`;

  // 业务画像
  const profile = `<div class="card c4">
    <div class="card-h"><h3>客户业务画像</h3><span class="cap">${c.analyzed ? 'AI 抽取' : '待分析'}</span></div>
    <div class="kv"><span>平台</span><b>${(c.platforms || []).length ? chips(c.platforms, 'blue') : '<span class="muted">—</span>'}</b></div>
    <div class="kv"><span>配送方式</span><b>${(c.logistics || []).length ? chips(c.logistics, 'teal') : '<span class="muted">—</span>'}</b></div>
    <div class="kv"><span>主营品类</span><b>${esc(c.category || '—')}</b></div>
    <div class="kv"><span>主要站点</span><b>${esc(c.sites || '—')}</b></div>
    <div class="kv"><span>使用板块</span><b style="font-size:11.5px">${(c.modules || []).length ? esc(c.modules.join(' · ')) : '—'}</b></div>
  </div>`;

  // KP
  const kpHtml = kp.length
    ? kp.map((p) => `<div class="person"><div class="p-ava">${esc((p.name || '?').slice(0, 1))}</div><div class="p-info"><div class="p-name">${esc(p.name)} <span class="badge gray" style="margin-left:4px">${esc(p.role || '成员')}</span></div><div class="p-role">${p.role && p.role !== '成员' ? '根据群昵称 / 身份推断' : '客户侧成员'}</div></div></div>`).join('')
    : `<div class="empty" style="padding:14px">还没有识别到客户侧成员<div style="margin-top:4px;font-size:11.5px;color:var(--ink3)">点「立即分析」时会自动同步群成员并识别 KP</div><div><button class="btn sm" id="btnRefreshKp" onclick="refreshKp()">⟳ 仅刷新群成员 / KP</button></div></div>`;
  const kpCard = `<div class="card c4">
    <div class="card-h"><h3>关键决策人 KP</h3><span class="cap">${kp.length ? '识别 ' + kp.length + ' 人' : '分析时自动识别'}${members.internal.length ? ' · 领星同事 ' + members.internal.length + ' 人' : ''}</span></div>
    ${kpHtml}
    ${kp.length ? `<div style="margin-top:8px"><button class="btn sm" onclick="refreshKp()">⟳ 刷新成员 / KP</button></div>` : ''}
  </div>`;

  // 情绪 mini
  const sentiCard = `<div class="card c4">
    <div class="card-h"><h3>情绪</h3><span class="cap">${latest ? esc(latest.date) : ''}</span></div>
    ${latest ? `<div style="display:flex;align-items:baseline;gap:8px"><span class="senti-num" style="color:${healthColor(latest.idx)}">${latest.idx}</span><span style="font-size:12px;color:var(--ink3)">/ 100 · 负面占比 ${Math.round((latest.neg || 0) * 100)}%</span></div>
      ${latest.quote ? `<blockquote class="quote" style="margin-top:10px">“${esc(latest.quote)}”</blockquote>` : ''}
      <div class="note" style="margin-top:10px">${esc(latest.neg_topic ? '负面话题：' + latest.neg_topic : '未识别到明显负面话题')}</div>`
      : `<div class="empty" style="padding:14px">分析后生成情绪指数</div>`}
  </div>`;

  // 近期需求（两列并行）
  const topImpl = implReqs.slice(0, 3), topOpt = optReqs.slice(0, 3);
  const recentReqCard = `<div class="card c8">
    <div class="card-h"><h3>近期需求</h3><span class="cap">实施需求与产品优化需求分列，各自独立 </span></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">
      <div>
        <div class="subh" style="margin-bottom:6px">实施 / 培训需求 <span class="badge teal">${implReqs.length}</span> <span class="link-btn" style="font-size:11px;margin-left:4px" onclick="setDetailTab('实施需求')">全部 →</span></div>
        ${topImpl.length ? topImpl.map((r) => reqCard(r)).join('') : '<div class="muted" style="font-size:12px;padding:8px 0">暂无实施需求</div>'}
      </div>
      <div>
        <div class="subh" style="margin-bottom:6px">产品优化需求 <span class="badge violet">${optReqs.length}</span> <span class="link-btn" style="font-size:11px;margin-left:4px" onclick="setDetailTab('产品优化需求')">全部 →</span></div>
        ${topOpt.length ? topOpt.map((r) => reqCard(r)).join('') : '<div class="muted" style="font-size:12px;padding:8px 0">暂无产品优化需求</div>'}
      </div>
    </div>
  </div>`;

  // 竞品 + 服务群
  const compPanel = `<div class="card c4">
    <div class="card-h"><h3>竞品信号</h3><span class="cap">${comps.length ? '共 ' + comps.length + ' 条' : ''}</span></div>
    ${comps.length ? comps.slice(0, 2).map(sigCard).join('') : '<div class="muted" style="font-size:12px;padding:6px 0">未发现竞品信号</div>'}
    <div class="divider"></div>
    <div style="font-size:11.5px;color:var(--ink3);margin-bottom:6px">关联服务群（同客户 ID 自动合并）</div>
    ${convs.map((cv) => `<div class="kv"><span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(cv.name)}">${esc(cv.name)}</span><b style="white-space:nowrap"><span class="chip">${esc(cv.kind || '服务群')}</span> ${cv.members ? cv.members + ' 人 · ' : ''}${cv.last_message_time ? ago(cv.last_message_time) : '—'}</b></div>`).join('')}
  </div>`;

  return `<div class="grid g12">
    <div class="card c8">
      <div class="card-h"><h3>✦ AI 洞察摘要</h3><span class="cap">${c.analyzed ? '分析于 ' + fmtTime(c.analyzed_at) + ' · ' + esc(c.model || '') : '尚未分析'}</span></div>
      ${summaryBody}
    </div>
    <div class="card c4">
      <div class="card-h"><h3>健康分拆解</h3><span class="cap">${c.analyzed ? c.health + ' · ' + esc(c.status) : '未分析'}</span></div>
      ${healthPanel}
    </div>
  </div>
  <div class="grid g12" style="margin-top:16px">${profile}${kpCard}${sentiCard}</div>
  <div class="grid g12" style="margin-top:16px">${recentReqCard}${compPanel}</div>`;
}

function compatSummary(comps) {
  return comps.slice(0, 3).map((k) => `${esc(k.competitor)}（L${k.level}）`).join('、') + (comps.length > 3 ? ` 等 ${comps.length} 条` : '');
}
function sigCard(k) {
  return `<div class="sig">
    <div class="sig-h">${levelBadge(k.level)}<b class="who">${esc(k.competitor)}</b>
      <span style="font-size:11.5px;color:var(--ink3)">${esc(k.quote_sender || '')}${k.occurred_at ? ' · ' + fmtTime(k.occurred_at) : ''} · 置信度 ${Math.round((k.confidence || 0) * 100)}%</span></div>
    ${k.quote ? `<blockquote class="quote">“${esc(k.quote)}”</blockquote>` : ''}
    ${k.suggestion ? `<div class="ai"><b>建议：</b>${esc(k.suggestion)}</div>` : ''}
  </div>`;
}

function custReqTab(list, kind) {
  const sub = kind === 'implementation'
    ? '客户要顾问 / 客服帮忙做的事：数据初始化、基础配置、流程搭建、培训赋能、系统对接、权限报表。'
    : '';
  return `<div class="card">
    <div class="card-h"><h3>客户实施和培训需求 <span class="badge teal" style="margin-left:4px">${list.length} 条</span></h3><span class="cap">交付类 · 顾问自行闭环</span></div>
    <div class="note" style="margin-bottom:12px">${esc(sub)}</div>
    ${list.length ? list.map((r) => reqCard(r)).join('') : emptyBox('📋', '暂无实施需求', '模型未从聊天记录中识别到实施类需求；可以点「立即分析」重新分析，或确认已同步该客户的近 14 天消息。')}
  </div>`;
}
function custOptTab(list) {
  return `<div class="card">
    <div class="card-h"><h3>产品优化需求 <span class="badge violet" style="margin-left:4px">${list.length} 条</span></h3><span class="cap">产品侧 · 可转飞书需求单</span></div>
    <div class="note" style="margin-bottom:12px">客户对领星 ERP 产品本身的不满或建议：功能缺失 / Bug / 体验吐槽 / 性能。点「↗ 飞书需求单」会按需求单字段自动预填并跳转飞书表单，确认后提交；也可点「复制」复制文案。</div>
    ${list.length ? list.map((r) => reqCard(r)).join('') : emptyBox('💡', '暂无产品优化需求', '客户没有吐槽产品，或还没分析。')}
  </div>`;
}
function custCompTab(comps) {
  return `<div class="card">
    <div class="card-h"><h3>竞品信号 <span class="badge amber" style="margin-left:4px">${comps.length} 条</span></h3><span class="cap">L4 流失风险 → L1 随口提及</span></div>
    ${comps.length ? comps.map(sigCard).join('') : emptyBox('📡', '暂无竞品信号', '聊天记录提到店小秘、马帮、易仓、通途、积加等竞品时会被识别。')}
  </div>`;
}
function custSentiTab(sents) {
  if (!sents.length) return `<div class="card">${emptyBox('🙂', '暂无情绪数据', '点击「立即分析」后生成情绪指数与负面话题。')}</div>`;
  const latest = sents[0];
  const rows = sents.map((s) => `<div class="senti-row">
      <span class="d">${esc(s.date.slice(5))}</span>
      <div class="b"><i style="width:${s.idx}%;background:${healthColor(s.idx)}"></i></div>
      <span class="v">${s.idx}</span>
      <span style="width:74px;text-align:right">负面 ${Math.round((s.neg || 0) * 100)}% · ${s.msg_count} 条</span>
      <span style="width:110px;text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(s.neg_topic || '')}">${esc(s.neg_topic || '—')}</span>
    </div>`).join('');
  return `<div class="grid g12">
    <div class="card c4">
      <div class="card-h"><h3>最新情绪指数</h3><span class="cap">${esc(latest.date)}</span></div>
      <div class="senti-big">
        <div class="senti-num" style="color:${healthColor(latest.idx)}">${latest.idx}</div>
        <div style="font-size:12.5px;color:var(--ink2);line-height:1.7">${latest.idx >= 70 ? '整体积极平稳' : latest.idx >= 55 ? '基本平稳，有少量负面' : '偏负面，需重点关注'}<br>负面占比 ${Math.round((latest.neg || 0) * 100)}% · 统计消息 ${latest.msg_count} 条</div>
      </div>
      ${latest.neg_topic ? `<div class="kv" style="margin-top:10px"><span>负面话题</span><b>${esc(latest.neg_topic)}</b></div>` : ''}
      ${latest.quote ? `<blockquote class="quote" style="margin-top:10px">“${esc(latest.quote)}”</blockquote>` : ''}
    </div>
    <div class="card c8">
      <div class="card-h"><h3>情绪历史</h3><span class="cap">按天 · 指数越高越健康</span></div>
      <div class="senti-bars">${rows}</div>
    </div>
  </div>`;
}

function msgText(t) {
  let s = String(t || '').replace(/\[(?:content_type=\d+|media|emoji|image|file|voice|video|link|card|location|sticker)\]/gi, '').trim();
  if (!s) return '（非文本消息：图片 / 文件 / 链接 / 表情等）';
  return s;
}

function custChatTab(d) {
  const convs = d.conversations || [];
  const st = d.message_stats || { count: 0 };
  const tools = `<div class="chat-tools">
    ${fchip('全部群', !S.msgConv, `setMsgConv('')`)}
    ${convs.map((cv) => fchip(cv.name.length > 22 ? cv.name.slice(0, 22) + '…' : cv.name, S.msgConv === cv.conversation_id, `setMsgConv('${esc(cv.conversation_id)}')`)).join('')}
    <span class="chat-stat">共 ${st.count} 条 · 最近 ${st.last ? fmtTime(st.last) : '—'}</span>
    <button class="btn sm" onclick="refreshMessages()">⟳ 刷新</button>
  </div>`;

  if (!S.detailMsgs) return `<div class="card">${tools}<div class="empty"><span class="spin"></span> 正在加载聊天记录…</div></div>`;
  if (S.detailMsgs.error) return `<div class="card">${tools}${emptyBox('⚠️', '加载消息失败', esc(S.detailMsgs.error), '<button class="btn sm" onclick="refreshMessages()">重试</button>')}</div>`;
  const items = S.detailMsgs.items || [];
  if (!items.length) return `<div class="card">${tools}${emptyBox('💬', '还没有同步这个客户的消息', '点右上角「⟳ 同步该客户」拉取近 14 天的群聊记录。')}</div>`;

  // 证据 tag 映射
  const reqTag = {}, compTag = {};
  (d.requirements || []).forEach((r) => {
    if (r.evidence_message_id) reqTag[r.evidence_message_id] = r;
  });
  (d.competitors || []).forEach((k) => { if (k.evidence_message_id) compTag[k.evidence_message_id] = k; });

  let lastDay = '';
  const html = items.map((m) => {
    const day = fmtDay(m.send_time);
    let daySep = '';
    if (day !== lastDay) { daySep = `<div class="chat-day">${day}</div>`; lastDay = day; }
    const isOurs = !!m.is_ours;
    let tags = '';
    const rr = reqTag[m.message_id];
    if (rr) tags += `<span class="msg-tag ${rr.kind === 'optimization' ? 'v' : ''}">需求证据 · ${esc(rr.kind === 'optimization' ? '优化' : '实施')} · ${esc(rr.title)}</span>`;
    const cc = compTag[m.message_id];
    if (cc) tags += `<span class="msg-tag a">竞品 · ${esc(cc.competitor)} L${cc.level}</span>`;
    return `${daySep}<div class="msg ${isOurs ? 'me' : ''}">
      <div class="msg-ava" style="background:${isOurs ? '#4C6FFF' : avaColor(m.sender || 'x')}">${esc((m.sender || '?').slice(0, 1))}</div>
      <div class="msg-b">
        <div class="msg-h"><b>${esc(m.sender || '未知')}</b>${isOurs ? '<span class="chip blue">领星</span>' : ''}<span>${fmtTime(m.send_time)}</span><span>· ${esc(m.conv_name || '')}</span>${m.is_revoke ? '<span class="chip amber">已撤回</span>' : ''}</div>
        <div class="msg-bubble${/^（非文本消息/.test(msgText(m.text)) ? ' muted' : ''}">${esc(msgText(m.text))}</div>
        ${tags ? `<div class="msg-tags">${tags}</div>` : ''}
      </div>
    </div>`;
  }).join('');

  const more = S.detailMsgs.total > items.length
    ? `<div style="text-align:center;margin-top:16px"><button class="btn sm" onclick="loadMoreMsgs()">加载更早的消息（已显示最近 ${items.length} / ${S.detailMsgs.total} 条）</button></div>` : '';

  return `<div class="card">
    ${tools}
    <div class="tag-legend"><span><span class="msg-tag" style="margin-right:4px">需求证据</span> 模型判定为需求原话的消息</span><span><span class="msg-tag a">竞品</span> 提到竞品的消息</span><span>右侧蓝底为领星同事发言</span></div>
    <div class="divider"></div>
    <div class="chatlog">${html}</div>
    ${more}
  </div>`;
}

/* ================================================================
   八、需求中心
================================================================ */
async function loadReqs() {
  const qs = new URLSearchParams();
  if (S.reqPri) qs.set('priority', S.reqPri);
  S.reqData = await api('/api/requirements?' + qs.toString());
}
function setReqPri(p) { S.reqPri = p; S.reqData = null; render(); }

function vRequirements() {
  const d = S.reqData || { items: [], counts: { implementation: 0, optimization: 0 } };
  const impl = d.items.filter((r) => r.kind === 'implementation');
  const opt = d.items.filter((r) => r.kind === 'optimization');
  const LIMIT = 60;
  const col = (title, badgeCls, list, kind) => `<div class="card c6">
    <div class="card-h"><h3>${title} <span class="badge ${badgeCls}" style="margin-left:4px">${kind === 'implementation' ? d.counts.implementation : d.counts.optimization} 条</span></h3><span class="cap">${S.reqPri ? S.reqPri + ' 级' : '按优先级排序'}</span></div>
    ${list.length ? list.slice(0, LIMIT).map((r) => reqCard(r, { showCustomer: true })).join('') + (list.length > LIMIT ? `<div class="muted" style="font-size:12px;text-align:center;padding:8px">只显示前 ${LIMIT} 条（共 ${list.length} 条）</div>` : '')
      : emptyBox(kind === 'implementation' ? '📋' : '💡', '暂无' + (kind === 'implementation' ? '实施' : '产品优化') + '需求', '在上方切换优先级筛选，或先同步聊天记录并分析客户。')}
  </div>`;

  return `
  <div class="page-head">
    <div>
      <div class="eyebrow">需求中心</div>
      <h1>需求中心</h1>
      <p class="sub">实施需求与产品优化需求两列并行展示，互不挤占 · 来自已分析客户的真实聊天记录。</p>
    </div>
    <div class="head-actions">
      <button class="btn" onclick="startAnalyze({limit:20})">✦ 分析 Top 20 活跃客户</button>
      <a class="btn primary" href="#/customers">客户列表 →</a>
    </div>
  </div>

  <div class="card tight" style="margin-bottom:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <span class="flab" style="width:auto">优先级</span>
    <div class="seg">${['', 'P0', 'P1', 'P2'].map((p) => `<button class="${S.reqPri === p ? 'on' : ''}" onclick="setReqPri('${p}')">${p || '全部'}</button>`).join('')}</div>
    <span style="margin-left:auto;font-size:12px;color:var(--ink3)">实施需求与产品优化需求为两个平行类别，各自独立成列</span>
  </div>

  <div class="grid g12">${col('客户实施和培训需求', 'teal', impl, 'implementation')}${col('产品优化需求', 'violet', opt, 'optimization')}</div>`;
}

/* ================================================================
   九、数据接入与设置
================================================================ */
async function loadSettings() {
  S.settings = await api('/api/settings');
  S.setDraft = {
    provider: S.settings.provider, base_url: S.settings.base_url || '', model: S.settings.model || '',
    api_key: '', temperature: S.settings.temperature, max_workers: S.settings.max_workers, sync_workers: S.settings.sync_workers,
    wecom_agent_dir: S.settings.wecom_agent_dir || '', wecom_data_dir: S.settings.wecom_data_dir || '',
  };
  S.testResult = null;
  S.wecomTest = null;
}
function setDraft(k, v) { if (S.setDraft) S.setDraft[k] = v; }
function pickProvider(id) {
  const p = (S.settings.providers || []).find((x) => x.id === id);
  if (!p) return;
  S.setDraft.provider = id;
  if (id === 'custom') { /* 保留用户手填的 base_url / model */ }
  else { S.setDraft.base_url = p.base_url || ''; S.setDraft.model = id === 'mock' ? 'mock' : ''; }
  S.setDraft.api_key = '';
  S.testResult = null;
  render();
}

function settingsFormHTML() {
  const s = S.settings, d = S.setDraft, provs = s.providers || [];
  const cur = provs.find((p) => p.id === d.provider) || provs[0] || { model_hint: '' };
  const isMock = d.provider === 'mock';
  return `
  <div class="card" style="margin-bottom:16px">
    <div class="card-h"><h3>模型 API 配置</h3><span class="cap">${s.has_key ? 'API Key 已保存：' + esc(s.api_key_masked) : '尚未保存 API Key'}</span></div>
    <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:14px">
      ${provs.map((p) => `<div class="prov-card ${d.provider === p.id ? 'on' : ''}" onclick="pickProvider('${p.id}')"><div style="flex:1;min-width:0"><b>${esc(p.name)}</b><span>${esc(p.base_url || '自定义地址')}</span></div></div>`).join('')}
    </div>
    <div class="form-grid">
      <div class="field full"><label>Base URL（OpenAI 兼容接口地址）</label>
        <input class="inp mono" id="s-base" value="${esc(d.base_url)}" placeholder="https://ark.cn-beijing.volces.com/api/v3" oninput="setDraft('base_url', this.value)" ${isMock ? 'disabled' : ''}>
        <span class="hint">调用地址为 <b>{Base URL}/chat/completions</b>，需支持 OpenAI Chat Completions 协议。</span></div>
      <div class="field"><label>模型名称 / 接入点 ID</label>
        <input class="inp" id="s-model" value="${esc(d.model)}" placeholder="${esc(cur.model_hint || '')}" oninput="setDraft('model', this.value)" ${isMock ? 'disabled' : ''}>
        <span class="hint">例：${esc(cur.model_hint || '按服务商控制台填写')}</span></div>
      <div class="field"><label>API Key</label>
        <input class="inp mono" id="s-key" type="password" value="${esc(d.api_key)}" placeholder="${s.has_key ? '已保存（' + esc(s.api_key_masked) + '），留空表示不修改' : '粘贴你的 API Key'}" oninput="setDraft('api_key', this.value)" ${isMock ? 'disabled' : ''}>
        <span class="hint">只保存在本机 app/data/settings.json（权限 600），不会上传。</span></div>
      <div class="field"><label>温度 temperature</label>
        <input class="inp" id="s-temp" type="number" min="0" max="1" step="0.05" value="${esc(d.temperature)}" oninput="setDraft('temperature', this.value)"></div>
      <div class="field"><label>分析并发数</label>
        <input class="inp" id="s-workers" type="number" min="1" max="12" value="${esc(d.max_workers)}" oninput="setDraft('max_workers', this.value)">
        <span class="hint">同时分析的客户数（1~12），越高越快但更容易被限流。</span></div>
      <div class="field"><label>同步并发数（固定为 1）</label>
        <input class="inp" value="1" disabled>
        <span class="hint">wecom-local 同一时刻只能跑一个调用，必须串行；并发只用于模型分析。</span></div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:16px">
      <button class="btn primary" onclick="saveSettings()">保存设置</button>
      <button class="btn" id="btnTestModel" onclick="testSettings()">⚡ 测试连接</button>
      ${isMock ? '<span class="badge amber" style="align-self:center">演示模型：不调用外部 API，仅用规则生成示例结果，不代表真实 AI 分析</span>' : ''}
    </div>
    <div id="testResult">${testResultHTML()}</div>
  </div>`;
}
function testResultHTML() {
  const r = S.testResult;
  if (!r) return '';
  if (r.ok) return `<div class="result-box ok">✅ 连接成功 · 耗时 ${r.latency_ms || 0} ms · 模型 ${esc(r.model || '')}${r.reply ? ' · 返回：' + esc(r.reply) : ''}</div>`;
  return `<div class="result-box err">❌ 连接失败：${esc(r.error || '未知错误')}</div>`;
}

async function saveSettings() {
  try {
    const d = S.setDraft;
    const isWin = S.settings && S.settings.platform === 'win32';
    const body = { provider: d.provider, base_url: d.base_url, model: d.model, temperature: d.temperature, max_workers: d.max_workers };
    if (isWin) { body.wecom_agent_dir = d.wecom_agent_dir || ''; body.wecom_data_dir = d.wecom_data_dir || ''; }
    if (d.api_key && d.api_key.trim()) body.api_key = d.api_key.trim();
    if (d.provider === 'custom') body.base_url = d.base_url;
    S.settings = await api('/api/settings', { method: 'POST', body: body });
    // 重新读取表单（保留输入，清空 key）
    const keep = { provider: S.setDraft.provider, base_url: S.settings.base_url, model: S.settings.model, temperature: S.settings.temperature, max_workers: S.settings.max_workers,
      wecom_agent_dir: S.settings.wecom_agent_dir || '', wecom_data_dir: S.settings.wecom_data_dir || '' };
    S.setDraft = Object.assign({ api_key: '' }, keep);
    toast('设置已保存', 'ok');
    await refreshStatus();
    render();
  } catch (e) { toast(e.message, 'err'); }
}

async function testSettings() {
  const btn = $('#btnTestModel');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 测试中…'; }
  try {
    const d = S.setDraft;
    const body = { provider: d.provider, base_url: d.base_url, model: d.model };
    if (d.api_key && d.api_key.trim()) body.api_key = d.api_key.trim();
    S.testResult = await api('/api/settings/test', { method: 'POST', body: body });
  } catch (e) {
    S.testResult = { ok: false, error: e.message };
  }
  const box = $('#testResult');
  if (box) box.innerHTML = testResultHTML();
  if (btn) { btn.disabled = false; btn.innerHTML = '⚡ 测试连接'; }
  if (S.testResult.ok) toast('模型连接成功', 'ok'); else toast('连接失败：' + S.testResult.error, 'err');
}

function wecomTestHTML() {
  const r = S.wecomTest;
  if (!r) return '';
  return r.ok ? `<div class="result-box ok">✅ ${esc(r.text || '读取成功')}</div>` : `<div class="result-box err">❌ ${esc(r.text || '检测失败')}</div>`;
}

function wecomWinCardHTML() {
  const s = S.settings;
  if (!s || s.platform !== 'win32') return '';
  const d = S.setDraft, w = s.wecom || {}, p = s.wecom_paths || {};
  return `
  <div class="card" style="margin-bottom:16px">
    <div class="card-h"><h3>Windows 数据源 · wecom-agent</h3><span class="cap">${w.ok ? '<span class="badge green">已就绪</span>' : '<span class="badge amber">未就绪</span>'}</span></div>
    <div class="form-grid">
      <div class="field full"><label>wecom-agent 目录（仓库根目录）</label>
        <input class="inp mono" id="s-wagent" value="${esc(d.wecom_agent_dir || '')}" placeholder="例：C:\\Users\\你\\wecom-agent" oninput="setDraft('wecom_agent_dir', this.value)">
        <span class="hint">目录下要有 decrypt\\windows\\run.ps1。留空时自动找 项目\\vendor\\wecom-agent、~/wecom-agent。${p.agent_dir ? ' 当前识别到：' + esc(p.agent_dir) : ''}</span></div>
      <div class="field full"><label>企业微信数据目录（WECOM_DATA_DIR，含 message.db 的账号目录）</label>
        <input class="inp mono" id="s-wdata" value="${esc(d.wecom_data_dir || '')}" placeholder="例：C:\\Users\\你\\Documents\\WXWork\\<账号>\\Data" oninput="setDraft('wecom_data_dir', this.value)">
        <span class="hint">留空时自动在 文档\\WXWork\\*\\Data 下找唯一一个含 message.db 的目录。${p.data_dir ? ' 当前识别到：' + esc(p.data_dir) : ''}</span></div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px">
      <button class="btn primary" onclick="saveWecomSource()">保存数据源设置</button>
      <button class="btn" id="btnTestWecom" onclick="testWecomSource()">⚡ 检测数据源（读取 1 次企微）</button>
    </div>
    <div id="wecomTestResult">${wecomTestHTML()}</div>
    <div class="note" style="margin-top:10px;font-size:11.5px;white-space:pre-wrap">${esc(w.text || '')}</div>
  </div>`;
}

async function saveWecomSource() {
  const d = S.setDraft;
  try {
    S.settings = await api('/api/settings', { method: 'POST', body: { wecom_agent_dir: d.wecom_agent_dir || '', wecom_data_dir: d.wecom_data_dir || '' } });
    S.setDraft.wecom_agent_dir = S.settings.wecom_agent_dir || '';
    S.setDraft.wecom_data_dir = S.settings.wecom_data_dir || '';
    toast('数据源设置已保存', 'ok');
    await refreshStatus();
    render();
  } catch (e) { toast(e.message, 'err'); }
}

async function testWecomSource() {
  const btn = $('#btnTestWecom');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 检测中（读取 1 次企微，约 5~15 秒）…'; }
  try {
    const d = S.setDraft;
    S.settings = await api('/api/settings', { method: 'POST', body: { wecom_agent_dir: d.wecom_agent_dir || '', wecom_data_dir: d.wecom_data_dir || '' } });
    S.wecomTest = await api('/api/settings/test-wecom', { method: 'POST', body: {} });
    S.settings = await api('/api/settings');
  } catch (e) { S.wecomTest = { ok: false, text: e.message }; }
  if (S.wecomTest.ok) toast('数据源检测通过', 'ok'); else toast('检测失败', 'err');
  render();
}

function vSettings() {
  const s = S.settings;
  if (!s) return '';
  const w = s.wecom || {};
  const st = S.status || {};
  const ls = st.last_sync;
  const isWin = s.platform === 'win32';
  const step1 = isWin
    ? '<b>安装 Windows 数据源 wecom-agent</b><span>git clone https://github.com/freanocank/wecom-agent 后执行 <b>pip install -r wecom-agent\\requirements.txt</b>；保持企业微信桌面端登录在线（不要用管理员身份运行本系统）。</span>'
    : '<b>安装企微读取工具 wecom-local</b><span>从 GitHub 安装 wecom-local 并放到 ~/.local/bin/wecom-local；保持企业微信桌面端登录在线。</span>';
  const step2 = isWin
    ? '<b>启动本系统</b><span>双击项目目录里的 <b>start.bat</b>（或执行 <b>python app\\server.py</b>），浏览器打开 http://127.0.0.1:8765 。再到上方「Windows 数据源」里填 wecom-agent 目录与企业微信数据目录，点「检测数据源」。</span>'
    : '<b>启动本系统</b><span>在项目目录执行 <b>python3 app/server.py</b>，浏览器打开 http://127.0.0.1:8765 。系统无需安装任何第三方 Python 依赖。</span>';
  return `
  <div class="page-head">
    <div>
      <div class="eyebrow">系统</div>
      <h1>数据接入与设置</h1>
      <p class="sub">本地运行：企微数据走本机 ${isWin ? 'wecom-agent' : 'wecom-local'}，模型 API 用你自己的 Key（OpenAI 兼容协议）。</p>
    </div>
    <div class="head-actions">
      <button class="btn" onclick="startSync('scan')">⟳ 重新扫描企微群</button>
      <button class="btn" onclick="startSync('today')">⟳ 同步今日聊天记录</button>
      <button class="btn primary" onclick="startSync('today', true)">⟳ 同步今日并分析</button>
      <button class="btn" onclick="openSyncModal('custom')">⏱ 自定义拉取范围</button>
    </div>
  </div>

  ${settingsFormHTML()}
  ${wecomWinCardHTML()}

  <div class="grid g12">
    <div class="card c6">
      <div class="card-h"><h3>企微数据源 · ${isWin ? 'wecom-agent（Windows）' : 'wecom-local'}</h3><span class="cap">${w.ok ? '<span class="badge green">已连接</span>' : '<span class="badge amber">未就绪</span>'}</span></div>
      <div class="kv"><span>可执行文件</span><b style="font-size:11.5px;word-break:break-all">${esc(w.binary || '—')}</b></div>
      <div class="kv"><span>数据目录</span><b style="font-size:11.5px;word-break:break-all">${esc(s.data_dir || '—')}</b></div>
      <div class="kv"><span>上次同步</span><b>${ls ? esc(fmtTime(ls.finished_at || ls.started_at)) + ' · ' + (ls.status === 'done' ? '成功' : '失败') : '尚未同步'}</b></div>
      ${ls ? `<div class="note" style="margin-top:10px">${esc(ls.detail || '')}</div>` : ''}
      <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn sm" onclick="refreshStatus().then(()=>render())">⟳ 重新检测</button>
        <button class="btn sm" onclick="startSync('today')">同步今日</button>
        <button class="btn sm" onclick="startSync('today', true)">同步并分析</button>
        <button class="btn sm" onclick="startSync('7d')">同步近 7 天</button>
        <button class="btn sm" onclick="openSyncModal('custom')">⏱ 自定义范围 / 全部历史</button>
        <button class="btn sm" onclick="startSync('scan')">仅扫描群名</button>
        <button class="btn sm" onclick="startAnalyzeAll()">✦ 分析全部客户</button>
      </div>
      <div class="note" style="margin-top:12px;font-size:11.5px;white-space:pre-wrap">${esc((w.text || '').slice(0, 260))}</div>
    </div>

    <div class="card c6">
      <div class="card-h"><h3>使用说明 · 封装与分发</h3><span class="cap">给同事的安装步骤</span></div>
      <div class="steps-num">
        <div class="step-row"><div class="no">1</div><div>${step1}</div></div>
        <div class="step-row"><div class="no">2</div><div>${step2}</div></div>
        <div class="step-row"><div class="no">3</div><div><b>同步企微客户群</b><span>「仅扫描群名」秒级生成客户列表（按群名里的客户 ID 识别公司并合并同 ID 多群）；「自定义拉取范围」可选 今日 / 近 7 天 / 近 30 天 / 近 90 天 / <b>全部历史</b> / <b>自定义天数</b>，并能勾选「同步并分析」；增量同步：已同步且无新消息的群自动跳过。</span></div></div>
        <div class="step-row"><div class="no">4</div><div><b>填自己的模型 API Key</b><span>豆包 / DeepSeek / OpenAI / 通义千问任选其一（或自定义 OpenAI 兼容地址），Key 只存在本机。保存后可「测试连接」。</span></div></div>
        <div class="step-row"><div class="no">5</div><div><b>开始分析</b><span>工作台点「同步今日并分析」一步到位；或单独点「分析 Top 20 活跃客户」/「分析全部客户」批量分析，也可在客户 360 里单客户「立即分析」；分析结果含实施需求 / 产品优化需求 / 竞品信号 / 情绪 / 健康分。</span></div></div>
      </div>
    </div>
  </div>`;
}

/* ================================================================
   十、启动
================================================================ */
async function boot() {
  await refreshStatus();
  const s = S.status || {};
  const running = (s.last_sync_job && s.last_sync_job.status === 'running') ? s.last_sync_job
    : ((s.last_analyze_job && s.last_analyze_job.status === 'running') ? s.last_analyze_job : null);
  if (running) startPolling(running.id, running.type);
  await render();
}

window.addEventListener('hashchange', () => { render(); });
document.addEventListener('keydown', (e) => {
  if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '')) {
    e.preventDefault(); focusCustomerSearch();
  }
});
boot();
