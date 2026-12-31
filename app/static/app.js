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
  const nativeQuit = !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.quitApp);
  if (!nativeQuit) {
    try { await api('/api/shutdown', { method: 'POST', body: {} }); } catch (e) { /* 服务可能已经先退出了 */ }
  }
  document.body.innerHTML = `<div style="position:fixed;inset:0;display:flex;align-items:center;justify-content:center;background:#f3f5fa;z-index:9999;font-family:system-ui,-apple-system,'PingFang SC','Microsoft YaHei',sans-serif"><div style="text-align:center;color:#334155"><div style="font-size:40px;margin-bottom:12px">👋</div><div style="font-size:18px;font-weight:700;margin-bottom:6px">客户洞察分析系统已退出</div><div style="font-size:13px;color:#64748b;line-height:1.7">本地服务已关闭，可以直接关闭这个窗口。<br>下次使用请重新双击「客户洞察分析系统」启动程序。</div></div></div>`;
  if (nativeQuit) {
    window.webkit.messageHandlers.quitApp.postMessage('');
    return;
  }
  setTimeout(() => { try { window.close(); } catch (e) { /* ignore */ } }, 800);
}

async function api(path, opts) {
  opts = opts || {};
  const init = { method: opts.method || 'GET', headers: {} };
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let res;
  try { res = await fetch(path, init); } catch (e) { throw new Error('无法连接本地服务，请重新打开「客户洞察分析系统」启动程序'); }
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
  if (c.status === '长期未咨询') {
    const extra = c.analyzed && c.health !== null && c.health !== undefined ? ` · ${c.health}` : '';
    const tip = c.silent_days ? `群内最近一条消息在 ${c.silent_days} 天前（超过 30 天无咨询）` : '群内长期静默';
    return `<span class="badge silent" title="${esc(tip)}">长期未咨询${extra}</span>`;
  }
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
function reqSubmitBadge(r) {
  if (!r || r.kind !== 'optimization') return '';
  const submitted = (r.submit_status || '待提需求') === '客服已提需求';
  return `<span class="badge ${submitted ? 'teal' : 'amber'}" title="${submitted ? '聊天中领星客服 / 顾问已回复帮客户提需求' : '聊天中暂未识别到领星客服 / 顾问回复已帮提需求'}">${submitted ? '客服已提需求' : '待提需求'}</span>`;
}
function reqSubmitEvidenceHtml(r) {
  if (!r || r.kind !== 'optimization' || (r.submit_status || '') !== '客服已提需求' || !r.submit_evidence) return '';
  const jump = r.submit_evidence_message_id && r.customer_id
    ? ` <button class="link-btn" onclick="jumpToEvidence('${esc(r.customer_id)}', ${Number(r.submit_evidence_message_id)})" title="跳转到会话纪要并定位到客服回复原话">查看客服回复 →</button>` : '';
  return `<div class="submit-evidence"><span class="se-lab">客服回复</span>“${esc(r.submit_evidence)}”${r.submit_sender ? '—— ' + esc(r.submit_sender) : ''}${r.submit_time ? ' · ' + fmtTime(r.submit_time) : ''}${jump}</div>`;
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
  { key: 'customer', label: '客户', fixed: true, sortable: true },
  { key: 'active', label: '最近活跃时间', sortable: true },
  { key: 'grade', label: '等级', sortable: true },
  { key: 'biz', label: '客户业务', sortable: true },
  { key: 'kp', label: '主要 KP', sortable: true },
  { key: 'stage', label: '实施状态', sortable: true },
  { key: 'owner', label: '实施负责人', sortable: true },
  { key: 'region', label: '地区', sortable: true },
  { key: 'address', label: '详细地址', sortable: true },
  { key: 'hstatus', label: '健康状态', sortable: true },
  { key: 'health', label: '健康分', sortable: true },
  { key: 'comp', label: '竞品信号', sortable: true },
  { key: 'ops', label: '操作', fixed: true },
];
const CUST_SORT_KEYS = ['customer', 'grade', 'biz', 'kp', 'stage', 'owner', 'region', 'address', 'hstatus', 'health', 'comp', 'active'];
// 客户列表固定列宽：表格使用 table-layout:fixed + colgroup，避免排序后因内容重排导致列宽跳动；
// 表头右侧拖拽条可拉长 / 缩短列宽，宽度保存在本机 localStorage。
const CUST_COL_WIDTH_DEFAULTS = {
  customer: 212, active: 122, grade: 74, biz: 142, kp: 128, stage: 92, owner: 92, region: 112,
  address: 212, hstatus: 100, health: 116, comp: 96, ops: 172,
};
const CUST_COL_MIN_WIDTHS = {
  customer: 170, active: 100, grade: 62, biz: 100, kp: 88, stage: 80, owner: 76, region: 84,
  address: 140, hstatus: 86, health: 100, comp: 82, ops: 152,
};
const CUST_COL_MAX_WIDTH = 560;
function custDefaultColWidths() {
  const o = {};
  CUST_COL_DEFS.forEach((d) => { o[d.key] = CUST_COL_WIDTH_DEFAULTS[d.key] || 110; });
  return o;
}
function loadCustColWidths() {
  const out = custDefaultColWidths();
  try {
    const saved = JSON.parse(localStorage.getItem('ci_cust_col_widths') || 'null');
    if (saved && typeof saved === 'object') {
      CUST_COL_DEFS.forEach((d) => {
        if (!Object.prototype.hasOwnProperty.call(saved, d.key)) return;
        const w = parseInt(saved[d.key], 10);
        if (Number.isFinite(w)) out[d.key] = Math.max(CUST_COL_MIN_WIDTHS[d.key] || 70, Math.min(CUST_COL_MAX_WIDTH, w));
      });
    }
  } catch (e) { /* ignore */ }
  return out;
}
function loadCustSort() {
  try {
    const saved = JSON.parse(localStorage.getItem('ci_cust_sort') || 'null');
    if (saved && CUST_SORT_KEYS.indexOf(saved.key) >= 0 && (saved.dir === 'asc' || saved.dir === 'desc')) return { key: saved.key, dir: saved.dir };
  } catch (e) { /* ignore */ }
  return { key: '', dir: '' };
}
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
  custFilter: { q: '', grade: [], stage: [], owner: [], region: [], module: [], biz: [], status: [] },
  dashFilter: { q: '', grade: [], stage: [], owner: [], region: [], module: [], biz: [], status: [] },
  mapFilter: { q: '', grade: [], stage: [], owner: [], region: [], module: [], biz: [], status: [] },
  mapData: null,
  mapInstance: null,
  mapView: null,
  mapFitPending: true,
  filterOpen: '',
  customers: null,
  custTotal: 0,
  custPage: 1,
  custPageSize: loadCustPageSize(),
  custCols: loadCustCols(),
  custColWidths: loadCustColWidths(),
  custSort: loadCustSort(),
  custOwners: [],
  custRegions: [],
  colPanel: false,
  detail: null,
  detailId: null,
  detailTab: '概览',
  detailMsgs: null,
  msgConv: '',
  msgLimit: 200,
  pendingMsgId: null,
  focusMsgId: null,
  reqData: null,
  reqKind: 'implementation',
  reqFilters: {
    implementation: { pri: '', range: '', from: '', to: '', q: '', submit: '', grade: [], stage: [], owner: [], region: [] },
    optimization: { pri: '', range: '', from: '', to: '', view: 'group', q: '', submit: '', grade: [], stage: [], owner: [], region: [] },
  },
  reqOpenGroups: {},
  reqOpenFilter: '',
  ticketData: null,
  ticketFilter: { q: '', severity: [], result: '', overdue: false, range: '', from: '', to: '', grade: [], stage: [], owner: [], region: [] },
  ticketOpenFilter: '',
  trainingPlan: null,
  trainingPlanLoading: false,
  settings: null,
  setDraft: null,
  modelSync: null,
  modelCustom: false,
  testResult: null,
  wecomTest: null,
  amapTest: null,
  jobTimer: null,
  update: null,
  updateChecking: false,
  updateBannerDismissed: '',
};

function parseHash() {
  const h = location.hash.replace(/^#\/?/, '');
  const segs = h.split('?')[0].split('/').filter(Boolean).map((x) => { try { return decodeURIComponent(x); } catch (e) { return x; } });
  if (segs[0] === 'customers') return { name: 'customers' };
  if (segs[0] === 'map') return { name: 'map' };
  if (segs[0] === 'customer') return { name: 'customer', id: segs[1] || '' };
  if (segs[0] === 'requirements') return { name: 'requirements', kind: segs[1] === 'optimization' ? 'optimization' : 'implementation' };
  if (segs[0] === 'tickets') return { name: 'tickets' };
  if (segs[0] === 'settings') return { name: 'settings' };
  return { name: 'dashboard' };
}

function highlightNav(route) {
  const map = { dashboard: '/dashboard', customers: '/customers', map: '/map', customer: '/customer', tickets: '/tickets', settings: '/settings' };
  const target = route.name === 'requirements'
    ? '/requirements/' + (route.kind === 'optimization' ? 'optimization' : 'implementation')
    : (map[route.name] || '/dashboard');
  $$('.nav-item').forEach((el) => el.classList.toggle('active', el.getAttribute('data-route') === target));
}
function setCrumb(group, name) {
  const g = $('#crumbGroup'), n = $('#crumbName');
  if (g) g.textContent = group;
  if (n) n.textContent = name;
}
function goCustomer(id) {
  S.pendingMsgId = null;
  S.focusMsgId = null;
  try { localStorage.setItem('ci_last_customer', String(id)); } catch (e) {}
  location.hash = '#/customer/' + encodeURIComponent(id);
}
function jumpToEvidence(cid, mid) {
  if (!cid) return;
  const num = Number(mid);
  if (!num) { goCustomer(cid); return; }
  S.pendingMsgId = num;
  if (S.route.name === 'customer' && String(S.detailId) === String(cid)) {
    render();
  } else {
    try { localStorage.setItem('ci_last_customer', String(cid)); } catch (e) {}
    location.hash = '#/customer/' + encodeURIComponent(cid);
  }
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
  highlightNav(r);
  // 工作台 / 客户列表 / 客户地图 / 工单识别页页面中部已有筛选搜索栏，隐藏顶栏搜索框避免重复
  const topSearch = $('#topSearch');
  if (topSearch) topSearch.style.display = (r.name === 'dashboard' || r.name === 'customers' || r.name === 'map' || r.name === 'tickets') ? 'none' : '';
  if (S.mapInstance && r.name !== 'map') destroyMapView();
  const view = $('#view');
  try {
    if (r.name === 'dashboard') {
      setCrumb('工作区', '工作台总览');
      if (!S.dash || force) await loadDashboard();
      if (seq !== renderSeq) return;
      view.innerHTML = vDashboard();
      restoreDashSearch();
    } else if (r.name === 'customers') {
      setCrumb('工作区', '客户列表');
      if (!S.customers || force) await loadCustomers();
      if (seq !== renderSeq) return;
      view.innerHTML = vCustomers();
      restoreSearchFocus();
    } else if (r.name === 'map') {
      setCrumb('工作区', '客户地图');
      if (!S.mapData || force) await loadMapData();
      if (seq !== renderSeq) return;
      view.innerHTML = vMap();
      initMapView();
      restoreMapSearch();
    } else if (r.name === 'customer') {
      setCrumb('工作区', '客户 360');
      if (!r.id) {
        let lastCid = '';
        try { lastCid = localStorage.getItem('ci_last_customer') || ''; } catch (e) {}
        if (lastCid) { location.hash = '#/customer/' + encodeURIComponent(lastCid); return; }
        view.innerHTML = `
          <div class="page-head"><div><div class="eyebrow">客户 360</div><h1>客户 360</h1>
          <p class="sub">一屏看清客户画像、实施需求、产品功能需求、竞品信号与情绪变化。</p></div>
          <div class="head-actions"><a class="btn primary" href="#/customers">去客户列表选择客户 →</a></div></div>
          <div class="card">${emptyBox('🔍', '还没有选择客户', '从客户列表点击任意客户，即可进入客户 360 查看完整档案。', '<a class="btn primary sm" href="#/customers">去客户列表 →</a>')}</div>`;
        return;
      }
      try { localStorage.setItem('ci_last_customer', String(r.id)); } catch (e) {}
      if (S.detailId !== r.id) { S.detailId = r.id; S.detail = null; S.detailMsgs = null; S.msgConv = ''; S.detailTab = '概览'; S.msgLimit = 200; S.focusMsgId = null; }
      if (!S.detail || force) S.detail = await api('/api/customers/' + encodeURIComponent(r.id));
      if (seq !== renderSeq) return;
      if (S.pendingMsgId) {
        S.detailTab = '会话纪要';
        S.msgConv = '';
        S.detailMsgs = null;
        S.focusMsgId = S.pendingMsgId;
        S.pendingMsgId = null;
      }
      view.innerHTML = vCustomer360();
      syncChatBackTop();
      setCrumb('工作区', S.detail.customer.name);
      if (S.detailTab === '会话纪要') {
        if (!S.detailMsgs) await loadMessages(seq, S.focusMsgId || null);
        else if (S.focusMsgId) scrollToFocusMsg(S.focusMsgId);
      }
    } else if (r.name === 'requirements') {
      const kind = r.kind === 'optimization' ? 'optimization' : 'implementation';
      S.reqKind = kind;
      setCrumb('工作区', kind === 'implementation' ? '实施培训需求' : '产品功能需求');
      if (!S.reqData || S.reqData.kind !== kind || force) {
        const fetched = await loadReqs(kind);
        if (seq !== renderSeq) return;
        S.reqData = fetched;
      }
      if (seq !== renderSeq) return;
      view.innerHTML = vRequirements(kind);
      restoreReqSearchFocus();
    } else if (r.name === 'tickets') {
      setCrumb('工作区', '群内工单识别');
      if (!S.ticketData || force) {
        const fetched = await loadTickets();
        if (seq !== renderSeq) return;
        S.ticketData = fetched;
      }
      if (seq !== renderSeq) return;
      view.innerHTML = vTickets();
      restoreTicketSearchFocus();
    } else if (r.name === 'settings') {
      setCrumb('系统', '数据接入与设置');
      if (!S.settings || !S.setDraft || force) await loadSettings();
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
  const label = j.type === 'sync' ? '同步企微数据' : (j.type === 'geocode' ? '高德地址精准解析' : 'AI 分析客户');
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
      if (j.type === 'geocode') {
        const sample = (r.errors && r.errors.length) ? `；失败样例：${r.errors.slice(0, 2).join('；')}` : '';
        toast(`地址精准解析完成：成功 ${r.done || 0} · 失败 ${r.failed || 0}${sample}`, (r.failed ? '' : 'ok'));
      } else if (j.type === 'sync') {
        toast('同步完成：' + (r.detail || ''), 'ok');
        if (r.analyze_job_id) {
          toast(`同步完成 → 开始 AI 分析 ${r.analyze_total || 0} 家客户…`, 'ok');
          S.dash = null; S.customers = null; S.detail = null; S.reqData = null; S.mapData = null;
          await refreshStatus();
          startPolling(r.analyze_job_id, 'analyze');
          return;
        }
        if (r.analyze_note) toast(r.analyze_note);
      } else {
        toast(`分析完成：成功 ${r.ok || 0} · 跳过 ${r.skipped || 0} · 失败 ${r.failed || 0}（${r.dur || 0}s）`, r.failed ? '' : 'ok');
      }
    } else {
      const failLabel = j.type === 'analyze' ? '分析失败：' : (j.type === 'geocode' ? '地址解析失败：' : '同步失败：');
      toast(failLabel + (j.error || '未知错误'), 'err');
    }
    S.dash = null; S.customers = null; S.detail = null; S.reqData = null; S.mapData = null;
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
  if (scope === 'all') return '会逐群<b>读取每个群的全部本地历史聊天记录</b>（macOS 单次读取整群、Windows 批量读取，不再受页数 / 7 天上限限制）。群多、消息多时耗时较长，进度条在页面顶部实时显示，期间可继续使用其它页面。';
  if (scope === 'custom') return '按<b>自定义天数</b>拉取，例如填 60 即拉取近 60 天；已同步且无新消息的群会自动跳过（增量同步）。';
  return '只拉取所选时间窗内的消息；<b>已同步且无新消息的群会自动跳过</b>（增量同步），只有新消息的群才会拉取（macOS 长时段单次读取整群）。';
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
      <p class="sub">数据来自本机企业微信服务群 · ${d.filters_active ? `当前筛选 <b>${c.customers}</b> / 共 ${c.all_customers || c.customers} 家客户` : `共 ${c.customers} 家客户`} · 已分析 ${c.analyzed} 家 · 今日消息 ${c.messages_today} 条</p>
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

  const allCount = c.all_customers === undefined ? c.customers : c.all_customers;
  if (!allCount) {
    return head + `
    <div class="card" style="padding:26px 28px">
      <div class="eyebrow">开始使用 · 三步</div>
      <h2 style="margin:4px 0 10px;font-size:20px;letter-spacing:-.01em">把本机企微里的客户群，变成你的客户洞察工作台</h2>
      <p class="sub" style="margin:0 0 18px;color:var(--ink2);font-size:13px">系统会自动扫描你企业微信里的「领星」客户群，按群名里的客户 ID 识别公司名称并合并同一客户的多个群（财务群 / 供应链群等），无需手工建客户。</p>
      <div class="steps-num">
        <div class="step-row"><div class="no">1</div><div><b>企业微信数据源（${srcName}）</b><span>${w.ok ? '已就绪：检测到本机企业微信进程 ✅' : '未就绪：请先打开企业微信桌面端并确认已安装 ' + srcName + '（' + esc(w.text || '') + '）'}</span></div></div>
        <div class="step-row"><div class="no">2</div><div><b>扫描企微群并同步聊天记录</b><span>先点「仅扫描群名」秒级生成客户列表；再按需拉取群消息——支持今日 / 近 7 天 / 近 30 天 / 近 90 天 / <b>全部历史</b> / <b>自定义天数</b>（${isWin ? 'Windows 走 wecom-agent，批量读取多个群；每次批量调用会重新取密钥' : 'wecom-local 需串行调用，每个群约 2~3 秒（长时段单次读取整群，不再逐页翻取）'}；已同步且无新消息的群会自动跳过，只有新消息的群才会重新拉取）。</span>
          <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm primary" onclick="startSync('scan')">⟳ 仅扫描群名</button><button class="btn sm" onclick="startSync('today')">⟳ 同步今日聊天记录</button><button class="btn sm" onclick="startSync('today', true)">⟳ 同步今日并分析</button><button class="btn sm" onclick="openSyncModal('custom')">⏱ 自定义拉取范围</button></div></div></div>
        <div class="step-row"><div class="no">3</div><div><b>配置模型 API 并开始分析</b><span>${m.configured ? '模型已配置：' + esc(m.provider_name + ' · ' + m.model) + ' ✅' : '尚未配置模型：到「数据接入与设置」里填豆包 / DeepSeek / OpenAI / 通义千问的 API Key，或先用「演示模型」体验。'}</span>
          <div style="margin-top:8px"><a class="btn sm" href="#/settings">前往数据接入与设置 →</a></div></div></div>
      </div>
    </div>`;
  }

  const fmeta = `<span>筛选出 <b class="num" style="color:var(--ink)">${c.customers}</b> / 共 ${allCount} 家</span>`;
  if (d.filters_active && !c.customers) {
    return head + filterBarHtml('dash', fmeta) + `<div class="card">${emptyBox('🔍', '当前筛选没有匹配客户', '调整筛选条件或重置后再查看综合情况。', '<button class="btn sm primary" onclick="resetFilter(\'dash\')">重置筛选</button>')}</div>`;
  }

  const kpis = `<div class="kpis">
    ${kpiCard('服务中客户', ICO.users, '#EEF1FF', '#3B5BDB', c.customers, '家', `<span class="muted">企微群 ${c.conversations} 个 · 已验收 ${c.verified || 0} 家${d.filters_active ? ` · 全部 ${c.all_customers || c.customers} 家` : ''}</span>`)}
    ${kpiCard('风险 / 流失预警', ICO.alert, '#FEECEB', '#E5484D', c.risk, '家', `<span class="muted">已分析 ${c.analyzed} 家</span>`)}
    ${kpiCard('待跟进需求', ICO.check, '#E6F7F5', '#0E9F8E', c.impl_needs + c.opt_needs, '条', `<span class="muted">实施 ${c.impl_needs} · 优化 ${c.opt_needs}${c.p0_needs ? ' · P0 ' + c.p0_needs : ''}</span>`)}
    ${kpiCard('竞品高风险客户', ICO.radar, '#FFF3E0', '#B45309', c.comp_high, '家', `<span class="muted">出现 L3+ 竞品信号</span>`)}
    ${kpiCard('平均情绪指数', ICO.smile, '#F2EEFF', '#5B34D6', d.avg_sentiment === null || d.avg_sentiment === undefined ? '—' : d.avg_sentiment, '', `<span class="muted">已分析客户均值 · 0–100</span>`)}
  </div>`;

  // 健康分布
  const sd = d.status_dist || [];
  const colorOf = { '健康': '#12B76A', '需关注': '#F59E0B', '风险': '#F97316', '长期未咨询': '#64748B', '流失预警': '#E5484D', '未分析': '#CBD5E1' };
  const segs = sd.filter((x) => x.n > 0).map((x) => ({ v: x.n, c: colorOf[x.status] || '#CBD5E1' }));
  const healthCard = `<div class="card c5">
    <div class="card-h"><h3>客户健康分布</h3><span class="cap">${d.filters_active ? '筛选范围 · ' : ''}${c.customers} 家客户</span></div>
    <div style="display:flex;align-items:center;gap:22px;flex-wrap:wrap;justify-content:center;padding-top:6px">
      ${donutSVG(segs, 168, 22, c.analyzed, '已分析 / 总数')}
      <div class="legend" style="flex:1;min-width:128px">
        ${sd.map((x) => `<div class="lg"><i class="sw" style="background:${colorOf[x.status] || '#CBD5E1'}"></i>${esc(x.status)} <b>${x.n}</b></div>`).join('')}
      </div>
    </div>
    ${(sd.find((x) => x.status === '长期未咨询' && x.n > 0)) ? `<div class="note" style="margin-top:12px;background:#F4F6FA;border-color:#E2E8F0;color:#475569">「长期未咨询」= 群内最近一条消息距今超过 30 天（已触发「流失预警」的客户仍优先归为流失预警）。</div>` : ''}
    ${c.analyzed < c.customers ? `<div class="note" style="margin-top:12px">还有 ${c.customers - c.analyzed} 家客户未分析。点右上角「分析 Top 20 活跃客户」先跑一批、「分析全部客户」批量跑完，或在客户 360 里单客户分析。</div>` : ''}
  </div>`;

  // 需求分类分布
  const implCats = d.req_cats ? d.req_cats.implementation : [];
  const optCats = d.req_cats ? d.req_cats.optimization : [];
  const maxImpl = Math.max(1, ...implCats.map((x) => x.n));
  const maxOpt = Math.max(1, ...optCats.map((x) => x.n));
  const reqDistCard = `<div class="card c7">
    <div class="card-h"><h3>需求分布</h3><span class="cap">来自已分析客户 · <a class="more" href="#/requirements/implementation">实施培训看板 →</a> · <a class="more" href="#/requirements/optimization">产品功能看板 →</a></span></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:18px">
      <div>
        <div class="subh" style="margin-bottom:4px"><a href="#/requirements/implementation" style="color:inherit">实施培训需求 <span class="badge teal">${c.impl_needs}</span> →</a></div>
        ${implCats.length ? implCats.map((x) => hbar(x.category, x.n, maxImpl, '#4C6FFF')).join('') : '<div class="muted" style="font-size:12px;padding:10px 0">暂无数据，同步并分析后生成</div>'}
      </div>
      <div>
        <div class="subh" style="margin-bottom:4px"><a href="#/requirements/optimization" style="color:inherit">产品功能需求 <span class="badge violet">${c.opt_needs}</span> →</a></div>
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
  const recent = (d.recent_needs || []).map((r) => `<div class="insight-li" style="cursor:pointer" onclick="jumpToEvidence('${esc(r.customer_id)}', ${r.evidence_message_id ? Number(r.evidence_message_id) : 'null'})">
      <i class="dot" style="background:${r.kind === 'optimization' ? '#7A5AF8' : '#4C6FFF'}"></i>
      <div style="flex:1;min-width:0"><b>${esc(r.title)}</b>
        <div style="font-size:11.5px;color:var(--ink3);margin-top:2px">${esc(r.customer_name || r.customer_id)} · ${r.kind === 'optimization' ? '产品功能' : '实施'} · ${esc(r.priority)} · ${fmtTime(r.quote_time || r.created_at)}</div></div>
      <span style="flex:none">${priChip(r.priority)}</span>
    </div>`).join('');
  const recentCard = `<div class="card c5">
    <div class="card-h"><h3>最新识别需求</h3><span class="cap"><a class="more" href="#/requirements/implementation">实施看板 →</a> · <a class="more" href="#/requirements/optimization">功能看板 →</a></span></div>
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

  return head + filterBarHtml('dash', fmeta) + kpis + `<div class="grid g12">${healthCard}${reqDistCard}</div>
  <div class="grid g12" style="margin-top:16px">${riskCard}${recentCard}</div>
  <div class="grid g12" style="margin-top:16px">${compCard}${syncCard}</div>`;
}

/* ================================================================
   六、客户列表
================================================================ */
const MODULE_OPTS = ['订单', '采购', '库存', 'FBA', '广告', '财务', '报表'];
const BIZ_OPTS = ['Amazon', 'Walmart', 'TikTok Shop', 'Temu', 'Shopee', '独立站', 'Wayfair', 'eBay', 'FBA', 'FBM', '海外仓', '自发货'];
const GRADE_OPTS = ['S', 'A', 'B', 'C', 'K', 'D', '__none__'];
const STAGE_OPTS = ['实施中', '已验收'];
const HEALTH_OPTS = [['健康', '健康'], ['需关注', '需关注'], ['风险', '风险'], ['长期未咨询', '长期未咨询（30天+）'], ['流失预警', '流失预警'], ['未分析', '未分析']];
const FILTER_KEYS = ['grade', 'stage', 'owner', 'region', 'module', 'biz', 'status'];
const FILTER_DEFS = [['grade', '等级'], ['stage', '实施状态'], ['owner', '实施负责人'], ['region', '地区'], ['module', '使用板块'], ['biz', '业务情况'], ['status', '健康状态']];

function emptyFilter(withQ) {
  return { q: withQ ? '' : '', grade: [], stage: [], owner: [], region: [], module: [], biz: [], status: [] };
}
function filterState(ctx) { return ctx === 'dash' ? S.dashFilter : (ctx === 'map' ? S.mapFilter : S.custFilter); }
function jsArg(v) { return esc(JSON.stringify(String(v))); }
function filterOptions(key, owners, regions) {
  if (key === 'grade') return GRADE_OPTS.map((v) => [v, v === '__none__' ? '未赋级' : v + ' 级']);
  if (key === 'stage') return STAGE_OPTS.map((v) => [v, v]);
  if (key === 'status') return HEALTH_OPTS.map(([v, l]) => [v, l]);
  if (key === 'module') return MODULE_OPTS.concat(['__none__']).map((v) => [v, v === '__none__' ? '未识别' : v]);
  if (key === 'biz') return BIZ_OPTS.concat(['__none__']).map((v) => [v, v === '__none__' ? '未识别' : v]);
  if (key === 'owner') {
    const list = (owners || []).filter((o) => o).map((o) => [o, o]);
    list.push(['__none__', '未分配']);
    return list;
  }
  if (key === 'region') {
    const list = (regions || []).filter((r) => r).map((r) => [r, r]);
    list.push(['__none__', '未填写地区']);
    return list;
  }
  return [];
}
function filterValueLabel(key, val, opts) {
  const hit = (opts || []).find((x) => x[0] === val);
  return hit ? hit[1] : val;
}
function filterQuery(f) {
  const qs = new URLSearchParams();
  if ((f.q || '').trim()) qs.set('q', f.q.trim());
  FILTER_KEYS.forEach((k) => (f[k] || []).forEach((v) => qs.append(k, v)));
  return qs;
}
function custFilterQuery() { return filterQuery(S.custFilter).toString(); }
function dashFilterQuery() { return filterQuery(S.dashFilter).toString(); }
function filterActive(f) {
  return !!((f.q || '').trim() || FILTER_KEYS.some((k) => (f[k] || []).length));
}

function filterDropdown(ctx, key, label, opts) {
  const f = filterState(ctx);
  const sel = f[key] || [];
  const open = S.filterOpen === ctx + ':' + key;
  const summary = sel.map((v) => filterValueLabel(key, v, opts)).join('、');
  const wide = key === 'region' || opts.length > 10;
  const items = opts.map(([v, l]) => `<label class="fopt" data-label="${esc(String(l).toLowerCase())}" onclick="event.stopPropagation()"><input type="checkbox" ${sel.indexOf(v) >= 0 ? 'checked' : ''} onchange="toggleFilterValue('${ctx}','${key}',${jsArg(v)})"><span>${esc(l)}</span></label>`).join('');
  return `<div class="fdrop ${open ? 'open' : ''}">
    <button type="button" class="fbtn ${sel.length ? 'on' : ''}" onclick="event.stopPropagation();toggleFilterMenu('${ctx}','${key}')" title="${esc(label + (summary ? '：' + summary : ''))}">
      <span class="fbtn-lab">${esc(label)}</span>${sel.length ? `<span class="fbtn-val">${esc(summary)}</span>` : ''}<span class="fbtn-caret">▾</span>
    </button>
    ${open ? `<div class="fmenu ${wide ? 'wide' : ''}" onclick="event.stopPropagation()">
      <div class="fmenu-h"><span>${esc(label)} · 可多选</span>${sel.length ? `<button type="button" class="link-btn" onclick="clearFilterKey('${ctx}','${key}')">清空</button>` : ''}</div>
      ${wide ? `<div class="fmenu-search"><input class="inp" placeholder="输入关键词筛选选项…" oninput="filterDropMenu(this)" onclick="event.stopPropagation()"></div>` : ''}
      <div class="fmenu-list ${wide ? 'wide' : ''}">${items || '<span class="muted" style="font-size:12px">暂无可选项</span>'}</div>
    </div>` : ''}
  </div>`;
}
function filterDropMenu(input) {
  const menu = input.closest('.fmenu');
  if (!menu) return;
  const q = String(input.value || '').trim().toLowerCase();
  menu.querySelectorAll('.fopt').forEach((el) => {
    el.style.display = (!q || String(el.getAttribute('data-label') || '').indexOf(q) >= 0) ? '' : 'none';
  });
}

function filterResetButton(ctx, active) {
  return `<button type="button" class="btn sm filter-reset-btn" onclick="resetFilter('${ctx}')" title="清空搜索与全部筛选条件，恢复不筛选状态" ${active ? '' : 'disabled'}>↺ 重置筛选</button>`;
}

function filterBarHtml(ctx, metaHtml) {
  const f = filterState(ctx);
  const owners = ctx === 'dash' ? ((S.dash && S.dash.owners) || []) : (ctx === 'map' ? ((S.mapData && S.mapData.owners) || []) : (S.custOwners || []));
  const regions = ctx === 'dash' ? ((S.dash && S.dash.regions) || []) : (ctx === 'map' ? ((S.mapData && S.mapData.regions) || []) : (S.custRegions || []));
  const searchId = ctx === 'dash' ? 'dashSearch' : (ctx === 'map' ? 'mapSearch' : 'custSearch');
  const placeholder = ctx === 'dash' ? '按客户名称 / ID / 地区筛选…' : (ctx === 'map' ? '搜索客户名称 / ID / 详细地址 / 地区…' : '搜索客户名称 / ID / 别名 / 地区…');
  const tags = [];
  FILTER_DEFS.forEach(([key, label]) => {
    const opts = filterOptions(key, owners, regions);
    (f[key] || []).forEach((v) => {
      tags.push(`<span class="ftag"><span>${esc(label)}：${esc(filterValueLabel(key, v, opts))}</span><button type="button" title="移除" onclick="removeFilterValue('${ctx}','${key}',${jsArg(v)})">×</button></span>`);
    });
  });
  if ((f.q || '').trim()) tags.push(`<span class="ftag"><span>搜索：${esc(f.q.trim())}</span><button type="button" title="清除搜索" onclick="clearFilterSearch('${ctx}')">×</button></span>`);
  const drops = FILTER_DEFS.map(([key, label]) => filterDropdown(ctx, key, label, filterOptions(key, owners, regions))).join('');
  const hasVal = !!(f.q || '').trim();
  return `<div class="filter-card card tight">
    <div class="filter-row">
      <div class="search-box${hasVal ? ' has-val' : ''}">
        <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
        <input class="inp" id="${searchId}" placeholder="${placeholder}" value="${esc(f.q || '')}" oninput="setFilterSearch('${ctx}', this.value)">
        ${hasVal ? `<button type="button" class="search-clear" title="清空搜索" onclick="clearFilterSearch('${ctx}')">×</button>` : ''}
      </div>
      <div class="fdrops">${drops}${filterResetButton(ctx, filterActive(f))}</div>
      <div class="filter-meta">${metaHtml || ''}</div>
    </div>
    ${tags.length ? `<div class="filter-tags"><span class="ftags-lab">已选</span>${tags.join('')}<button type="button" class="link-btn ftags-reset" onclick="resetFilter('${ctx}')">重置全部</button></div>` : ''}
  </div>`;
}

function toggleFilterMenu(ctx, key) {
  const allowed = ctx === 'dash' ? 'dashboard' : (ctx === 'map' ? 'map' : 'customers');
  if (S.route.name !== allowed) return;
  const id = ctx + ':' + key;
  S.filterOpen = S.filterOpen === id ? '' : id;
  refreshFilterView();
}
function closeFilterMenus() {
  if (!S.filterOpen) return;
  S.filterOpen = '';
  $$('.fdrop.open').forEach((el) => { el.classList.remove('open'); const m = el.querySelector('.fmenu'); if (m) m.remove(); });
}
function refreshFilterView() {
  if (S.route.name === 'dashboard') { const v = $('#view'); if (v) { v.innerHTML = vDashboard(); restoreDashSearch(); } }
  else if (S.route.name === 'customers') refreshCustomersView();
  else if (S.route.name === 'map') refreshMapView();
}
function reloadCtxFilter(ctx) {
  if (ctx === 'dash') return loadDashboard().then(() => render());
  if (ctx === 'map') { S.mapFitPending = true; return loadMapData().then(() => refreshMapView()); }
  return loadCustomers().then(() => render());
}
function toggleFilterValue(ctx, key, val) {
  const f = filterState(ctx);
  const arr = f[key] || (f[key] = []);
  const i = arr.indexOf(val);
  if (i >= 0) arr.splice(i, 1); else arr.push(val);
  if (ctx === 'cust') S.custPage = 1;
  reloadCtxFilter(ctx).catch((e) => toast(e.message, 'err'));
}
function removeFilterValue(ctx, key, val) {
  const f = filterState(ctx);
  f[key] = (f[key] || []).filter((v) => v !== val);
  if (ctx === 'cust') S.custPage = 1;
  reloadCtxFilter(ctx).catch((e) => toast(e.message, 'err'));
}
function clearFilterKey(ctx, key) {
  const f = filterState(ctx);
  f[key] = [];
  if (ctx === 'cust') S.custPage = 1;
  reloadCtxFilter(ctx).catch((e) => toast(e.message, 'err'));
}
function clearFilterSearch(ctx) {
  const f = filterState(ctx);
  f.q = '';
  if (ctx === 'cust') S.custPage = 1;
  reloadCtxFilter(ctx).catch((e) => toast(e.message, 'err'));
}
function resetFilter(ctx) {
  S.filterOpen = '';
  if (ctx === 'dash') {
    S.dashFilter = emptyFilter(true);
    loadDashboard().then(() => render()).catch((e) => toast(e.message, 'err'));
  } else if (ctx === 'map') {
    S.mapFilter = emptyFilter(true);
    S.mapFitPending = true;
    loadMapData().then(() => refreshMapView()).catch((e) => toast(e.message, 'err'));
  } else {
    S.custFilter = emptyFilter(true);
    S.custPage = 1;
    loadCustomers().then(() => render()).catch((e) => toast(e.message, 'err'));
  }
}
function setFilterSearch(ctx, val) {
  const f = filterState(ctx);
  f.q = val;
  if (ctx === 'dash') {
    S._focusDash = true;
    clearTimeout(S._dashTimer);
    S._dashTimer = setTimeout(async () => { try { await loadDashboard(); await render(); } catch (e) { toast(e.message, 'err'); } }, 260);
  } else if (ctx === 'map') {
    S._focusMapSearch = true;
    S.mapFitPending = true;
    clearTimeout(S._mapTimer);
    S._mapTimer = setTimeout(async () => { try { await loadMapData(); refreshMapView(); } catch (e) { toast(e.message, 'err'); } }, 260);
  } else {
    S._focusSearch = true;
    S.custPage = 1;
    clearTimeout(S._qTimer);
    S._qTimer = setTimeout(async () => { try { await loadCustomers(); await render(); } catch (e) { toast(e.message, 'err'); } }, 260);
  }
}
function restoreDashSearch() {
  if (!S._focusDash) return;
  S._focusDash = false;
  const el = $('#dashSearch');
  if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* ignore */ } }
}
async function loadDashboard() {
  const seq = (S._dashSeq = (S._dashSeq || 0) + 1);
  const qs = dashFilterQuery();
  const r = await api('/api/dashboard' + (qs ? '?' + qs : ''));
  if (seq === S._dashSeq) S.dash = r;
}

function custSortQuery() {
  const s = S.custSort || {};
  if (!s.key || CUST_SORT_KEYS.indexOf(s.key) < 0) return '';
  const qs = new URLSearchParams();
  qs.set('sort', s.key);
  qs.set('order', s.dir === 'asc' ? 'asc' : 'desc');
  return qs.toString();
}
function saveCustSort() {
  try { localStorage.setItem('ci_cust_sort', JSON.stringify(S.custSort || { key: '', dir: '' })); } catch (e) { /* ignore */ }
}
function setCustSort(key, dir) {
  if (CUST_SORT_KEYS.indexOf(key) < 0) return;
  const d = dir === 'asc' ? 'asc' : 'desc';
  if (S.custSort && S.custSort.key === key && S.custSort.dir === d) S.custSort = { key: '', dir: '' };
  else S.custSort = { key: key, dir: d };
  saveCustSort();
  S.custPage = 1;
  loadCustomers().then(() => refreshCustomersView()).catch((e) => toast(e.message, 'err'));
}
function toggleCustSort(key) {
  if (CUST_SORT_KEYS.indexOf(key) < 0) return;
  const cur = S.custSort || {};
  if (cur.key !== key) setCustSort(key, 'asc');
  else if (cur.dir === 'asc') setCustSort(key, 'desc');
  else setCustSort(key, 'desc');
}
function clearCustSort() {
  S.custSort = { key: '', dir: '' };
  saveCustSort();
  S.custPage = 1;
  loadCustomers().then(() => refreshCustomersView()).catch((e) => toast(e.message, 'err'));
}

async function loadCustomers() {
  const seq = (S._custSeq = (S._custSeq || 0) + 1);
  const qs = new URLSearchParams(custFilterQuery());
  const sq = custSortQuery();
  if (sq) { const sqp = new URLSearchParams(sq); sqp.forEach((v, k) => qs.set(k, v)); }
  qs.set('page', String(S.custPage || 1));
  qs.set('page_size', String(S.custPageSize || 20));
  const r = await api('/api/customers?' + qs.toString());
  if (seq !== S._custSeq) return;
  S.customers = r.items || [];
  S.custTotal = r.total || 0;
  S.custOwners = r.owners || [];
  S.custRegions = r.regions || [];
  if (r.page) S.custPage = r.page;
}

function downloadAcceptance(cid) {
  const id = cid || S.detailId;
  if (!id) return;
  const a = document.createElement('a');
  a.href = '/api/customers/' + encodeURIComponent(id) + '/acceptance-report';
  a.download = '';
  document.body.appendChild(a); a.click(); a.remove();
  toast('正在生成客户验收单 Word 文档…', 'ok');
}

function exportCustomers() {
  const sp = new URLSearchParams(custFilterQuery());
  const sq = custSortQuery();
  if (sq) { const sqp = new URLSearchParams(sq); sqp.forEach((v, k) => sp.set(k, v)); }
  const qs = sp.toString();
  const url = '/api/customers/export' + (qs ? '?' + qs : '');
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.appendChild(a); a.click(); a.remove();
  toast(`正在导出${custFilterActive() ? '当前筛选的 ' : ''}${S.custTotal} 条客户为 CSV`, 'ok');
}

function resetCustFilter() { resetFilter('cust'); }
function custFilterActive() { return filterActive(S.custFilter); }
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
function saveCustColWidths() { try { localStorage.setItem('ci_cust_col_widths', JSON.stringify(S.custColWidths || custDefaultColWidths())); } catch (e) { /* ignore */ } }
function custColWidth(key) {
  const def = CUST_COL_WIDTH_DEFAULTS[key] || 110;
  const min = CUST_COL_MIN_WIDTHS[key] || 70;
  const cur = parseInt((S.custColWidths || {})[key], 10);
  return Math.max(min, Math.min(CUST_COL_MAX_WIDTH, Number.isFinite(cur) ? cur : def));
}
function resetCustColWidth(key, ev) {
  if (ev) { ev.preventDefault(); ev.stopPropagation(); }
  if (!CUST_COL_WIDTH_DEFAULTS[key]) return;
  if (!S.custColWidths) S.custColWidths = custDefaultColWidths();
  S.custColWidths[key] = CUST_COL_WIDTH_DEFAULTS[key];
  saveCustColWidths();
  refreshCustomersView();
}
function resetCustColWidths() {
  S.custColWidths = custDefaultColWidths();
  saveCustColWidths();
  refreshCustomersView();
}
function startCustColResize(ev, key) {
  if (ev.button !== undefined && ev.button !== 0) return;
  ev.preventDefault();
  ev.stopPropagation();
  const th = ev.currentTarget && ev.currentTarget.closest ? ev.currentTarget.closest('th') : null;
  const table = th && th.closest('table');
  if (!th || !table) return;
  const handle = ev.currentTarget;
  const startX = ev.clientX;
  const startW = Math.max(CUST_COL_MIN_WIDTHS[key] || 70, Math.round(th.getBoundingClientRect().width));
  const minW = CUST_COL_MIN_WIDTHS[key] || 70;
  const col = table.querySelector(`col[data-col="${key}"]`);
  if (!S.custColWidths) S.custColWidths = custDefaultColWidths();
  let curW = startW;
  handle.classList.add('dragging');
  document.body.classList.add('col-resizing');
  const syncTableWidth = () => {
    let total = 0;
    table.querySelectorAll('col').forEach((c) => { total += parseFloat(c.style.width) || 0; });
    table.style.width = total + 'px';
  };
  const onMove = (e) => {
    const dx = e.clientX - startX;
    curW = Math.max(minW, Math.min(CUST_COL_MAX_WIDTH, Math.round(startW + dx)));
    if (col) col.style.width = curW + 'px';
    th.style.width = curW + 'px';
    syncTableWidth();
  };
  const onUp = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onUp);
    handle.classList.remove('dragging');
    document.body.classList.remove('col-resizing');
    S.custColWidths[key] = curW;
    saveCustColWidths();
  };
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp);
  window.addEventListener('pointercancel', onUp);
}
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
  const defaultOrder = (!S.custSort || !S.custSort.key) ? ' · 默认按最近活跃时间从新到旧' : '';
  return `<div class="pager-wrap">
    <div>第 ${total ? (page - 1) * size + 1 : 0}–${Math.min(page * size, total)} 条 / 共 ${total} 条${custFilterActive() ? ' · 筛选后' : ''}${defaultOrder} · 第 ${page} / ${pages} 页</div>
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

  const cellMap = {
    customer: (c) => `<td><div class="cust"><div class="c-ava" style="background:${avaColor(c.id)}">${esc(shortName(c.name))}</div><div><div class="c-name">${esc(c.name)}</div><div class="c-id">${esc(c.id)}${c.conv_count > 1 ? ' · ' + c.conv_count + ' 个群' : ''}</div></div></div></td>`,
    grade: (c) => `<td>${gradeHtml(c.grade)}</td>`,
    biz: (c) => {
      const biz = (c.platforms || []).map((p) => `<span class="chip blue">${esc(p)}</span>`).join('') + (c.logistics || []).map((l) => `<span class="chip teal">${esc(l)}</span>`).join('');
      const mods = (c.modules || []).length ? '板块：' + c.modules.join(' · ') : '';
      return `<td>${biz || mods ? `<div class="chips">${biz || '<span class="muted">未识别</span>'}</div>${mods ? `<div class="sub cell-ellipsis" title="${esc(mods)}">${esc(mods)}</div>` : ''}` : '<span class="muted">待分析</span>'}</td>`;
    },
    kp: (c) => {
      const kp = (c.kp || []).slice(0, 2).map((p) => p.name + (p.role && p.role !== '成员' ? '（' + p.role + '）' : '')).join('、');
      return `<td class="cell-kp" title="${esc(kp)}">${kp ? esc(kp) : '<span class="muted">—</span>'}</td>`;
    },
    stage: (c) => `<td>${stageBadge(c.stage)}</td>`,
    owner: (c) => `<td style="font-size:12px;color:var(--ink2);white-space:nowrap">${c.owner ? esc(c.owner) : '<span class="muted">未分配</span>'}</td>`,
    region: (c) => `<td style="font-size:12px;white-space:nowrap">${c.region ? `<span class="chip">📍 ${esc(c.region)}</span>` : '<span class="muted">未填写</span>'}</td>`,
    address: (c) => `<td class="cell-address" title="${esc(c.address || '')}">${c.address ? esc(c.address) : '<span class="muted">未填写</span>'}</td>`,
    hstatus: (c) => `<td>${healthBadge(c)}</td>`,
    health: (c) => `<td>${healthBar(c.health)}</td>`,
    comp: (c) => `<td>${compBadge(c.comp)}</td>`,
    active: (c) => {
      if (!c.last_active) return `<td class="cell-active" title="暂无聊天记录"><span class="muted">从未聊天</span></td>`;
      const abs = fmtTime(c.last_active);
      const rel = ago(c.last_active);
      const relTxt = /^\d/.test(rel) ? '' : `（${rel}）`;
      return `<td class="cell-active" title="最近活跃时间：${esc(fmtDay(c.last_active))} ${esc(fmtClock(c.last_active))}${esc(relTxt)}">${esc(abs)}</td>`;
    },
    ops: (c) => `<td style="white-space:nowrap"><span class="link-btn" onclick="event.stopPropagation();goCustomer('${esc(c.id)}')">查看客户详情 →</span> <span class="muted">·</span> <span class="link-btn" onclick="event.stopPropagation();downloadAcceptance('${esc(c.id)}')" title="生成并下载客户验收单 Word（仅填客户信息，其余留空盖章）">生成验收单</span></td>`,
  };

  const colOn = S.custCols || custDefaultCols();
  const activeCols = CUST_COL_DEFS.filter((d) => d.fixed || colOn[d.key]);
  const curSort = S.custSort || { key: '', dir: '' };
  const colWidths = activeCols.map((d) => custColWidth(d.key));
  const tableWidth = colWidths.reduce((a, b) => a + b, 0);
  const colgroupHtml = `<colgroup>${activeCols.map((d, i) => `<col data-col="${d.key}" style="width:${colWidths[i]}px">`).join('')}</colgroup>`;
  const theadHtml = activeCols.map((d, i) => {
    let inner;
    if (d.sortable) {
      const active = curSort.key === d.key;
      const arrow = active ? (curSort.dir === 'asc' ? '▲' : '▼') : '↕';
      inner = `<button class="th-sort ${active ? 'on' : ''}" onclick="toggleCustSort('${d.key}')" title="点击切换升序 / 降序"><span class="th-label">${esc(d.label)}</span><span class="sort-arrow">${arrow}</span></button>`;
    } else {
      inner = `<span class="th-label">${esc(d.label)}</span>`;
    }
    return `<th data-col="${d.key}" style="width:${colWidths[i]}px"><div class="th-inner">${inner}</div><span class="col-resizer" onpointerdown="startCustColResize(event,'${d.key}')" ondblclick="resetCustColWidth('${d.key}', event)" title="拖拽调整列宽，双击恢复默认宽度"></span></th>`;
  }).join('');
  const body = rows.map((c) => `<tr class="link" onclick="goCustomer('${esc(c.id)}')">${activeCols.map((d) => cellMap[d.key](c)).join('')}</tr>`).join('');

  const colPanelHtml = S.colPanel ? `<div class="col-panel">
    <div class="col-panel-h"><b>显示列 / 排序</b><span>勾选显示字段；点 ↑ 升序 / ↓ 降序排序（再点一次取消）。提示：拖拽表头右侧竖线可拉长 / 缩短列宽，双击竖线恢复该列默认宽度；列宽与列设置保存在本机。</span>${curSort.key ? `<button class="btn sm" onclick="clearCustSort()">清除排序</button>` : ''}<button class="btn sm" onclick="resetCustColWidths()">恢复默认列宽</button><button class="btn sm" onclick="resetCustCols()">恢复默认列</button></div>
    <div class="col-chks">${CUST_COL_DEFS.map((d) => {
      const active = curSort.key === d.key;
      const sb = d.sortable ? `<span class="col-sort-btns"><button class="col-sort-btn ${active && curSort.dir === 'asc' ? 'on' : ''}" onclick="setCustSort('${d.key}','asc')" title="按${esc(d.label)}升序">↑</button><button class="col-sort-btn ${active && curSort.dir === 'desc' ? 'on' : ''}" onclick="setCustSort('${d.key}','desc')" title="按${esc(d.label)}降序">↓</button></span>` : '';
      return `<div class="col-chk-wrap"><label class="col-chk ${d.fixed ? 'disabled' : ''}"><input type="checkbox" ${colOn[d.key] ? 'checked' : ''} ${d.fixed ? 'disabled' : ''} onchange="toggleCustCol('${d.key}', this.checked)"><span>${esc(d.label)}${d.fixed ? '（固定）' : ''}</span></label>${sb}</div>`;
    }).join('')}</div>
  </div>` : '';

  const tableHtml = rows.length ? `<div class="tbl-wrap cust-tbl-wrap"><table class="tbl cust-table" style="width:${tableWidth}px">
    ${colgroupHtml}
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

  ${filterBarHtml('cust', `<span>筛选出 <b class="num" style="color:var(--ink)">${total}</b> 条</span><button class="btn sm" onclick="toggleCustColPanel()">⚙ 列设置${S.colPanel ? ' ▴' : ' ▾'}</button>`)}
  ${colPanelHtml}

  <div class="card" style="padding:8px 18px 10px">${tableHtml}</div>`;
}

/* ---------------- 客户信息 CSV 导入 / 导出（以客户ID为准） ---------------- */
function openImportModal() { IMPORT = { open: true, msg: '', busy: false }; const m = $('#modalRoot'); if (m) m.innerHTML = importModalHtml(); }
function closeImportModal() { IMPORT.open = false; const m = $('#modalRoot'); if (m) m.innerHTML = ''; render(); }
async function openImportFromMap() {
  openImportModal();
  if (location.hash === '#/customers') await render(); else location.hash = '#/customers';
}
function importModalHtml() {
  return `<div class="modal-mask" onclick="if(event.target===this) closeImportModal()">
    <div class="modal" style="width:600px">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <span class="badge indigo">表格导入</span>
        <span style="font-size:11.5px;color:var(--ink3)">支持 Excel（.xlsx / .xlsm）、CSV / TSV，兼容 WPS 导出的 .xls XML/HTML 表格 · 以客户ID为准匹配</span>
      </div>
      <h3>批量导入客户信息</h3>
      <p>一次可更新 <b>客户名称、客户等级、实施状态、实施负责人、地区、详细地址</b>：以<b>客户ID</b>为唯一匹配依据，留空的单元格保持原值，表格里没列出的客户不受影响。</p>
      <div class="modal-kv">
        <div class="kv"><span>识别列名</span><b>客户ID / 客户名称 / 客户等级 / 实施状态 / 实施负责人 / 地区 / 详细地址</b></div>
        <div class="kv"><span>客户等级</span><b>S · A · B · C · K · D（填「未赋级」或「无」可清空）</b></div>
        <div class="kv"><span>实施状态</span><b>实施中 · 已验收（「验收」「已上线」自动归为已验收）</b></div>
        <div class="kv"><span>实施负责人</span><b>直接填姓名（兼容列名「负责人」「顾问」）；留空保持原值，填「无」或「-」可清空</b></div>
        <div class="kv"><span>地区</span><b>如「深圳宝安」「深圳福田」（兼容列名「客户地区」「所在地区」）；用于客户列表检索、同地区培训排期与地图兜底定位，留空保持原值，填「无」或「-」可清空</b></div>
        <div class="kv"><span>详细地址</span><b>如「广东省深圳市宝安区新安街道兴东社区 68 号」（兼容列名「客户地址」「公司地址」「办公地址」「地址」）；用于<b>客户地图</b>定位，留空保持原值，填「无」或「-」可清空；地址变化后地图会自动重新定位</b></div>
        <div class="kv"><span>匹配规则</span><b>只认客户ID，ID 不存在则计入「未匹配」，不会按名称猜测</b></div>
      </div>
      <div class="dropzone" style="margin-top:12px">
        <b>选择表格文件（Excel / CSV）</b>
        推荐流程：先下载模板或点「导出 CSV」→ 在 Excel / WPS 里修改 → 直接上传 .xlsx / .xlsm / .csv / .tsv（中文 CSV 的 UTF-8 / GBK 编码均可自动识别）
        <div class="dz-btn" style="display:flex;justify-content:center;gap:6px;margin-top:10px;flex-wrap:wrap">
          <button type="button" class="btn sm primary" onclick="pickImportFile()">选择表格文件</button>
          <input id="importFileInput" class="file-pick-input" type="file" accept=".xlsx,.xlsm,.xls,.csv,.tsv,.txt,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv" onchange="importCustomerFile(this)">
          <button class="btn sm" onclick="downloadImportTemplateXlsx()">下载 Excel 模板</button>
          <button class="btn sm" onclick="downloadImportTemplate()">下载 CSV 模板</button>
        </div>
      </div>
      ${IMPORT.msg ? `<div class="note" style="margin-top:10px;color:${IMPORT.busy ? 'var(--ink3)' : '#0A7F7C'};white-space:pre-wrap">${esc(IMPORT.msg)}</div>` : ''}
      <div class="modal-actions"><button class="btn primary" onclick="closeImportModal()">完成</button></div>
    </div>
  </div>`;
}

function parseCSV(text) {
  text = String(text || '').replace(/^\uFEFF/, '');
  const firstLine = (text.split(/\r?\n/, 1)[0] || '');
  let delim = ',';
  if (firstLine.indexOf('\t') >= 0) delim = '\t';
  else if (firstLine.indexOf(',') < 0 && firstLine.indexOf('，') >= 0) delim = '，';
  const rows = [];
  let row = [], cur = '', inQ = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQ) {
      if (ch === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else inQ = false; }
      else cur += ch;
    } else if (ch === '"' && cur === '') {
      inQ = true;
    } else if (ch === delim) {
      row.push(cur.trim()); cur = '';
    } else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cur.trim()); cur = '';
      if (row.some((c) => c !== '')) rows.push(row);
      row = [];
    } else {
      cur += ch;
    }
  }
  if (cur !== '' || row.length) {
    row.push(cur.trim());
    if (row.some((c) => c !== '')) rows.push(row);
  }
  return rows;
}

async function decodeCsvFile(file) {
  const buf = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buf);
  } catch (e) {
    // Excel 在中文 Windows 上默认另存为 GBK/GB18030，UTF-8 解码失败时自动回退
    for (const enc of ['gb18030', 'gbk', 'big5']) {
      try { return new TextDecoder(enc).decode(buf); } catch (e2) { /* try next */ }
    }
    return new TextDecoder('utf-8').decode(buf);
  }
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

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => { const s = String(fr.result || ''); resolve(s.slice(s.indexOf(',') + 1)); };
    fr.onerror = () => reject(new Error('读取文件失败'));
    fr.readAsDataURL(file);
  });
}
async function readTableRows(file) {
  const name = String(file.name || '').toLowerCase();
  if (/\.(xlsx|xlsm|xls)$/.test(name)) {
    if (file.size > 5 * 1024 * 1024) throw new Error('文件超过 5MB，请精简后再导入');
    IMPORT.msg = '正在解析 Excel 表格…'; IMPORT.busy = true; refreshImportModal();
    const b64 = await fileToBase64(file);
    const parsed = await api('/api/customers/parse-table', { method: 'POST', body: { filename: file.name, data_base64: b64 } });
    IMPORT.busy = false;
    return parsed.rows || [];
  }
  const text = await decodeCsvFile(file);
  return parseCSV(text);
}
function pickImportFile() {
  const el = document.getElementById('importFileInput');
  if (!el) { toast('未找到文件选择控件，请重新打开导入窗口', 'err'); return; }
  el.value = '';
  el.click();
}
async function importCustomerFile(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  input.value = '';
  let rows = [];
  try { rows = await readTableRows(file); } catch (e) { IMPORT.busy = false; IMPORT.msg = '读取或解析表格失败：' + e.message; refreshImportModal(); return; }
  if (rows.length < 2) { IMPORT.msg = '文件是空的（至少需要一行表头 + 一行数据）'; refreshImportModal(); return; }
  const header = rows[0];
  const ci = findImportCol(header, ['客户ID', '客户id', '客户编号', '企业ID', 'ID'], ['客户ID', '客户id', '企业ID', '客户编号']);
  if (ci < 0) { IMPORT.msg = '没有找到「客户ID」列：请用「导出 CSV」或模板作为表头（至少包含 客户ID 列）'; refreshImportModal(); return; }
  const ni = findImportCol(header, ['客户名称', '公司名称', '客户全称', '名称'], ['客户名称', '公司名称']);
  const gi = findImportCol(header, ['客户等级', '等级', '客户级别'], ['等级']);
  const si = findImportCol(header, ['实施状态', '状态'], ['实施状态']);
  const oi = findImportCol(header, ['实施负责人', '负责人', '顾问'], ['实施负责人', '负责人']);
  const ri = findImportCol(header, ['地区', '客户地区', '所在地区', '所属地区', '城市地区'], ['地区']);
  const ai = findImportCol(header, ['详细地址', '客户地址', '公司地址', '办公地址', '联系地址', '地址'], ['详细地址', '客户地址', '公司地址', '办公地址', '联系地址', '地址']);
  if (ni < 0 && gi < 0 && si < 0 && oi < 0 && ri < 0 && ai < 0) {
    IMPORT.msg = '只有客户ID列，没有可更新的列（客户名称 / 客户等级 / 实施状态 / 实施负责人 / 地区 / 详细地址）'; refreshImportModal(); return;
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
    if (ri >= 0) item.region = String(r[ri] || '').trim();
    if (ai >= 0) item.address = String(r[ai] || '').trim();
    if (!item.id && !item.name && !item.grade && !item.stage && !item.owner && !item.region && !item.address) continue;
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
    S.mapData = null;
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
  const sample = (S.customers || []).slice(0, 5).map((c) => [q(c.id), q(c.name || ''), q(c.grade || ''), q(c.stage || '实施中'), q(c.owner || ''), q(c.region || ''), q(c.address || '')].join(',')).join('\n');
  const csv = '\uFEFF客户ID,客户名称,客户等级,实施状态,实施负责人,地区,详细地址\n' + (sample || '10023881,示例客户,S,实施中,张三,深圳宝安,广东省深圳市宝安区新安街道兴东社区 68 号') + '\n';
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = '客户信息导入模板.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function downloadImportTemplateXlsx() {
  const a = document.createElement('a');
  a.href = '/api/customers/import-template.xlsx';
  a.download = '';
  document.body.appendChild(a); a.click(); a.remove();
  toast('正在生成 Excel 导入模板…', 'ok');
}

/* ================================================================
   六之二、客户地图看板
================================================================ */
function mapGradeColor(g) {
  return { S: '#E5484D', A: '#F59E0B', B: '#4C6FFF', C: '#0E9F8E', K: '#7A5AF8', D: '#64748B' }[g] || '#94A3B8';
}
function mapLevelName(level) {
  return { amap: '高德精准定位', district: '区县级近似', city: '市级近似', province: '省级近似' }[level] || '未定位';
}
async function loadMapData() {
  const seq = (S._mapSeq = (S._mapSeq || 0) + 1);
  const qs = filterQuery(S.mapFilter).toString();
  const r = await api('/api/map/customers' + (qs ? '?' + qs : ''));
  if (seq !== S._mapSeq) return;
  S.mapData = r;
}

function saveMapView() {
  if (!S.mapInstance) return;
  try {
    const c = S.mapInstance.getCenter();
    S.mapView = { lat: c.lat, lng: c.lng, zoom: S.mapInstance.getZoom() };
  } catch (e) { /* ignore */ }
}
function destroyMapView() {
  saveMapView();
  if (S.mapInstance) {
    try { S.mapInstance.remove(); } catch (e) { /* ignore */ }
  }
  S.mapInstance = null;
}
function refreshMapView() {
  if (S.route.name !== 'map') return;
  saveMapView();
  const v = $('#view');
  if (!v) return;
  v.innerHTML = vMap();
  initMapView();
  restoreMapSearch();
}
function restoreMapSearch() {
  if (!S._focusMapSearch) return;
  S._focusMapSearch = false;
  const el = $('#mapSearch');
  if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* ignore */ } }
}
function mapHashId(id) {
  let h = 2166136261;
  const str = String(id || '');
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}
function mapJitteredLatLng(p) {
  const h = mapHashId(p.id);
  const ang = (h % 6283) / 1000;
  const radius = p.level === 'amap' ? 0.00016 : (p.level === 'district' ? 0.007 : (p.level === 'city' ? 0.035 : 0.06));
  const k = 0.35 + ((Math.floor(h / 97) % 100) / 100) * 0.65;
  const lat = Number(p.lat) + Math.sin(ang) * radius * k;
  const lng = Number(p.lng) + Math.cos(ang) * radius * k * 1.15;
  return [lat, lng];
}
function mapFitPoints(points) {
  const map = S.mapInstance;
  if (!map) return;
  const pts = points || ((S.mapData && S.mapData.points) || []);
  const mappts = pts.filter((p) => p && p.lat != null && p.lng != null);
  if (!mappts.length) {
    map.setView([35.86, 104.19], 4);
    return;
  }
  if (mappts.length === 1) {
    map.setView(mapJitteredLatLng(mappts[0]), 13);
    return;
  }
  const bounds = L.latLngBounds(mappts.map(mapJitteredLatLng));
  map.fitBounds(bounds, { padding: [42, 42], maxZoom: 12 });
}
function resetMapView() {
  mapFitPoints(null);
}
function focusMapArea(area) {
  const map = S.mapInstance;
  if (!map || !S.mapData) return;
  const pts = (S.mapData.points || []).filter((p) => p.area === area);
  if (!pts.length) return;
  if (pts.length === 1) {
    map.setView(mapJitteredLatLng(pts[0]), 14);
  } else {
    map.fitBounds(L.latLngBounds(pts.map(mapJitteredLatLng)), { padding: [54, 54], maxZoom: 14 });
  }
}
function mapPopupHtml(p) {
  const levelText = mapLevelName(p.level);
  const approx = p.level !== 'amap';
  return `<div class="map-pop">
    <div class="map-pop-t"><b>${esc(p.name || p.id)}</b>${p.grade ? `<span class="map-grade" style="background:${mapGradeColor(p.grade)}">${esc(p.grade)}</span>` : ''}</div>
    <div class="map-pop-sub">${esc(p.id)}${p.owner ? ' · 负责人 ' + esc(p.owner) : ' · 未分配负责人'}${p.stage ? ' · ' + esc(p.stage) : ''}</div>
    <div class="map-pop-row"><span>详细地址</span>${esc(p.address || p.region || '—')}</div>
    <div class="map-pop-row"><span>定位精度</span><b class="${approx ? 'approx' : 'exact'}">${esc(levelText)}${p.label && p.label !== (p.address || p.region) ? ' · ' + esc(p.label) : ''}</b></div>
    <div style="margin-top:9px"><button class="btn sm primary" onclick="goCustomer(${jsArg(p.id)})">查看客户 360 →</button></div>
  </div>`;
}
function initMapView() {
  const el = $('#customerMap');
  if (!el) return;
  if (S.mapInstance) {
    try { S.mapInstance.remove(); } catch (e) { /* ignore */ }
    S.mapInstance = null;
  }
  if (!window.L) {
    el.innerHTML = '<div class="map-no-lib">地图组件未加载：请确认 app/static/vendor/leaflet 资源完整后重启应用。</div>';
    return;
  }
  const d = S.mapData || { points: [] };
  const points = d.points || [];
  const saved = S.mapView;
  const map = L.map(el, { zoomControl: true, attributionControl: true, minZoom: 3, maxZoom: 18 });
  map.attributionControl.setPrefix(false);
  map.setView(saved && typeof saved.lat === 'number' ? [saved.lat, saved.lng] : [35.86, 104.19], saved && saved.zoom ? saved.zoom : 4);

  const tiles = L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}', {
    subdomains: ['1', '2', '3', '4'], minZoom: 3, maxZoom: 18, attribution: '© 高德地图',
  });
  let tileErrs = 0;
  tiles.on('tileerror', () => {
    tileErrs += 1;
    const warn = $('#mapTileWarn');
    if (warn && tileErrs >= 3) warn.style.display = 'block';
  });
  tiles.addTo(map);

  const canCluster = typeof L.markerClusterGroup === 'function';
  const clusterOpts = {
    showCoverageOnHover: false,
    maxClusterRadius: 46,
    disableClusteringAtZoom: 17,
    spiderfyOnMaxZoom: true,
    iconCreateFunction(cluster) {
      const n = cluster.getChildCount();
      const size = n < 10 ? 34 : (n < 50 ? 40 : (n < 200 ? 46 : 54));
      return L.divIcon({
        html: `<div class="map-cluster-inner"><b>${n}</b><span>家</span></div>`,
        className: 'map-cluster-icon', iconSize: [size, size],
      });
    },
  };
  const group = canCluster ? L.markerClusterGroup(clusterOpts) : L.layerGroup();
  const markers = {};
  points.forEach((p) => {
    const ll = mapJitteredLatLng(p);
    const color = mapGradeColor(p.grade);
    const approx = p.level !== 'amap';
    const size = approx ? 16 : 20;
    const icon = L.divIcon({
      className: 'map-pin-icon',
      html: `<div class="map-pin ${approx ? 'approx' : 'exact'}" style="--pin:${color}"></div>`,
      iconSize: [size, size], iconAnchor: [size / 2, size / 2], popupAnchor: [0, -size / 2],
    });
    const m = L.marker(ll, { icon, title: p.name || p.id });
    m.bindPopup(mapPopupHtml(p), { maxWidth: 320, minWidth: 220 });
    markers[String(p.id)] = m;
    group.addLayer(m);
  });
  group.addTo(map);
  S.mapMarkers = markers;
  S.mapInstance = map;
  map.on('moveend zoomend', saveMapView);
  if (S.mapFitPending) {
    S.mapFitPending = false;
    mapFitPoints(points);
  }
  setTimeout(() => { try { map.invalidateSize(); } catch (e) { /* ignore */ } }, 80);
}

function vMap() {
  const d = S.mapData || { total: 0, located: 0, exact: 0, approx: 0, unlocated: 0, no_source: 0, unresolved: 0, pending_exact: 0, has_key: false, points: [], areas: [], area_count: 0, unlocated_items: [], owners: [], regions: [] };
  const total = d.total || 0;
  const pct = total ? Math.round((d.located || 0) * 100 / total) : 0;
  const head = `
  <div class="page-head">
    <div>
      <div class="eyebrow">客户地图</div>
      <h1>客户地图看板</h1>
      <p class="sub">按详细客户地址展示客户地理分布：导入详细地址后自动定位到区县 / 城市（无需 Key）；配置高德 Web 服务 Key 后可精准解析到街道门牌。未填详细地址的客户自动退回「地区」近似定位。</p>
    </div>
    <div class="head-actions">
      <button class="btn" onclick="openImportFromMap()">⇪ 导入客户地址</button>
      ${d.has_key
        ? `<button class="btn soft" onclick="startMapGeocode(false)" ${d.pending_exact ? '' : 'disabled title="所有已填地址的客户都已精准解析"'}>✦ 精准解析地址${d.pending_exact ? '（' + d.pending_exact + '）' : ''}</button>`
        : `<a class="btn soft" href="#/settings">🗺 配置高德 Key（精准定位）</a>`}
    </div>
  </div>`;
  const fmeta = `<span>筛选出 <b class="num" style="color:var(--ink)">${total}</b> 家 · 已定位 ${d.located || 0} 家</span>`;
  const kpis = `<div class="kpis map-kpis">
    ${kpiCard('筛选客户数', ICO.users, '#EEF1FF', '#3B5BDB', total, '家', `<span class="muted">${filterActive(S.mapFilter) ? '当前筛选范围' : '全部客户'}</span>`)}
    ${kpiCard('已在地图定位', '<path d="M12 21s7-5.1 7-11a7 7 0 1 0-14 0c0 5.9 7 11 7 11z"/><circle cx="12" cy="10" r="2.6"/>', '#E6F7F5', '#0E9F8E', d.located || 0, '家', `<span class="muted">定位覆盖率 ${pct}%</span>`)}
    ${kpiCard('高德精准定位', ICO.check, '#F2EEFF', '#5B34D8', d.exact || 0, '家', `<span class="muted">${d.has_key ? '高德 Key 已配置' : '尚未配置高德 Key'}</span>`)}
    ${kpiCard('未定位客户', ICO.alert, '#FFF3E0', '#B45309', d.unlocated || 0, '家', `<span class="muted">缺地址 ${d.no_source || 0} · 地址未识别 ${d.unresolved || 0}</span>`)}
  </div>`;

  const maxArea = Math.max(1, ...(d.areas || []).map((a) => a.n || 0));
  const topAreas = (d.areas || []).slice(0, 8);
  const areasHtml = topAreas.length ? topAreas.map((a, i) => `<button type="button" class="map-area-row" onclick="focusMapArea(${jsArg(a.area)})" title="点击在地图上定位该区域">
      <span class="map-area-rank">${i + 1}</span>
      <span class="map-area-main"><b>${esc(a.city || a.area)}${a.district ? ' · ' + esc(a.district) : ''}</b><span>${a.n} 家${a.amap ? ' · 精准 ' + a.amap : ''}</span></span>
      <span class="map-area-bar"><i style="width:${Math.max(8, Math.round(a.n * 100 / maxArea))}%"></i></span>
    </button>`).join('') : emptyBox('🗺️', '还没有可定位的客户', '导入客户的详细地址或地区后，这里会按区域统计并在地图上显示分布。', '<button class="btn primary sm" onclick="openImportFromMap()">去导入客户地址 →</button>');

  const unlocTop = (d.unlocated_items || []).slice(0, 5);
  const unlocHtml = unlocTop.length ? unlocTop.map((it) => `<div class="map-unloc-row">
      <div class="map-unloc-main"><b>${esc(it.name || it.id)}</b><span>${esc(it.grade ? it.grade + ' 级 · ' : '')}${esc(it.owner || '未分配负责人')} · ${esc(it.reason)}</span></div>
      <button class="link-btn" onclick="goCustomer(${jsArg(it.id)})">查看 →</button>
    </div>`).join('') : (total ? '<div class="muted" style="font-size:12px">当前筛选范围内所有客户均已在地图定位。</div>' : '');

  const keyNote = d.has_key
    ? `<div class="note map-geo-note ok">✓ 已配置高德 Web 服务 Key（${esc(d.key_masked || '已保存')}）。${d.pending_exact ? `还有 <b>${d.pending_exact}</b> 家客户尚未精准定位（近似定位或地址未识别），可点右上角「精准解析地址」升级到街道 / 门牌级。` : '所有有地址的客户均已完成高德精准解析；地址变更后会自动失效并需重新解析。'}</div>`
    : `<div class="note map-geo-note">当前按详细地址 / 地区匹配到<b>区县或城市中心</b>近似展示分布（未填详细地址的客户用「地区」近似）。配置高德 Web 服务 Key 后可精确到街道门牌：<a class="link-btn" href="#/settings">去配置高德 Key →</a></div>`;

  const mapHtml = `<div class="card c8 map-card">
    <div class="card-h"><h3>客户地址分布地图</h3><span class="cap">${d.located || 0} 家已定位 · 底图 © 高德地图 · 点标记看客户</span></div>
    <div class="map-wrap">
      <div id="customerMap" class="customer-map" aria-label="客户地址分布地图"></div>
      <div class="map-legend">
        <span><i style="background:#E5484D"></i>S</span><span><i style="background:#F59E0B"></i>A</span><span><i style="background:#4C6FFF"></i>B</span><span><i style="background:#0E9F8E"></i>C</span><span><i style="background:#7A5AF8"></i>K</span><span><i style="background:#64748B"></i>D</span><span><i style="background:#94A3B8"></i>未赋级</span>
        <em><i class="ring exact"></i>精准</em><em><i class="ring approx"></i>近似</em>
      </div>
      <div class="map-tools"><button type="button" class="btn sm" onclick="resetMapView()" title="缩放回当前筛选客户的全部分布范围">⤢ 适应全部</button></div>
      <div id="mapTileWarn" class="map-tile-warn" style="display:none">地图底图加载失败，请检查网络连接；客户标记与区域统计仍可查看。</div>
      ${!d.located ? `<div class="map-empty-overlay">当前筛选下没有可定位的客户：请先为客户填写「详细地址」或「地区」。</div>` : ''}
    </div>
  </div>`;

  const sideHtml = `<div class="c4 map-side">
    <div class="card">
      <div class="card-h"><h3>区域分布 TOP ${topAreas.length || ''}</h3><span class="cap">${d.area_count || 0} 个区域 · 点击定位</span></div>
      <div class="map-area-list">${areasHtml}</div>
      ${(d.area_count || 0) > topAreas.length ? `<div class="map-more-note">共 ${d.area_count} 个区域，地图已展示全部客户标记；上方仅列出客户数最多的 ${topAreas.length} 个。</div>` : ''}
    </div>
    <div class="card">
      <div class="card-h"><h3>地址完整度与定位方式</h3><span class="cap">已定位 ${d.located || 0} / ${total} 家</span></div>
      <div class="map-cov">
        <div class="map-cov-row"><span><i class="sw exact"></i>高德精准定位</span><b>${d.exact || 0}</b></div>
        <div class="map-cov-row"><span><i class="sw approx"></i>区县 / 城市近似</span><b>${d.approx || 0}</b></div>
        <div class="map-cov-row"><span><i class="sw none"></i>未定位（缺地址 ${d.no_source || 0} / 未识别 ${d.unresolved || 0}）</span><b>${d.unlocated || 0}</b></div>
      </div>
      ${keyNote}
      ${d.has_key && (d.pending_exact > 0) ? `<div style="margin-top:10px"><button class="btn primary sm" onclick="startMapGeocode(false)">✦ 精准解析 ${d.pending_exact} 家地址</button></div>` : ''}
      ${d.has_key && !d.pending_exact && total ? `<div style="margin-top:10px"><button class="btn sm" onclick="startMapGeocode(true)" title="忽略已有缓存，重新调用高德接口解析全部有地址的客户">↻ 全部重新精准解析</button></div>` : ''}
      <div class="divider" style="margin:12px 0"></div>
      <div class="card-h" style="margin-bottom:8px"><h3 style="font-size:13px">未定位客户</h3><span class="cap">${d.unlocated || 0} 家${(d.unlocated || 0) > unlocTop.length ? ' · 仅显示前 ' + unlocTop.length : ''}</span></div>
      ${unlocHtml}
    </div>
  </div>`;

  return head + filterBarHtml('map', fmeta) + kpis + `<div class="grid g12">${mapHtml}${sideHtml}</div>`;
}

async function startMapGeocode(force) {
  try {
    const r = await api('/api/map/geocode', { method: 'POST', body: force ? { force: true } : {} });
    if (r.noop) { toast(r.message || '没有需要精准解析的客户地址', 'ok'); return; }
    if (r.running) toast('已有地址解析任务在进行中，继续显示进度');
    else toast(`开始精准解析 ${r.total || 0} 家客户地址（高德 Web 服务）`, 'ok');
    startPolling(r.job_id, 'geocode');
  } catch (e) { toast(e.message, 'err'); }
}

/* ================================================================
   七、客户 360
================================================================ */
async function loadMessages(seq, focusId) {
  const id = S.detailId;
  const qs = new URLSearchParams();
  qs.set('limit', '200');
  qs.set('offset', '0');
  if (S.msgConv) qs.set('conv', S.msgConv);
  if (focusId) qs.set('focus', String(focusId));
  try {
    const r = await api('/api/customers/' + encodeURIComponent(id) + '/messages?' + qs.toString());
    if (S.detailId !== id) return;
    r.next_offset = (r.offset || 0) + (r.items || []).length;
    S.detailMsgs = r;
  } catch (e) {
    if (focusId) {
      // 原话消息可能已被清理/重新同步，退回最新聊天记录并提示
      S.focusMsgId = null;
      S.detailMsgs = null;
      toast('未找到对应的原话消息，已显示最新聊天记录', '');
      return loadMessages(seq);
    }
    S.detailMsgs = { total: 0, items: [], error: e.message };
  }
  if (S.route.name === 'customer' && S.detailTab === '会话纪要') {
    const v = $('#view'); if (v) v.innerHTML = vCustomer360();
    syncChatBackTop();
    if (focusId) scrollToFocusMsg(focusId);
  }
}

function scrollToFocusMsg(mid) {
  const target = mid || S.focusMsgId;
  if (!target) return;
  setTimeout(() => {
    const el = document.getElementById('msg-' + target) || document.querySelector('.msg.msg-focus');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, 80);
}
function syncChatBackTop() {
  const btn = document.getElementById('chatBackTop');
  if (btn) btn.classList.toggle('show', window.scrollY > 240);
}
function scrollChatTop() {
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function setDetailTab(tab) {
  S.detailTab = tab;
  if (tab === '会话纪要' && S.detailMsgs && S.detailMsgs.error) S.detailMsgs = null;
  if (tab !== '会话纪要') { /* keep cached msgs */ }
  render();
}
function refreshMessages() { S.focusMsgId = null; S.detailMsgs = null; render(); }
function setMsgConv(cid) { S.msgConv = cid; S.focusMsgId = null; S.detailMsgs = null; render(); }
async function loadMoreMsgs() {
  const id = S.detailId, cur = S.detailMsgs;
  if (!id || !cur || cur.loadingMore || !(cur.items || []).length) return;
  cur.loadingMore = true;
  try {
    const qs = new URLSearchParams();
    qs.set('limit', '300');
    qs.set('offset', String(cur.next_offset != null ? cur.next_offset : cur.items.length));
    if (S.msgConv) qs.set('conv', S.msgConv);
    const r = await api('/api/customers/' + encodeURIComponent(id) + '/messages?' + qs.toString());
    if (S.detailId !== id) return;
    S.detailMsgs = { total: r.total, items: (r.items || []).concat(cur.items || []), loadingMore: false,
      has_more: r.has_more, offset: r.offset || 0,
      next_offset: (r.offset || 0) + (r.items || []).length, focus_id: r.focus_id || null };
  } catch (e) {
    cur.loadingMore = false;
    toast('加载更早消息失败：' + e.message, 'err');
  }
  if (S.route.name === 'customer' && S.detailTab === '会话纪要') {
    const v = $('#view'); if (v) v.innerHTML = vCustomer360();
    syncChatBackTop();
  }
}

async function patchCustomer(k, v) {
  try {
    const r = await api('/api/customers/' + encodeURIComponent(S.detailId), { method: 'PATCH', body: { [k]: v } });
    if (S.detail) S.detail.customer = Object.assign(S.detail.customer, r);
    S.customers = null; S.dash = null; S.mapData = null;
    toast(({ grade: '客户等级', stage: '实施状态', owner: '实施负责人', region: '地区', address: '详细地址' }[k] || '客户信息') + '已更新', 'ok');
    render();
  } catch (e) { toast(e.message, 'err'); }
}

async function syncCustomer() {
  try {
    toast('正在同步该客户的群消息…');
    const r = await api('/api/customers/' + encodeURIComponent(S.detailId) + '/sync', { method: 'POST', body: { days: 14 } });
    if (r.failed) toast(`已同步 ${r.groups} 个群，写入 ${r.saved} 条消息；${r.failed} 个群失败：${(r.errors || []).join('；')}`, 'err');
    else toast(`已同步 ${r.groups} 个群，写入 ${r.saved} 条消息`, 'ok');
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
    toast(`已识别 ${r.kp.length} 位关键人（含角色 ${r.kp.filter((p) => p.role && p.role !== '成员').length} 位，客户侧成员 ${r.member_count} 人）`, 'ok');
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
    S.reqData = null;
    toast('需求状态已更新为「' + status + '」', 'ok');
    await render(true);
  } catch (e) { toast(e.message, 'err'); }
}

function copyReq(id) {
  let r = null;
  if (S.detail) r = (S.detail.requirements || []).find((x) => x.id === id);
  if (!r && S.reqData) r = (S.reqData.items || []).find((x) => x.id === id);
  if (!r) return;
  let t = '';
  if (r.kind === 'optimization') {
    const desc = r.feedback_desc || `${r.detail || ''}`;
    t = `【产品功能需求】${r.title}\n客服提单：${r.submit_status || '待提需求'}${r.submit_evidence ? `（客服回复：${r.submit_evidence}${r.submit_sender ? ' —— ' + r.submit_sender : ''}）` : ''}\n模块-落地页：${r.module_page || '全局-全局'}\n反馈描述：${desc}\n反馈角色：${r.feedback_role || '其他'}\n已支持的竞品：${r.competitor || '无'}\n反馈平台：${r.platform || ''}\n区域：${r.region || '全球（无区域特性）'}\n快速需求类型：${r.quick_type || ''}\n原话：${r.quote || ''}（${r.quote_sender || ''} ${r.quote_time ? fmtTime(r.quote_time) : ''}）`;
  } else {
    t = `【实施需求】${r.title}\n${r.detail || ''}\n原话：${r.quote || ''}（${r.quote_sender || ''} ${r.quote_time ? fmtTime(r.quote_time) : ''}）`;
  }
  copyText(t);
}

/* ---------------- 飞书需求单预填（产品功能需求） ---------------- */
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
      ${d.requirement.quote ? `<blockquote class="quote" style="margin:10px 0 0">“${esc(d.requirement.quote)}”${d.requirement.quote_sender ? ' —— ' + esc(d.requirement.quote_sender) : ''}${d.requirement.evidence_message_id && d.customer.id ? ` <button class="link-btn" onclick="closeFeishuModal();jumpToEvidence('${esc(d.customer.id)}', ${Number(d.requirement.evidence_message_id)})">查看原话 →</button>` : ''}</blockquote>` : ''}
      <div class="note" style="margin:10px 0 12px;line-height:1.7">已按飞书需求收集表字段自动生成预填内容，可直接修改。点「打开飞书需求单」会带上预填值，核对后点提交即可；<b>售前客户编号、反馈附件</b>不支持预填，<b>模块-落地页</b>已按需求内容匹配（未命中默认「全局-全局」），可在弹窗里改选。</div>
      <div class="form-grid">
        <div class="field"><label>企业ID${tag('企业ID')}</label><input class="inp" id="fs-company" value="${esc(v['企业ID'] || '')}" placeholder="如 100048" oninput="feishuSet('企业ID', this.value)">${hint('企业ID')}</div>
        <div class="field"><label>模块-落地页${tag('模块-落地页')}</label><input class="inp" id="fs-page" list="fs-page-list" value="${esc(v['模块-落地页'] || '')}" placeholder="如 财务-利润报表" oninput="feishuSet('模块-落地页', this.value)"><datalist id="fs-page-list">${pageOpts}</datalist>${hint('模块-落地页')}</div>
        <div class="field"><label>反馈角色${tag('反馈角色')}</label><select class="inp" id="fs-role" onchange="feishuSet('反馈角色', this.value)">${feishuSelectHtml('反馈角色', '请选择')}</select>${hint('反馈角色')}</div>
        <div class="field"><label>已支持的竞品${tag('已支持的竞品')}</label><select class="inp" id="fs-comp" onchange="feishuSet('已支持的竞品', this.value)">${feishuSelectHtml('已支持的竞品', '请选择')}</select>${hint('已支持的竞品')}</div>
        <div class="field"><label>反馈平台${tag('反馈平台')}</label><select class="inp" id="fs-platform" onchange="feishuSet('反馈平台', this.value)">${feishuSelectHtml('反馈平台', '请选择（未识别，需手选）')}</select>${hint('反馈平台')}</div>
        <div class="field"><label>区域${tag('区域')}</label><select class="inp" id="fs-region" onchange="feishuSet('区域', this.value)">${feishuSelectHtml('区域', '请选择')}</select>${hint('区域')}</div>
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
  const nativeOpen = !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.openExternal);
  let opened = false;
  if (nativeOpen) {
    window.webkit.messageHandlers.openExternal.postMessage(url);
    opened = true;
  } else {
    const w = window.open(url, '_blank');
    opened = !!w;
  }
  if (!opened) { toast('浏览器拦截了新窗口，请允许弹窗后重试', 'err'); return; }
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
    ? `<div style="font-size:11.5px;color:var(--ink3);margin-bottom:4px"><span class="link-btn" onclick="event.stopPropagation();goCustomer('${esc(r.customer_id)}')">${esc(r.customer_name)} · 查看客户详情 →</span>${r.grade ? ' · ' + esc(r.grade) + ' 级' : ''}${r.owner ? ' · 负责人 ' + esc(r.owner) : ''}${r.customer_region ? ` · <span class="chip" style="height:18px;font-size:10.5px;padding:0 5px" title="客户地区">📍 ${esc(r.customer_region)}</span>` : ''}</div>` : '';
  const featMeta = kind === 'optimization' ? `<div class="feat-meta">
      <span><b>模块-落地页</b>${esc(r.module_page || '全局-全局')}</span>
      <span><b>反馈角色</b>${esc(r.feedback_role || '其他')}</span>
      <span><b>反馈平台</b>${esc(r.platform || '—')}</span>
      <span><b>区域</b>${esc(r.region || '全球（无区域特性）')}</span>
      <span><b>已支持的竞品</b>${esc(r.competitor || '无')}</span>
      ${r.quick_type ? `<span><b>快速需求类型</b>${esc(r.quick_type)}</span>` : ''}
    </div>` : '';
  return `<div class="kcard ${kind === 'optimization' ? 'comp-card' : ''}">
    ${custLine}
    <div class="k-top">${priChip(r.priority)}${catChip(kind, r.category)}${reqSubmitBadge(r)}${reqStatusBadge(r.status)}
      <span style="margin-left:auto;font-size:11px;color:var(--ink3);white-space:nowrap">置信度 ${Math.round((r.confidence || 0) * 100)}%</span></div>
    <h4>${esc(r.title)}</h4>
    ${featMeta}
    ${r.detail ? `<div class="k-detail">${esc(r.detail)}</div>` : ''}
    ${kind === 'optimization' && r.feedback_desc ? `<div class="k-feedback"><b>反馈描述：</b>${esc(r.feedback_desc)}</div>` : ''}
    ${r.quote ? `<blockquote class="quote">“${esc(r.quote)}”</blockquote>` : ''}
    ${reqSubmitEvidenceHtml(r)}
    <div class="k-meta">
      <span style="min-width:0;overflow:hidden;text-overflow:ellipsis" title="需求产生时间（优先取原话发生时间）">${esc(r.quote_sender || '—')} · 产生于 ${fmtTime(r.quote_time || r.created_at)}</span>
      <span class="chips" style="flex:none">
        <select class="inp sm" style="width:auto;height:26px" onchange="setReqStatus(${r.id}, this.value)">${REQ_STATUSES.map((s) => `<option ${((r.status || '待确认') === s) ? 'selected' : ''}>${s}</option>`).join('')}</select>
        ${r.evidence_message_id && r.customer_id ? `<button class="btn sm" onclick="jumpToEvidence('${esc(r.customer_id)}', ${Number(r.evidence_message_id)})" title="跳转到会话纪要并定位到原话">💬 查看原话</button>` : ''}
        ${kind === 'optimization' ? `<button class="btn sm primary" onclick="openFeishuModal(${r.id})" title="自动预填并跳转飞书需求单">↗ 飞书需求单</button>` : ''}
        <button class="btn sm" onclick="copyReq(${r.id})">复制</button>
      </span>
    </div>
  </div>`;
}

function reqGroupMemberRow(r) {
  const desc = r.feedback_desc || r.detail || '';
  return `<div class="rg-member">
    <div class="rg-member-h">${priChip(r.priority)}<b>${esc(r.title)}</b>${reqSubmitBadge(r)}${reqStatusBadge(r.status)}</div>
    <div class="rg-member-sub">
      <span><span class="link-btn" onclick="goCustomer('${esc(r.customer_id)}')">${esc(r.customer_name || r.customer_id || '未知客户')}</span>${r.grade ? ' · ' + esc(r.grade) + ' 级' : ''}${r.owner ? ' · 负责人 ' + esc(r.owner) : ''}${r.customer_region ? ' · 📍 ' + esc(r.customer_region) : ''} · ${esc(r.quote_sender || '—')} · 产生于 ${fmtTime(r.quote_time || r.created_at)}</span>
      <span class="chips" style="flex:none">
        <select class="inp sm" style="width:auto;height:26px" onchange="setReqStatus(${r.id}, this.value)">${REQ_STATUSES.map((s) => `<option ${((r.status || '待确认') === s) ? 'selected' : ''}>${s}</option>`).join('')}</select>
        ${r.evidence_message_id && r.customer_id ? `<button class="btn sm" onclick="jumpToEvidence('${esc(r.customer_id)}', ${Number(r.evidence_message_id)})" title="跳转到会话纪要并定位到原话">💬 查看原话</button>` : ''}
        <button class="btn sm primary" onclick="openFeishuModal(${r.id})" title="自动预填并跳转飞书需求单">↗ 飞书需求单</button>
        <button class="btn sm" onclick="copyReq(${r.id})">复制</button>
      </span>
    </div>
    ${desc ? `<div class="k-feedback"><b>反馈描述：</b>${esc(desc)}</div>` : ''}
    ${r.quote ? `<blockquote class="quote">“${esc(r.quote)}”</blockquote>` : ''}
    ${reqSubmitEvidenceHtml(r)}
  </div>`;
}

function reqGroupCard(g, byId) {
  const members = (g.ids || []).map((id) => byId[id]).filter(Boolean);
  if (!members.length) return '';
  if (members.length === 1) return reqCard(members[0], { showCustomer: true });
  const rep = members[0];
  const open = !!S.reqOpenGroups[g.key];
  const customers = [];
  const seenCust = {};
  members.forEach((r) => {
    if (!r.customer_id || seenCust[r.customer_id]) return;
    seenCust[r.customer_id] = true;
    customers.push(r);
  });
  const uniq = (key, fallback) => Array.from(new Set(members.map((r) => (r[key] || '').trim()).filter(Boolean)));
  const modules = uniq('module_page');
  const roles = uniq('feedback_role');
  const regions = uniq('region');
  const statuses = {};
  members.forEach((r) => { const s = r.status || '待确认'; statuses[s] = (statuses[s] || 0) + 1; });
  const statusText = Object.keys(statuses).map((s) => `${s} ${statuses[s]}`).join(' · ');
  const submittedN = members.filter((r) => (r.submit_status || '待提需求') === '客服已提需求').length;
  const submitText = `已提 ${submittedN} · 待提 ${members.length - submittedN}`;
  const priText = ['P0', 'P1', 'P2'].map((p) => {
    const n = members.filter((r) => (r.priority || 'P2') === p).length;
    return n ? `${p} ${n}` : '';
  }).filter(Boolean).join(' · ');
  const latest = Math.max(...members.map((r) => Number(r.quote_time || r.created_at || 0)));
  const titles = g.titles || uniq('title');
  const variantNote = titles.length > 1 ? `<span class="rg-variants">另有 ${titles.length - 1} 种相似表述</span>` : '';
  return `<div class="kcard comp-card req-group-card${open ? ' open' : ''}">
    <div class="k-top">${priChip(g.priority)}<span class="badge violet">相似汇总 · ${members.length} 条 / ${customers.length} 家客户</span>
      <span class="rg-latest">最近产生于 ${fmtTime(latest)}</span></div>
    <h4>${esc(rep.title)} ${variantNote}</h4>
    <div class="rg-customers"><span class="rg-lab">涉及客户</span>${customers.map((r) => `<span class="rg-cust"><span class="link-btn" onclick="goCustomer('${esc(r.customer_id)}')">${esc(r.customer_name || r.customer_id)}</span>${r.grade ? `<span class="grade ${esc(r.grade)}" style="width:17px;height:17px;border-radius:4px;font-size:9.5px">${esc(r.grade)}</span>` : ''}</span>`).join('')}</div>
    <div class="feat-meta">
      <span><b>模块-落地页</b>${esc(modules.join(' / ') || '全局-全局')}</span>
      <span><b>反馈角色</b>${esc(roles.join(' / ') || '其他')}</span>
      ${regions.length ? `<span><b>区域</b>${esc(regions.join(' / '))}</span>` : ''}
      <span><b>优先级分布</b>${esc(priText)}</span>
      <span><b>状态分布</b>${esc(statusText)}</span>
      <span><b>客服提单</b>${esc(submitText)}</span>
    </div>
    ${rep.feedback_desc ? `<div class="k-feedback"><b>典型反馈描述：</b>${esc(rep.feedback_desc)}</div>` : ''}
    <div class="rg-actions">
      <button class="btn sm primary" onclick="toggleReqGroup('${esc(g.key)}')">${open ? '收起' : '展开'} ${members.length} 条原始需求 ${open ? '▲' : '▼'}</button>
      <span class="rg-tip">展开后可按客户分别查看原话、更新处理状态或转飞书需求单</span>
    </div>
    ${open ? `<div class="rg-members">${members.map(reqGroupMemberRow).join('')}</div>` : ''}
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
            ${c.region ? `<span class="chip">📍 ${esc(c.region)}</span>` : ''}
            ${healthBadge(c)}
            <span>· ${(d.conversations || []).length} 个群 · ${st.count} 条消息${st.last ? ' · 最近 ' + fmtTime(st.last) : ''}</span>
          </div>
        </div>
      </div>
      <div class="c-actions">
        <button class="btn sm" onclick="syncCustomer()">⟳ 同步该客户</button>
        <button class="btn sm primary" id="btnAnalyzeOne" onclick="analyzeCustomer()">✦ 立即分析</button>
        <button class="btn sm" onclick="downloadAcceptance()" title="按验收单模板生成 Word：只填客户 ID、名称、服务群名称，其余留空给客户验收盖章">⇩ 生成验收单</button>
        <a class="btn sm" href="#/customers">← 客户列表</a>
      </div>
    </div>
    <div class="c-edit">
      <span>客户等级</span>
      <select class="inp" onchange="patchCustomer('grade', this.value)">
        ${[['', '未赋级'], ['S', 'S 级'], ['A', 'A 级'], ['B', 'B 级'], ['C', 'C 级'], ['K', 'K 级'], ['D', 'D 级']].map(([v, l]) => `<option value="${v}" ${(c.grade || '') === v ? 'selected' : ''}>${l}</option>`).join('')}
      </select>
      <span style="margin-left:10px">实施状态</span>
      <select class="inp" onchange="patchCustomer('stage', this.value)">
        ${['实施中', '已验收'].map((s) => `<option ${c.stage === s ? 'selected' : ''}>${s}</option>`).join('')}
      </select>
      <span style="margin-left:10px">实施负责人</span>
      <input class="inp" style="width:110px" placeholder="未分配" value="${esc(c.owner || '')}" onchange="patchCustomer('owner', this.value.trim())" onkeydown="if(event.key==='Enter') this.blur()">
      <span style="margin-left:10px">地区</span>
      <input class="inp" style="width:120px" placeholder="如 深圳宝安" value="${esc(c.region || '')}" list="regionSuggest" onchange="patchCustomer('region', this.value.trim())" onkeydown="if(event.key==='Enter') this.blur()">
      <datalist id="regionSuggest">${(S.custRegions || []).map((r) => `<option value="${esc(r)}"></option>`).join('')}</datalist>
      <span style="margin-left:10px">详细地址</span>
      <input class="inp" style="width:300px;min-width:220px" placeholder="如 广东省深圳市宝安区新安街道…" value="${esc(c.address || '')}" onchange="patchCustomer('address', this.value.trim())" onkeydown="if(event.key==='Enter') this.blur()">
      ${c.analyzed ? `<span style="margin-left:12px">上次分析 ${fmtTime(c.analyzed_at)}${c.model ? ' · ' + esc(c.model) : ''}</span>` : '<span style="margin-left:12px">尚未分析</span>'}
    </div>
  </div>`;

  // ---- 页签
  const tabsDef = [
    ['概览', ''],
    ['实施需求', implReqs.length ? `<span class="cnt">${implReqs.length}</span>` : ''],
    ['产品功能需求', optReqs.length ? `<span class="cnt">${optReqs.length}</span>` : ''],
    ['竞品', comps.length ? `<span class="cnt">${comps.length}</span>` : ''],
    ['情绪', ''],
    ['会话纪要', st.count ? `<span class="cnt">${st.count}</span>` : ''],
  ];
  const tabsHtml = `<div class="tabs">${tabsDef.map(([name, cnt]) => `<div class="tab ${S.detailTab === name ? 'active' : ''}" onclick="setDetailTab('${name}')">${name}${cnt}</div>`).join('')}</div>`;

  let body = '';
  if (S.detailTab === '概览') body = custOverview(d);
  else if (S.detailTab === '实施需求') body = custReqTab(implReqs, 'implementation');
  else if (S.detailTab === '产品功能需求') body = custOptTab(optReqs);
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
    summaryBody = emptyBox('✨', '该客户还没有 AI 分析结果', '先点「同步该客户」拉近 14 天群聊，再点「立即分析」识别实施需求 / 产品功能需求 / 竞品信号 / 情绪。<div style="margin-top:8px"><button class="btn primary sm" onclick="analyzeCustomer()">✦ 立即分析</button></div>');
  } else {
    const p0 = reqs.filter((r) => r.priority === 'P0').length;
    const negTopic = latest && latest.neg_topic ? `负面话题：${esc(latest.neg_topic)}` : '';
    summaryBody = `<div style="font-size:13.5px;line-height:1.85">${esc(c.summary || '模型未返回摘要')}</div>
    <div class="divider"></div>
    <div class="insight-li"><i class="dot" style="background:#4C6FFF"></i><div><b>需求：</b>实施需求 ${implReqs.length} 条${p0 ? `（含 P0 ${p0} 条）` : ''} · 产品功能需求 ${optReqs.length} 条</div></div>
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
    <div style="font-size:11.5px;color:var(--ink3);line-height:1.7">综合健康分 = 情绪指数 − 需求负荷扣分（每条 −1.5，封顶 10）− 竞品扣分（L4 −30 / L3 −20 / L2 −10 / L1 −2）− 负面占比扣分（×20）<br>当前：<b class="num" style="color:var(--ink)">${c.health}</b> · ${esc(c.status)}${c.status === '长期未咨询' ? `<br>群内最近一条消息在 ${c.silent_days || '30+'} 天前（超过 30 天无咨询，自动标记为「长期未咨询」）` : ''}</div>`
    : `<div class="empty" style="padding:18px">${c.status === '长期未咨询' ? `群内最近一条消息在 ${c.silent_days || '30+'} 天前，已标记「长期未咨询」` : '分析后展示健康分拆解'}</div>`;

  // 业务画像
  const profile = `<div class="card c4">
    <div class="card-h"><h3>客户业务画像</h3><span class="cap">${c.analyzed ? 'AI 抽取' : '待分析'}</span></div>
    <div class="kv"><span>平台</span><b>${(c.platforms || []).length ? chips(c.platforms, 'blue') : '<span class="muted">—</span>'}</b></div>
    <div class="kv"><span>配送方式</span><b>${(c.logistics || []).length ? chips(c.logistics, 'teal') : '<span class="muted">—</span>'}</b></div>
    <div class="kv"><span>主营品类</span><b>${esc(c.category || '—')}</b></div>
    <div class="kv"><span>主要站点</span><b>${esc(c.sites || '—')}</b></div>
    <div class="kv"><span>使用板块</span><b style="font-size:11.5px">${(c.modules || []).length ? esc(c.modules.join(' · ')) : '—'}</b></div>
    <div class="kv"><span>详细地址</span><b style="font-size:11.5px;max-width:260px">${c.address ? esc(c.address) : '<span class="muted">未填写 · 可在上方编辑或到客户列表导入</span>'}</b></div>
  </div>`;

  // KP
  const kpHtml = kp.length
    ? kp.map((p) => `<div class="person"><div class="p-ava">${esc((p.name || '?').slice(0, 1))}</div><div class="p-info"><div class="p-name">${esc(p.name)} <span class="badge gray" style="margin-left:4px">${esc(p.role || '成员')}</span></div><div class="p-role">${p.role && p.role !== '成员' ? '根据群昵称 / 聊天内容推断' : '客户侧成员（暂未识别到具体角色）'}</div></div></div>`).join('')
    : `<div class="empty" style="padding:14px">还没有识别到客户侧成员<div style="margin-top:4px;font-size:11.5px;color:var(--ink3)">点「立即分析」时会自动同步群成员，并根据群昵称与聊天内容识别 KP 角色</div><div><button class="btn sm" id="btnRefreshKp" onclick="refreshKp()">⟳ 仅刷新群成员 / KP</button></div></div>`;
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
    <div class="card-h"><h3>近期需求</h3><span class="cap">实施需求与产品功能需求分列，各自独立 </span></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">
      <div>
        <div class="subh" style="margin-bottom:6px">实施 / 培训需求 <span class="badge teal">${implReqs.length}</span> <span class="link-btn" style="font-size:11px;margin-left:4px" onclick="setDetailTab('实施需求')">全部 →</span></div>
        ${topImpl.length ? topImpl.map((r) => reqCard(r)).join('') : '<div class="muted" style="font-size:12px;padding:8px 0">暂无实施需求</div>'}
      </div>
      <div>
        <div class="subh" style="margin-bottom:6px">产品功能需求 <span class="badge violet">${optReqs.length}</span> <span class="link-btn" style="font-size:11px;margin-left:4px" onclick="setDetailTab('产品功能需求')">全部 →</span></div>
        ${topOpt.length ? topOpt.map((r) => reqCard(r)).join('') : '<div class="muted" style="font-size:12px;padding:8px 0">暂无产品功能需求</div>'}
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
      <div class="card-h"><h3>健康分拆解</h3><span class="cap">${c.analyzed ? c.health + ' · ' + esc(c.status) : esc(c.status === '长期未咨询' ? '长期未咨询' : '未分析')}</span></div>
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
    <div class="card-h"><h3>产品功能需求 <span class="badge violet" style="margin-left:4px">${list.length} 条</span></h3><span class="cap">产品侧 · 可转飞书需求单</span></div>
    <div class="note" style="margin-bottom:12px">只统计「产品功能需求」：客户明确希望领星 ERP 新增 / 扩展的功能（不含 Bug、报错、性能卡顿、体验吐槽、工单）。系统会识别聊天中领星客服 / 顾问是否已回复帮客户提需求，自动标记「客服已提需求」或「待提需求」；字段格式与飞书需求收集表一致：模块-落地页、反馈描述、反馈角色、已支持的竞品、反馈平台、区域、快速需求类型；区域无法识别默认「全球（无区域特性）」。点「↗ 飞书需求单」自动预填并跳转。</div>
    ${list.length ? list.map((r) => reqCard(r)).join('') : emptyBox('💡', '暂无产品功能需求', '模型未从聊天记录中识别到需要产品新增的功能需求。')}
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

  const focusId = S.focusMsgId;
  let lastDay = '';
  const html = items.map((m) => {
    const day = fmtDay(m.send_time);
    let daySep = '';
    if (day !== lastDay) { daySep = `<div class="chat-day">${day}</div>`; lastDay = day; }
    const isOurs = !!m.is_ours;
    const isFocus = !!(focusId && String(m.message_id) === String(focusId));
    let tags = '';
    const rr = reqTag[m.message_id];
    if (rr) tags += `<span class="msg-tag ${rr.kind === 'optimization' ? 'v' : ''}">需求证据 · ${esc(rr.kind === 'optimization' ? '产品功能' : '实施')} · ${esc(rr.title)}</span>`;
    const cc = compTag[m.message_id];
    if (cc) tags += `<span class="msg-tag a">竞品 · ${esc(cc.competitor)} L${cc.level}</span>`;
    return `${daySep}<div class="msg ${isOurs ? 'me' : ''}${isFocus ? ' msg-focus' : ''}" id="msg-${m.message_id}">
      <div class="msg-ava" style="background:${isOurs ? '#4C6FFF' : avaColor(m.sender || 'x')}">${esc((m.sender || '?').slice(0, 1))}</div>
      <div class="msg-b">
        <div class="msg-h"><b>${esc(m.sender || '未知')}</b>${isOurs ? '<span class="chip blue">领星</span>' : ''}${isFocus ? '<span class="chip amber">需求原话</span>' : ''}<span>${fmtTime(m.send_time)}</span><span>· ${esc(m.conv_name || '')}</span>${m.is_revoke ? '<span class="chip amber">已撤回</span>' : ''}</div>
        <div class="msg-bubble${/^（非文本消息/.test(msgText(m.text)) ? ' muted' : ''}">${esc(msgText(m.text))}</div>
        ${tags ? `<div class="msg-tags">${tags}</div>` : ''}
      </div>
    </div>`;
  }).join('');

  const hasMore = S.detailMsgs.has_more !== undefined ? S.detailMsgs.has_more : (S.detailMsgs.total > items.length);
  const more = hasMore
    ? `<div style="text-align:center;margin-top:16px"><button class="btn sm" onclick="loadMoreMsgs()">加载更早的消息（已加载 ${items.length} / ${S.detailMsgs.total} 条）</button></div>` : '';

  return `<div class="card">
    ${tools}
    <div class="tag-legend"><span><span class="msg-tag" style="margin-right:4px">需求证据</span> 模型判定为需求原话的消息</span><span><span class="msg-tag a">竞品</span> 提到竞品的消息</span><span>右侧蓝底为领星同事发言</span></div>
    <div class="divider"></div>
    <div class="chatlog">${html}</div>
    ${more}
  </div>
  <button id="chatBackTop" class="chat-back-top" onclick="scrollChatTop()" title="直接回到页面顶部" aria-label="直达顶部">↑ 直达顶部</button>`;
}

/* ================================================================
   八、需求看板（实施培训需求 / 产品功能需求 两个并行独立看板）
================================================================ */
function tzDayStr(offsetDays) {
  const d = new Date(Date.now() + TZ * 1000 + (offsetDays || 0) * 86400000);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}
function reqFilter(kind) { return S.reqFilters[kind === 'optimization' ? 'optimization' : 'implementation']; }
async function loadReqs(kind) {
  const f = reqFilter(kind);
  const qs = new URLSearchParams();
  qs.set('kind', kind);
  if (f.pri) qs.set('priority', f.pri);
  if (f.from) qs.set('date_from', f.from);
  if (f.to) qs.set('date_to', f.to);
  if ((f.q || '').trim()) qs.set('q', f.q.trim());
  if (kind === 'optimization' && f.submit) qs.set('submit_status', f.submit);
  ['grade', 'stage', 'owner', 'region'].forEach((k) => (f[k] || []).forEach((v) => qs.append(k, v)));
  if (kind === 'optimization' && f.view === 'group') qs.set('group', '1');
  const d = await api('/api/requirements?' + qs.toString());
  d.kind = kind;
  return d;
}
function setReqPri(p) { reqFilter(S.reqKind).pri = p; S.reqOpenFilter = ''; S.reqData = null; render(true); }
function setReqSubmit(v) {
  const f = reqFilter(S.reqKind);
  f.submit = f.submit === v ? '' : v;
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function setReqKeyword(val) {
  const f = reqFilter(S.reqKind);
  f.q = val;
  S.reqOpenFilter = '';
  S._focusReqSearch = true;
  clearTimeout(S._reqQTimer);
  S._reqQTimer = setTimeout(() => {
    S.reqData = null;
    render(true).catch((e) => toast(e.message, 'err'));
  }, 260);
}
function clearReqKeyword() {
  const f = reqFilter(S.reqKind);
  clearTimeout(S._reqQTimer);
  f.q = '';
  S.reqOpenFilter = '';
  S.reqData = null;
  S._focusReqSearch = true;
  render(true);
}
function restoreReqSearchFocus() {
  if (!S._focusReqSearch) return;
  S._focusReqSearch = false;
  const el = $('#reqCustSearch');
  if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* ignore */ } }
}
function setReqRange(range) {
  const f = reqFilter(S.reqKind);
  f.range = range;
  if (range === 'today') { const d = tzDayStr(0); f.from = d; f.to = d; }
  else if (range === 'yesterday') { const d = tzDayStr(-1); f.from = d; f.to = d; }
  else if (range === '3') { f.from = tzDayStr(-2); f.to = tzDayStr(0); }
  else if (range === '7') { f.from = tzDayStr(-6); f.to = tzDayStr(0); }
  else if (range === '30') { f.from = tzDayStr(-29); f.to = tzDayStr(0); }
  else if (range === '90') { f.from = tzDayStr(-89); f.to = tzDayStr(0); }
  else if (range === '') { f.from = ''; f.to = ''; }
  else if (range === 'custom') { if (!f.from) f.from = tzDayStr(-29); if (!f.to) f.to = tzDayStr(0); }
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function setReqDate(which, val) {
  const f = reqFilter(S.reqKind);
  const nf = which === 'from' ? val : f.from;
  const nt = which === 'to' ? val : f.to;
  if (nf && nt && nf > nt) { toast('开始日期不能晚于结束日期', 'err'); render(true); return; }
  f.from = nf; f.to = nt; f.range = 'custom';
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function resetReqTime() {
  const f = reqFilter(S.reqKind);
  f.range = ''; f.from = ''; f.to = '';
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function setReqDay(day) {
  const f = reqFilter(S.reqKind);
  if (f.from === day && f.to === day) {
    // 再次点击已选中的柱子：取消只看当天，回到全部时间
    f.range = ''; f.from = ''; f.to = '';
  } else {
    f.from = day; f.to = day; f.range = 'custom';
  }
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function reqResetButton(handler, active, title) {
  return `<button type="button" class="btn sm req-reset-inline" onclick="${handler}" title="${esc(title)}" ${active ? '' : 'disabled'}>↺ 重置</button>`;
}
function reqFilterDropdown(key, label, owners, regions) {
  const f = reqFilter(S.reqKind);
  const sel = f[key] || [];
  const opts = filterOptions(key, owners, regions);
  const id = S.reqKind + ':' + key;
  const open = S.reqOpenFilter === id;
  const wide = key === 'region' || opts.length > 10;
  const summary = sel.map((v) => filterValueLabel(key, v, opts)).join('、');
  const items = opts.map(([v, l]) => `<label class="fopt" data-label="${esc(String(l).toLowerCase())}" onclick="event.stopPropagation()"><input type="checkbox" ${sel.indexOf(v) >= 0 ? 'checked' : ''} onchange="toggleReqFilterValue('${key}',${jsArg(v)})"><span>${esc(l)}</span></label>`).join('');
  return `<div class="fdrop ${open ? 'open' : ''}">
    <button type="button" class="fbtn ${sel.length ? 'on' : ''}" onclick="event.stopPropagation();toggleReqFilterMenu('${key}')" title="${esc(label + (summary ? '：' + summary : ''))}">
      <span class="fbtn-lab">${esc(label)}</span>${sel.length ? `<span class="fbtn-val">${esc(summary)}</span>` : ''}<span class="fbtn-caret">▾</span>
    </button>
    ${open ? `<div class="fmenu ${wide ? 'wide' : ''}" onclick="event.stopPropagation()">
      <div class="fmenu-h"><span>${esc(label)} · 可多选</span>${sel.length ? `<button type="button" class="link-btn" onclick="clearReqFilterKey('${key}')">清空</button>` : ''}</div>
      ${wide ? `<div class="fmenu-search"><input class="inp" placeholder="输入关键词筛选选项…" oninput="filterDropMenu(this)" onclick="event.stopPropagation()"></div>` : ''}
      <div class="fmenu-list ${wide ? 'wide' : ''}">${items || '<span class="muted" style="font-size:12px">暂无可选项</span>'}</div>
    </div>` : ''}
  </div>`;
}
function refreshReqFilterView() {
  if (S.route.name === 'requirements') {
    const v = $('#view');
    if (v) v.innerHTML = vRequirements(S.reqKind);
  }
}
function toggleReqFilterMenu(key) {
  const id = S.reqKind + ':' + key;
  S.reqOpenFilter = S.reqOpenFilter === id ? '' : id;
  refreshReqFilterView();
}
function closeReqFilterMenus() {
  if (!S.reqOpenFilter) return;
  S.reqOpenFilter = '';
  $$('.req-filter-card .fdrop.open').forEach((el) => {
    el.classList.remove('open');
    const m = el.querySelector('.fmenu');
    if (m) m.remove();
  });
}
function toggleReqFilterValue(key, val) {
  const f = reqFilter(S.reqKind);
  const arr = f[key] || (f[key] = []);
  const i = arr.indexOf(val);
  if (i >= 0) arr.splice(i, 1); else arr.push(val);
  S.reqData = null;
  render(true);
}
function removeReqFilterValue(key, val) {
  const f = reqFilter(S.reqKind);
  f[key] = (f[key] || []).filter((v) => v !== val);
  S.reqData = null;
  render(true);
}
function clearReqFilterKey(key) {
  const f = reqFilter(S.reqKind);
  f[key] = [];
  S.reqData = null;
  render(true);
}
function clearReqCustomerFilters() {
  const f = reqFilter(S.reqKind);
  f.q = ''; f.grade = []; f.stage = []; f.owner = []; f.region = [];
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function resetReqFilters() {
  const k = S.reqKind;
  clearTimeout(S._reqQTimer);
  const view = k === 'optimization' ? reqFilter(k).view : 'list';
  S.reqFilters[k] = { pri: '', range: '', from: '', to: '', view: view, q: '', submit: '', grade: [], stage: [], owner: [], region: [] };
  S.reqOpenFilter = '';
  S.reqData = null;
  render(true);
}
function setReqView(view) {
  const f = reqFilter('optimization');
  if (f.view === view) return;
  f.view = view;
  S.reqOpenGroups = {};
  S.reqData = null;
  render(true);
}
function toggleReqGroup(key) {
  S.reqOpenGroups[key] = !S.reqOpenGroups[key];
  render();
}

function vRequirements(kind) {
  const isImpl = kind === 'implementation';
  const title = isImpl ? '实施培训需求' : '产品功能需求';
  const d = (S.reqData && S.reqData.kind === kind) ? S.reqData : { items: [], stats: {}, by_day: [], counts: {} };
  const items = d.items || [];
  const st = d.stats || { total: 0, open: 0, p0: 0, p1: 0, customers: 0 };
  const f = reqFilter(kind);
  const isGroupView = !isImpl && f.view === 'group';
  const byId = {};
  items.forEach((r) => { byId[r.id] = r; });
  const groups = d.groups || [];
  const owners = d.owners || [];
  const regions = d.regions || [];
  const custDefs = [['grade', '等级'], ['stage', '实施状态'], ['owner', '实施负责人'], ['region', '地区']];
  const qVal = (f.q || '').trim();
  const custActiveCount = custDefs.reduce((n, [k]) => n + (f[k] || []).length, 0) + (qVal ? 1 : 0);
  const timeActive = !!(f.range || f.from || f.to);
  const submitActive = !isImpl && !!f.submit;
  const hasFilter = !!(f.pri || timeActive || custActiveCount || submitActive);
  const total = d.total !== undefined ? d.total : items.length;
  const days = (d.by_day || []).slice().reverse();
  const maxDay = Math.max(1, ...days.map((x) => x.n));
  const dayTotal = days.reduce((sum, x) => sum + x.n, 0);
  const rangeText = (f.from || f.to)
    ? ((f.from && f.to && f.from === f.to) ? f.from : `${f.from || '最早'} 至 ${f.to || '今天'}`)
    : '全部时间';
  const activeDay = (f.from && f.to && f.from === f.to) ? f.from : '';
  const custTags = [];
  if (qVal) custTags.push(`<span class="ftag"><span>客户搜索：${esc(qVal)}</span><button type="button" title="清除客户搜索" onclick="clearReqKeyword()">×</button></span>`);
  custDefs.forEach(([key, label]) => {
    const opts = filterOptions(key, owners, regions);
    (f[key] || []).forEach((v) => {
      custTags.push(`<span class="ftag"><span>${esc(label)}：${esc(filterValueLabel(key, v, opts))}</span><button type="button" title="移除" onclick="removeReqFilterValue('${key}',${jsArg(v)})">×</button></span>`);
    });
  });
  const custFilterHtml = `<div class="req-filter-row req-customer-row">
      <span class="flab" style="width:auto">客户筛选</span>
      <div class="search-box req-search-box${qVal ? ' has-val' : ''}">
        <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
        <input class="inp" id="reqCustSearch" placeholder="按客户ID / 客户名称筛选…" value="${esc(f.q || '')}" oninput="setReqKeyword(this.value)" autocomplete="off">
        ${qVal ? `<button type="button" class="search-clear" title="清空客户搜索" onclick="clearReqKeyword()">×</button>` : ''}
      </div>
      <div class="fdrops req-fdrops">${custDefs.map(([key, label]) => reqFilterDropdown(key, label, owners, regions)).join('')}${reqResetButton('clearReqCustomerFilters()', custActiveCount > 0, '重置客户筛选（客户ID / 名称搜索 / 等级 / 实施状态 / 实施负责人 / 地区）')}</div>
      <span class="req-hint">客户ID / 名称搜索与等级 / 实施状态 / 实施负责人 / 地区多选，与时间、优先级条件同时满足</span>
    </div>
    ${custTags.length ? `<div class="filter-tags req-filter-tags"><span class="ftags-lab">已选客户</span>${custTags.join('')}<button type="button" class="link-btn ftags-reset" onclick="clearReqCustomerFilters()">清空客户筛选</button></div>` : ''}`;
  const submitFilterHtml = !isImpl ? `<div class="req-filter-row req-submit-row">
      <span class="flab" style="width:auto">客服提单</span>
      <div class="seg">${[['', '全部'], ['客服已提需求', '客服已提需求'], ['待提需求', '待提需求']].map(([v, label]) => `<button class="${((f.submit || '') === v) ? 'on' : ''}" onclick="setReqSubmit('${v}')">${label}</button>`).join('')}</div>
      ${reqResetButton("setReqSubmit('')", !!f.submit, '重置客服提单状态（回到全部）')}
      <span class="req-hint req-time-hint" title="分析聊天记录时自动识别：客户提出产品需求后，领星客服 / 顾问回复「这边帮您提个需求」等已提交的话术记为客服已提需求，否则记为待提需求">按领星客服 / 顾问回复自动识别</span>
    </div>` : '';

  const presets = [['', '全部时间'], ['today', '今天'], ['yesterday', '昨天'], ['3', '近 3 天'], ['7', '近 7 天'], ['30', '近 30 天'], ['90', '近 90 天'], ['custom', '自定义']];
  const trendHtml = days.length ? `<div class="req-trend-wrap">
      <div class="req-trend-h"><b>按产生日期统计</b><span>${days.length} 个有需求的日期 · 共 ${dayTotal} 条 · 柱状图始终展示全部日期（不受产生时间筛选影响）${activeDay ? '，点击其它柱子可切换，再次点击已选柱子取消只看当天' : '，点击柱子只看当天'}</span></div>
      <div class="req-trend">${days.map((x) => `<button type="button" class="req-day${activeDay === x.day ? ' active' : ''}" onclick="setReqDay('${esc(x.day)}')" title="${esc(x.day)}：${x.n} 条 · ${activeDay === x.day ? '再次点击取消只看当天' : '点击只看当天'}">
        <b>${x.n}</b><i style="height:${Math.max(4, Math.round(x.n / maxDay * 44))}px"></i><span>${esc(x.day.slice(5))}</span></button>`).join('')}</div>
    </div>` : '<div class="muted" style="font-size:12px;padding:8px 0">当前筛选条件下暂无需求产生记录</div>';

  const empty = emptyBox(isImpl ? '📋' : '💡', `暂无${title}`,
    hasFilter ? '当前筛选条件下没有匹配需求，可放宽时间、优先级、客服提单或客户筛选条件后再看。' : '先同步聊天记录并分析客户，识别的需求会自动出现在这里。',
    hasFilter ? '<button class="btn sm" onclick="resetReqFilters()">清空筛选条件</button>' : '');

  return `
  <div class="page-head">
    <div>
      <div class="eyebrow">${isImpl ? '实施赋能看板' : '产品需求看板'}</div>
      <h1>${title}</h1>
      <p class="sub">${isImpl
        ? '聚焦客户实施与培训赋能需求，按需求在聊天中产生的时间统计与筛选，支持按客户ID、等级、实施状态、实施负责人、地区筛选，并可按地区汇总安排集中培训。'
        : '聚焦需要产品新增或优化的功能需求，按需求在聊天中产生的时间统计与筛选；自动识别客服是否已帮客户提需求（客服已提需求 / 待提需求），支持按客户ID、等级、实施状态、实施负责人、地区筛选，并支持把相同 / 相似需求汇总查看。'}</p>
    </div>
    <div class="head-actions">
      ${!isImpl ? `<div class="seg req-view-seg" title="切换产品功能需求的查看方式">
        <button class="${isGroupView ? 'on' : ''}" onclick="setReqView('group')">相似需求汇总</button>
        <button class="${!isGroupView ? 'on' : ''}" onclick="setReqView('list')">原始明细</button>
      </div>` : ''}
      ${isImpl ? `<button class="btn primary" onclick="openTrainingPlan()" title="按当前筛选范围内的待处理培训需求，把同地区客户安排在同一场培训">🗺 智能按地区排期</button>` : ''}
      <button class="btn" onclick="startAnalyze({limit:20})">✦ 分析 Top 20 活跃客户</button>
      <a class="btn" href="#/customers">客户列表 →</a>
    </div>
  </div>

  <div class="card tight req-stats-card">
    <div class="kpi-mini">
      <div class="km"><span>需求总数</span><b>${st.total} <small>条</small></b><em>${esc(rangeText)}</em></div>
      <div class="km"><span>待处理（未解决 / 未忽略）</span><b>${st.open} <small>条</small></b><em>待确认 · 已确认 · 已提单</em></div>
      <div class="km"><span>P0 / P1 高优先级</span><b>${st.p0} <small>条</small> / ${st.p1} <small>条</small></b><em>P0 立即 · P1 今天</em></div>
      <div class="km"><span>涉及客户</span><b>${st.customers} <small>家</small></b><em>筛选范围内去重客户数</em></div>
      ${!isImpl ? `<div class="km"><span>客服已提需求</span><b>${st.submitted || 0} <small>条</small></b><em>待提需求 ${st.pending || 0} 条 · 按客服 / 顾问回复识别</em></div>` : ''}
      ${isGroupView ? `<div class="km"><span>相似需求汇总</span><b>${st.merged_groups || 0} <small>组</small></b><em>${st.merged_groups ? `合并 ${st.merged_items} 条需求，减少 ${st.duplicate_items} 条重复` : '暂无相同 / 相似需求'}</em></div>` : ''}
    </div>
    ${trendHtml}
  </div>

  <div class="card tight req-filter-card">
    <div class="req-filter-row">
      <span class="flab" style="width:auto">产生时间</span>
      <div class="seg">${presets.map(([v, label]) => `<button class="${f.range === v ? 'on' : ''}" onclick="setReqRange('${v}')">${label}</button>`).join('')}</div>
      <span class="req-date-range">
        <input type="date" class="inp" style="width:134px" value="${esc(f.from)}" onchange="setReqDate('from', this.value)" title="开始日期（含当天）">
        <span>至</span>
        <input type="date" class="inp" style="width:134px" value="${esc(f.to)}" onchange="setReqDate('to', this.value)" title="结束日期（含当天）">
      </span>
      ${reqResetButton('resetReqTime()', timeActive, '重置产生时间（回到全部时间）')}
      <span class="req-hint req-time-hint" title="按需求原话发生时间统计；无原话时间时取需求识别时间">按原话时间</span>
    </div>
    <div class="req-filter-row">
      <span class="flab" style="width:auto">优先级</span>
      <div class="seg">${['', 'P0', 'P1', 'P2'].map((p) => `<button class="${f.pri === p ? 'on' : ''}" onclick="setReqPri('${p}')">${p || '全部'}</button>`).join('')}</div>
      ${reqResetButton("setReqPri('')", !!f.pri, '重置优先级（回到全部）')}
      <span class="req-row-meta"><span>${isGroupView ? `当前显示 ${groups.length} 个主题（${items.length} 条需求）` : `当前显示 ${items.length} / ${total} 条`} · ${esc(rangeText)}${f.pri ? ' · ' + esc(f.pri) + ' 级' : ''}${submitActive ? ' · ' + esc(f.submit) : ''}</span><button type="button" class="btn sm req-reset-all" onclick="resetReqFilters()" title="清空产生时间、优先级、客服提单、客户筛选等全部筛选条件，恢复不筛选状态" ${hasFilter ? '' : 'disabled'}>↺ 重置筛选</button></span>
    </div>
    ${submitFilterHtml}
    ${custFilterHtml}
  </div>

  <div class="req-board${isGroupView ? ' grouped' : ''}">
    ${items.length ? (isGroupView ? groups.map((g) => reqGroupCard(g, byId)).join('') : items.map((r) => reqCard(r, { showCustomer: true })).join('')) : `<div class="card">${empty}</div>`}
  </div>`;
}

/* ================================================================
   八·B、群内工单识别看板（Bug + 客服已提工单 + 处理结果）
================================================================ */
async function loadTickets() {
  const f = S.ticketFilter;
  const qs = new URLSearchParams();
  if ((f.q || '').trim()) qs.set('q', f.q.trim());
  (f.severity || []).forEach((v) => qs.append('severity', v));
  if (f.result) qs.set('result_status', f.result);
  if (f.overdue) qs.set('overdue', '1');
  if (f.from) qs.set('date_from', f.from);
  if (f.to) qs.set('date_to', f.to);
  ['grade', 'stage', 'owner', 'region'].forEach((k) => (f[k] || []).forEach((v) => qs.append(k, v)));
  return api('/api/tickets?' + qs.toString());
}
function setTicketResult(v) {
  S.ticketFilter.result = v;
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function toggleTicketOverdue() {
  S.ticketFilter.overdue = !S.ticketFilter.overdue;
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function setTicketOverdue(v) {
  S.ticketFilter.overdue = !!v;
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function setTicketKeyword(val) {
  S.ticketFilter.q = val;
  S.ticketOpenFilter = '';
  S._focusTicketSearch = true;
  clearTimeout(S._ticketQTimer);
  S._ticketQTimer = setTimeout(() => {
    S.ticketData = null;
    render(true).catch((e) => toast(e.message, 'err'));
  }, 260);
}
function clearTicketKeyword() {
  clearTimeout(S._ticketQTimer);
  S.ticketFilter.q = '';
  S.ticketOpenFilter = '';
  S.ticketData = null;
  S._focusTicketSearch = true;
  render(true);
}
function restoreTicketSearchFocus() {
  if (!S._focusTicketSearch) return;
  S._focusTicketSearch = false;
  const el = $('#ticketSearch');
  if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* ignore */ } }
}
function setTicketRange(range) {
  const f = S.ticketFilter;
  f.range = range;
  if (range === 'today') { const d = tzDayStr(0); f.from = d; f.to = d; }
  else if (range === 'yesterday') { const d = tzDayStr(-1); f.from = d; f.to = d; }
  else if (range === '3') { f.from = tzDayStr(-2); f.to = tzDayStr(0); }
  else if (range === '7') { f.from = tzDayStr(-6); f.to = tzDayStr(0); }
  else if (range === '30') { f.from = tzDayStr(-29); f.to = tzDayStr(0); }
  else if (range === '90') { f.from = tzDayStr(-89); f.to = tzDayStr(0); }
  else if (range === '') { f.from = ''; f.to = ''; }
  else if (range === 'custom') { if (!f.from) f.from = tzDayStr(-29); if (!f.to) f.to = tzDayStr(0); }
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function setTicketDate(which, val) {
  const f = S.ticketFilter;
  const nf = which === 'from' ? val : f.from;
  const nt = which === 'to' ? val : f.to;
  if (nf && nt && nf > nt) { toast('开始日期不能晚于结束日期', 'err'); render(true); return; }
  f.from = nf; f.to = nt; f.range = 'custom';
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function resetTicketTime() {
  const f = S.ticketFilter;
  f.range = ''; f.from = ''; f.to = '';
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function setTicketDay(day) {
  const f = S.ticketFilter;
  if (f.from === day && f.to === day) {
    f.range = ''; f.from = ''; f.to = '';
  } else {
    f.from = day; f.to = day; f.range = 'custom';
  }
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function ticketFilterDropdown(key, label, owners, regions) {
  const f = S.ticketFilter;
  const sel = f[key] || [];
  const opts = key === 'severity'
    ? [['高', '高严重度'], ['中', '中严重度'], ['低', '低严重度']]
    : filterOptions(key, owners, regions);
  const id = 'ticket:' + key;
  const open = S.ticketOpenFilter === id;
  const wide = key === 'region' || opts.length > 10;
  const summary = sel.map((v) => filterValueLabel(key, v, opts)).join('、');
  const items = opts.map(([v, l]) => `<label class="fopt" data-label="${esc(String(l).toLowerCase())}" onclick="event.stopPropagation()"><input type="checkbox" ${sel.indexOf(v) >= 0 ? 'checked' : ''} onchange="toggleTicketFilterValue('${key}',${jsArg(v)})"><span>${esc(l)}</span></label>`).join('');
  return `<div class="fdrop ${open ? 'open' : ''}">
    <button type="button" class="fbtn ${sel.length ? 'on' : ''}" onclick="event.stopPropagation();toggleTicketFilterMenu('${key}')" title="${esc(label + (summary ? '：' + summary : ''))}">
      <span class="fbtn-lab">${esc(label)}</span>${sel.length ? `<span class="fbtn-val">${esc(summary)}</span>` : ''}<span class="fbtn-caret">▾</span>
    </button>
    ${open ? `<div class="fmenu ${wide ? 'wide' : ''}" onclick="event.stopPropagation()">
      <div class="fmenu-h"><span>${esc(label)} · 可多选</span>${sel.length ? `<button type="button" class="link-btn" onclick="clearTicketFilterKey('${key}')">清空</button>` : ''}</div>
      ${wide ? `<div class="fmenu-search"><input class="inp" placeholder="输入关键词筛选选项…" oninput="filterDropMenu(this)" onclick="event.stopPropagation()"></div>` : ''}
      <div class="fmenu-list ${wide ? 'wide' : ''}">${items || '<span class="muted" style="font-size:12px">暂无可选项</span>'}</div>
    </div>` : ''}
  </div>`;
}
function refreshTicketFilterView() {
  if (S.route.name === 'tickets') {
    const v = $('#view');
    if (v) v.innerHTML = vTickets();
  }
}
function toggleTicketFilterMenu(key) {
  const id = 'ticket:' + key;
  S.ticketOpenFilter = S.ticketOpenFilter === id ? '' : id;
  refreshTicketFilterView();
}
function closeTicketFilterMenus() {
  if (!S.ticketOpenFilter) return;
  S.ticketOpenFilter = '';
  $$('.ticket-filter-card .fdrop.open').forEach((el) => {
    el.classList.remove('open');
    const m = el.querySelector('.fmenu');
    if (m) m.remove();
  });
}
function toggleTicketFilterValue(key, val) {
  const f = S.ticketFilter;
  const arr = f[key] || (f[key] = []);
  const i = arr.indexOf(val);
  if (i >= 0) arr.splice(i, 1); else arr.push(val);
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function removeTicketFilterValue(key, val) {
  const f = S.ticketFilter;
  f[key] = (f[key] || []).filter((v) => v !== val);
  S.ticketData = null;
  render(true);
}
function clearTicketFilterKey(key) {
  S.ticketFilter[key] = [];
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function clearTicketCustomerFilters() {
  const f = S.ticketFilter;
  f.q = ''; f.grade = []; f.stage = []; f.owner = []; f.region = [];
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function resetTicketFilters() {
  clearTimeout(S._ticketQTimer);
  S.ticketFilter = { q: '', severity: [], result: '', overdue: false, range: '', from: '', to: '', grade: [], stage: [], owner: [], region: [] };
  S.ticketOpenFilter = '';
  S.ticketData = null;
  render(true);
}
function ticketSeverityBadge(sev) {
  const s = sev || '中';
  const cls = s === '高' ? 'red' : (s === '中' ? 'amber' : 'gray');
  return `<span class="badge ${cls}" title="工单严重程度：高=核心业务阻塞/数据风险；中=重要功能异常；低=轻微体验问题">${esc(s)}严重度</span>`;
}
function ticketResultBadge(t) {
  if ((t.result_status || '待反馈') === '已反馈') return '<span class="badge green">已反馈结果</span>';
  return `<span class="badge ${t.overdue ? 'red' : 'amber'}">${t.overdue ? '超时未反馈' : '待反馈'}</span>`;
}
function ticketCard(t) {
  const cid = esc(t.customer_id || '');
  const submitJump = t.submit_evidence_message_id && t.customer_id
    ? `<button class="link-btn" onclick="jumpToEvidence('${cid}', ${Number(t.submit_evidence_message_id)})" title="跳转到会话纪要并定位到客服确认提工单的回复">查看客服回复 →</button>` : '';
  const resultJump = t.result_evidence_message_id && t.customer_id
    ? `<button class="link-btn" onclick="jumpToEvidence('${cid}', ${Number(t.result_evidence_message_id)})" title="跳转到会话纪要并定位到工单处理结果回复">查看结果回复 →</button>` : '';
  const resultHtml = (t.result_status || '待反馈') === '已反馈'
    ? `<div class="ticket-result-box done">
        <div class="tr-h"><b>工单处理结果</b><span>${esc(t.result_sender || '领星客服')} · ${fmtTime(t.result_time)}</span>${resultJump}</div>
        <div class="tr-body">${esc(t.result_detail || t.result_quote || '')}</div>
        ${t.result_quote && t.result_quote !== t.result_detail ? `<blockquote class="quote">“${esc(t.result_quote)}”</blockquote>` : ''}
      </div>`
    : `<div class="ticket-result-box pending">
        <div class="tr-h"><b>工单处理结果</b><span class="badge amber">待反馈</span></div>
        <div class="tr-body">${t.overdue ? `⚠ ${esc(t.overdue_reason || ('已等待 ' + t.wait_days + ' 天未反馈'))}` : `已等待 ${t.wait_days || 0} 天，后续分析会继续从群聊更新处理结果`}</div>
      </div>`;
  const metaBits = [];
  metaBits.push(`<span>${esc(t.quote_sender || '客户')} 反馈于 <b>${fmtTime(t.report_time)}</b></span>`);
  metaBits.push(`<span>工单提出于 <b>${fmtTime(t.submit_time)}</b></span>`);
  if (t.report_evidence_message_id && t.customer_id) {
    metaBits.push(`<button class="btn sm" onclick="jumpToEvidence('${cid}', ${Number(t.report_evidence_message_id)})" title="跳转到客户反馈 Bug 的原话">💬 查看客户原话</button>`);
  }
  return `<div class="kcard ticket-card sev-${esc(t.severity || '中')}${t.overdue ? ' overdue' : ''}" data-tid="${Number(t.id) || 0}">
    <div class="k-top">
      ${ticketSeverityBadge(t.severity)}
      ${ticketResultBadge(t)}
      ${t.ticket_no ? `<span class="chip">工单号 ${esc(t.ticket_no)}</span>` : ''}
      <span class="rg-latest" style="margin-left:auto">提出于 ${fmtTime(t.submit_time)}</span>
    </div>
    <div class="ticket-cust">
      <span class="link-btn" onclick="goCustomer('${cid}')">${esc(t.customer_name || t.customer_id || '未知客户')}</span>
      <span class="muted">ID ${esc(t.customer_id || '—')}</span>
      ${t.grade ? gradeHtml(t.grade) : ''}
      ${t.owner ? `<span class="chip">负责人 ${esc(t.owner)}</span>` : '<span class="chip">未分配负责人</span>'}
      ${t.stage ? `<span class="chip">${esc(t.stage)}</span>` : ''}
      ${t.customer_region ? `<span class="chip teal">📍 ${esc(t.customer_region)}</span>` : ''}
    </div>
    <h4>${esc(t.title || '客户反馈 Bug')}</h4>
    ${t.detail ? `<div class="k-detail">${esc(t.detail)}</div>` : ''}
    ${t.quote ? `<div class="ticket-sec-lab">客户反馈原话</div><blockquote class="quote">“${esc(t.quote)}”</blockquote>` : ''}
    <div class="submit-evidence ticket-submit-evidence">
      <span class="se-lab">已提工单</span>“${esc(t.submit_evidence || '客服确认已提工单')}”${t.submit_sender ? '—— ' + esc(t.submit_sender) : ''}${t.submit_time ? ' · ' + fmtTime(t.submit_time) : ''}${submitJump}
    </div>
    ${resultHtml}
    <div class="k-meta ticket-card-foot">
      <span class="ticket-meta-vals">${metaBits.join('')}</span>
    </div>
  </div>`;
}
function vTickets() {
  const d = S.ticketData || { items: [], stats: {}, by_day: [] };
  const items = d.items || [];
  const st = d.stats || { total: 0, high: 0, medium: 0, low: 0, pending: 0, feedback: 0, overdue: 0, customers: 0 };
  const f = S.ticketFilter;
  const owners = d.owners || [];
  const regions = d.regions || [];
  const th = d.thresholds || { high_days: 7, medium_days: 14 };
  const custDefs = [['grade', '等级'], ['stage', '实施状态'], ['owner', '实施负责人'], ['region', '地区']];
  const qVal = (f.q || '').trim();
  const custActiveCount = custDefs.reduce((n, [k]) => n + (f[k] || []).length, 0) + (qVal ? 1 : 0);
  const timeActive = !!(f.range || f.from || f.to);
  const hasFilter = !!(f.severity.length || f.result || f.overdue || timeActive || custActiveCount);
  const total = d.total !== undefined ? d.total : items.length;
  const days = (d.by_day || []).slice().reverse();
  const maxDay = Math.max(1, ...days.map((x) => x.n));
  const dayTotal = days.reduce((sum, x) => sum + x.n, 0);
  const rangeText = (f.from || f.to)
    ? ((f.from && f.to && f.from === f.to) ? f.from : `${f.from || '最早'} 至 ${f.to || '今天'}`)
    : '全部时间';
  const activeDay = (f.from && f.to && f.from === f.to) ? f.from : '';
  const tags = [];
  if (qVal) tags.push(`<span class="ftag"><span>搜索：${esc(qVal)}</span><button type="button" title="清除搜索" onclick="clearTicketKeyword()">×</button></span>`);
  (f.severity || []).forEach((v) => tags.push(`<span class="ftag"><span>严重程度：${esc(v)}</span><button type="button" title="移除" onclick="removeTicketFilterValue('severity',${jsArg(v)})">×</button></span>`));
  if (f.result) tags.push(`<span class="ftag"><span>处理结果：${esc(f.result)}</span><button type="button" title="移除" onclick="setTicketResult('')">×</button></span>`);
  if (f.overdue) tags.push(`<span class="ftag"><span>仅超时未反馈</span><button type="button" title="移除" onclick="setTicketOverdue(false)">×</button></span>`);
  custDefs.forEach(([key, label]) => {
    const opts = filterOptions(key, owners, regions);
    (f[key] || []).forEach((v) => tags.push(`<span class="ftag"><span>${esc(label)}：${esc(filterValueLabel(key, v, opts))}</span><button type="button" title="移除" onclick="removeTicketFilterValue('${key}',${jsArg(v)})">×</button></span>`));
  });
  const presets = [['', '全部时间'], ['today', '今天'], ['yesterday', '昨天'], ['3', '近 3 天'], ['7', '近 7 天'], ['30', '近 30 天'], ['90', '近 90 天'], ['custom', '自定义']];
  const trendHtml = days.length ? `<div class="req-trend-wrap">
      <div class="req-trend-h"><b>按工单提出日期统计</b><span>${days.length} 个有工单的日期 · 共 ${dayTotal} 条 · 柱状图始终展示全部日期（不受时间筛选影响）${activeDay ? '，点击其它柱子可切换，再次点击已选柱子取消只看当天' : '，点击柱子只看当天'}</span></div>
      <div class="req-trend">${days.map((x) => `<button type="button" class="req-day${activeDay === x.day ? ' active' : ''}" onclick="setTicketDay('${esc(x.day)}')" title="${esc(x.day)}：${x.n} 条 · ${activeDay === x.day ? '再次点击取消只看当天' : '点击只看当天'}">
        <b>${x.n}</b><i style="height:${Math.max(4, Math.round(x.n / maxDay * 44))}px"></i><span>${esc(x.day.slice(5))}</span></button>`).join('')}</div>
    </div>` : '<div class="muted" style="font-size:12px;padding:8px 0">当前筛选条件下暂无工单提出记录</div>';
  const empty = emptyBox('🛠', '暂无群内已提工单的 Bug',
    hasFilter ? '当前筛选条件下没有匹配工单，可放宽时间、严重程度、处理结果、超时未反馈或客户筛选条件后再看。' : `先同步聊天记录并分析客户：系统会识别客户反馈的 Bug 及领星客服 / 实施顾问是否回复「已提工单」；后续分析会继续更新工单处理结果。`,
    hasFilter ? '<button class="btn sm" onclick="resetTicketFilters()">清空筛选条件</button>' : '');

  return `
  <div class="page-head">
    <div>
      <div class="eyebrow">群内工单看板</div>
      <h1>群内工单识别</h1>
      <p class="sub">从客户群聊中识别客户反馈的 Bug、严重程度以及领星客服 / 实施是否已提工单；记录 Bug 问题、提出时间与工单处理结果，后续分析自动更新处理结果。高严重度超过 ${th.high_days} 天 / 中严重度超过 ${th.medium_days} 天仍未反馈处理结果会标记「超时未反馈」，默认按严重程度从高到低排序。</p>
    </div>
    <div class="head-actions">
      <button class="btn" onclick="render(true)">↻ 刷新</button>
      <button class="btn primary" onclick="startAnalyze({limit:20})">✦ 分析 Top 20 活跃客户</button>
      <a class="btn" href="#/customers">客户列表 →</a>
    </div>
  </div>

  <div class="card tight req-stats-card">
    <div class="kpi-mini">
      <div class="km"><span>已提工单 Bug 总数</span><b>${st.total} <small>条</small></b><em>涉及 ${st.customers || 0} 家客户 · ${esc(rangeText)}</em></div>
      <div class="km"><span>严重程度分布</span><b>${st.high || 0} <small>高</small> / ${st.medium || 0} <small>中</small> / ${st.low || 0} <small>低</small></b><em>默认按 高 → 中 → 低 排序</em></div>
      <div class="km"><span>待反馈 / 已反馈结果</span><b>${st.pending || 0} <small>条</small> / ${st.feedback || 0} <small>条</small></b><em>后续分析会自动更新处理结果</em></div>
      <div class="km"><span>超时未反馈</span><b>${st.overdue || 0} <small>条</small></b><em>高≥${th.high_days} 天 ${st.overdue_high || 0} 条 · 中≥${th.medium_days} 天 ${st.overdue_medium || 0} 条</em></div>
    </div>
    ${trendHtml}
  </div>

  <div class="card tight req-filter-card ticket-filter-card">
    <div class="req-filter-row">
      <span class="flab" style="width:auto">提出时间</span>
      <div class="seg">${presets.map(([v, label]) => `<button class="${f.range === v ? 'on' : ''}" onclick="setTicketRange('${v}')">${label}</button>`).join('')}</div>
      <span class="req-date-range">
        <input type="date" class="inp" style="width:134px" value="${esc(f.from)}" onchange="setTicketDate('from', this.value)" title="开始日期（含当天）">
        <span>至</span>
        <input type="date" class="inp" style="width:134px" value="${esc(f.to)}" onchange="setTicketDate('to', this.value)" title="结束日期（含当天）">
      </span>
      ${reqResetButton('resetTicketTime()', timeActive, '重置提出时间（回到全部时间）')}
      <span class="req-hint req-time-hint" title="按客服确认已提工单的时间统计；缺失时回退客户反馈时间">按客服确认提单时间</span>
    </div>
    <div class="req-filter-row">
      <span class="flab" style="width:auto">严重程度</span>
      ${ticketFilterDropdown('severity', '严重程度', owners, regions)}
      ${reqResetButton("clearTicketFilterKey('severity')", f.severity.length > 0, '重置严重程度（回到全部）')}
      <span class="flab" style="width:auto;margin-left:4px">处理结果</span>
      <div class="seg">${[['', '全部'], ['待反馈', '待反馈'], ['已反馈', '已反馈结果']].map(([v, label]) => `<button class="${((f.result || '') === v) ? 'on' : ''}" onclick="setTicketResult('${v}')">${label}</button>`).join('')}</div>
      ${reqResetButton("setTicketResult('')", !!f.result, '重置处理结果（回到全部）')}
      <button type="button" class="btn sm ${f.overdue ? 'soft' : ''}" onclick="toggleTicketOverdue()" title="只查看超过阈值仍未反馈处理结果的工单：高严重度≥${th.high_days}天，中严重度≥${th.medium_days}天">⏱ 仅超时未反馈</button>
      ${reqResetButton('setTicketOverdue(false)', !!f.overdue, '重置超时未反馈筛选')}
      <span class="req-row-meta"><span>当前显示 ${items.length} / ${total} 条 · ${esc(rangeText)}${f.result ? ' · ' + esc(f.result) : ''}${f.overdue ? ' · 仅超时未反馈' : ''}</span><button type="button" class="btn sm req-reset-all" onclick="resetTicketFilters()" title="清空时间、严重程度、处理结果、超时未反馈、客户筛选等全部筛选条件，恢复不筛选状态" ${hasFilter ? '' : 'disabled'}>↺ 重置筛选</button></span>
    </div>
    <div class="req-filter-row req-customer-row">
      <span class="flab" style="width:auto">客户筛选</span>
      <div class="search-box req-search-box${qVal ? ' has-val' : ''}">
        <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
        <input class="inp" id="ticketSearch" placeholder="按客户ID / 名称 / Bug关键词 / 工单号筛选…" value="${esc(f.q || '')}" oninput="setTicketKeyword(this.value)" autocomplete="off">
        ${qVal ? `<button type="button" class="search-clear" title="清空搜索" onclick="clearTicketKeyword()">×</button>` : ''}
      </div>
      <div class="fdrops req-fdrops">${custDefs.map(([key, label]) => ticketFilterDropdown(key, label, owners, regions)).join('')}${reqResetButton('clearTicketCustomerFilters()', custActiveCount > 0, '重置客户筛选（客户ID / 名称 / Bug / 工单号搜索 / 等级 / 实施状态 / 实施负责人 / 地区）')}</div>
      <span class="req-hint">支持客户ID / 名称 / Bug 关键词 / 工单号搜索，以及等级、实施状态、实施负责人、地区多选</span>
    </div>
    ${tags.length ? `<div class="filter-tags req-filter-tags"><span class="ftags-lab">已选条件</span>${tags.join('')}<button type="button" class="link-btn ftags-reset" onclick="resetTicketFilters()">清空全部筛选</button></div>` : ''}
  </div>

  <div class="req-board ticket-board">
    ${items.length ? items.map(ticketCard).join('') : `<div class="card">${empty}</div>`}
  </div>`;
}

/* ---------------- 智能按地区培训排期 ---------------- */
function planTimingClass(t) { return t === '本周优先' ? 'p0' : (t === '本周安排' ? 'p1' : 'p2'); }
function planFilterSummary(m) {
  const fl = [];
  if (m.date_from || m.date_to) fl.push('产生时间 ' + ((m.date_from && m.date_to && m.date_from === m.date_to) ? m.date_from : ((m.date_from || '最早') + ' 至 ' + (m.date_to || '今天'))));
  if (m.priority) fl.push(m.priority + ' 级');
  [['grade', '等级'], ['stage', '实施状态'], ['owner', '实施负责人'], ['region', '地区']].forEach(([k, label]) => {
    const vals = m[k] || [];
    if (vals.length) fl.push(label + '：' + vals.map((v) => v === '__none__' ? (k === 'region' ? '未填写地区' : (k === 'owner' ? '未分配' : '未赋级')) : v).join(' / '));
  });
  return fl.join(' · ');
}
function planBatchHtml(region, b) {
  return `<div class="plan-batch">
    <div class="plan-b-head">
      <span class="plan-b-label">${esc(b.label)} · ${b.customer_count} 家客户</span>
      <span class="plan-time ${planTimingClass(b.timing)}">${esc(b.timing)}</span>
      <span class="plan-b-meta">${b.p0 ? 'P0 ' + b.p0 + ' 条 · ' : ''}待处理需求 ${b.need_count} 条</span>
      <button type="button" class="link-btn plan-copy" onclick="copyPlanBatch(${jsArg(region)}, ${b.index})">复制本场</button>
    </div>
    <div class="plan-custs">${b.customers.map((c) => `<div class="plan-cust">
      <div class="plan-cust-h">
        <button type="button" class="link-btn plan-cust-name" onclick="planGoCustomer(${jsArg(c.customer_id)})">${esc(c.customer_name)}</button>
        ${gradeHtml(c.grade)}${stageBadge(c.stage)}
        <span class="plan-owner">负责人：${c.owner ? esc(c.owner) : '未分配'}</span>
        <span class="plan-need-n">${c.need_count} 条需求</span>
      </div>
      <div class="plan-needs">${c.needs.slice(0, 3).map((n) => `<div class="plan-need"><span class="plan-pri ${esc(n.priority || 'P2')}">${esc(n.priority || 'P2')}</span><span class="plan-need-t">${esc(n.title || '（未命名需求）')}</span><span class="plan-need-time">${n.quote_time ? esc(fmtTime(n.quote_time)) : ''}</span></div>`).join('')}${c.needs.length > 3 ? `<div class="plan-more">另有 ${c.needs.length - 3} 条需求…</div>` : ''}</div>
    </div>`).join('')}</div>
  </div>`;
}
function trainingPlanModalHtml() {
  const closeBar = `<button type="button" class="plan-close" onclick="closeTrainingPlan()" aria-label="关闭">×</button>`;
  if (S.trainingPlanLoading) {
    return `<div class="modal-mask" onclick="if(event.target===this) closeTrainingPlan()"><div class="modal plan-modal"><div class="plan-head"><div><span class="badge indigo">同地区集中触达</span><h3>智能按地区培训排期</h3></div>${closeBar}</div><div class="plan-loading"><span class="spin"></span> 正在汇总各地区待处理培训需求…</div></div></div>`;
  }
  const d = S.trainingPlan;
  if (!d) return '';
  if (d.error) {
    return `<div class="modal-mask" onclick="if(event.target===this) closeTrainingPlan()"><div class="modal plan-modal"><div class="plan-head"><div><span class="badge indigo">同地区集中触达</span><h3>智能按地区培训排期</h3></div>${closeBar}</div><div class="plan-empty">生成排期失败：${esc(d.error)}</div><div class="modal-actions"><button class="btn" onclick="closeTrainingPlan()">关闭</button></div></div></div>`;
  }
  const sm = d.summary || {};
  const groups = d.groups || [];
  const missing = d.missing || { customer_count: 0, need_count: 0, customers: [] };
  const fsum = planFilterSummary(d.filters || {});
  const kpis = `<div class="plan-kpis">
    <div class="plan-kpi"><span>覆盖地区</span><b>${sm.region_count || 0} <small>个</small></b></div>
    <div class="plan-kpi"><span>纳入客户</span><b>${sm.named_customer_count || 0} <small>家</small></b></div>
    <div class="plan-kpi"><span>待处理需求</span><b>${sm.need_count || 0} <small>条</small></b></div>
    <div class="plan-kpi"><span>建议集中场次</span><b>${sm.batch_count || 0} <small>场</small></b></div>
    <div class="plan-kpi ${sm.missing_customer_count ? 'warn' : ''}"><span>待补地区</span><b>${sm.missing_customer_count || 0} <small>家</small></b></div>
  </div>`;
  const groupsHtml = groups.map((g) => `<div class="plan-group">
    <div class="plan-g-head">
      <div class="plan-g-title"><span class="plan-rank">${g.rank}</span><b>📍 ${esc(g.region)}</b>
        <span class="plan-g-meta">${g.customer_count} 家客户 · ${g.need_count} 条需求 · 建议 ${g.batch_count} 场</span>
        ${g.p0 ? `<span class="plan-pill p0">P0 ${g.p0}</span>` : ''}${g.p1 ? `<span class="plan-pill p1">P1 ${g.p1}</span>` : ''}
      </div>
      <button type="button" class="btn sm" onclick="planOnlyRegion(${jsArg(g.region)})" title="在实施培训需求看板中筛选该地区（保留其他筛选条件）">只看该地区</button>
    </div>
    ${g.owners && g.owners.length ? `<div class="plan-g-sub">涉及实施负责人：${g.owners.map((o) => `<span class="chip">${esc(o)}</span>`).join('')}</div>` : ''}
    <div class="plan-batches">${(g.batches || []).map((b) => planBatchHtml(g.region, b)).join('')}</div>
  </div>`).join('');
  let missHtml = '';
  if (missing.customer_count) {
    const mc = missing.customers || [];
    missHtml = `<div class="plan-group plan-missing">
      <div class="plan-g-head">
        <div class="plan-g-title"><b>📍 未填写地区的客户</b><span class="plan-g-meta">${missing.customer_count} 家客户 · ${missing.need_count} 条待处理需求</span></div>
        <button type="button" class="btn sm" onclick="planGoCustomers()">去客户列表补全</button>
      </div>
      <div class="plan-miss-list">${mc.slice(0, 16).map((c) => `<span class="plan-miss-item"><button type="button" class="link-btn plan-cust-name" onclick="planGoCustomer(${jsArg(c.customer_id)})">${esc(c.customer_name)}</button>${c.p0 || c.p1 ? `<em>${c.p0 ? 'P0 ' + c.p0 : ''}${c.p0 && c.p1 ? ' · ' : ''}${c.p1 ? 'P1 ' + c.p1 : ''}</em>` : ''}<i>${c.need_count} 条</i></span>`).join('')}${mc.length > 16 ? `<span class="plan-miss-more">另有 ${mc.length - 16} 家…</span>` : ''}</div>
      <div class="plan-tip">这些客户还没有「地区」信息，暂不参与同地区排期；在客户 360 或「批量导入客户信息」补全地区后会自动纳入。</div>
    </div>`;
  }
  const emptyHtml = (!groups.length) ? `<div class="plan-empty">当前筛选范围内没有可排期的待处理实施培训需求${missing.customer_count ? '（下方有未填写地区的客户）' : '，可放宽时间、优先级或客户类别筛选后再试'}。</div>` : '';
  const bodyHtml = groupsHtml + missHtml;
  return `<div class="modal-mask" onclick="if(event.target===this) closeTrainingPlan()">
    <div class="modal plan-modal">
      <div class="plan-head">
        <div>
          <span class="badge indigo">同地区集中触达</span>
          <h3>智能按地区培训排期</h3>
          <p>基于当前筛选范围内的未解决实施培训需求，把同地区客户尽量排在同一场；地区内按 P0 → P1 → 需求数排序，每 ${d.batch_size || 4} 家客户建议一场。</p>
        </div>
        ${closeBar}
      </div>
      ${kpis}
      ${fsum ? `<div class="plan-filter-note">继承当前看板筛选：${esc(fsum)}</div>` : ''}
      <div class="plan-body">${emptyHtml}${bodyHtml}</div>
      <div class="plan-foot">
        <span class="plan-tip-inline">「本周优先 / 本周安排 / 下周安排」为相对节奏建议，具体日期由实施负责人确定。</span>
        <div class="modal-actions" style="margin:0">
          ${groups.length ? '<button type="button" class="btn sm" onclick="copyPlanAll()">复制全部排期</button>' : ''}
          <button type="button" class="btn sm primary" onclick="closeTrainingPlan()">关闭</button>
        </div>
      </div>
    </div>
  </div>`;
}
function refreshTrainingPlanModal() { const m = $('#modalRoot'); if (m) m.innerHTML = trainingPlanModalHtml(); }
function openTrainingPlan() {
  const f = reqFilter('implementation');
  const qs = new URLSearchParams();
  if (f.pri) qs.set('priority', f.pri);
  if (f.from) qs.set('date_from', f.from);
  if (f.to) qs.set('date_to', f.to);
  ['grade', 'stage', 'owner', 'region'].forEach((k) => (f[k] || []).forEach((v) => qs.append(k, v)));
  const token = (S._planSeq = (S._planSeq || 0) + 1);
  S.trainingPlan = null;
  S.trainingPlanLoading = true;
  refreshTrainingPlanModal();
  api('/api/training-plan' + (qs.toString() ? '?' + qs.toString() : '')).then((d) => {
    if (token !== S._planSeq) return;
    S.trainingPlan = d;
    S.trainingPlanLoading = false;
    refreshTrainingPlanModal();
  }).catch((e) => {
    if (token !== S._planSeq) return;
    S.trainingPlan = { error: e.message };
    S.trainingPlanLoading = false;
    refreshTrainingPlanModal();
  });
}
function closeTrainingPlan() {
  S._planSeq = (S._planSeq || 0) + 1;
  S.trainingPlan = null;
  S.trainingPlanLoading = false;
  const m = $('#modalRoot'); if (m) m.innerHTML = '';
}
function planGoCustomer(cid) {
  closeTrainingPlan();
  goCustomer(cid);
}
function planGoCustomers() {
  closeTrainingPlan();
  location.hash = '#/customers';
}
function planOnlyRegion(region) {
  closeTrainingPlan();
  const f = reqFilter('implementation');
  f.region = [region];
  S.reqOpenFilter = '';
  S.reqData = null;
  if (S.route.name !== 'requirements' || S.reqKind !== 'implementation') location.hash = '#/requirements/implementation';
  else render(true);
}
function planNeedText(n) {
  return (n.priority ? '[' + n.priority + '] ' : '') + (n.title || '（未命名需求）');
}
function planGroupLines(g, withHeader) {
  const lines = [];
  if (withHeader) lines.push(`📍 ${g.region}（${g.customer_count} 家客户 / ${g.need_count} 条需求 / 建议 ${g.batch_count} 场${g.p0 ? ' / P0 ' + g.p0 : ''}${g.p1 ? ' / P1 ' + g.p1 : ''}）`);
  (g.batches || []).forEach((b) => {
    lines.push(`  ${b.label}（${b.timing} · ${b.customer_count} 家客户 · ${b.need_count} 条需求）`);
    b.customers.forEach((c) => {
      const meta = [c.grade ? c.grade + ' 级' : '未赋级', c.stage || '实施中', '负责人：' + (c.owner || '未分配')].join(' · ');
      lines.push(`    - ${c.customer_name}（${meta}）：${c.needs.map(planNeedText).join('；')}`);
    });
  });
  return lines;
}
function copyPlanBatch(region, idx) {
  const d = S.trainingPlan;
  if (!d || d.error) return;
  const g = (d.groups || []).find((x) => x.region === region);
  const b = g && (g.batches || []).find((x) => x.index === idx);
  if (!b) return;
  const lines = [`【${region} · ${b.label} · ${b.timing}】`];
  b.customers.forEach((c) => {
    const meta = [c.grade ? c.grade + ' 级' : '未赋级', c.stage || '实施中', '负责人：' + (c.owner || '未分配')].join(' · ');
    lines.push(`- ${c.customer_name}（${meta}）：${c.needs.map(planNeedText).join('；')}`);
  });
  copyText(lines.join('\n'));
}
function copyPlanAll() {
  const d = S.trainingPlan;
  if (!d || d.error) return;
  const lines = [`【同地区培训排期建议】共 ${(d.summary && d.summary.customer_count) || 0} 家客户 / ${(d.summary && d.summary.need_count) || 0} 条待处理需求 / 建议 ${(d.summary && d.summary.batch_count) || 0} 场`];
  const fsum = planFilterSummary(d.filters || {});
  if (fsum) lines.push(`筛选范围：${fsum}`);
  (d.groups || []).forEach((g) => { lines.push(''); lines.push(...planGroupLines(g, true)); });
  const miss = (d.missing && d.missing.customers) || [];
  if (miss.length) {
    lines.push(''); lines.push(`📍 未填写地区（${d.missing.customer_count} 家 / ${d.missing.need_count} 条）：` + miss.map((c) => c.customer_name).join('、'));
  }
  copyText(lines.join('\n'));
}

/* ================================================================
   九、数据接入与设置
================================================================ */
async function loadSettings() {
  S.settings = await api('/api/settings');
  S.setDraft = {
    provider: S.settings.provider, base_url: S.settings.base_url || '', model: S.settings.model || '',
    api_key: '', temperature: S.settings.temperature, max_workers: S.settings.max_workers, sync_workers: S.settings.sync_workers,
    wecom_agent_dir: S.settings.wecom_agent_dir || '', wecom_data_dir: S.settings.wecom_data_dir || '', amap_key: '',
  };
  const curProv = (S.settings.providers || []).find((p) => p.id === S.setDraft.provider) || { models: [] };
  if (!S.setDraft.model && S.setDraft.provider !== 'custom') {
    S.setDraft.model = curProv.default_model || (curProv.models && curProv.models[0]) || '';
  }
  S.modelSync = null;
  S.modelCustom = !!(S.setDraft.model && (curProv.models || []).indexOf(S.setDraft.model) < 0);
  S.testResult = null;
  S.wecomTest = null;
  S.amapTest = null;
}
function setDraft(k, v) { if (S.setDraft) S.setDraft[k] = v; }
function pickProvider(id) {
  const p = (S.settings.providers || []).find((x) => x.id === id);
  if (!p) return;
  S.setDraft.provider = id;
  S.modelSync = null;
  S.modelCustom = false;
  if (id === 'custom') { /* 保留用户手填的 base_url / model */ }
  else {
    S.setDraft.base_url = p.base_url || '';
    S.setDraft.model = p.default_model || (p.models && p.models[0]) || (id === 'mock' ? 'mock' : '');
  }
  S.setDraft.api_key = '';
  S.testResult = null;
  render();
}
function currentProvider() {
  const s = S.settings || {}, d = S.setDraft || {}, provs = s.providers || [];
  return provs.find((p) => p.id === d.provider) || provs[0] || { models: [], model_hint: '' };
}
function modelOptionsForProvider(cur) {
  if (S.modelSync && Array.isArray(S.modelSync.list) && S.modelSync.list.length) return S.modelSync.list.slice();
  return Array.isArray(cur.models) ? cur.models.slice() : [];
}
function pickModelOption(value) {
  if (!S.setDraft) return;
  if (value === '__custom__') {
    S.modelCustom = true;
    S.setDraft.model = '';
    render();
    setTimeout(() => { const el = $('#s-model'); if (el) el.focus(); }, 40);
    return;
  }
  if (value === '') return;
  S.modelCustom = false;
  S.setDraft.model = value;
  render();
}
function modelSyncNoteHtml() {
  const m = S.modelSync;
  if (!m) return '';
  if (m.loading) return '<span class="hint" style="color:var(--brand)"><span class="spin"></span> 正在向服务商请求模型列表…</span>';
  if (m.error) return `<span class="hint" style="color:#B45309">⚠ 未能同步实时模型：${esc(m.error)}。已保留当前列表，也可选「自定义输入…」手动填写。</span>`;
  if (m.message) return `<span class="hint" style="color:#0A7F6E">✓ ${esc(m.message)}</span>`;
  return '';
}
async function syncModelList() {
  if (!S.setDraft || (S.modelSync && S.modelSync.loading)) return;
  const d = S.setDraft, cur = currentProvider();
  const baseline = Array.isArray(cur.models) ? cur.models.slice() : [];
  S.modelSync = { loading: true, list: baseline, message: '', error: '', live: false };
  render();
  let res;
  try {
    res = await api('/api/settings/models', { method: 'POST', body: { provider: d.provider, base_url: d.base_url || '', api_key: d.api_key || '' } });
  } catch (e) {
    S.modelSync = { loading: false, list: baseline, message: '', error: e.message, live: false };
    render();
    toast('同步模型列表失败：' + e.message, 'err');
    return;
  }
  const list = (Array.isArray(res.models) && res.models.length) ? res.models : baseline;
  S.modelSync = { loading: false, list: list, message: res.ok ? (res.message || '') : '', error: res.ok ? '' : (res.error || '同步失败'), live: !!res.live };
  if (res.ok && !S.setDraft.model && list.length) {
    S.setDraft.model = list[0];
    S.modelCustom = false;
  }
  render();
  if (res.ok) toast(res.live ? ('已同步 ' + (res.live_count || 0) + ' 个实时模型') : (res.message || '模型列表已更新'), 'ok');
  else toast('未同步到实时模型：' + (res.error || '未知错误'), 'err');
}

function settingsFormHTML() {
  const s = S.settings, d = S.setDraft, provs = s.providers || [];
  const cur = provs.find((p) => p.id === d.provider) || provs[0] || { model_hint: '', models: [] };
  const isMock = d.provider === 'mock';
  const opts = modelOptionsForProvider(cur);
  const modelVal = String(d.model || '').trim();
  const known = opts.indexOf(modelVal) >= 0;
  const customOpen = !isMock && (S.modelCustom || (!!modelVal && !known) || (!modelVal && opts.length === 0));
  const selVal = isMock ? 'mock' : (customOpen ? '__custom__' : (known ? modelVal : ''));
  const syncLoading = !!(S.modelSync && S.modelSync.loading);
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
      <div class="field full">
        <div class="field-head"><label>模型名称 / 接入点 ID</label>
          <button class="btn sm" id="btnSyncModels" onclick="syncModelList()" ${isMock || syncLoading ? 'disabled' : ''} title="向服务商 GET /models 拉取实时模型列表（需要 API Key）">${syncLoading ? '<span class="spin"></span> 同步中…' : '⟳ 同步模型列表'}</button>
        </div>
        <select class="inp" id="s-model-select" onchange="pickModelOption(this.value)" ${isMock ? 'disabled' : ''}>
          ${isMock ? '' : `<option value="" disabled ${selVal === '' ? 'selected' : ''}>请选择模型…</option>`}
          ${opts.map((m) => `<option value="${esc(m)}" ${selVal === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}
          ${isMock ? '' : `<option value="__custom__" ${selVal === '__custom__' ? 'selected' : ''}>✏️ 自定义输入（模型未在列表中）…</option>`}
        </select>
        ${customOpen ? `<input class="inp" id="s-model" value="${esc(d.model)}" placeholder="输入模型名称或接入点 ID（如 ep-2026…）" oninput="setDraft('model', this.value)" style="margin-top:2px">` : ''}
        <span class="hint">从下拉选择内置常用模型；点「同步模型列表」可向服务商实时拉取（需先填 API Key）；若模型未及时更新或使用火山方舟接入点 ID，请选「自定义输入…」手填。示例：${esc(cur.model_hint || '按服务商控制台填写')}</span>
        ${modelSyncNoteHtml()}
      </div>
      <div class="field"><label>API Key</label>
        <input class="inp mono" id="s-key" type="password" value="${esc(d.api_key)}" placeholder="${s.has_key ? '已保存（' + esc(s.api_key_masked) + '），留空表示不修改' : '粘贴你的 API Key'}" oninput="setDraft('api_key', this.value)" ${isMock ? 'disabled' : ''}>
        <span class="hint">只保存在本机 ${esc(s.data_dir || '数据目录')}/settings.json（权限 600），不会上传。</span></div>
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
    if (d.provider !== 'mock' && !String(d.model || '').trim()) { toast('请先选择或填写模型名称', 'err'); return; }
    const isWin = S.settings && S.settings.platform === 'win32';
    const body = { provider: d.provider, base_url: d.base_url, model: d.model, temperature: d.temperature, max_workers: d.max_workers };
    if (isWin) { body.wecom_agent_dir = d.wecom_agent_dir || ''; body.wecom_data_dir = d.wecom_data_dir || ''; }
    if (d.api_key && d.api_key.trim()) body.api_key = d.api_key.trim();
    if (d.provider === 'custom') body.base_url = d.base_url;
    S.settings = await api('/api/settings', { method: 'POST', body: body });
    // 重新读取表单（保留输入，清空 key）
    const keep = { provider: S.setDraft.provider, base_url: S.settings.base_url, model: S.settings.model, temperature: S.settings.temperature, max_workers: S.settings.max_workers,
      wecom_agent_dir: S.settings.wecom_agent_dir || '', wecom_data_dir: S.settings.wecom_data_dir || '', amap_key: '' };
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
  const ready = !!(p.agent_dir && p.data_dir);
  const autoTip = ready
    ? '<div class="result-box ok" style="margin-top:10px">✅ <b>已自动识别并配置</b>，无需手动填写目录；保持企业微信桌面端已登录即可。</div>'
    : `<div class="result-box info" style="margin-top:10px">系统会自动搜索并配置目录${p.agent_dir ? '' : '（暂未找到内置 wecom-agent，请确认使用的是 Windows 免安装压缩包）'}${p.data_dir ? '' : '（暂未找到企业微信数据目录，请先打开并登录企业微信桌面端，再点「重新自动识别」）'}。</div>`;
  return `
  <div class="card" style="margin-bottom:16px">
    <div class="card-h"><h3>Windows 数据源 · wecom-agent（自动配置）</h3><span class="cap">${w.ok ? '<span class="badge green">已就绪</span>' : '<span class="badge amber">未就绪</span>'}</span></div>
    <div class="kv"><span>wecom-agent 目录（自动识别）</span><b style="font-size:11.5px;word-break:break-all">${esc(p.agent_dir || '未找到')}</b></div>
    <div class="kv"><span>企业微信数据目录（自动识别）</span><b style="font-size:11.5px;word-break:break-all">${esc(p.data_dir || '未找到')}</b></div>
    ${autoTip}
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">
      <button class="btn" onclick="autoDetectWecomSource()">⟳ 重新自动识别</button>
      <button class="btn primary" id="btnTestWecom" onclick="testWecomSource()">⚡ 检测数据源（读取 1 次企微）</button>
    </div>
    <div id="wecomTestResult">${wecomTestHTML()}</div>
    <details style="margin-top:12px">
      <summary style="cursor:pointer;font-size:12.5px;color:var(--ink2);font-weight:600">高级：手动指定目录（一般不用填）</summary>
      <div class="form-grid" style="margin-top:10px">
        <div class="field full"><label>wecom-agent 目录（仓库根目录）</label>
          <input class="inp mono" id="s-wagent" value="${esc(d.wecom_agent_dir || '')}" placeholder="留空即可自动识别" oninput="setDraft('wecom_agent_dir', this.value)">
          <span class="hint">目录下要有 decrypt\\windows\\run.ps1。留空时自动使用内置 vendor\\wecom-agent。</span></div>
        <div class="field full"><label>企业微信数据目录（含 message.db 的账号目录）</label>
          <input class="inp mono" id="s-wdata" value="${esc(d.wecom_data_dir || '')}" placeholder="留空即可自动识别" oninput="setDraft('wecom_data_dir', this.value)">
          <span class="hint">留空时自动读取注册表 DataLocationPath（支持迁移到 D 盘等）和 文档\\WXWork，多个账号自动选最近活跃的账号。</span></div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <button class="btn" onclick="saveWecomSource()">保存手动目录</button>
      </div>
    </details>
    <div class="note" style="margin-top:10px;font-size:11.5px;white-space:pre-wrap">${esc(w.text || '')}</div>
  </div>`;
}

async function autoDetectWecomSource() {
  try {
    S.settings = await api('/api/settings/auto-wecom', { method: 'POST', body: {} });
    S.setDraft.wecom_agent_dir = S.settings.wecom_agent_dir || '';
    S.setDraft.wecom_data_dir = S.settings.wecom_data_dir || '';
    S.wecomTest = null;
    await refreshStatus();
    render();
    const p = S.settings.wecom_paths || {};
    if (p.agent_dir && p.data_dir) toast('已自动识别并配置数据源', 'ok');
    else toast('暂未找到企业微信数据目录，请先登录企业微信桌面端再试', 'err');
  } catch (e) { toast(e.message, 'err'); }
}

async function saveWecomSource() {
  const d = S.setDraft;
  try {
    S.settings = await api('/api/settings', { method: 'POST', body: { wecom_agent_dir: d.wecom_agent_dir || '', wecom_data_dir: d.wecom_data_dir || '', wecom_manual: true } });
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
    const cur = S.settings || {};
    const changed = (d.wecom_agent_dir || '') !== (cur.wecom_agent_dir || '') || (d.wecom_data_dir || '') !== (cur.wecom_data_dir || '');
    if (changed) {
      S.settings = await api('/api/settings', { method: 'POST', body: { wecom_agent_dir: d.wecom_agent_dir || '', wecom_data_dir: d.wecom_data_dir || '', wecom_manual: true } });
    }
    S.wecomTest = await api('/api/settings/test-wecom', { method: 'POST', body: {} });
    S.settings = await api('/api/settings');
  } catch (e) { S.wecomTest = { ok: false, text: e.message }; }
  if (S.wecomTest.ok) toast('数据源检测通过', 'ok'); else toast('检测失败', 'err');
  render();
}

function amapTestHTML() {
  const r = S.amapTest;
  if (!r) return '';
  if (r.ok) return `<div class="result-box ok">✅ ${esc(r.message || '高德 Key 可用')}（经纬度 ${esc(String(r.lng || ''))}, ${esc(String(r.lat || ''))} · ${esc(r.level || '')}）${S.setDraft && String(S.setDraft.amap_key || '').trim() ? '，记得点「保存地图 Key」保存' : ''}</div>`;
  return `<div class="result-box err">❌ 高德 Key 检测失败：${esc(r.error || '未知错误')}</div>`;
}

function mapSettingsCardHTML() {
  const s = S.settings, d = S.setDraft || {};
  return `<div class="card" style="margin-bottom:16px">
    <div class="card-h"><h3>客户地图 · 高德地址解析</h3><span class="cap">${s.has_amap_key ? '高德 Web 服务 Key 已保存：' + esc(s.amap_key_masked) : '未配置高德 Key（可先用区县 / 市级近似定位）'}</span></div>
    <div class="form-grid">
      <div class="field full"><label>高德 Web 服务 Key（可选）</label>
        <input class="inp mono" id="s-amap-key" type="password" value="${esc(d.amap_key || '')}" placeholder="${s.has_amap_key ? '已保存（' + esc(s.amap_key_masked) + '），留空表示不修改' : '粘贴高德开放平台「Web 服务」Key'}" oninput="setDraft('amap_key', this.value)">
        <span class="hint">客户地图底图与离线区县 / 城市近似定位<b>无需 Key</b>；配置后可在客户地图把详细地址精准解析到街道 / 门牌。申请方式：高德开放平台 → 控制台 → 应用管理 → 我的应用 → 添加 Key → 服务平台选<b>「Web 服务」</b>。Key 只保存在本机 ${esc(s.data_dir || '数据目录')}/settings.json（权限 600），不会上传。</span></div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">
      <button class="btn primary" onclick="saveMapKey()">保存地图 Key</button>
      <button class="btn" id="btnTestAmap" onclick="testAmapKey()">⚡ 测试高德 Key</button>
      ${s.has_amap_key ? '<button class="btn" onclick="clearMapKey()">清除地图 Key</button>' : ''}
      <a class="btn" href="#/map">打开客户地图 →</a>
    </div>
    <div id="amapTestResult">${amapTestHTML()}</div>
    <div class="note" style="margin-top:10px;font-size:11.5px">高德个人开发者 Web 服务 Key 有免费日调用额度，足够日常客户地址解析；批量精准解析按约 5 次/秒限速并缓存结果，只有客户地址变化后才会重新调用。未配置 Key 时，系统按详细地址 / 地区里的省市区县名称匹配到区县或城市中心（近似分布）。</div>
  </div>`;
}

async function saveMapKey() {
  const key = String((S.setDraft && S.setDraft.amap_key) || '').trim();
  if (!key) { toast('请先填写高德 Web 服务 Key', 'err'); return; }
  try {
    S.settings = await api('/api/settings', { method: 'POST', body: { amap_key: key } });
    S.setDraft.amap_key = '';
    S.amapTest = null;
    S.mapData = null;
    toast('高德地图 Key 已保存', 'ok');
    render();
  } catch (e) { toast(e.message, 'err'); }
}
async function clearMapKey() {
  if (!confirm('确定清除已保存的高德 Web 服务 Key 吗？清除后客户地图将退回区县 / 市级近似定位。')) return;
  try {
    S.settings = await api('/api/settings', { method: 'POST', body: { clear_amap_key: true } });
    S.setDraft.amap_key = '';
    S.amapTest = null;
    S.mapData = null;
    toast('高德地图 Key 已清除', 'ok');
    render();
  } catch (e) { toast(e.message, 'err'); }
}
async function testAmapKey() {
  const btn = $('#btnTestAmap');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 测试中…'; }
  try {
    const key = String((S.setDraft && S.setDraft.amap_key) || '').trim();
    S.amapTest = await api('/api/map/test', { method: 'POST', body: { key: key } });
  } catch (e) {
    S.amapTest = { ok: false, error: e.message };
  }
  const box = $('#amapTestResult');
  if (box) box.innerHTML = amapTestHTML();
  if (btn) { btn.disabled = false; btn.innerHTML = '⚡ 测试高德 Key'; }
  if (S.amapTest.ok) toast('高德 Key 检测通过', 'ok'); else toast('高德 Key 检测失败：' + S.amapTest.error, 'err');
}

function vSettings() {
  const s = S.settings;
  if (!s) return '';
  const w = s.wecom || {};
  const st = S.status || {};
  const ls = st.last_sync;
  const isWin = s.platform === 'win32';
  const isMacApp = s.platform === 'darwin' && s.packaged;
  const step1 = isWin
    ? '<b>Windows 数据源 wecom-agent 已内置</b><span>压缩包已内置 wecom-agent，启动后会自动识别内置目录和企业微信数据目录（支持安装在 D 盘等非默认位置，多账号自动选最近活跃账号），无需手动填写；<b>管理员身份运行也可正常使用</b>。只需保持企业微信桌面端登录在线。</span>'
    : (isMacApp
      ? '<b>数据源已内置</b><span>本应用已内置 wecom-local，无需另行安装。请到 <b>系统设置 → 隐私与安全性 → 完全磁盘访问权限</b> 中开启「客户洞察分析系统」，并保持企业微信桌面端登录在线；如未授权，应用启动时会弹出窗口引导。</span>'
      : '<b>安装企微读取工具 wecom-local</b><span>从 GitHub 安装 wecom-local 并放到 ~/.local/bin/wecom-local；保持企业微信桌面端登录在线。</span>');
  const step2 = isWin
    ? '<b>启动本系统</b><span>直接双击解压目录里的 <b>客户洞察分析系统.exe</b> 即可，无需终端或浏览器输入地址；打开后到上方「Windows 数据源」点「检测数据源」确认就绪（目录已自动配置）。</span>'
    : (isMacApp
      ? '<b>启动本系统</b><span>直接双击「应用程序」里的 <b>客户洞察分析系统</b> 即可，无需终端或浏览器输入地址。首次或未授权时按「权限与数据源」窗口操作，授权后回到窗口点「重新检测」。</span>'
      : '<b>启动本系统</b><span>在项目目录执行 <b>python3 app/server.py</b>，浏览器打开 http://127.0.0.1:8765 。系统无需安装任何第三方 Python 依赖。</span>');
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
  ${mapSettingsCardHTML()}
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
        <div class="step-row"><div class="no">5</div><div><b>开始分析</b><span>工作台点「同步今日并分析」一步到位；或单独点「分析 Top 20 活跃客户」/「分析全部客户」批量分析，也可在客户 360 里单客户「立即分析」；分析结果含实施需求 / 产品功能需求 / 竞品信号 / 情绪 / 健康分。</span></div></div>
      </div>
    </div>
  </div>`;
}

/* ================================================================
   帮助文档 · 首次启动引导
================================================================ */
function helpModalHtml() {
  return `<div class="modal-mask" onclick="if(event.target===this) closeHelp()">
    <div class="modal help-modal" role="dialog" aria-modal="true" aria-label="使用帮助">
      <div class="help-head">
        <div>
          <span class="badge indigo">使用帮助</span>
          <h3>客户洞察分析系统 · 使用指南</h3>
          <p>把企微客户群聊天记录变成客户健康度、实施培训需求与产品功能需求；数据与 API Key 只保存在本机。</p>
        </div>
        <button class="help-x" onclick="closeHelp()" title="关闭">×</button>
      </div>
      <div class="help-body">
        <div class="help-overview">
          <div><b>工作台总览</b><span>全局客户健康度、风险与需求概览</span></div>
          <div><b>客户列表</b><span>客户档案、筛选、批量导入（含详细地址）、导出与列宽拖拽</span></div>
          <div><b>客户地图</b><span>按详细地址展示客户地理分布、区域 TOP 与定位完整度</span></div>
          <div><b>客户 360</b><span>单客户 AI 画像、KP、会话纪要与原话定位</span></div>
          <div><b>实施培训需求</b><span>培训需求看板、按地区智能排期</span></div>
          <div><b>产品功能需求</b><span>需求看板、客服提单识别、相似需求汇总、飞书需求单</span></div>
          <div><b>群内工单识别</b><span>聊天中 Bug + 客服已提工单识别、处理结果跟踪、超时未反馈标识与筛选</span></div>
          <div><b>数据接入与设置</b><span>企微同步、模型 API Key、测试连接</span></div>
        </div>
        <div class="help-sec">
          <h4>① 先准备客户清单（推荐）</h4>
          <p>进入 <b>客户列表 → 批量导入客户信息</b>，上传 Excel（.xlsx / .xlsm）或 CSV / TSV。系统按 <b>客户ID</b> 匹配已有客户，建议至少准备以下列：</p>
          <div class="guide-table">
            <div class="gt-row gt-head"><span>客户ID</span><span>客户名称</span><span>实施负责人</span><span>客户等级</span><span>实施状态</span><span>客户地区</span></div>
            <div class="gt-row"><span>10023881</span><span>示例客户</span><span>张三</span><span>S</span><span>实施中</span><span>深圳宝安</span></div>
          </div>
          <p class="help-note">等级支持 S / A / B / C / K / D；实施状态支持 实施中 / 已验收；地区可填「深圳宝安」「深圳福田」等，用于客户筛选、看板筛选和同地区培训排期。留空的单元格保持原值，未列出的客户不受影响；客户列表里可直接下载 Excel 模板。如果要在「客户地图」看地址分布，请在表格里再加一列 <b>详细地址</b>（如「广东省深圳市宝安区新安街道兴东社区 68 号」，兼容列名 客户地址 / 公司地址 / 办公地址 / 地址）。客户列表的列宽可拖拽表头右侧竖线拉长 / 缩短（双击竖线恢复默认），排序时列宽和间距保持稳定，不会跳动。</p>
        </div>
        <div class="help-sec">
          <h4>② 配置模型 API Key（开启 AI 分析）</h4>
          <ol class="help-steps">
            <li>打开左侧 <b>数据接入与设置</b>，在「模型 API 配置」里选择服务商。</li>
            <li>在 <b>模型名称 / 接入点 ID</b> 下拉里选择模型；也可点「同步模型列表」从服务商实时拉取（需先填 API Key）；列表里没有最新模型时，选「自定义输入…」手动填写。</li>
            <li>粘贴该服务商控制台申请的 <b>API Key</b>（豆包 · 火山方舟、DeepSeek、OpenAI、通义千问等均可；Key 只保存在本机 settings.json，不会上传）。</li>
            <li>点击 <b>保存设置</b>，再点 <b>测试连接</b>，看到「连接成功」即可开始分析。</li>
          </ol>
          <p class="help-note">只想先体验功能：服务商选「演示模型（Mock）」，无需 API Key，但不会调用真实模型。火山方舟的接入点 ID（ep-…）请用「自定义输入」填写。</p>
        </div>
        <div class="help-sec">
          <h4>③ 同步企微聊天记录并分析</h4>
          <ol class="help-steps">
            <li>保持企业微信桌面端登录。每次使用点右上角 <b>同步今日</b>，或到设置页选择「自定义拉取范围」拉取近 7 天 / 近 30 天 / 全部历史。</li>
            <li>点 <b>同步今日并分析</b> 一步完成；也可在工作台点「分析 Top 20 活跃客户」或「分析全部客户」。</li>
            <li>分析完成后在 <b>客户 360</b> 查看主要 KP、健康分、竞品信号、情绪与会话纪要；在 <b>实施培训需求 / 产品功能需求</b> 看板按时间、客户ID / 名称、等级、实施状态、实施负责人、地区筛选。产品功能需求会自动识别聊天中领星客服 / 顾问是否已回复帮客户提需求（<b>客服已提需求</b> / <b>待提需求</b>，可点击查看客服回复原话），支持相似需求汇总；实施培训需求支持「智能按地区排期」。</li>
            <li><b>群内工单识别：</b>分析时自动从群聊识别客户反馈的 Bug、严重程度（高 / 中 / 低）以及领星客服 / 实施是否明确回复已提工单，记录 Bug 问题与提出时间；后续分析会从新聊天记录里更新工单处理结果（如已修复、下个版本修复、已排期、处理中、无法复现等）。高严重度超过 7 天 / 中严重度超过 14 天仍未反馈会标记「超时未反馈」，默认按严重程度从高到低排序；看板支持按客户ID / 名称 / Bug 关键词 / 工单号搜索及严重程度、处理结果、超时未反馈、客户等级、实施状态、实施负责人、地区等多选筛选，并可跳转查看客户原话、客服提单回复与处理结果回复。</li>
          </ol>
        </div>
        <div class="help-sec">
          <h4>④ 客户地图看板（地址分布）</h4>
          <ol class="help-steps">
            <li>到 <b>客户列表 → 批量导入客户信息</b> 上传带 <b>详细地址</b> 列的表格；也可在客户 360 的详细地址输入框里直接修改。</li>
            <li>打开左侧 <b>客户地图</b>：系统按地址自动定位并在地图上显示标记，按客户等级着色、支持点聚合、区域分布 TOP（点击可定位到该区域）与未定位客户清单；筛选栏与工作台一致（等级 / 实施状态 / 负责人 / 地区 / 使用板块 / 业务情况 / 健康状态，全部支持多选和搜索详细地址）。</li>
            <li><b>定位精度：</b>未配置高德 Key 时，系统用内置全国省 / 市 / 区县中心点做<b>区县级或市级近似定位</b>（未填详细地址的客户退回「地区」近似），开箱即用。</li>
            <li><b>精准到街道 / 门牌（可选）：</b>到「数据接入与设置 → 客户地图 · 高德地址解析」填入高德开放平台 <b>「Web 服务」Key</b> 并保存、测试；再回客户地图点「精准解析地址」，系统会在后台批量解析并缓存结果（约 5 次/秒限速）。</li>
          </ol>
        </div>
        <div class="help-sec">
          <h4>⑤ 常见问题</h4>
          <ul class="help-faq">
            <li><b>企微数据源未就绪 / 拉取被拒绝：</b>macOS 需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」中授权「客户洞察分析系统」；重新安装后需删除旧条目并重新添加 App。Windows 免安装压缩包已内置 wecom-agent（含管理员兼容补丁），会自动识别安装目录和企业微信数据目录，管理员身份也可直接运行；请确认企业微信桌面端已登录，再到「数据接入与设置」点「重新自动识别」或「检测数据源」。如果提示数据目录缺少 message.db，请先登录企业微信。</li>
            <li><b>分析失败：</b>先到「数据接入与设置」确认模型名称、Base URL、API Key 正确，并点「测试连接」；提示限流时降低「分析并发数」。</li>
            <li><b>模型列表同步失败：</b>部分服务商不提供 /models 接口，或 Key 尚未填写；可直接使用内置常用模型，或选「自定义输入…」手动填写。</li>
            <li><b>导入匹配不到客户：</b>只认客户ID，不按名称猜测；请确认表格里的客户ID与企微群名识别出的 ID 一致。</li>
            <li><b>客户地图上没有某个客户：</b>检查客户 360 是否填写了「详细地址」或「地区」；若地址是英文或小地名暂时识别不了，可配置高德 Web 服务 Key 后点「精准解析地址」。地图底图需要联网（高德瓦片）。</li>
            <li><b>如何检查更新 / 升级：</b>系统启动时会自动向 GitHub 查询项目的最新 Release 版本；如果发现比当前版本更新的版本，右上角「⬆ 检查更新」按钮会高亮显示新版本号，页面顶部也会出现新版本横幅。点击按钮或横幅里的「前往 GitHub 下载」会打开系统浏览器跳转到 GitHub 最新 Release 页面，按页面说明下载对应安装包即可。平时点击该按钮可手动重新检查；若提示「无法连接 GitHub」，请检查网络或稍后重试。更新提示以 GitHub 上已发布的 Release 为准。</li>
          </ul>
        </div>
        <div class="help-sign">—— 领星小文</div>
      </div>
      <div class="help-foot">
        <button class="btn" onclick="helpNavigate('#/customers', true)">去客户列表导入</button>
        <button class="btn" onclick="helpNavigate('#/settings')">去配置模型</button>
        <button class="btn primary" onclick="closeHelp()">我知道了</button>
      </div>
    </div>
  </div>`;
}
function openHelp() {
  const m = $('#modalRoot');
  if (m) m.innerHTML = helpModalHtml();
}
function closeHelp() {
  const m = $('#modalRoot');
  if (m) m.innerHTML = '';
}
function helpNavigate(hash, openImport) {
  closeHelp();
  if (openImport) openImportModal();
  if (location.hash === hash) render(); else location.hash = hash;
}

function onboardingModalHtml() {
  return `<div class="modal-mask" onclick="if(event.target===this) closeOnboarding()">
    <div class="modal onboarding-modal" role="dialog" aria-modal="true" aria-label="首次使用引导">
      <div class="onboard-head">
        <span class="onboard-badge">👋 首次使用引导</span>
        <h3>欢迎使用客户洞察分析系统</h3>
        <p>先花 1 分钟完成下面 3 步准备，后续筛选客户和分析聊天记录会更准确。</p>
      </div>
      <div class="onboard-steps">
        <div class="onboard-step">
          <div class="no">1</div>
          <div class="ob-body">
            <b>先导入客户清单（推荐）</b>
            <p>到「客户列表 → 批量导入客户信息」上传 Excel / CSV，建议包含：<b>客户ID、客户名称、实施负责人、客户等级、实施状态、客户地区</b>；需要在地图看分布可再加 <b>详细地址</b>。补全负责人、等级和地区后，才能按这些条件筛选客户、看板统计和安排同地区培训。</p>
            <div class="onboard-fields"><span>客户ID</span><span>实施负责人</span><span>客户等级</span><span>客户地区</span><span>详细地址</span><span>实施状态</span><span>客户名称</span></div>
            <button class="btn primary sm" onclick="onboardingGoImport()">去客户列表导入 →</button>
          </div>
        </div>
        <div class="onboard-step">
          <div class="no">2</div>
          <div class="ob-body">
            <b>配置模型 API Key，开启 AI 分析</b>
            <p>进入「数据接入与设置」→ 选服务商 → 在模型下拉中选择（或点「同步模型列表」/「自定义输入」）→ 粘贴 API Key → 点「保存设置」和「测试连接」。API Key 只保存在本机，不会上传。</p>
            <button class="btn sm" onclick="onboardingGoSettings()">去配置 API Key →</button>
          </div>
        </div>
        <div class="onboard-step">
          <div class="no">3</div>
          <div class="ob-body">
            <b>同步聊天记录并开始分析</b>
            <p>点右上角「同步今日」或设置页「自定义拉取范围」拉取聊天记录，再点「同步今日并分析」/「分析全部客户」。结果会显示在客户 360 和实施培训需求、产品功能需求看板。</p>
          </div>
        </div>
      </div>
      <div class="modal-actions onboard-foot">
        <span class="onboard-tip">随时可以点右上角「📖 帮助」再次查看这份指南</span>
        <button class="btn" onclick="closeOnboarding()">稍后再说</button>
      </div>
    </div>
  </div>`;
}
function dismissOnboarding(mark) {
  const m = $('#modalRoot');
  if (m) m.innerHTML = '';
  if (mark && S.status && !S.status.onboarding_seen) {
    S.status.onboarding_seen = true;
    api('/api/onboarding/seen', { method: 'POST', body: {} }).catch(() => {});
  }
}
function closeOnboarding() { dismissOnboarding(true); }
function maybeShowOnboarding() {
  if (!S.status || S.status.onboarding_seen !== false) return;
  const m = $('#modalRoot');
  if (!m || m.innerHTML.trim()) return;
  m.innerHTML = onboardingModalHtml();
}
async function onboardingGoImport() {
  dismissOnboarding(true);
  openImportModal();
  if (location.hash === '#/customers') await render(); else location.hash = '#/customers';
}
async function onboardingGoSettings() {
  dismissOnboarding(true);
  if (location.hash === '#/settings') await render(); else location.hash = '#/settings';
}

/* ================================================================
   十、GitHub 更新检测与提示
================================================================ */
const UPDATE_LATEST_FALLBACK = 'https://github.com/lingxingwen-bot/lingxing-customer-insight/releases/latest';

function openExternalUrl(url) {
  const nativeOpen = !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.openExternal);
  if (nativeOpen) {
    window.webkit.messageHandlers.openExternal.postMessage(url);
    return true;
  }
  const w = window.open(url, '_blank');
  return !!w;
}

function _updateGetDismissed() {
  if (S.updateBannerDismissed) return S.updateBannerDismissed;
  try { return sessionStorage.getItem('ci_update_dismissed') || ''; } catch (e) { return ''; }
}

function dismissUpdateBanner() {
  const u = S.update || {};
  S.updateBannerDismissed = u.latest_version || '1';
  try { sessionStorage.setItem('ci_update_dismissed', S.updateBannerDismissed); } catch (e) {}
  renderUpdateUI();
}

function renderUpdateUI() {
  const btn = $('#btnUpdate');
  const banner = $('#updateBanner');
  const u = S.update || {};
  if (btn) {
    btn.disabled = !!S.updateChecking;
    btn.classList.remove('has-update');
    if (S.updateChecking) {
      btn.innerHTML = '<span class="spin"></span> 检查中…';
      btn.title = '正在检查 GitHub 最新版本…';
    } else if (u.ok && u.has_update) {
      btn.innerHTML = '⬆ 新版本 v' + esc(u.latest_version || '');
      btn.classList.add('has-update');
      btn.title = '发现新版本 v' + (u.latest_version || '') + '（当前 v' + (u.current_version || '') + '），点击前往 GitHub 下载';
    } else if (u.ok) {
      btn.innerHTML = '⬆ 检查更新';
      btn.title = '当前已是最新版本 v' + (u.current_version || '') + '，点击可重新检查';
    } else {
      btn.innerHTML = '⬆ 检查更新';
      btn.title = u.error ? ('上次检查失败：' + u.error + '（点击重试）') : '检查 GitHub 最新版本';
    }
  }
  if (!banner) return;
  const dismissed = _updateGetDismissed();
  if (u.ok && u.has_update && dismissed !== String(u.latest_version || '')) {
    const name = u.release_name ? (' · ' + esc(u.release_name)) : '';
    banner.innerHTML = `<div class="ub-inner">
      <span class="ub-ico">🎉</span>
      <div class="ub-txt"><b>发现新版本 v${esc(u.latest_version || '')}</b>（当前 v${esc(u.current_version || '')}）${name}<br>点击右侧按钮会打开系统浏览器，跳转到 GitHub 最新 Release 页面下载最新安装包。</div>
      <div class="ub-actions">
        <button class="btn sm primary" onclick="openUpdateRelease()">⬆ 前往 GitHub 下载</button>
        <button class="btn sm" onclick="dismissUpdateBanner()">稍后</button>
      </div>
    </div>`;
    banner.classList.add('show');
  } else {
    banner.innerHTML = '';
    banner.classList.remove('show');
  }
}

function openUpdateRelease() {
  const u = S.update || {};
  const url = u.release_url || u.download_url || UPDATE_LATEST_FALLBACK;
  const opened = openExternalUrl(url);
  if (!opened) {
    toast('浏览器拦截了新窗口，请允许弹窗后再次点击更新按钮', 'err');
    return;
  }
  if (u.latest_version) toast('已打开 GitHub 新版本 v' + u.latest_version + ' 下载页面，请按页面说明下载安装', 'ok');
  else toast('已打开 GitHub 最新版本下载页面', 'ok');
}

async function checkUpdate(force, opts) {
  opts = opts || {};
  if (S.updateChecking) return S.update;
  S.updateChecking = true;
  renderUpdateUI();
  let res = null;
  try {
    const r = await api('/api/update/check' + (force ? '?force=1' : ''));
    if (r && typeof r === 'object') res = r;
    else res = { ok: false, current_version: (S.status && S.status.version) || '', error: '更新检查返回格式异常' };
  } catch (e) {
    res = { ok: false, current_version: (S.status && S.status.version) || '', error: (e && e.message) || '网络请求失败' };
  }
  S.update = res;
  S.updateChecking = false;
  renderUpdateUI();
  if (res.ok && res.has_update && opts.startup) {
    const key = 'ci_update_prompted_' + (res.latest_version || '');
    let prompted = false;
    try { prompted = sessionStorage.getItem(key) === '1'; } catch (e) {}
    if (!prompted) {
      try { sessionStorage.setItem(key, '1'); } catch (e) {}
      toast('发现新版本 v' + res.latest_version + '，点击右上角「⬆ 新版本」可前往 GitHub 下载', 'ok');
    }
  }
  if (opts.notify) {
    if (res.ok && res.has_update) toast('发现新版本 v' + res.latest_version + '，可点击更新', 'ok');
    else if (res.ok) toast('当前已是最新版本 v' + res.current_version, 'ok');
    else toast('检查更新失败：' + (res.error || '请检查网络后重试'), 'err');
  }
  return res;
}

async function onUpdateClick() {
  const u = S.update || {};
  if (!S.updateChecking && u.ok && u.has_update) { openUpdateRelease(); return; }
  const res = await checkUpdate(true, { notify: false });
  if (!res) return;
  if (res.ok && res.has_update) { openUpdateRelease(); return; }
  if (res.ok) toast('当前已是最新版本 v' + res.current_version, 'ok');
  else toast('检查更新失败：' + (res.error || '请检查网络后重试'), 'err');
}

/* ================================================================
   十一、启动
================================================================ */
async function boot() {
  await refreshStatus();
  const s = S.status || {};
  const running = (s.last_sync_job && s.last_sync_job.status === 'running') ? s.last_sync_job
    : ((s.last_analyze_job && s.last_analyze_job.status === 'running') ? s.last_analyze_job : null);
  if (running) startPolling(running.id, running.type);
  await render();
  maybeShowOnboarding();
  checkUpdate(false, { startup: true });
}

window.addEventListener('hashchange', () => { S.filterOpen = ''; S.reqOpenFilter = ''; S.ticketOpenFilter = ''; render(); });
window.addEventListener('scroll', syncChatBackTop, { passive: true });
window.addEventListener('resize', syncChatBackTop, { passive: true });
document.addEventListener('click', closeFilterMenus);
document.addEventListener('click', closeReqFilterMenus);
document.addEventListener('click', closeTicketFilterMenus);
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    const root = $('#modalRoot');
    if (root && root.querySelector('.onboarding-modal')) { closeOnboarding(); return; }
    if (root && root.querySelector('.help-modal')) { closeHelp(); return; }
    if (S.filterOpen) { closeFilterMenus(); return; }
    if (S.reqOpenFilter) { closeReqFilterMenus(); return; }
    if (S.ticketOpenFilter) { closeTicketFilterMenus(); return; }
  }
  const modalOpen = !!(document.getElementById('modalRoot') && document.getElementById('modalRoot').children.length);
  if (e.key === '/' && !modalOpen && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '')) {
    e.preventDefault(); focusCustomerSearch();
  }
});
boot();
