/* 家和账房 · 家庭、设置、弹窗与路由 */

/* ---------- 家庭 ---------- */
async function loadFamily() {
  state.dashboard = await api(`/dashboard/summary?month=${state.month}`);
}
function displayInviteToken() {
  return state.family?.invite_token || '暂无邀请码';
}
function renderFamily() {
  const d = state.dashboard;
  const privacy = state.family?.default_visibility || 'smart';
  const content = `
    <div class="family-grid">
      <section class="family-hero">
        <div><div class="family-label">YOUR FAMILY SPACE</div><h2>${esc(state.family?.name || '我的家')}</h2><p>两个人的账本，两种隐私边界。共同生活，也保留各自的小金库。</p></div>
        <div class="family-members">${state.members.map((member) => `<div class="family-member">${avatar(member, 'lg')}<div class="family-member-info"><strong>${esc(member.name)}</strong><span>${member.role === 'owner' ? '家庭创建者' : '家庭成员'}${member.id === state.user.id ? ' · 我' : ''}</span></div></div>`).join('')}</div>
      </section>
      <section class="card invite-panel">
        <div class="invite-title">${icon('users')}<h3>邀请伴侣一起管</h3><span class="pill ${state.members.length >= 2 ? 'green' : 'amber'}">${state.members.length} / 2 人</span></div>
        <p>${state.members.length >= 2 ? '本版本家庭已满员。邀请链接会在成员变化后重新生成。' : '把链接或邀请码发给伴侣。TA 加入后，可自行选择默认共享规则。'}</p>
        <div class="invite-code-row"><div class="invite-code" id="invite-code">${esc(displayInviteToken())}</div><button class="btn btn-soft" type="button" data-action="copy-invite">${icon('file', 'icon-sm')} 复制链接</button></div>
        <button class="btn btn-primary btn-block" type="button" data-action="new-invite" ${state.members.length >= 2 ? 'disabled' : ''}>${icon('refresh', 'icon-sm')} 重新生成邀请</button>
        <div class="invite-note">${icon('clock', 'icon-sm')} 邀请链接 72 小时内有效 · 一次性加入</div>
      </section>
    </div>
    <div class="family-grid" style="margin-top:17px">
      <section class="card privacy-rule-card">
        <div class="card-head"><div><h2 class="card-title">我的默认共享规则</h2><div class="card-sub">只影响你以后新记的账，历史账目不会改变</div></div><span class="pill">${icon('shield', 'icon-sm')} 隐私优先</span></div>
        <form data-form="privacy-save">
          <div class="privacy-options">
            <label class="privacy-option ${privacy === 'smart' ? 'selected' : ''}"><input type="radio" name="privacy" value="smart" ${privacy === 'smart' ? 'checked' : ''} /><span><strong>共同类目共享，个人消费私密</strong><span>餐饮、居家、医疗等共同开销默认共享；购物、娱乐、其他默认仅自己可见。</span></span></label>
            <label class="privacy-option ${privacy === 'shared' ? 'selected' : ''}"><input type="radio" name="privacy" value="shared" ${privacy === 'shared' ? 'checked' : ''} /><span><strong>全部对伴侣可见</strong><span>适合完全共同管账的家庭。之后仍可逐笔修改。</span></span></label>
            <label class="privacy-option ${privacy === 'private' ? 'selected' : ''}"><input type="radio" name="privacy" value="private" ${privacy === 'private' ? 'checked' : ''} /><span><strong>全部默认私密</strong><span>更保守，适合刚开始共享账本。共同支出需要手动打开可见性。</span></span></label>
          </div>
          <button class="btn btn-primary" type="submit" style="margin-top:14px">保存默认规则</button>
        </form>
      </section>
      <section class="card privacy-rule-card">
        <div class="card-head"><div><h2 class="card-title">这个月，隐私边界如何运作</h2><div class="card-sub">汇总真实，明细克制</div></div></div>
        <div class="privacy-flow">
          <div class="privacy-flow-row"><span>家庭总支出</span><strong>计入所有账目</strong></div>
          <div class="privacy-flow-row"><span>分类占比</span><strong>伴侣私密单独汇总</strong></div>
          <div class="privacy-flow-row"><span>商家与明细</span><strong>只对账目主人可见</strong></div>
          <div class="privacy-flow-row"><span>一句话查账</span><strong>查询层强制过滤</strong></div>
        </div>
        <div style="display:flex;gap:22px;margin-top:19px">
          <div><div class="small muted">我的私密</div><div style="font-size:20px;font-weight:600">${money(d?.totals?.my_private_cents || 0)}</div></div>
          <div><div class="small muted">伴侣私密汇总</div><div style="font-size:20px;font-weight:600">${money(d?.totals?.hidden_private_cents || 0)}</div></div>
        </div>
        <div class="divider"></div>
        <button class="btn btn-danger btn-sm" type="button" data-action="leave-family">退出家庭空间</button>
      </section>
    </div>`;
  $('#app').innerHTML = shell(content, 'family', '');
  afterShellRender();
}
async function copyInvite() {
  const token = displayInviteToken();
  if (!token || token === '暂无邀请码') { toast('还没有可用的邀请码', 'error'); return; }
  const text = `${location.origin}/?invite=${token}`;
  try {
    await navigator.clipboard.writeText(text);
    toast('邀请链接已复制，发给伴侣即可', 'success');
  } catch (error) {
    window.prompt('复制这条邀请链接：', text);
  }
}
async function newInvite() {
  try {
    const result = await api('/families/invite', { method: 'POST' });
    await hydrate();
    toast(result.members >= 2 ? '家庭已满员' : '新的邀请链接已生成', result.members >= 2 ? 'error' : 'success');
    renderRoute();
  } catch (error) { toast(error.message, 'error'); }
}
async function leaveFamily() {
  const ok = await confirmDialog({
    title: '退出家庭空间？',
    message: '你的个人账目仍归你所有，但会退出当前共享账本。共同账目将保留给另一位成员。',
    confirmText: '确认退出',
    danger: true
  });
  if (!ok) return;
  try {
    await api('/families/leave', { method: 'POST' });
    await hydrate();
    toast('已退出家庭空间', 'success');
    renderOnboarding();
  } catch (error) { toast(error.message, 'error'); }
}

/* ---------- 设置 ---------- */
async function loadSettings(tab) {
  if (tab === 'budget') state.budgets = await api(`/budgets?month=${state.month}`);
}
function settingsActions() {
  return '';
}
function renderSettings(tab) {
  state.settingsTab = tab;
  const tabs = [
    ['budget', '预算设置', 'target'],
    ['accounts', '负债账户', 'creditCard'],
    ['privacy', '隐私与通知', 'shield'],
    ['data', '数据与账号', 'download']
  ];
  let panel = '';
  if (tab === 'budget') panel = budgetPanel();
  else if (tab === 'accounts') panel = accountsPanel();
  else if (tab === 'privacy') panel = privacyPanel();
  else panel = dataPanel();
  const content = `<div class="settings-layout">
    <aside class="settings-tabs">${tabs.map(([key, label, iconName]) => `<button class="settings-tab ${tab === key ? 'active' : ''}" type="button" data-action="settings-tab" data-value="${key}">${icon(iconName)} ${label}</button>`).join('')}</aside>
    <div class="settings-panel">${panel}</div>
  </div>`;
  $('#app').innerHTML = shell(content, 'settings', settingsActions());
  afterShellRender();
}
function budgetPanel() {
  const b = state.budgets;
  const expenseCats = (state.meta?.categories || []).filter((cat) => cat.direction === 'expense');
  const configured = new Map((b?.categories || []).map((row) => [row.category_id, row]));
  return `<section class="card settings-card">
    <div class="settings-card-head"><div><h3>本月家庭预算</h3><p>预算按自然月设置。达到 80% 和 100% 时会生成提醒。</p></div><span class="pill ${b?.pct >= 80 ? 'amber' : 'green'}">${monthLabel(state.month)} · 已用 ${b?.pct || 0}%</span></div>
    <form data-form="budget-save">
      <div class="budget-total-row">
        <div class="field"><label for="budget-total">总预算（元）</label><input class="input" id="budget-total" name="total" inputmode="decimal" value="${((b?.total_cents || 0) / 100).toFixed(0)}" placeholder="例如：19000" /></div>
        <div class="budget-preview"><span>本月已花</span><strong>${money(b?.spent_cents || 0)}</strong><span>剩余 ${money(b?.remaining_cents || 0)}</span></div>
      </div>
      <div class="budget-list">
        ${expenseCats.map((cat) => {
          const row = configured.get(cat.id);
          return `<div class="budget-line"><span class="budget-line-icon">${esc(cat.icon)}</span><span class="budget-line-name">${esc(cat.name)}<span>已用 ${money(row?.spent_cents || 0)} · ${row?.pct || 0}%</span></span><span class="budget-input-wrap"><span>¥</span><input name="cat-${cat.id}" data-cat-id="${cat.id}" inputmode="decimal" value="${((row?.amount_cents || 0) / 100).toFixed(0)}" placeholder="0" /></span></div>`;
        }).join('')}
      </div>
      <div class="modal-foot" style="padding:18px 0 0"><button class="btn btn-primary" type="submit">保存预算</button></div>
    </form>
  </section>
  <section class="card settings-card">
    <div class="settings-card-head"><div><h3>预算建议</h3><p>根据近 3 个月的家庭支出节奏，给你一个参考区间。</p></div></div>
    <div class="privacy-flow">
      <div class="privacy-flow-row"><span>近 6 个月平均月支出</span><strong>${money(state.dashboard?.trend?.reduce((sum, m) => sum + m.expense_cents, 0) / Math.max(state.dashboard?.trend?.length || 1, 1))}</strong></div>
      <div class="privacy-flow-row"><span>本月已花</span><strong>${money(b?.spent_cents || 0)}</strong></div>
      <div class="privacy-flow-row"><span>预算使用率</span><strong>${b?.pct || 0}%</strong></div>
    </div>
  </section>`;
}
function accountsPanel() {
  const cards = state.accounts;
  return `<section class="card settings-card">
    <div class="settings-card-head"><div><h3>信用卡与负债账户</h3><p>只记录卡名尾号、还款日和账单金额，不存密码、不代还。</p></div><button class="btn btn-soft btn-sm" type="button" data-action="open-account">${icon('plus', 'icon-sm')} 添加账户</button></div>
    <div class="account-grid">
      ${cards.length ? cards.map((card) => `<div class="account-card ${cardTypeTone(card.type)}"><div class="account-card-top"><div><strong>${esc(card.alias)}</strong><span>${esc(accountTypeLabel(card.type))}${card.tail_no ? ' · 尾号 ' + esc(card.tail_no) : ''}</span></div><button class="btn btn-icon btn-ghost" style="color:rgba(255,255,255,.72)" type="button" data-action="edit-account" data-id="${card.id}" aria-label="编辑">${icon('edit', 'icon-sm')}</button></div><div class="account-card-bill"><span>当前账单</span><strong>${money(card.bill_cents, 2)}</strong></div><div class="account-card-bottom"><span>${card.repayment_day ? `每月 ${card.repayment_day} 日还款` : '储蓄 / 电子钱包'}</span><span>${esc(accountTypeLabel(card.type))}</span></div></div>`).join('') : ''}
      <button class="account-add" type="button" data-action="open-account">${icon('plus')}<span>添加信用卡 / 花呗</span></button>
    </div>
    <div class="import-source-note" style="margin-top:14px">${icon('shield', 'icon-sm')} 账单金额仅用于还款提醒，不会与银行直连，也不会发起任何扣款。</div>
  </section>`;
}
function cardTypeTone(type) { return { huabei: 'orange', debit: 'slate', wallet: 'sand' }[type] || ''; }
function accountTypeLabel(type) { return { credit: '信用卡', huabei: '花呗 / 白条', debit: '储蓄卡', wallet: '电子钱包' }[type] || '账户'; }
function privacyPanel() {
  const family = state.family || {};
  return `<section class="card settings-card">
    <div class="settings-card-head"><div><h3>默认共享规则</h3><p>新建账目时的默认可见性，可逐笔修改。</p></div></div>
    <form data-form="privacy-save">
      <div class="privacy-options">
        <label class="privacy-option ${family.default_visibility === 'smart' ? 'selected' : ''}"><input type="radio" name="privacy" value="smart" ${family.default_visibility === 'smart' ? 'checked' : ''} /><span><strong>共同类目共享，个人消费私密（推荐）</strong><span>购物、娱乐、其他默认私密，其余共同类目默认共享。</span></span></label>
        <label class="privacy-option ${family.default_visibility === 'shared' ? 'selected' : ''}"><input type="radio" name="privacy" value="shared" ${family.default_visibility === 'shared' ? 'checked' : ''} /><span><strong>全部对伴侣可见</strong><span>适合完全共同管账的家庭。</span></span></label>
        <label class="privacy-option ${family.default_visibility === 'private' ? 'selected' : ''}"><input type="radio" name="privacy" value="private" ${family.default_visibility === 'private' ? 'checked' : ''} /><span><strong>全部默认私密</strong><span>共同支出需手动打开可见性。</span></span></label>
      </div>
      <div class="form-grid" style="margin-top:17px">
        <div class="field"><label for="dnd-start">免打扰开始</label><input class="input" id="dnd-start" name="dnd_start" type="time" value="${esc(family.dnd_start || '22:00')}" /></div>
        <div class="field"><label for="dnd-end">免打扰结束</label><input class="input" id="dnd-end" name="dnd_end" type="time" value="${esc(family.dnd_end || '08:00')}" /></div>
      </div>
      <div class="toggle-row"><div class="toggle-info"><strong>推送提醒</strong><span>未开启时，所有提醒仍会留在站内提醒中心</span></div><label class="switch"><input type="checkbox" name="notify_push" ${family.notify_push !== false ? 'checked' : ''} /><span></span></label></div>
      <div class="toggle-row"><div class="toggle-info"><strong>还款日提醒</strong><span>还款日前 3 天、1 天和当天各提醒一次</span></div><label class="switch"><input type="checkbox" name="notify_repay" ${family.notify_repay !== false ? 'checked' : ''} /><span></span></label></div>
      <div class="toggle-row"><div class="toggle-info"><strong>预算预警</strong><span>总预算或分类预算达到 80% / 100% 时提醒</span></div><label class="switch"><input type="checkbox" name="notify_budget" ${family.notify_budget !== false ? 'checked' : ''} /><span></span></label></div>
      <div class="toggle-row"><div class="toggle-info"><strong>订阅侦查</strong><span>发现周期扣费时合并为每日一条提醒</span></div><label class="switch"><input type="checkbox" name="notify_subscription" ${family.notify_subscription !== false ? 'checked' : ''} /><span></span></label></div>
      <button class="btn btn-primary" type="submit" style="margin-top:17px">保存设置</button>
    </form>
  </section>
  <section class="card settings-card"><div class="settings-card-head"><div><h3>隐私说明</h3><p>MVP 的安全边界</p></div></div><div class="privacy-flow"><div class="privacy-flow-row"><span>资金操作</span><strong>不接支付、不代扣、不代还</strong></div><div class="privacy-flow-row"><span>伴侣私密明细</span><strong>服务端查询层强制过滤</strong></div><div class="privacy-flow-row"><span>账单原文件</span><strong>本地演示不落盘</strong></div><div class="privacy-flow-row"><span>金额计算</span><strong>确定性程序，AI 不碰算术</strong></div></div></section>`;
}
function dataPanel() {
  return `<section class="card settings-card">
    <div class="settings-card-head"><div><h3>数据与账号</h3><p>你的账目可以随时带走，也可以注销。</p></div></div>
    <div class="data-actions">
      <button class="data-action" type="button" data-action="export-data"><div class="data-action-copy"><strong>导出全部账目</strong><span>CSV 格式，包含日期、金额、分类、成员与可见性</span></div>${icon('download')}</button>
      <button class="data-action" type="button" data-action="open-import"><div class="data-action-copy"><strong>导入新账单</strong><span>支持微信 / 支付宝 / 银行 CSV、Excel、ZIP 与截图</span></div>${icon('upload')}</button>
      <button class="data-action" type="button" data-action="logout"><div class="data-action-copy"><strong>退出当前账号</strong><span>不会删除任何家庭账目</span></div>${icon('logout')}</button>
    </div>
  </section>
  <section class="card settings-card danger-zone">
    <div class="settings-card-head"><div><h3>注销账号</h3><p>个人身份信息将被匿名化。家庭共同账目会保留给另一位成员。</p></div></div>
    <button class="btn btn-danger" type="button" data-action="delete-account">${icon('trash', 'icon-sm')} 注销我的账号</button>
  </section>
  <section class="card settings-card"><div class="settings-card-head"><div><h3>关于家和账房</h3><p>MVP 1.0 · 家庭财务 AI 管家</p></div><span class="pill green">${icon('shield', 'icon-sm')} 本地演示</span></div><p class="small muted" style="margin:0;line-height:1.8">本产品全程只读，不接入任何支付、扣款或转账通道。账单解析、分类与查账均为确定性逻辑；演示环境无需任何外部 API 密钥即可运行。</p></section>`;
}

async function saveBudget(form) {
  const total = Math.round(Number(form.total.value || 0) * 100);
  if (!Number.isFinite(total) || total < 0) { toast('请输入有效的预算金额', 'error'); return; }
  const categories = $$('input[data-cat-id]', form).map((input) => ({ category_id: Number(input.dataset.catId), amount_cents: Math.max(0, Math.round(Number(input.value || 0) * 100)) }));
  try {
    state.budgets = await api('/budgets', { method: 'PUT', body: { month: state.month, total_cents: total, categories } });
    toast('预算已保存', 'success');
    renderSettings('budget');
  } catch (error) { toast(error.message, 'error'); }
}
async function savePrivacy(form) {
  const data = { default_visibility: form.privacy.value };
  if (form.dnd_start) data.dnd_start = form.dnd_start.value;
  if (form.dnd_end) data.dnd_end = form.dnd_end.value;
  if (form.notify_push) data.notify_push = form.notify_push.checked;
  if (form.notify_repay) data.notify_repay = form.notify_repay.checked;
  if (form.notify_budget) data.notify_budget = form.notify_budget.checked;
  if (form.notify_subscription) data.notify_subscription = form.notify_subscription.checked;
  try {
    const context = await api('/families', { method: 'PATCH', body: data });
    await applyContext(context);
    toast('隐私与通知设置已保存', 'success');
    renderRoute();
  } catch (error) { toast(error.message, 'error'); }
}
async function exportData() {
  try {
    const response = await fetch(`${API}/transactions/export`, { headers: { Authorization: `Bearer ${state.token}` } });
    if (!response.ok) throw new Error('导出失败');
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `家和账房_账目导出_${todayISO()}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('账目已导出', 'success');
  } catch (error) { toast(error.message, 'error'); }
}
async function deleteAccount() {
  const ok = await confirmDialog({ title: '注销账号？', message: '这会匿名化你的手机号与姓名，并退出家庭空间。已入账的共同账目会保留。操作不可撤销。', confirmText: '继续注销', danger: true });
  if (!ok) return;
  const phrase = window.prompt('请输入「注销」以确认：');
  if (phrase !== '注销') { toast('已取消', 'info'); return; }
  try {
    await api('/me', { method: 'DELETE', body: { confirm: phrase } });
    state.token = '';
    localStorage.removeItem(TOKEN_KEY);
    clearState();
    closeModal(true);
    toast('账号已注销', 'success');
    renderAuth();
  } catch (error) { toast(error.message, 'error'); }
}

/* ---------- 通用弹窗 ---------- */
function openModal(html, className = '') {
  const root = $('#modal-root');
  root.innerHTML = `<div class="modal-backdrop" data-backdrop><div class="modal ${className}" role="dialog" aria-modal="true">${html}</div></div>`;
  document.body.classList.add('modal-open');
  setTimeout(() => { const input = root.querySelector('input:not([type=hidden]), textarea'); if (input && !root.querySelector('.modal .no-autofocus')) input.focus(); }, 80);
}
function closeModal(force = false) {
  if (!force && state.confirmResolver) { resolveConfirm(false); return; }
  $('#modal-root').innerHTML = '';
  document.body.classList.remove('modal-open');
  state.voiceDraft = null;
  state.activeTxn = null;
}
function resolveConfirm(value) {
  const resolver = state.confirmResolver;
  state.confirmResolver = null;
  closeModal(true);
  if (resolver) resolver(value);
}
function confirmDialog({ title, message, confirmText = '确认', cancelText = '取消', danger = false }) {
  return new Promise((resolve) => {
    state.confirmResolver = resolve;
    openModal(`
      <div class="modal-head"><div><h3>${esc(title)}</h3><p>${esc(message)}</p></div><button class="modal-close" type="button" data-action="close-modal">${icon('x')}</button></div>
      <div class="modal-body"><div style="display:flex;justify-content:flex-end;gap:8px"><button class="btn btn-soft" type="button" data-action="confirm-no">${esc(cancelText)}</button><button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" type="button" data-action="confirm-yes">${esc(confirmText)}</button></div></div>
    `);
  });
}

/* ---------- 记一笔 ---------- */
function modalHeader(title, desc) {
  return `<div class="modal-head"><div><h3>${esc(title)}</h3><p>${esc(desc)}</p></div><button class="modal-close" type="button" data-action="close-modal">${icon('x')}</button></div>`;
}
function categoryChoices(direction, selectedId = null) {
  const cats = (state.meta?.categories || []).filter((cat) => cat.direction === direction);
  return cats.map((cat) => `<button class="category-choice ${Number(selectedId) === cat.id ? 'selected' : ''}" type="button" data-action="txn-category" data-id="${cat.id}" data-code="${esc(cat.code)}"><span class="cat-icon">${esc(cat.icon)}</span>${esc(cat.name)}</button>`).join('');
}
function openAddModal(direction = 'expense') {
  const cats = (state.meta?.categories || []).filter((cat) => cat.direction === direction);
  const first = cats[0];
  const defaultVisible = !['shopping', 'fun', 'other'].includes(first?.code);
  const accounts = state.accounts || [];
  const now = new Date();
  openModal(`
    ${modalHeader('记一笔', '金额只由确定性程序换算为分，确认后才会入账。')}
    <form data-form="add-txn">
      <div class="modal-body">
        <div class="segmented" style="margin-bottom:8px"><button type="button" class="${direction === 'expense' ? 'active' : ''}" data-action="txn-direction" data-value="expense">支出</button><button type="button" class="${direction === 'income' ? 'active' : ''}" data-action="txn-direction" data-value="income">收入</button></div>
        <div class="amount-input"><span>¥</span><input name="amount" inputmode="decimal" placeholder="0.00" autocomplete="off" /><small>CNY</small></div>
        <input type="hidden" name="direction" value="${direction}" />
        <div class="field"><label>分类</label><div class="category-grid" data-category-grid>${categoryChoices(direction, first?.id)}</div><input type="hidden" name="category_id" value="${first?.id || ''}" data-category-input /></div>
        <div class="form-grid">
          <div class="field"><label for="add-merchant">商家 / 地点</label><input class="input" id="add-merchant" name="merchant" maxlength="80" placeholder="例如：便利店、盒马鲜生" /></div>
          <div class="field"><label for="add-date">日期</label><input class="input" id="add-date" name="txn_date" type="date" max="${todayISO()}" value="${todayISO()}" /></div>
          <div class="field"><label for="add-item">买了什么 / 事由</label><input class="input" id="add-item" name="item" maxlength="120" placeholder="例如：一瓶绿茶、周末采购" /></div>
          <div class="field"><label for="add-account">支付账户</label><select class="select" id="add-account" name="account_id"><option value="">不指定</option>${accounts.map((account) => `<option value="${account.id}">${esc(account.alias)}${account.tail_no ? ` (${esc(account.tail_no)})` : ''}</option>`).join('')}</select></div>
          <div class="field span-2"><label for="add-note">备注 / 原因（可选）</label><input class="input" id="add-note" name="note" maxlength="200" placeholder="例如：口渴、加班、朋友聚会" /></div>
        </div>
        <div class="visibility-toggle"><div class="visibility-copy">${icon('lock')}<div><strong>对伴侣可见</strong><span>关闭后仅自己可见；家庭汇总仍会计入总额</span></div></div><label class="switch"><input type="checkbox" name="visible" ${defaultVisible ? 'checked' : ''} /><span></span></label></div>
        <button class="voice-cta" type="button" data-action="open-voice">${icon('mic')} 懒得打字？说一句「买咖啡 28」</button>
        <div class="modal-foot" style="padding:0"><button class="btn btn-soft" type="button" data-action="close-modal">取消</button><button class="btn btn-primary" type="submit">确认记账</button></div>
      </div>
    </form>
  `);
  setTimeout(() => $('input[name=amount]')?.focus(), 120);
}
function changeTxnDirection(button) {
  const direction = button.dataset.value;
  const form = button.closest('form');
  $$('.segmented [data-action="txn-direction"]', form).forEach((el) => el.classList.toggle('active', el.dataset.value === direction));
  form.direction.value = direction;
  const cats = (state.meta?.categories || []).filter((cat) => cat.direction === direction);
  const first = cats[0];
  $('[data-category-grid]', form).innerHTML = categoryChoices(direction, first?.id);
  $('[data-category-input]', form).value = first?.id || '';
}
function selectTxnCategory(button) {
  const form = button.closest('form');
  $$('.category-choice', form).forEach((el) => el.classList.remove('selected'));
  button.classList.add('selected');
  $('[data-category-input]', form).value = button.dataset.id;
}
async function submitAdd(form, event) {
  event.preventDefault();
  const button = $('button[type=submit]', form);
  const amount = Number(form.amount.value);
  if (!Number.isFinite(amount) || amount <= 0) { toast('请输入大于 0 的金额', 'error'); form.amount.focus(); return; }
  if (!form.category_id.value) { toast('请选择一个分类', 'error'); return; }
  button.disabled = true;
  try {
    const result = await api('/transactions', {
      method: 'POST',
      body: {
        amount_yuan: amount,
        direction: form.direction.value,
        category_id: Number(form.category_id.value),
        merchant: form.merchant.value,
        item: form.item.value,
        note: form.note?.value || '',
        txn_date: form.txn_date.value,
        account_id: form.account_id.value ? Number(form.account_id.value) : null,
        visible_to_partner: form.visible.checked,
        source: 'manual',
        client_txn_id: `web-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      }
    });
    closeModal(true);
    toast('已经记下这一笔', 'success');
    renderRoute();
  } catch (error) {
    button.disabled = false;
    toast(error.message, 'error');
  }
}

/* ---------- 语音记一笔 ---------- */
function openVoiceModal() {
  openModal(`
    ${modalHeader('语音记一笔', '一句话只记一笔。先出草稿，确认后才入账。')}
    <div class="modal-body">
      <form data-form="voice-parse">
        <div class="field"><label for="voice-text">说一句话</label><textarea class="textarea" id="voice-text" name="text" rows="3" maxlength="120" placeholder="例如：今天中午吃火锅花了 168"></textarea></div>
        <div class="filter-chips" style="margin-bottom:13px">${['买咖啡 28', '昨天超市买菜 86.5', '打车 35 块'].map((text) => `<button class="filter-chip" type="button" data-action="voice-example" data-text="${esc(text)}">${esc(text)}</button>`).join('')}</div>
        <div class="voice-cta" style="margin-bottom:15px" data-action="voice-dictate">${icon('mic')} 点击开始说话（使用浏览器语音识别）</div>
        <div class="modal-foot" style="padding:0"><button class="btn btn-soft" type="button" data-action="close-modal">取消</button><button class="btn btn-primary" type="submit">${icon('sparkles', 'icon-sm')} 生成草稿</button></div>
      </form>
    </div>
  `, 'wide');
}
async function parseVoice(form, event) {
  event.preventDefault();
  const text = form.text.value.trim();
  if (!text) { toast('先说一句话吧', 'error'); return; }
  const button = $('button[type=submit]', form);
  button.disabled = true;
  try {
    const result = await api('/transactions/voice-parse', { method: 'POST', body: { text } });
    state.voiceDraft = result;
    if (result.status === 'need_clarify') renderVoiceClarify(result);
    else renderVoiceDraft(result);
  } catch (error) { toast(error.message, 'error'); button.disabled = false; }
}
function renderVoiceClarify(result) {
  openModal(`
    ${modalHeader('听起来不止一笔', result.message || '一次只记一笔，先选哪一笔？')}
    <div class="modal-body">
      <div class="voice-candidates">${(result.candidates || []).map((candidate, index) => `<button class="voice-candidate" type="button" data-action="voice-candidate" data-index="${index}"><div class="candidate-main"><strong>${esc(candidate.item || candidate.merchant || '一笔消费')}</strong><span>${esc(candidate.category?.name || '待分类')} · ${esc(candidate.direction === 'income' ? '收入' : '支出')}</span></div><em>${money(candidate.amount_cents, 2)}</em>${icon('chevronRight')}</button>`).join('')}</div>
      <div class="import-source-note" style="margin-top:15px">${icon('info')} 系统不会自动拆成多笔。选定一笔后生成草稿，其余可以稍后补记。</div>
      <div class="modal-foot" style="padding:18px 0 0"><button class="btn btn-soft" type="button" data-action="open-voice">重新说</button></div>
    </div>
  `, 'wide');
}
function renderVoiceDraft(result) {
  const draft = result.draft || {};
  state.voiceDraft = result;
  const missing = result.missing || [];
  const categories = (state.meta?.categories || []).filter((cat) => cat.direction === (draft.direction || 'expense'));
  const purpose = draft.purpose || '';
  const expenseType = draft.expense_type || null;
  const typeMissing = missing.includes('expense_type') || !expenseType;
  const extract = result.extract || draft.extract;
  openModal(`
    ${modalHeader(
      result.engine === 'llm' ? '模型已识别' : '规则已识别',
      result.engine === 'llm'
        ? '模型只做理解，金额已与原话核对。'
        : '模型未启用或调用失败，已自动回退到确定性规则。'
    )}
    <form data-form="voice-confirm">
      <div class="modal-body">
        ${draft.complete_sentence ? `<div class="draft-complete">${icon('sparkles')} <span><strong>已自动补全原话：</strong>${esc(draft.complete_sentence)}</span></div>` : ''}
        <div class="voice-required">
          <span class="${draft.amount_cents ? 'ok' : 'missing'}">${icon('wallet', 'icon-sm')} 金额 <strong>${draft.amount_cents ? money(draft.amount_cents, 2) : '待补'}</strong></span>
          <span class="${purpose ? 'ok' : 'missing'}">${icon('file', 'icon-sm')} 费用用途 <strong>${esc(purpose || '待补')}</strong></span>
          <span class="${!typeMissing ? 'ok' : 'missing'}">${icon('target', 'icon-sm')} 费用类型 <strong>${esc(expenseType?.name || '待选')}</strong></span>
        </div>
        ${draft.warning ? `<div class="draft-warning">${icon('alert')} ${esc(draft.warning)}</div>` : ''}
        ${missing.includes('amount') ? `<div class="draft-warning">${icon('alert')} 没有识别到金额，请补一个具体数字。</div>` : ''}
        ${missing.includes('purpose') ? `<div class="draft-warning">${icon('alert')} 没有识别到这笔钱花在什么上，请补充费用用途。</div>` : ''}
        ${typeMissing ? `<div class="draft-warning">${icon('alert')} 费用类型还不确定，请手动选择。</div>` : ''}
        <div class="amount-input"><span>¥</span><input name="amount_yuan" inputmode="decimal" value="${draft.amount_cents ? (draft.amount_cents / 100).toFixed(2) : ''}" placeholder="0.00" /><small>元</small></div>
        <div class="form-grid">
          <div class="field"><label for="voice-item">费用用途 / 买了什么</label><input class="input" id="voice-item" name="item" value="${esc(purpose)}" maxlength="120" placeholder="例如：烤串、咖啡、打车" /></div>
          <div class="field"><label for="voice-merchant">商家 / 地点</label><input class="input" id="voice-merchant" name="merchant" value="${esc(draft.merchant || '')}" maxlength="80" /></div>
          <div class="field"><label for="voice-category">费用类型</label><select class="select" id="voice-category" name="category_id"><option value="" ${typeMissing ? 'selected' : ''}>请选择费用类型</option>${categories.map((cat) => `<option value="${cat.id}" ${cat.id === expenseType?.id ? 'selected' : ''}>${esc(cat.icon)} ${esc(cat.name)}</option>`).join('')}</select><div class="field-hint">确认后会记住这个商家的分类</div></div>
          <div class="field"><label for="voice-date">日期</label><input class="input" id="voice-date" name="txn_date" type="date" max="${todayISO()}" value="${esc(draft.txn_date || todayISO())}" /></div>
          ${extract ? `<div class="field span-2"><label for="voice-note">原因</label><select class="select" id="voice-note" name="note"><option value="个人需求" ${draft.note !== '社交邀请' ? 'selected' : ''}>个人需求</option><option value="社交邀请" ${draft.note === '社交邀请' ? 'selected' : ''}>社交邀请</option></select><div class="field-hint">仅当句中出现朋友/同事/请客/邀请时才是社交邀请</div></div>` : `<div class="field span-2"><label for="voice-note">备注 / 原因（可选）${draft.reason_source === 'inferred' ? '<span class="reason-badge">系统推测</span>' : ''}</label><input class="input" id="voice-note" name="note" maxlength="200" value="${esc(draft.note || '')}" placeholder="例如：口渴、加班" />${draft.reason_source === 'inferred' ? `<div class="field-hint">按「${esc(draft.brand?.name || '应用类型')}」推测，可修改</div>` : ''}</div>`}
        </div>
        <div class="visibility-toggle" style="margin-top:13px"><div class="visibility-copy">${icon('lock')}<div><strong>对伴侣可见</strong><span>关闭后仅自己可见</span></div></div><label class="switch"><input type="checkbox" name="visible" checked /><span></span></label></div>
        <div class="modal-foot" style="padding:19px 0 0"><button class="btn btn-soft" type="button" data-action="open-voice">重新说</button><button class="btn btn-primary" type="submit">${icon('check', 'icon-sm')} 确认记账</button></div>
      </div>
    </form>
  `, 'wide');
  if (missing.includes('amount') || !draft.amount_cents) setTimeout(() => $('input[name=amount_yuan]')?.focus(), 120);
  else if (!purpose) setTimeout(() => $('#voice-item')?.focus(), 120);
  else if (typeMissing) setTimeout(() => $('#voice-category')?.focus(), 120);
}
async function confirmVoice(form, event) {
  event.preventDefault();
  const amount = Number(form.amount_yuan.value);
  if (!Number.isFinite(amount) || amount <= 0) { toast('请补一个大于 0 的具体金额', 'error'); form.amount_yuan.focus(); return; }
  const purpose = form.item.value.trim();
  if (!purpose) { toast('请补充这笔钱花在什么上', 'error'); form.item.focus(); return; }
  if (!form.category_id.value) { toast('请选择费用类型', 'error'); form.category_id.focus(); return; }
  const button = $('button[type=submit]', form);
  button.disabled = true;
  try {
    await api('/transactions', {
      method: 'POST',
      body: {
        amount_yuan: amount,
        direction: state.voiceDraft?.draft?.direction || 'expense',
        category_id: Number(form.category_id.value),
        merchant: form.merchant.value,
        item: form.item.value,
        note: form.note?.value || '',
        txn_date: form.txn_date.value,
        txn_time: state.voiceDraft?.draft?.txn_time || undefined,
        visible_to_partner: form.visible.checked,
        source: 'voice',
        client_txn_id: `voice-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      }
    });
    const extract = state.voiceDraft?.extract || state.voiceDraft?.draft?.extract;
    if (extract) {
      const normalize = (item) => ({
        action: String(item.action || '').trim(),
        location: String(item.location || '').trim(),
        amount: Number(item.amount || 0),
        reason: item.reason
      });
      const original = normalize(extract);
      const corrected = normalize({
        action: form.item.value,
        location: form.merchant.value,
        amount,
        reason: form.note?.value
      });
      if (JSON.stringify(original) !== JSON.stringify(corrected)) {
        await api('/transactions/voice-corrections', {
          method: 'POST',
          body: { source_text: state.voiceDraft.raw_text || '', original: extract, corrected }
        }).catch(() => {});
      }
    }
    closeModal(true);
    toast('语音账目已入账', 'success');
    renderRoute();
  } catch (error) { button.disabled = false; toast(error.message, 'error'); }
}
function startDictation(textarea) {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { toast('当前浏览器不支持语音识别，请直接输入文字。', 'error'); return; }
  const recognition = new SR();
  recognition.lang = 'zh-CN';
  recognition.interimResults = false;
  recognition.onresult = (event) => { textarea.value = event.results[0][0].transcript; };
  recognition.onerror = () => toast('没有听清，请再试一次或直接输入。', 'error');
  try { recognition.start(); toast('正在听…', 'info'); } catch (error) { toast('语音识别暂不可用', 'error'); }
}
function useVoiceCandidate(index) {
  const candidate = state.voiceDraft?.candidates?.[index];
  if (!candidate) return;
  const result = { status: 'draft', message: '已选好一笔，确认后入账。', missing: [], draft: { ...candidate, txn_date: todayISO(), confidence: .85, warning: '' }, candidates: [] };
  renderVoiceDraft(result);
}

/* ---------- 账单导入 ---------- */
function openImportModal() {
  state.importBatch = null;
  openModal(`
    ${modalHeader('导入账单', '支持微信 / 支付宝 / 银行 CSV、Excel、ZIP、PDF 与账单截图。')}
    <div class="modal-body">
      <div class="dropzone" data-dropzone><div class="drop-icon">${icon('upload')}</div><strong>把账单文件拖到这里</strong><p>或点击选择文件 · CSV / Excel / ZIP / PDF / 截图 · 单文件不超过 100MB</p><input type="file" accept=".csv,.txt,.xlsx,.zip,.pdf,.png,.jpg,.jpeg,.webp" hidden data-file-input /></div>
      <div class="import-options">
        <button class="import-option" type="button" data-action="import-sample">${icon('sparkles')}<div><strong>载入示例账单</strong><span>6 笔微信账目，体验识别与确认</span></div></button>
        <a class="import-option" href="/api/v1/imports/template" download>${icon('download')}<div><strong>下载 CSV 模板</strong><span>按模板整理后上传</span></div></a>
      </div>
      <div class="import-source-note">${icon('shield')} <span>原文件不在本地落盘；金额、日期缺失或分类低置信的条目会进入待确认，不会静默入账。</span></div>
      <div id="import-stage"></div>
      <div class="modal-foot" style="padding:19px 0 0"><button class="btn btn-soft" type="button" data-action="close-modal">关闭</button></div>
    </div>
  `, 'xwide');
  const dropzone = $('[data-dropzone]');
  const fileInput = $('[data-file-input]');
  dropzone?.addEventListener('click', () => fileInput.click());
  fileInput?.addEventListener('change', () => { if (fileInput.files[0]) uploadImport(fileInput.files[0]); });
  ['dragenter', 'dragover'].forEach((name) => dropzone?.addEventListener(name, (event) => { event.preventDefault(); dropzone.classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach((name) => dropzone?.addEventListener(name, (event) => { event.preventDefault(); dropzone.classList.remove('dragover'); }));
  dropzone?.addEventListener('drop', (event) => { const file = event.dataTransfer.files[0]; if (file) uploadImport(file); });
}
async function uploadImport(file) {
  const stage = $('#import-stage');
  if (!stage) return;
  stage.innerHTML = `<div class="import-result" style="background:var(--paper-2);color:var(--ink-soft)">${icon('clock')} 正在解析 ${esc(file.name)}…</div>`;
  const form = new FormData();
  form.append('file', file);
  form.append('client_batch_id', `web-${Date.now()}`);
  try {
    const batch = await api('/imports/upload', { method: 'POST', body: form });
    state.importBatch = batch;
    renderImportPreview(batch);
  } catch (error) {
    stage.innerHTML = `<div class="form-error">${icon('alert')} ${esc(error.message)}</div>`;
  }
}
async function loadSampleImport() {
  const stage = $('#import-stage');
  if (stage) stage.innerHTML = `<div class="import-result" style="background:var(--paper-2);color:var(--ink-soft)">${icon('clock')} 正在载入示例账单…</div>`;
  try {
    const batch = await api('/imports/sample', { method: 'POST' });
    state.importBatch = batch;
    renderImportPreview(batch);
  } catch (error) { if (stage) stage.innerHTML = `<div class="form-error">${icon('alert')} ${esc(error.message)}</div>`; }
}
function renderImportPreview(batch) {
  const stage = $('#import-stage');
  if (!stage) return;
  const items = batch.items || [];
  const sourceLabelMap = { wechat: '微信支付', alipay: '支付宝', bank: '银行卡', screenshot: '截图识别' };
  stage.innerHTML = `
    <div style="margin-top:17px">
      <div class="import-preview-head"><div><strong>识别到 ${items.length} 笔</strong><span> · ${esc(batch.filename)} · ${sourceLabelMap[batch.source] || batch.source}${batch.fail ? ` · ${batch.fail} 笔未识别` : ''}</span></div><span class="pill ${batch.duplicates ? 'amber' : 'green'}">${batch.duplicates ? `${batch.duplicates} 笔疑似重复` : '准备确认'}</span></div>
      ${items.length ? '' : `<div class="form-error">${icon('alert')} 没有可入账的明细。请确认文件里包含「交易时间」「金额」「收/支」列；若为加密 ZIP 或旧版 XLS，请先在微信中重新导出 CSV。</div>`}
      <div class="import-list">${items.map((item) => `<div class="import-line ${item.status === 'duplicate' ? 'duplicate' : ''}"><input type="checkbox" data-import-check="${item.id}" ${item.status === 'duplicate' ? 'disabled' : 'checked'} /><div class="import-line-main"><strong>${esc(item.merchant || item.item)}</strong><span>${esc(item.txn_date)} · ${esc(item.item || '')} ${item.confidence < .8 ? '· 待确认' : ''}</span></div><div class="import-line-side"><strong style="color:${item.direction === 'income' ? 'var(--forest-3)' : 'var(--ink)'}">${item.direction === 'income' ? '+' : '−'}${money(item.amount_cents, 2)}</strong><select data-import-cat="${item.id}">${(state.meta?.categories || []).filter((cat) => cat.direction === item.direction).map((cat) => `<option value="${cat.id}" ${cat.id === item.category?.id ? 'selected' : ''}>${esc(cat.icon)} ${esc(cat.name)}</option>`).join('')}</select></div></div>`).join('')}</div>
      <div class="visibility-toggle" style="margin-top:12px"><div class="visibility-copy">${icon('lock')}<div><strong>默认对伴侣可见</strong><span>确认前可统一调整；之后仍可逐笔修改</span></div></div><label class="switch"><input type="checkbox" data-import-visible checked /><span></span></label></div>
      <div class="modal-foot" style="padding:17px 0 0"><button class="btn btn-soft" type="button" data-action="open-import">重新选择</button>${items.length ? `<button class="btn btn-primary" type="button" data-action="confirm-import">确认入账 ${items.filter((item) => item.status !== 'duplicate').length} 笔</button>` : ''}</div>
    </div>`;
}
async function confirmImport() {
  const batch = state.importBatch;
  if (!batch) return;
  const checked = $$('[data-import-check]:checked').map((el) => Number(el.dataset.importCheck));
  if (!checked.length) { toast('至少选择一笔', 'error'); return; }
  const edits = checked.map((id) => ({ raw_id: id, category_id: Number($(`[data-import-cat="${id}"]`)?.value) || null, visible_to_partner: $('[data-import-visible]')?.checked !== false }));
  const button = $('[data-action="confirm-import"]');
  if (button) { button.disabled = true; button.innerHTML = '正在入账…'; }
  try {
    const result = await api(`/imports/${batch.batch_id}/confirm`, { method: 'POST', body: { item_ids: checked, edits } });
    const stage = $('#import-stage');
    if (stage) stage.innerHTML = `<div style="margin-top:17px"><div class="import-result">${icon('check')} <div><strong>${esc(result.message)}</strong><br/><span style="font-size:10px;opacity:.7">重复与失败账目不会污染家庭账本。</span></div></div><div class="modal-foot" style="padding:0"><button class="btn btn-soft" type="button" data-action="close-modal">完成</button><button class="btn btn-primary" type="button" data-action="import-go-ledger">查看账目 ${icon('arrowUpRight', 'icon-sm')}</button></div></div>`;
    toast('账单已确认入账', 'success');
    await loadHome();
  } catch (error) { toast(error.message, 'error'); if (button) { button.disabled = false; button.textContent = '确认入账'; } }
}

/* ---------- 月份选择 ---------- */
function openMonthPicker() {
  const months = [];
  for (let index = 7; index >= 0; index -= 1) months.push(shiftMonthKey(currentMonth(), -index));
  openModal(`
    ${modalHeader('选择账期', '看板、账目与预算会同步切换。')}
    <div class="modal-body"><div class="category-grid" style="grid-template-columns:repeat(3,1fr)">${months.map((month) => `<button class="category-choice ${month === state.month ? 'selected' : ''}" type="button" data-action="select-month" data-month="${month}">${monthLabel(month)}</button>`).join('')}</div><div class="import-source-note" style="margin-top:15px">${icon('info')} 当前演示数据覆盖近 6 个月，可用于查看趋势与环比。</div></div>
  `);
}
async function selectMonth(month) {
  state.month = month;
  closeModal(true);
  renderRoute();
}

/* ---------- 账目详情 ---------- */
function openTxnDetail(id) {
  const txn = state.txnCache.get(Number(id));
  if (!txn) { toast('账目信息已过期，请刷新列表', 'error'); return; }
  state.activeTxn = txn;
  const mine = txn.is_mine;
  const categories = (state.meta?.categories || []).filter((cat) => cat.direction === txn.direction);
  openModal(`
    ${modalHeader('账目详情', mine ? '修改分类会形成你的个人规则，下次同类商家自动沿用。' : '这是伴侣共享给你的账目，你可以查看但不能修改。')}
    <div class="modal-body">
      <div class="detail-top"><div class="txn-icon" style="background:${safeColor(txn.category?.color)}18">${esc(txn.category?.icon || '·')}</div><div class="detail-amount ${txn.direction === 'income' ? 'income' : ''}">${txn.direction === 'income' ? '+' : '−'}${money(txn.amount_cents, 2)}</div><div class="detail-merchant">${esc(txn.merchant || txn.item || '未命名账目')}</div></div>
      <div class="detail-rows">
        <div class="detail-row"><span>分类</span><strong>${esc(txn.category?.icon)} ${esc(txn.category?.name)}</strong></div>
        <div class="detail-row"><span>日期</span><strong>${fullDateLabel(txn.txn_date)} ${esc(txn.txn_time)}</strong></div>
        <div class="detail-row"><span>成员</span><strong>${esc(txn.owner?.name)}${txn.is_mine ? '（我）' : ''}</strong></div>
        <div class="detail-row"><span>支付账户</span><strong>${esc(txn.account?.alias || '未指定')}</strong></div>
        <div class="detail-row"><span>可见性</span><strong>${txn.visible_to_partner ? '对伴侣可见' : '仅自己可见'}</strong></div>
        <div class="detail-row"><span>来源</span><strong>${esc(sourceLabel(txn.source))}</strong></div>
        ${txn.note ? `<div class="detail-row"><span>备注 / 原因</span><strong>${esc(txn.note)}</strong></div>` : ''}
      </div>
      ${mine ? `<div class="detail-edit">
        <div class="form-grid"><div class="field"><label>修改分类</label><select class="select" id="detail-category">${categories.map((cat) => `<option value="${cat.id}" ${cat.id === txn.category?.id ? 'selected' : ''}>${esc(cat.icon)} ${esc(cat.name)}</option>`).join('')}</select></div><div class="field"><label>可见性</label><select class="select" id="detail-visible"><option value="1" ${txn.visible_to_partner ? 'selected' : ''}>对伴侣可见</option><option value="0" ${!txn.visible_to_partner ? 'selected' : ''}>仅自己可见</option></select></div></div>
        <div class="detail-actions"><button class="btn btn-primary" type="button" data-action="save-txn">${icon('check', 'icon-sm')} 保存修改</button><button class="btn btn-danger" type="button" data-action="delete-txn">${icon('trash', 'icon-sm')} 删除</button></div>
      </div>` : ''}
    </div>
  `);
}
async function saveTxn() {
  const txn = state.activeTxn;
  if (!txn) return;
  try {
    const result = await api(`/transactions/${txn.id}`, { method: 'PATCH', body: { category_id: Number($('#detail-category').value), visible_to_partner: $('#detail-visible').value === '1' } });
    state.txnCache.set(txn.id, result.transaction);
    closeModal(true);
    toast('账目已更新，分类规则已学习', 'success');
    renderRoute();
  } catch (error) { toast(error.message, 'error'); }
}
async function deleteTxn() {
  const txn = state.activeTxn;
  if (!txn) return;
  const ok = await confirmDialog({ title: '删除这笔账？', message: '删除后会红冲，不计入总额与预算。该操作会保留审计记录。', confirmText: '删除', danger: true });
  if (!ok) return;
  try {
    await api(`/transactions/${txn.id}`, { method: 'DELETE' });
    closeModal(true);
    toast('已删除并红冲', 'success');
    renderRoute();
  } catch (error) { toast(error.message, 'error'); }
}

/* ---------- 账户弹窗 ---------- */
function openAccountModal(id = null) {
  const card = id ? state.accounts.find((item) => item.id === Number(id)) : null;
  openModal(`
    ${modalHeader(card ? '编辑负债账户' : '添加负债账户', '只记录卡名、尾号、还款日与账单金额。')}
    <form data-form="account-save" data-id="${card?.id || ''}">
      <div class="modal-body">
        <div class="form-grid">
          <div class="field"><label for="acct-alias">账户名称</label><input class="input" id="acct-alias" name="alias" maxlength="30" value="${esc(card?.alias || '')}" placeholder="例如：招商银行信用卡" /></div>
          <div class="field"><label for="acct-type">类型</label><select class="select" id="acct-type" name="type" ${card ? 'disabled' : ''}>${['credit', 'huabei', 'debit', 'wallet'].map((type) => `<option value="${type}" ${card?.type === type ? 'selected' : ''}>${accountTypeLabel(type)}</option>`).join('')}</select></div>
          <div class="field"><label for="acct-tail">卡号尾号</label><input class="input" id="acct-tail" name="tail_no" maxlength="4" value="${esc(card?.tail_no || '')}" placeholder="4 位数字" /></div>
          <div class="field"><label for="acct-day">每月还款日</label><input class="input" id="acct-day" name="repayment_day" type="number" min="1" max="31" value="${card?.repayment_day || ''}" placeholder="例如：28" /></div>
          <div class="field span-2"><label for="acct-bill">当前账单金额（元）</label><input class="input" id="acct-bill" name="bill" inputmode="decimal" value="${card ? (card.bill_cents / 100).toFixed(2) : ''}" placeholder="0.00" /></div>
        </div>
        <div class="import-source-note" style="margin-top:13px">${icon('shield')} 不存储银行卡密码、短信验证码或完整卡号。提醒只做站内提示。</div>
        <div class="modal-foot" style="padding:19px 0 0"><button class="btn btn-soft" type="button" data-action="close-modal">取消</button><button class="btn btn-primary" type="submit">保存账户</button></div>
      </div>
    </form>
  `);
}
async function saveAccount(form, event) {
  event.preventDefault();
  const id = form.dataset.id ? Number(form.dataset.id) : null;
  const body = {
    alias: form.alias.value.trim(),
    type: form.type.value,
    tail_no: form.tail_no.value.trim() || null,
    repayment_day: form.repayment_day.value ? Number(form.repayment_day.value) : null,
    bill_cents: Math.max(0, Math.round(Number(form.bill.value || 0) * 100))
  };
  if (!body.alias) { toast('请填写账户名称', 'error'); return; }
  try {
    if (id) await api(`/accounts/${id}`, { method: 'PATCH', body });
    else await api('/accounts', { method: 'POST', body });
    const context = await api('/auth/me');
    await applyContext(context);
    closeModal(true);
    toast(id ? '账户已更新' : '账户已添加', 'success');
    renderRoute();
  } catch (error) { toast(error.message, 'error'); }
}

/* ---------- 提醒动作 ---------- */
async function reminderAction(id, action) {
  try {
    await api(`/reminders/${id}/action`, { method: 'POST', body: { action } });
    toast({ done: '已标记处理', ignore: '已忽略', mute: '不再提醒', read: '已读' }[action] || '已更新', 'success');
    await loadReminders();
    renderReminders();
  } catch (error) { toast(error.message, 'error'); }
}
async function subscriptionAction(id, action) {
  try {
    await api(`/subscriptions/${id}/action`, { method: 'POST', body: { action } });
    toast(action === 'subscribed' ? '已纳入续费监控' : '已标记为非订阅', 'success');
    await loadReminders();
    renderReminders();
  } catch (error) { toast(error.message, 'error'); }
}
async function scanReminders() {
  try {
    const result = await api('/reminders/scan', { method: 'POST' });
    toast('检查完成，新的提醒会出现在这里', 'success');
    await loadReminders();
    renderReminders();
  } catch (error) { toast(error.message, 'error'); }
}
async function readAllReminders() {
  try {
    await api('/reminders/read-all', { method: 'POST' });
    await loadReminders();
    renderReminders();
    toast('已全部标记已读', 'success');
  } catch (error) { toast(error.message, 'error'); }
}

/* ---------- 路由 ---------- */
function navigate(page, params = {}) {
  const query = new URLSearchParams(params).toString();
  const target = `#/${page}${query ? `?${query}` : ''}`;
  if (location.hash === target) renderRoute(); else location.hash = target;
}
function parseRoute() {
  const raw = location.hash.replace(/^#\/?/, '') || 'home';
  const [page, query] = raw.split('?');
  return { page: page || 'home', params: new URLSearchParams(query || '') };
}
async function renderRoute() {
  const seq = ++state.renderSeq;
  if (!state.token) { renderAuth(); return; }
  if (!state.user) {
    try { await hydrate(); } catch (error) { renderAuth(error.message); return; }
  }
  if (!state.family) { renderOnboarding(); return; }
  const route = parseRoute();
  const page = ['home', 'ledger', 'ask', 'reminders', 'family', 'settings'].includes(route.page) ? route.page : 'home';
  state.page = page;
  if (page === 'settings') {
    const tab = ['budget', 'accounts', 'privacy', 'data'].includes(route.params.get('tab')) ? route.params.get('tab') : 'budget';
    state.settingsTab = tab;
  }
  if (page === 'ask') { renderAsk(); return; }
  const actions = page === 'home' || page === 'ledger' ? homeActions() : page === 'reminders' ? `<button class="btn btn-soft" type="button" data-action="scan-reminders">${icon('refresh', 'icon-sm')} 重新检查</button>` : '';
  $('#app').innerHTML = loadingShell(page, actions);
  try {
    if (page === 'home') {
      await loadHome();
      if (seq !== state.renderSeq) return;
      renderHome();
    } else if (page === 'ledger') {
      await loadLedger();
      if (seq !== state.renderSeq) return;
      renderLedger();
    } else if (page === 'reminders') {
      await loadReminders();
      if (seq !== state.renderSeq) return;
      renderReminders();
    } else if (page === 'family') {
      await loadFamily();
      if (seq !== state.renderSeq) return;
      renderFamily();
    } else if (page === 'settings') {
      await loadSettings(state.settingsTab);
      if (seq !== state.renderSeq) return;
      renderSettings(state.settingsTab);
    }
  } catch (error) {
    if (seq !== state.renderSeq) return;
    $('#app').innerHTML = shell(errorPanel(error.message), page, actions);
    afterShellRender();
  }
}

/* ---------- 全局事件 ---------- */
document.addEventListener('click', async (event) => {
  const nav = event.target.closest('[data-nav]');
  if (nav) {
    event.preventDefault();
    navigate(nav.dataset.nav);
    return;
  }
  const target = event.target.closest('[data-action]');
  if (!target) return;
  const action = target.dataset.action;
  try {
    if (action === 'fill-code') {
      requestLoginCode(target);
    } else if (action === 'demo-login') {
      demoLogin(target.dataset.person);
    } else if (action === 'logout') {
      const ok = await confirmDialog({ title: '退出登录？', message: '不会删除任何账目。下次登录可继续使用。', confirmText: '退出' });
      if (ok) logoutLocal();
    } else if (action === 'month-picker') {
      openMonthPicker();
    } else if (action === 'select-month') {
      selectMonth(target.dataset.month);
    } else if (action === 'open-add') {
      openAddModal('expense');
    } else if (action === 'open-import' || action === 'import-sample') {
      if (action === 'import-sample') loadSampleImport();
      else openImportModal();
    } else if (action === 'open-voice') {
      openVoiceModal();
    } else if (action === 'open-account') {
      openAccountModal();
    } else if (action === 'edit-account') {
      openAccountModal(target.dataset.id);
    } else if (action === 'open-txn') {
      openTxnDetail(target.dataset.id);
    } else if (action === 'close-modal') {
      closeModal();
    } else if (action === 'confirm-yes') {
      resolveConfirm(true);
    } else if (action === 'confirm-no') {
      resolveConfirm(false);
    } else if (action === 'retry') {
      renderRoute();
    } else if (action === 'ledger-filter') {
      state.ledger.filters[target.dataset.group] = target.dataset.value;
      renderRoute();
    } else if (action === 'reset-ledger') {
      state.ledger.filters = { direction: '', visibility: '', owner: '', q: '' };
      renderRoute();
    } else if (action === 'reminder-filter') {
      state.reminderFilter = target.dataset.value;
      renderReminders();
    } else if (action === 'reminder-done') {
      reminderAction(Number(target.dataset.id), 'done');
    } else if (action === 'reminder-ignore') {
      reminderAction(Number(target.dataset.id), 'ignore');
    } else if (action === 'reminder-mute') {
      reminderAction(Number(target.dataset.id), 'mute');
    } else if (action === 'scan-reminders') {
      scanReminders();
    } else if (action === 'read-all') {
      readAllReminders();
    } else if (action === 'subscription-action') {
      subscriptionAction(Number(target.dataset.id), target.dataset.op);
    } else if (action === 'settings-tab') {
      navigate('settings', { tab: target.dataset.value });
    } else if (action === 'ask-suggestion') {
      askQuestion(target.dataset.q);
    } else if (action === 'agent-run') {
      runAgent(target.dataset.q);
    } else if (action === 'agent-memory-save') {
      saveAgentMemory();
    } else if (action === 'agent-memory-delete') {
      deleteAgentMemory(Number(target.dataset.id));
    } else if (action === 'ask-dictate') {
      chatVoice();
    } else if (action === 'txn-direction') {
      changeTxnDirection(target);
    } else if (action === 'txn-category') {
      selectTxnCategory(target);
    } else if (action === 'voice-example') {
      const textarea = $('#voice-text');
      if (textarea) { textarea.value = target.dataset.text; textarea.focus(); }
    } else if (action === 'voice-dictate') {
      const textarea = $('#voice-text');
      if (textarea) startDictation(textarea);
    } else if (action === 'voice-candidate') {
      useVoiceCandidate(Number(target.dataset.index));
    } else if (action === 'confirm-import') {
      confirmImport();
    } else if (action === 'import-go-ledger') {
      closeModal(true);
      navigate('ledger');
    } else if (action === 'save-txn') {
      saveTxn();
    } else if (action === 'delete-txn') {
      deleteTxn();
    } else if (action === 'copy-invite') {
      copyInvite();
    } else if (action === 'new-invite') {
      newInvite();
    } else if (action === 'leave-family') {
      leaveFamily();
    } else if (action === 'export-data') {
      exportData();
    } else if (action === 'delete-account') {
      deleteAccount();
    }
  } catch (error) {
    toast(error.message || '操作失败', 'error');
  }
});

document.addEventListener('submit', async (event) => {
  const form = event.target.closest('form[data-form]');
  if (!form) return;
  const kind = form.dataset.form;
  try {
    if (kind === 'login') { event.preventDefault(); await doLogin(form); }
    else if (kind === 'create-family') { event.preventDefault(); await createFamily(form); }
    else if (kind === 'join-family') { event.preventDefault(); await joinFamily(form); }
    else if (kind === 'add-txn') { await submitAdd(form, event); }
    else if (kind === 'voice-parse') { await parseVoice(form, event); }
    else if (kind === 'voice-confirm') { await confirmVoice(form, event); }
    else if (kind === 'ledger-search') { event.preventDefault(); state.ledger.filters.q = form.q.value.trim(); renderRoute(); }
    else if (kind === 'ask') {
      event.preventDefault();
      const text = form.text.value.trim();
      form.text.value = '';
      if (/复盘|超支|省钱|节省|审计|分析|建议/.test(text)) await runAgent(text);
      else await askQuestion(text);
    }
    else if (kind === 'budget-save') { event.preventDefault(); await saveBudget(form); }
    else if (kind === 'privacy-save') { event.preventDefault(); await savePrivacy(form); }
    else if (kind === 'account-save') { await saveAccount(form, event); }
  } catch (error) {
    toast(error.message || '操作失败', 'error');
  }
});

document.addEventListener('change', (event) => {
  const radio = event.target.closest('.privacy-option input[type=radio]');
  if (radio) {
    $$('.privacy-option', radio.closest('.privacy-options')).forEach((option) => option.classList.toggle('selected', option.contains(radio)));
  }
});

document.addEventListener('click', (event) => {
  if (event.target.matches('[data-backdrop]')) closeModal();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') {
    if (state.confirmResolver) resolveConfirm(false);
    else if ($('#modal-root').innerHTML) closeModal();
  }
});
window.addEventListener('hashchange', () => renderRoute());

/* ---------- 启动 ---------- */
(async function boot() {
  if ('serviceWorker' in navigator && location.protocol !== 'file:') {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
  if (!state.meta) {
    try { state.meta = await api('/meta'); } catch (error) { state.meta = { categories: [], demo_mode: false }; }
  }
  const demoPerson = new URLSearchParams(location.search).get('demo');
  if (!state.token && demoPerson && state.meta?.demo_mode) { await demoLogin(demoPerson); return; }
  if (!state.token) { renderAuth(); return; }
  try {
    await hydrate();
    if (!state.family) renderOnboarding(); else renderRoute();
  } catch (error) {
    renderAuth(error.message);
  }
})();
