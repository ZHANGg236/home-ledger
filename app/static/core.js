/* 家和账房 · 核心：工具、会话、外壳与首页 */
'use strict';

const API = '/api/v1';
const TOKEN_KEY = 'homeledger_token';
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const ICONS = {
  home: '<path d="M3 10.7 12 3l9 7.7"/><path d="M5.2 9.4V21h13.6V9.4"/><path d="M9.5 21v-6.2h5V21"/>',
  ledger: '<path d="M5 4.5h14a1 1 0 0 1 1 1V21H6a2 2 0 0 1-2-2V5.5a1 1 0 0 1 1-1Z"/><path d="M4 17.2h16"/><path d="M8 8h7M8 11.5h5"/>',
  sparkles: '<path d="M12 3.5l1.5 4.2 4.2 1.5-4.2 1.5L12 15l-1.5-4.3L6.3 9.2l4.2-1.5L12 3.5Z"/><path d="M18.4 15.2l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z"/><path d="M5.2 14.5l.6 1.7 1.7.6-1.7.6-.6 1.7-.6-1.7-1.7-.6 1.7-.6.6-1.7Z"/>',
  bell: '<path d="M18 9a6 6 0 1 0-12 0c0 6-2 6.5-2 8h16c0-1.5-2-2-2-8Z"/><path d="M10 20.2a2.2 2.2 0 0 0 4 0"/>',
  users: '<path d="M16 20v-1.6a3.8 3.8 0 0 0-3.8-3.8H6.8A3.8 3.8 0 0 0 3 18.4V20"/><circle cx="9.5" cy="7.8" r="3.3"/><path d="M21 20v-1.7a3.8 3.8 0 0 0-2.8-3.6"/><path d="M15.7 4.6a3.3 3.3 0 0 1 0 6.4"/>',
  settings: '<circle cx="12" cy="12" r="3.1"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 8.98 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15.04a1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 8.98a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 8.96 4.6 1.7 1.7 0 0 0 9.99 3.04V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V9a1.7 1.7 0 0 0 1.56 1.03H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.56 1.03Z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="10.8" cy="10.8" r="6.6"/><path d="m16 16 4.2 4.2"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0"/><path d="M12 17.5V21M9 21h6"/>',
  send: '<path d="m21 3-7.2 18-3.3-7.5L3 10.2 21 3Z"/><path d="M10.5 13.5 21 3"/>',
  chevronRight: '<path d="m9 5 7 7-7 7"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  arrowUpRight: '<path d="M7 17 17 7M8 7h9v9"/>',
  arrowUp: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  arrowDown: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17"/>',
  wallet: '<path d="M4 7.5A2.5 2.5 0 0 1 6.5 5H19a1 1 0 0 1 1 1v13H6a2 2 0 0 1-2-2V7.5Z"/><path d="M4 8h14"/><path d="M16 13h4M16 16h4"/><circle cx="16.2" cy="13" r="2.2"/>',
  lock: '<rect x="4.5" y="10" width="15" height="10.5" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/><path d="M12 14v2.5"/>',
  eye: '<path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.7"/>',
  eyeOff: '<path d="M3 3l18 18"/><path d="M10.6 6.2A10.8 10.8 0 0 1 12 6c6 0 9.5 6 9.5 6a16.4 16.4 0 0 1-3.2 3.7"/><path d="M6.1 6.1C3.9 7.8 2.5 12 2.5 12s3.5 6 9.5 6a10 10 0 0 0 4-.8"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V16"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 19.5h16"/>',
  refresh: '<path d="M20 7v5h-5"/><path d="M19.2 12a7.5 7.5 0 1 0-.9 4.6"/>',
  check: '<path d="m5 12.5 4.2 4.2L19 7"/>',
  alert: '<path d="M12 3 2.8 20h18.4L12 3Z"/><path d="M12 9v5M12 17.2v.2"/>',
  creditCard: '<rect x="2.8" y="5" width="18.4" height="14" rx="2"/><path d="M3 9.8h18"/><path d="M7 15h4"/>',
  target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1"/>',
  repeat: '<path d="M4 9V7a3 3 0 0 1 3-3h10l3 3"/><path d="m17 4 3 3-3 3"/><path d="M20 15v2a3 3 0 0 1-3 3H7l-3-3"/><path d="m7 20-3-3 3-3"/>',
  shield: '<path d="M12 3 20 6v5.5c0 5-3.4 8.3-8 9.5-4.6-1.2-8-4.5-8-9.5V6l8-3Z"/><path d="m8.5 12 2.3 2.3 4.7-4.7"/>',
  trash: '<path d="M4 7h16M9 7V4.5h6V7M6.5 7l1 13.5h9L17.5 7"/><path d="M10 11v5.5M14 11v5.5"/>',
  edit: '<path d="M4 20h4l11-11-4-4L4 16v4Z"/><path d="m13.5 6.5 4 4"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5.2l3.2 2"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  camera: '<path d="M4 7h3l1.5-2h7L17 7h3a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1Z"/><circle cx="12" cy="12.7" r="3.3"/>',
  file: '<path d="M6 3h8l4 4v14H6V3Z"/><path d="M14 3v5h5"/><path d="M9 12h6M9 15.5h6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.2"/>',
  logout: '<path d="M10 4H5.5A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H10"/><path d="M14 8l4 4-4 4M18 12H8"/>',
  message: '<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9.6 9.6 0 0 1-3.8-.9L3 21l1.9-5a8.4 8.4 0 0 1-.9-3.8 8.4 8.4 0 0 1 8.4-8.2 8.4 8.4 0 0 1 8.6 7.5Z"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  shoppingBag: '<path d="M5 8h14l-1 13H6L5 8Z"/><path d="M9 9V6a3 3 0 0 1 6 0v3"/>',
  flame: '<path d="M12 22c4 0 6.5-2.4 6.5-6 0-4.5-4.5-6.5-4-12-2.5 1-4 3.7-4 5.5 0 1.4-1 2-1.8 1.2C7.4 9.5 7 8 7 8c-1.1 1.4-1.5 3.2-1.5 5 0 5 2.5 9 6.5 9Z"/>'
};

function icon(name, cls = '') {
  return `<svg class="icon ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.info}</svg>`;
}
function logoMark() {
  return `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M5 14.2 16 5l11 9.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M8 13.2V27h16V13.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M13 27v-7h6v7" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><circle cx="16" cy="14.8" r="1.7" fill="currentColor"/></svg>`;
}

const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
function money(cents, decimals = 0) {
  const value = Number(cents || 0) / 100;
  const digits = decimals === 'auto' ? (Math.abs(value) % 1 === 0 ? 0 : 2) : decimals;
  return '¥' + value.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
function moneyPlain(cents, decimals = 0) {
  return (Number(cents || 0) / 100).toLocaleString('zh-CN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}
function signedMoney(cents, decimals = 0) {
  const value = Number(cents || 0);
  return `${value > 0 ? '+' : value < 0 ? '−' : ''}${money(Math.abs(value), decimals)}`;
}
function parseLocalDate(value) {
  if (!value) return null;
  const [year, month, day] = String(value).slice(0, 10).split('-').map(Number);
  return new Date(year, month - 1, day);
}
const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
function dayLabel(value) {
  const date = parseLocalDate(value);
  if (!date) return '';
  const today = new Date();
  const normalized = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const diff = Math.round((normalized - date) / 86400000);
  if (diff === 0) return '今天';
  if (diff === 1) return '昨天';
  if (diff === 2) return '前天';
  return `${date.getMonth() + 1}月${date.getDate()}日`;
}
function fullDateLabel(value) {
  const date = parseLocalDate(value);
  if (!date) return value || '';
  return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日 ${WEEKDAYS[date.getDay()]}`;
}
function shortDateLabel(value) {
  const date = parseLocalDate(value);
  if (!date) return '';
  return `${date.getMonth() + 1}月${date.getDate()}日 ${WEEKDAYS[date.getDay()]}`;
}
function monthLabel(key) {
  if (!key) return '';
  const [year, month] = key.split('-').map(Number);
  return `${year}年${month}月`;
}
function currentMonth() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
}
function shiftMonthKey(key, delta) {
  const [year, month] = key.split('-').map(Number);
  const index = year * 12 + (month - 1) + delta;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`;
}
function todayISO() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}
function greeting() {
  const hour = new Date().getHours();
  if (hour < 6) return '夜深了';
  if (hour < 11) return '早上好';
  if (hour < 14) return '中午好';
  if (hour < 18) return '下午好';
  return '晚上好';
}
function relativeTime(value) {
  if (!value) return '';
  const date = new Date(value);
  const diff = Math.max(0, Date.now() - date.getTime());
  if (diff < 60000) return '刚刚';
  if (diff < 3600000) return `${Math.floor(diff / 60000)} 分钟前`;
  if (diff < 86400000) return `${Math.floor(diff / 3600000)} 小时前`;
  if (diff < 604800000) return `${Math.floor(diff / 86400000)} 天前`;
  return `${date.getMonth() + 1}月${date.getDate()}日`;
}
function initials(name) {
  const value = String(name || '?').trim();
  if (!value) return '?';
  return /[\u4e00-\u9fa5]/.test(value) ? value.slice(-1) : value.slice(0, 1).toUpperCase();
}
function safeColor(value) {
  return /^#[0-9a-fA-F]{3,8}$/.test(String(value || '')) ? value : '#0E6B4F';
}
function avatar(member, cls = '') {
  const color = member?.color || member?.avatar_color || '#0E6B4F';
  return `<span class="avatar ${cls}" style="background:${safeColor(color)}">${esc(initials(member?.name))}</span>`;
}
function typeIcon(type) {
  return { repayment: 'creditCard', budget: 'target', subscription: 'repeat', insight: 'sparkles' }[type] || 'bell';
}
function sourceLabel(source) {
  return { import: '账单导入', voice: '语音记账', photo: '拍照识别', manual: '手动记账' }[source] || source;
}

const state = {
  token: localStorage.getItem(TOKEN_KEY) || '',
  user: null, family: null, members: [], partner: null, accounts: [], meta: null,
  page: 'home', month: currentMonth(), dashboard: null, reminders: [], reminderCounts: {},
  subscriptions: [], reminderFilter: 'pending',
  ledger: { items: [], total: 0, filters: { direction: '', visibility: '', owner: '', q: '' } },
  budgets: null, settingsTab: 'budget', chat: [], chatInit: false, asking: false,
  agentMemories: [], agentMemoriesLoaded: false,
  txnCache: new Map(), activeTxn: null, importBatch: null,
  pendingInvite: sessionStorage.getItem('homeledger_invite') || new URLSearchParams(location.search).get('invite') || '',
  voiceDraft: null, recognition: null, confirmResolver: null, renderSeq: 0, loading: false
};
if (state.pendingInvite) sessionStorage.setItem('homeledger_invite', state.pendingInvite);

async function api(path, options = {}) {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  let body = options.body;
  if (body && !(body instanceof FormData) && typeof body !== 'string') {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }
  const response = await fetch(API + path, { method: options.method || 'GET', headers, body });
  const contentType = response.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) {
    const error = new Error((data && data.message) || (typeof data === 'string' ? data : '请求失败，请稍后再试'));
    error.status = response.status;
    error.data = data;
    if (response.status === 401) logoutLocal(true);
    throw error;
  }
  return data;
}

function toast(message, type = 'info') {
  const root = $('#toast-root');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.innerHTML = `${icon(type === 'error' ? 'alert' : type === 'success' ? 'check' : 'info')}<span>${esc(message)}</span>`;
  root.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transform = 'translateY(6px)';
    el.style.transition = 'opacity .2s ease, transform .2s ease';
    setTimeout(() => el.remove(), 220);
  }, 3800);
}
function setToken(token) { state.token = token; localStorage.setItem(TOKEN_KEY, token); }
function clearState() {
  state.user = null; state.family = null; state.members = []; state.partner = null;
  state.accounts = []; state.dashboard = null; state.reminders = []; state.subscriptions = [];
  state.chat = []; state.chatInit = false; state.importBatch = null; state.budgets = null;
  state.txnCache.clear();
}
function logoutLocal(quiet = false) {
  state.token = '';
  localStorage.removeItem(TOKEN_KEY);
  clearState();
  closeModal(true);
  if (!quiet) toast('已退出登录', 'success');
  renderAuth();
}
function pageTitle(page) {
  return {
    home: ['家庭看板', '账单自动进来，全家一眼看懂。'],
    ledger: ['账目流水', '每一笔都清楚，但不必每一笔都共享。'],
    ask: ['问一句，账就清楚了', '数字由确定性引擎计算，AI 只负责理解与表达。'],
    reminders: ['提醒中心', '在逾期、超支和续费发生之前，先告诉你。'],
    family: ['家庭空间', '两个人的账本，两种隐私边界。'],
    settings: ['设置', '预算、负债账户与数据安全，都在这里。']
  }[page] || ['家和账房', ''];
}

/* ---------- 登录 ---------- */
function authLayout(formHtml, demoMode = true) {
  const terms = demoMode
    ? '登录即表示你同意仅为家庭内部记账使用本服务。<br/>演示环境不会发送真实短信，也不会接入任何支付账户。'
    : '登录即表示你同意《隐私政策》与《用户协议》。<br/>验证码仅用于登录验证，不接入任何支付账户。';
  return `<div class="auth-shell">
    <section class="brand-panel">
      <div class="brand-top">
        <div class="logo-lockup"><span class="logo-mark">${logoMark()}</span><span class="logo-word"><strong>家和账房</strong><span>HomeLedger</span></span></div>
        <span class="brand-tag">FAMILY FINANCE · AI</span>
      </div>
      <div class="brand-center">
        <div class="brand-kicker">给中国小家庭的 AI 财务管家</div>
        <h1 class="brand-title">把家里的钱，<br/>过成<em>明白日子</em>。</h1>
        <p class="brand-sub">账单自动进来，全家一眼看懂，AI 主动帮你盯着。不是又一册流水账，而是两个人共同经营生活的底气。</p>
        <div class="brand-features">
          <div class="brand-feature"><span class="dot"></span><p><strong>无感记账</strong>　导入微信、支付宝与银行卡账单，自动分类、去重、待确认。</p></div>
          <div class="brand-feature"><span class="dot"></span><p><strong>双人协同</strong>　一本家庭账，两种隐私边界。共同开支共享，个人消费留白。</p></div>
          <div class="brand-feature"><span class="dot"></span><p><strong>主动提醒</strong>　还款日、预算超支、自动续费，在损失发生之前提醒你。</p></div>
        </div>
      </div>
      <div class="brand-bottom"><span class="privacy">${icon('shield', 'icon-sm')} 全程只读 · 不碰资金 · 不代扣</span><span>HOME LEDGER / MVP 1.0</span></div>
    </section>
    <section class="auth-panel"><div class="auth-card">${formHtml}<p class="auth-terms">${terms}</p></div></section>
  </div>`;
}
function renderAuth(inviteMessage = '') {
  state.page = 'auth';
  const demoMode = state.meta?.demo_mode !== false;
  const form = `
    <div class="auth-eyebrow">WELCOME BACK</div>
    <h2 class="auth-title">回到你家的账本</h2>
    <p class="auth-copy">手机号即账号，首次登录自动创建家庭空间。</p>
    ${state.pendingInvite ? `<div class="invite-banner">${icon('users', 'icon-sm')} 你正在加入一个家庭空间，登录后确认邀请即可。</div>` : ''}
    ${inviteMessage ? `<div class="form-error">${icon('alert', 'icon-sm')} ${esc(inviteMessage)}</div>` : ''}
    <form data-form="login" novalidate>
      <div class="field"><label for="login-mobile">手机号</label><div class="input-wrap">${icon('wallet')}<input class="input" id="login-mobile" name="mobile" inputmode="numeric" autocomplete="tel" maxlength="11" placeholder="请输入 11 位手机号" /></div></div>
      <div class="field"><label for="login-code">验证码</label><div class="auth-code-row"><div class="input-wrap">${icon('lock')}<input class="input" id="login-code" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="6 位验证码" /></div><button class="code-hint" type="button" data-action="fill-code">获取验证码</button></div></div>
      <div data-form-error></div>
      <button class="btn btn-primary btn-lg auth-submit" type="submit" data-submit>进入家庭账本 ${icon('arrowUpRight', 'icon-sm')}</button>
    </form>
    ${demoMode ? `<div class="auth-divider">或者直接体验演示家庭</div>
    <div class="demo-label">选择一个成员身份，立即进入已配置好的双人家庭</div>
    <div class="demo-options">
      <button class="demo-card" type="button" data-action="demo-login" data-person="a">${avatar({ name: '林知夏', color: '#0E6B4F' })}<span><strong>林知夏 · 管账人</strong><span>138****8000</span></span></button>
      <button class="demo-card" type="button" data-action="demo-login" data-person="b">${avatar({ name: '周予安', color: '#C07A55' })}<span><strong>周予安 · 伴侣</strong><span>139****9000</span></span></button>
    </div>` : ''}`;
  $('#app').innerHTML = authLayout(form, demoMode);
  setTimeout(() => { if (state.pendingInvite) $('#login-code')?.focus(); else $('#login-mobile')?.focus(); }, 80);
}
async function doLogin(form) {
  const button = $('[data-submit]', form), errorBox = $('[data-form-error]', form);
  const mobile = form.mobile.value.trim(), code = form.code.value.trim();
  if (!/^1[3-9]\d{9}$/.test(mobile)) { errorBox.innerHTML = `<div class="form-error">${icon('alert', 'icon-sm')} 请输入有效的 11 位手机号</div>`; return; }
  if (!code) { errorBox.innerHTML = `<div class="form-error">${icon('alert', 'icon-sm')} 请先获取并输入验证码</div>`; return; }
  errorBox.innerHTML = '';
  button.disabled = true;
  button.innerHTML = `正在登录 ${icon('clock', 'icon-sm')}`;
  try {
    const result = await api('/auth/login', { method: 'POST', body: { mobile, code } });
    setToken(result.token);
    await applyContext(result);
    if (!result.family) renderOnboarding(); else navigate('home');
  } catch (error) {
    errorBox.innerHTML = `<div class="form-error">${icon('alert', 'icon-sm')} ${esc(error.message)}</div>`;
    button.disabled = false;
    button.innerHTML = `进入家庭账本 ${icon('arrowUpRight', 'icon-sm')}`;
  }
}
async function requestLoginCode(button) {
  const mobileInput = $('#login-mobile');
  const mobile = mobileInput?.value.trim() || '';
  if (!/^1[3-9]\d{9}$/.test(mobile)) {
    toast('请先输入有效的 11 位手机号', 'error');
    mobileInput?.focus();
    return;
  }
  const original = button.textContent;
  button.disabled = true;
  button.textContent = '发送中…';
  try {
    const result = await api('/auth/request-code', { method: 'POST', body: { mobile } });
    if (result.demo_code) {
      const codeInput = $('#login-code');
      if (codeInput) codeInput.value = result.demo_code;
      toast(`演示验证码已填入：${result.demo_code}`, 'success');
      button.disabled = false;
      button.textContent = original;
      return;
    }
    toast('验证码已发送，请查看短信', 'success');
    let seconds = Number(result.resend_in || 60);
    button.textContent = `${seconds}s 后重发`;
    const timer = setInterval(() => {
      seconds -= 1;
      if (seconds <= 0) {
        clearInterval(timer);
        button.disabled = false;
        button.textContent = original;
      } else {
        button.textContent = `${seconds}s 后重发`;
      }
    }, 1000);
  } catch (error) {
    toast(error.message, 'error');
    button.disabled = false;
    button.textContent = original;
  }
}

async function demoLogin(person) {
  try {
    const keepRoute = location.hash && !location.hash.includes('/home') ? location.hash : '';
    const result = await api('/auth/demo', { method: 'POST', body: { person } });
    setToken(result.token);
    await applyContext(result);
    toast(person === 'b' ? '已切换到周予安的视角' : '已进入林知夏的家庭', 'success');
    if (keepRoute) { history.replaceState(null, '', keepRoute); renderRoute(); }
    else navigate('home');
  } catch (error) { toast(error.message, 'error'); }
}
async function applyContext(context) {
  state.user = context.user;
  state.family = context.family;
  state.members = context.members || [];
  state.partner = context.partner || null;
  state.accounts = context.accounts || [];
  if (!state.meta) {
    try { state.meta = await api('/meta'); } catch (error) { state.meta = { categories: [] }; }
  }
}
async function hydrate() {
  const [context, meta] = await Promise.all([api('/auth/me'), state.meta ? Promise.resolve(state.meta) : api('/meta')]);
  state.meta = meta;
  await applyContext(context);
}
function renderOnboarding() {
  state.page = 'onboarding';
  const defaultName = `${state.user?.name || '我们'}的家`;
  $('#app').innerHTML = authLayout(`
    <div class="auth-eyebrow">SET UP YOUR HOME</div>
    <h2 class="auth-title">先建一个家</h2>
    <p class="auth-copy">本版本仅支持两人家庭。创建后可邀请一位伴侣加入。</p>
    ${state.pendingInvite ? `<div class="invite-banner">${icon('users', 'icon-sm')} 已读取邀请码，加入后即可看到共同账本。</div>` : ''}
    <form data-form="create-family">
      <div class="field"><label for="family-name">家庭名称</label><input class="input" id="family-name" name="name" maxlength="20" placeholder="例如：林家和账房" value="${esc(defaultName)}" /></div>
      <div class="field"><label for="family-privacy">默认共享规则</label><select class="select" id="family-privacy" name="privacy"><option value="smart" selected>共同类目共享，个人消费默认私密（推荐）</option><option value="shared">全部对伴侣可见</option><option value="private">全部默认私密</option></select></div>
      <button class="btn btn-primary btn-lg btn-block" type="submit">创建家庭空间 ${icon('arrowUpRight', 'icon-sm')}</button>
    </form>
    <div class="auth-divider">或者加入伴侣的家</div>
    <form data-form="join-family"><div class="field"><label for="join-token">邀请码</label><div class="invite-code-row"><input class="input" id="join-token" name="token" placeholder="HOME-XXXXXXXX" value="${esc(state.pendingInvite)}" /><button class="btn btn-soft" type="submit">加入</button></div></div></form>
    <button class="btn btn-ghost btn-block" type="button" data-action="logout" style="margin-top:16px">切换账号</button>
  `, state.meta?.demo_mode !== false);
}
async function createFamily(form) {
  const button = $('button[type=submit]', form);
  button.disabled = true;
  try {
    const name = form.name.value.trim();
    if (name.length < 2) throw new Error('家庭名称至少 2 个字');
    const context = await api('/families', { method: 'POST', body: { name, default_visibility: form.privacy.value } });
    await applyContext(context);
    state.pendingInvite = '';
    sessionStorage.removeItem('homeledger_invite');
    toast('家庭空间创建好了', 'success');
    navigate('home');
  } catch (error) { toast(error.message, 'error'); button.disabled = false; }
}
async function joinFamily(form) {
  const button = $('button[type=submit]', form);
  button.disabled = true;
  try {
    const token = form.token.value.trim();
    if (!token) throw new Error('请输入邀请码');
    const context = await api('/families/join', { method: 'POST', body: { token, default_visibility: 'smart' } });
    await applyContext(context);
    state.pendingInvite = '';
    sessionStorage.removeItem('homeledger_invite');
    toast('已加入家庭空间', 'success');
    navigate('home');
  } catch (error) { toast(error.message, 'error'); button.disabled = false; }
}

/* ---------- 外壳 ---------- */
const NAV_ITEMS = [
  { page: 'home', label: '家庭看板', icon: 'home' },
  { page: 'ledger', label: '账目流水', icon: 'ledger' },
  { page: 'ask', label: '一句话查账', icon: 'sparkles' },
  { page: 'reminders', label: '提醒中心', icon: 'bell', badge: true },
  { page: 'family', label: '家庭空间', icon: 'users' },
  { page: 'settings', label: '设置', icon: 'settings' }
];
function navLink(item, activePage) {
  return `<a class="nav-link ${activePage === item.page ? 'active' : ''}" href="#/${item.page}">${icon(item.icon)}<span>${item.label}</span>${item.badge && state.dashboard?.counts?.pending_reminders ? `<span class="nav-badge">${state.dashboard.counts.pending_reminders}</span>` : ''}</a>`;
}
function shell(content, page, actions = '') {
  const [title, desc] = pageTitle(page);
  const me = state.members.find((member) => member.id === state.user?.id) || state.user;
  const pending = state.dashboard?.counts?.pending_reminders || state.reminderCounts?.pending || 0;
  return `<div class="app-shell">
    <aside class="sidebar">
      <div class="logo-lockup"><span class="logo-mark">${logoMark()}</span><span class="logo-word"><strong>家和账房</strong><span>HOME LEDGER</span></span></div>
      <button class="sidebar-month" type="button" data-action="month-picker"><span>当前账期</span><strong>${monthLabel(state.month)} <span class="month-dot"></span></strong></button>
      <nav class="nav" aria-label="主导航"><div class="nav-label">我的家</div>${NAV_ITEMS.slice(0, 4).map((item) => navLink(item, page)).join('')}<div class="nav-label">家庭与设置</div>${NAV_ITEMS.slice(4).map((item) => navLink(item, page)).join('')}</nav>
      <div class="sidebar-spacer"></div>
      <a class="family-mini" href="#/family"><div class="family-mini-top"><span>家庭空间</span><span class="mini-link">管理 →</span></div><strong>${esc(state.family?.name || '我的家')}</strong><div class="avatar-stack">${state.members.map((member) => avatar(member, 'sm')).join('')}<span class="member-count">${state.members.length} / 2 人</span></div></a>
      <div class="sidebar-user">${avatar(me, 'sm')}<div class="user-meta"><strong>${esc(state.user?.name || '')}</strong><span>${state.family?.role === 'owner' ? '家庭创建者' : '家庭成员'}</span></div><button class="btn btn-icon btn-ghost" type="button" data-action="logout" aria-label="退出登录">${icon('logout', 'icon-sm')}</button></div>
    </aside>
    <main class="main">
      <header class="topbar">
        <div class="topbar-left"><a class="mobile-brand" href="#/home"><span class="logo-mark">${logoMark()}</span><strong>家和账房</strong></a><div><div class="topbar-title">${title}</div><div class="topbar-sub">${esc(state.family?.name || '')} · ${monthLabel(state.month)}</div></div></div>
        <div class="topbar-right"><button class="topbar-month" type="button" data-action="month-picker">${icon('calendar')} ${monthLabel(state.month)} ${icon('chevronDown', 'icon-sm')}</button><button class="btn btn-icon btn-soft notif-btn" type="button" data-nav="reminders" aria-label="提醒中心">${icon('bell')}${pending ? '<span class="notif-dot"></span>' : ''}</button><a href="#/settings" aria-label="设置">${avatar(state.user, 'sm avatar-ring')}</a></div>
      </header>
      <div class="page">
        <div class="page-head"><div><div class="page-eyebrow">${monthLabel(state.month)} · ${esc(state.family?.name || '')}</div><h1 class="page-title">${title}</h1><p class="page-desc">${desc}</p></div><div class="page-actions">${actions}</div></div>
        ${content}
      </div>
    </main>
  </div>
  <nav class="bottom-nav" aria-label="移动端导航">
    <a class="bottom-link ${page === 'home' ? 'active' : ''}" href="#/home">${icon('home')}<span>首页</span></a>
    <a class="bottom-link ${page === 'ledger' ? 'active' : ''}" href="#/ledger">${icon('ledger')}<span>账目</span></a>
    <button class="bottom-add" type="button" data-action="open-add" aria-label="记一笔">${icon('plus')}</button>
    <a class="bottom-link ${page === 'ask' ? 'active' : ''}" href="#/ask">${icon('sparkles')}<span>AI 查账</span></a>
    <a class="bottom-link ${page === 'settings' || page === 'family' ? 'active' : ''}" href="#/settings">${icon('settings')}<span>我的</span></a>
  </nav>`;
}
function loadingShell(page, actions = '') {
  return shell(`<div class="card card-pad" style="min-height:360px"><div class="skeleton" style="height:14px;width:120px;margin-bottom:18px"></div><div class="skeleton" style="height:54px;width:58%;margin-bottom:14px"></div><div class="skeleton" style="height:12px;width:90%;margin-bottom:9px"></div><div class="skeleton" style="height:12px;width:72%"></div><div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-top:36px"><div class="skeleton" style="height:90px"></div><div class="skeleton" style="height:90px"></div><div class="skeleton" style="height:90px"></div></div></div>`, page, actions);
}
function errorPanel(message) {
  return `<div class="card card-pad"><div class="empty"><div class="empty-icon">${icon('alert')}</div><strong>这一页暂时没加载出来</strong><p>${esc(message || '请检查网络后重试')}</p><button class="btn btn-soft" type="button" data-action="retry">${icon('refresh', 'icon-sm')} 重试</button></div></div>`;
}

/* ---------- 首页 ---------- */
async function loadHome() {
  const [dashboard, reminders] = await Promise.all([api(`/dashboard/summary?month=${state.month}`), api('/reminders?status=pending')]);
  state.dashboard = dashboard;
  state.reminders = reminders.items || [];
  state.reminderCounts = reminders.counts || {};
}
function homeActions() {
  return `<button class="btn btn-soft" type="button" data-action="open-import">${icon('upload', 'icon-sm')}<span class="label">导入账单</span></button><button class="btn btn-primary" type="button" data-action="open-add">${icon('plus', 'icon-sm')} 记一笔</button>`;
}
function renderHome() {
  const d = state.dashboard;
  if (!d) return;
  const budget = d.budget;
  const pending = state.reminders.slice(0, 3);
  const displayName = state.user?.name?.slice(-2) || '';
  const change = d.totals.change_pct;
  const categoryItems = d.categories.slice(0, 6);
  const content = `
    <section class="hero">
      <div class="hero-main">
        <div class="hero-top"><div><div class="hero-greeting">${greeting()}，${esc(displayName)}</div><div class="hero-family">${esc(d.family_name)}<span>。</span></div></div><button class="hero-ask" type="button" data-nav="ask">${icon('sparkles')} 问一句，账就清楚了</button></div>
        <div><div class="hero-amount-label"><span class="dot"></span> 本月家庭总支出</div><div class="hero-amount"><span class="currency">¥</span>${moneyPlain(d.totals.expense_cents, 0)}</div><div class="hero-compare">${change === null || change === undefined ? '这是你家的第一份月度账单。' : `较上月 <strong>${change >= 0 ? '增加' : '减少'} ${Math.abs(change)}%</strong>`}<span style="opacity:.45">·</span> 共 ${d.totals.expense_count} 笔</div></div>
        <div class="hero-mini-stats"><div class="hero-mini-stat"><span>本月收入</span><strong>${money(d.totals.income_cents)}</strong></div><div class="hero-mini-stat"><span>本月结余</span><strong>${money(d.totals.balance_cents)}</strong></div><div class="hero-mini-stat"><span>我的私密</span><strong>${money(d.totals.my_private_cents)}</strong></div></div>
      </div>
      <div class="hero-side">${budgetRing(budget)}<div class="hero-budget-wrap"><div class="hero-budget-meta">已用 <strong>${budget.pct}%</strong> · 剩余 <strong>${money(budget.remaining_cents)}</strong></div><a class="hero-budget-link" href="#/settings?tab=budget">管理预算 ${icon('chevronRight')}</a></div></div>
    </section>
    <div class="insight-strip"><span class="ai-orb"></span><p><strong>AI 本月观察</strong>　${esc(d.insights[0]?.title || '等你的第一份账单')}${d.insights[0]?.text ? `：${esc(d.insights[0].text)}` : '。'}</p><button class="btn btn-ghost" type="button" data-nav="ask">追问 ${icon('chevronRight', 'icon-sm')}</button></div>
    <div class="metric-grid">
      ${metricCard('wallet', 'green', '本月收入', money(d.totals.income_cents), `${state.members.length} 位成员 · 含工资与理财`)}
      ${metricCard('chart', '', '本月结余', money(d.totals.balance_cents), d.totals.balance_cents >= 0 ? '收入大于支出' : '本月支出高于收入')}
      ${metricCard('lock', 'coral', '私密支出', money(d.totals.hidden_private_cents), '伴侣私密汇总，明细不可见')}
      ${metricCard('repeat', 'gold', '疑似订阅', `${d.counts.subscriptions} 个`, '点击查看订阅侦察', 'reminders')}
    </div>
    <div class="dash-grid">
      <section class="card member-split"><div class="card-head"><div><h2 class="card-title">谁在花，花多少</h2><div class="card-sub">成员拆分 · 私密金额只以汇总呈现</div></div><span class="pill green">${icon('shield', 'icon-sm')} 账目级隐私</span></div>${d.members.map((member) => memberRow(member, d.totals.expense_cents)).join('')}<div class="member-total"><div class="avatars">${d.members.map((member) => avatar(member, 'sm')).join('')}</div><span>家庭合计 <strong>${money(d.totals.expense_cents)}</strong></span></div></section>
      <section class="card member-split reminder-preview"><div class="card-pad"><div class="card-head"><div><h2 class="card-title">正在替你盯着</h2><div class="card-sub">还款、预算与自动续费</div></div><a class="card-link" href="#/reminders">全部 ${icon('chevronRight')}</a></div>${pending.length ? pending.map(reminderPreview).join('') : '<div class="reminder-empty">当下没有待处理提醒。<br/>本月账目看起来很稳。</div>'}</div></section>
    </div>
    <div class="dash-grid">
      <section class="card category-card"><div class="card-head"><div><h2 class="card-title">钱花在了哪里</h2><div class="card-sub">按一级类目 · 伴侣私密单独汇总</div></div><a class="card-link" href="#/ledger">看明细 ${icon('chevronRight')}</a></div>${categoryDonut(categoryItems, d.totals.expense_cents, d.categories)}</section>
      <section class="card trend-card"><div class="card-head"><div><h2 class="card-title">近 6 个月的节奏</h2><div class="card-sub">家庭总支出趋势</div></div><span class="pill">${d.trend[0]?.label || ''} — ${d.trend[d.trend.length - 1]?.label || ''}</span></div><div class="trend-headline"><strong>${money(d.totals.expense_cents)}</strong><span>本月</span></div>${trendChart(d.trend)}</section>
    </div>
    <section class="card recent-card"><div class="card-head"><div><h2 class="card-title">最近入账</h2><div class="card-sub">只显示你有权查看的账目明细</div></div><button class="card-link" type="button" data-nav="ledger">查看全部 ${icon('chevronRight')}</button></div>${d.recent.length ? `<div class="txn-list">${d.recent.map((txn) => { state.txnCache.set(txn.id, txn); return txnRow(txn, true); }).join('')}</div>` : `<div class="empty"><div class="empty-icon">${icon('ledger')}</div><strong>这个月还没有账目</strong><p>导入一份账单，或手动记一笔。</p><button class="btn btn-primary btn-sm" type="button" data-action="open-add">记第一笔</button></div>`}</section>
    <div class="dash-grid" style="grid-template-columns:repeat(3,minmax(0,1fr))">${d.insights.slice(0, 3).map((insight) => `<div class="card card-pad" style="padding:17px 18px"><div class="section-label">${insight.type === 'budget' ? '预算' : insight.type === 'privacy' ? '隐私' : insight.type === 'compare' ? '对比' : '洞察'}</div><div style="font-size:13px;font-weight:600;margin-top:8px">${esc(insight.title)}</div><p class="small muted" style="margin:4px 0 0;line-height:1.65">${esc(insight.text)}</p></div>`).join('')}</div>`;
  $('#app').innerHTML = shell(content, 'home', homeActions());
  afterShellRender();
}
function metricCard(iconName, tone, label, value, sub, action = '') {
  return `<div class="metric-card ${action ? 'clickable' : ''}" ${action ? `data-nav="${action}"` : ''}><span class="metric-icon ${tone}">${icon(iconName)}</span><div class="metric-body"><span>${label}</span><strong>${value}</strong><div class="metric-sub">${sub}</div></div></div>`;
}
function budgetRing(budget) {
  const pct = Math.min(Math.max(Number(budget.pct || 0), 0), 100);
  const radius = 67, circumference = 2 * Math.PI * radius, offset = circumference * (1 - pct / 100);
  return `<div class="ring"><svg viewBox="0 0 158 158" aria-hidden="true"><circle class="track" cx="79" cy="79" r="${radius}"></circle><circle class="bar" cx="79" cy="79" r="${radius}" stroke-dasharray="${circumference.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"></circle></svg><div class="ring-center"><strong>${pct}<span>%</span></strong><small>本月预算</small></div></div>`;
}
function memberRow(member, total) {
  const pct = total ? Math.max(2, Math.min(100, (member.expense_cents / total) * 100)) : 0;
  const privateNote = member.private_count ? `<span class="lock">${icon('lock')} ${member.private_count} 笔私密 ${member.is_me ? '' : '· 明细不可见'}</span>` : `<span>${member.is_me ? '我的支出' : '已共享账目'}</span>`;
  return `<div class="member-row">${avatar(member)}<div class="member-info"><div class="member-info-top"><strong>${esc(member.name)}<span>${member.is_me ? '我' : ''}</span></strong><em>${money(member.expense_cents)}</em></div><div class="member-bar"><span style="width:${pct}%;background:${safeColor(member.color)}"></span></div><div class="member-meta">${privateNote}<span>${member.pct}%</span></div></div></div>`;
}
function reminderPreview(item) {
  return `<div class="mini-reminder"><div class="mini-reminder-icon ${esc(item.type)}">${icon(typeIcon(item.type))}</div><div class="mini-reminder-body"><strong>${esc(item.title)}</strong><p>${esc(item.body)}</p><time>${item.due_date ? shortDateLabel(item.due_date) : relativeTime(item.created_at)}</time></div></div>`;
}
function categoryDonut(items, total, all) {
  if (!items.length || !total) return `<div class="empty"><div class="empty-icon">${icon('chart')}</div><strong>还没有分类数据</strong><p>账目会自动归类，也可以一键纠正。</p></div>`;
  const visible = items.slice(0, 6), rest = all.slice(6), restAmount = rest.reduce((sum, item) => sum + item.amount_cents, 0);
  let cursor = 0; const segments = [];
  for (const item of visible) {
    if (!item.amount_cents) continue;
    const start = cursor; cursor += total ? (item.amount_cents / total) * 100 : 0;
    segments.push(`${safeColor(item.color)} ${start.toFixed(2)}% ${Math.min(cursor, 100).toFixed(2)}%`);
  }
  if (restAmount) { const start = cursor; cursor += (restAmount / total) * 100; segments.push(`#c9c2b4 ${start.toFixed(2)}% ${Math.min(cursor, 100).toFixed(2)}%`); }
  return `<div class="donut-area"><div class="donut" style="background:conic-gradient(${segments.join(',')})"><div class="donut-center"><span>总支出</span><strong>${money(total)}</strong><small>${all.length} 个分类</small></div></div><div class="legend">${visible.map((item) => `<div class="legend-row"><span class="legend-dot" style="background:${safeColor(item.color)}"></span><span class="legend-name">${esc(item.name)}</span><span class="legend-value">${money(item.amount_cents)}</span><span class="legend-pct">${item.pct}%</span></div>`).join('')}${restAmount ? `<div class="legend-row"><span class="legend-dot" style="background:#c9c2b4"></span><span class="legend-name">其他 ${rest.length} 类</span><span class="legend-value">${money(restAmount)}</span><span class="legend-pct">${Math.round(restAmount / total * 100)}%</span></div>` : ''}</div><div class="category-bar-list">${visible.map((item) => `<div class="category-bar-row"><span class="bar-name">${esc(item.name)}</span><span class="bar-track"><span style="width:${Math.max(item.pct, 2)}%;background:${safeColor(item.color)}"></span></span><span class="bar-amount">${money(item.amount_cents)}</span></div>`).join('')}</div></div>`;
}
function trendChart(trend) {
  if (!trend || trend.length < 2) return '';
  const width = 620, height = 188, padX = 20, top = 24, bottom = 30;
  const values = trend.map((item) => item.expense_cents / 100);
  const max = Math.max(...values, 1) * 1.12, usableW = width - padX * 2, usableH = height - top - bottom;
  const points = values.map((value, index) => ({ x: padX + (usableW * index) / (values.length - 1), y: top + usableH - (value / max) * usableH, value, label: trend[index].label, index }));
  const smooth = (items) => {
    let d = `M ${items[0].x.toFixed(1)} ${items[0].y.toFixed(1)}`;
    for (let i = 0; i < items.length - 1; i += 1) {
      const p0 = items[i - 1] || items[i], p1 = items[i], p2 = items[i + 1], p3 = items[i + 2] || p2;
      const cp1x = p1.x + (p2.x - p0.x) / 6, cp1y = p1.y + (p2.y - p0.y) / 6;
      const cp2x = p2.x - (p3.x - p1.x) / 6, cp2y = p2.y - (p3.y - p1.y) / 6;
      d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
    }
    return d;
  };
  const line = smooth(points), area = `${line} L ${points[points.length - 1].x.toFixed(1)} ${height - bottom} L ${points[0].x.toFixed(1)} ${height - bottom} Z`;
  const grid = [0, 0.33, 0.66, 1].map((ratio) => `<line class="grid-line" x1="${padX}" y1="${(top + usableH * ratio).toFixed(1)}" x2="${width - padX}" y2="${(top + usableH * ratio).toFixed(1)}"></line>`).join('');
  return `<div class="chart-wrap"><svg class="chart-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="近六个月支出趋势"><defs><linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4e8a70" stop-opacity=".23"/><stop offset="1" stop-color="#4e8a70" stop-opacity="0"/></linearGradient></defs>${grid}<path class="area" d="${area}"></path><path class="line" d="${line}"></path>${points.map((point, index) => `<g><circle class="dot ${index === points.length - 1 ? 'current' : ''}" cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="${index === points.length - 1 ? 4.2 : 2.8}"></circle><text class="chart-label" x="${point.x.toFixed(1)}" y="${height - 9}" text-anchor="middle">${point.label}</text>${index === points.length - 1 ? `<text class="chart-value" x="${point.x.toFixed(1)}" y="${Math.max(point.y - 12, 11)}" text-anchor="end">${money(point.value * 100)}</text>` : ''}</g>`).join('')}</svg></div>`;
}
function txnRow(txn, clickable = false) {
  const income = txn.direction === 'income';
  const privateTag = !txn.visible_to_partner ? `<span class="txn-tag">${icon('lock')} 仅自己</span>` : '';
  return `<div class="txn-row ${clickable ? 'clickable' : ''}" ${clickable ? `data-action="open-txn" data-id="${txn.id}"` : ''}><div class="txn-icon" style="background:${safeColor(txn.category?.color)}18">${esc(txn.category?.icon || '·')}</div><div class="txn-main"><div class="txn-title"><strong>${esc(txn.merchant || txn.item || '未命名账目')}</strong>${privateTag}</div><div class="txn-sub"><span>${esc(txn.category?.name || '其他')}</span><span class="sep"></span><span>${esc(txn.owner?.name || '')}</span><span class="sep"></span><span>${esc(txn.account?.alias || '')}</span></div></div><div class="txn-side"><div class="txn-amount ${income ? 'income' : ''}">${income ? '+' : '−'}${money(txn.amount_cents, 2)}</div><div class="txn-tag">${dayLabel(txn.txn_date)} ${esc(txn.txn_time || '')}</div></div></div>`;
}
function afterShellRender() { window.scrollTo({ top: 0, behavior: 'auto' }); }
