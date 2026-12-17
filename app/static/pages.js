/* ---------- 账目页 ---------- */
async function loadLedger() {
  const filters = state.ledger.filters;
  const params = new URLSearchParams({ month: state.month, limit: '200' });
  if (filters.direction) params.set('direction', filters.direction);
  if (filters.visibility) params.set('visibility', filters.visibility);
  if (filters.q) params.set('q', filters.q);
  if (filters.owner === 'me' && state.user) params.set('owner_id', String(state.user.id));
  if (filters.owner === 'partner' && state.partner) params.set('owner_id', String(state.partner.id));
  const [dashboard, transactions] = await Promise.all([
    api(`/dashboard/summary?month=${state.month}`),
    api(`/transactions?${params.toString()}`)
  ]);
  state.dashboard = dashboard;
  state.ledger.items = transactions.items || [];
  state.ledger.total = transactions.total || 0;
  transactions.items.forEach((txn) => state.txnCache.set(txn.id, txn));
}

function ledgerActions() {
  return `<button class="btn btn-soft" type="button" data-action="open-import">${icon('upload', 'icon-sm')}<span class="label">导入账单</span></button>
    <button class="btn btn-primary" type="button" data-action="open-add">${icon('plus', 'icon-sm')} 记一笔</button>`;
}

function renderLedger() {
  const d = state.dashboard;
  const filters = state.ledger.filters;
  const groups = groupByDate(state.ledger.items);
  const hiddenNote = d?.totals?.hidden_private_cents
    ? `另有 ${state.partner?.name || '伴侣'} 的 ${d.totals.hidden_private_count} 笔私密账目（${money(d.totals.hidden_private_cents)}）未展示明细`
    : '所有金额均来自可见账目；私密账目仅本人可见';
  const content = `
    <div class="ledger-summary">
      <div><span>本月支出</span><strong>${money(d?.totals?.expense_cents || 0)}</strong></div>
      <div><span>本月收入</span><strong class="positive">${money(d?.totals?.income_cents || 0)}</strong></div>
      <div><span>账目笔数</span><strong>${d?.totals?.expense_count || 0} <small class="muted" style="font-size:10px;font-weight:400">笔支出</small></strong></div>
    </div>
    <div class="card ledger-card">
      <div class="ledger-toolbar" style="padding:17px 22px 0">
        <form class="search-field" data-form="ledger-search"><span style="position:absolute;left:13px;top:50%;transform:translateY(-50%);color:var(--muted)">${icon('search', 'icon-sm')}</span><input name="q" value="${esc(filters.q)}" placeholder="搜商家、商品或备注…" autocomplete="off" /></form>
        <div class="filter-chips">
          ${filterChip('direction', '', '全部')}
          ${filterChip('direction', 'expense', '支出')}
          ${filterChip('direction', 'income', '收入')}
          <span style="width:1px;background:var(--line);margin:0 2px"></span>
          ${filterChip('owner', '', '全家')}
          ${filterChip('owner', 'me', '我的')}
          ${filterChip('owner', 'partner', state.partner?.name || '伴侣')}
          ${filterChip('visibility', 'private', '仅自己')}
        </div>
      </div>
      ${groups.length ? `<div class="ledger-list">${groups.map((group) => `<div class="txn-day-group">
        <div class="txn-day-head"><strong>${esc(group.label)}</strong><span>${group.items.length} 笔 · ${money(group.total)}</span></div>
        ${group.items.map((txn) => txnRow(txn, true)).join('')}
      </div>`).join('')}</div>` : `<div class="empty" style="padding:80px 20px">
        <div class="empty-icon">${icon('search')}</div>
        <strong>没有找到符合条件的账目</strong>
        <p>换个筛选条件，或导入一份新账单。</p>
        <button class="btn btn-soft btn-sm" type="button" data-action="reset-ledger">清除筛选</button>
      </div>`}
      <div class="ledger-footnote">${icon('shield')} ${esc(hiddenNote)}</div>
    </div>`;
  $('#app').innerHTML = shell(content, 'ledger', ledgerActions());
  afterShellRender();
}

function filterChip(group, value, label) {
  const active = (state.ledger.filters[group] || '') === value;
  return `<button class="filter-chip ${active ? 'active' : ''}" type="button" data-action="ledger-filter" data-group="${group}" data-value="${value}">${esc(label)}</button>`;
}

function groupByDate(items) {
  const groups = [];
  const map = new Map();
  for (const item of items) {
    const key = item.txn_date;
    if (!map.has(key)) {
      const group = { date: key, label: fullDateLabel(key), items: [], total: 0 };
      map.set(key, group);
      groups.push(group);
    }
    map.get(key).items.push(item);
    if (item.direction === 'expense') map.get(key).total += item.amount_cents;
  }
  return groups;
}

/* ---------- 查账页 ---------- */
function renderAsk() {
  const suggestions = [
    '这个月我俩外卖一共多少？',
    '这个月谁花得更多？',
    '预算还剩多少？',
    '这个月和上个月比呢？',
    '有哪些自动续费？',
    '信用卡什么时候还？'
  ];
  const agentTasks = [
    ['做本月财务复盘', '帮我做本月财务复盘'],
    ['为什么超支', '这个月为什么超支'],
    ['给我省钱建议', '给我一些省钱的建议'],
    ['审计我的订阅', '帮我审计订阅和自动续费']
  ];
  const welcome = `<div class="chat-welcome">
    <span class="ai-orb"></span>
    <h2>这个月，想先问点什么？</h2>
    <p>简单问题走确定性查账；复杂问题交给 Agent 规划多步工具，金额仍由账本计算，不经过模型估算。</p>
    <div class="chat-starters">
      ${suggestions.map((text) => `<button class="chat-starter" type="button" data-action="ask-suggestion" data-q="${esc(text)}"><span>${esc(text)}</span>${icon('arrowUpRight')}</button>`).join('')}
    </div>
    <div class="agent-task-grid">
      ${agentTasks.map(([label, goal]) => `<button class="agent-task" type="button" data-action="agent-run" data-q="${esc(goal)}">${icon('sparkles', 'icon-sm')}<span>${esc(label)}</span></button>`).join('')}
    </div>
  </div>`;
  const content = `<div class="ask-layout">
    <aside class="ask-side">
      <div class="card ask-side-card">
        <div class="ai-identity"><span class="ai-orb"></span><div><strong>家和 AI · L3</strong><span>只读 · 不碰资金</span></div></div>
        <div class="ai-engine">${state.meta?.llm?.enabled ? `LLM · ${esc(state.meta.llm.model || '')}` : '规则引擎 · 可接 LLM'}</div>
        <p>简单查账用确定性 SQL；复盘、超支定位、省钱和订阅审计会先规划步骤，再调用账本工具并自检。</p>
        <div class="suggest-list">
          ${suggestions.slice(0, 4).map((text) => `<button class="suggest-btn" type="button" data-action="ask-suggestion" data-q="${esc(text)}">${icon('sparkles')}<span>${esc(text)}</span></button>`).join('')}
        </div>
      </div>
      <div class="card ask-side-card agent-memory-card">
        <div class="card-kicker">AGENT MEMORY</div>
        <h3>长期关注点</h3>
        <p class="muted">例如“多关注餐饮”“回答简洁一点”。只影响呈现，不改账本。</p>
        <div class="agent-memory-list" id="agent-memory-list">${agentMemoryChips()}</div>
        <div class="agent-memory-form">
          <input class="input" id="agent-memory-input" maxlength="120" placeholder="记住一个关注点" />
          <button class="btn btn-soft" type="button" data-action="agent-memory-save">记住</button>
        </div>
      </div>
      <div class="ask-privacy">${icon('shield')} <span>伴侣私密账目在查询层即被过滤。涉及总额时会明确说明其中包含私密汇总，但绝不展示商家与明细。</span></div>
    </aside>
    <section class="card chat-card">
      <div class="chat-scroll" id="chat-scroll">${state.chat.length ? state.chat.map(chatMessage).join('') : welcome}</div>
      <div class="chat-composer">
        <div id="voice-status"></div>
        <form class="composer-box" data-form="ask">
          <textarea id="ask-input" name="text" rows="1" maxlength="100" placeholder="例如：这个月外卖花了多少？"></textarea>
          <button class="composer-btn" type="button" data-action="ask-dictate" aria-label="语音输入">${icon('mic')}</button>
          <button class="composer-btn send" type="submit" aria-label="发送">${icon('send')}</button>
        </form>
        <div class="composer-hint">最多 100 字 · 回车发送，Shift + 回车换行 · 复杂问题会自动切到 Agent</div>
      </div>
    </section>
  </div>`;
  $('#app').innerHTML = shell(content, 'ask', '');
  const scroll = $('#chat-scroll');
  if (scroll) scroll.scrollTop = scroll.scrollHeight;
  const input = $('#ask-input');
  if (input) {
    setTimeout(() => input.focus(), 60);
    input.addEventListener('input', () => {
      input.style.height = 'auto';
      input.style.height = `${Math.min(input.scrollHeight, 100)}px`;
    });
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        $('form[data-form="ask"]')?.requestSubmit();
      }
    });
  }
  if (!state.agentMemoriesLoaded) loadAgentMemories();
}

function agentMemoryChips() {
  if (!state.agentMemories.length) return '<span class="muted">还没有记忆</span>';
  return state.agentMemories.map((item) => `<span class="agent-memory-chip">${esc(item.content)}<button type="button" data-action="agent-memory-delete" data-id="${item.id}" aria-label="删除记忆">×</button></span>`).join('');
}

async function loadAgentMemories() {
  try {
    const result = await api('/agent/memories');
    state.agentMemories = result.memories || [];
    state.agentMemoriesLoaded = true;
    const node = $('#agent-memory-list');
    if (node) node.innerHTML = agentMemoryChips();
  } catch (error) {
    state.agentMemoriesLoaded = true;
  }
}

async function saveAgentMemory() {
  const input = $('#agent-memory-input');
  const content = input?.value.trim() || '';
  if (!content) { input?.focus(); return; }
  try {
    await api('/agent/memories', { method: 'POST', body: { content } });
    input.value = '';
    state.agentMemoriesLoaded = false;
    await loadAgentMemories();
    toast('已记住这个关注点', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function deleteAgentMemory(id) {
  try {
    await api(`/agent/memories/${id}`, { method: 'DELETE' });
    state.agentMemoriesLoaded = false;
    await loadAgentMemories();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function chatMessage(message) {
  if (message.role === 'user') {
    return `<div class="msg me">${avatar(state.user, 'sm')}<div class="bubble">${esc(message.text)}</div></div>`;
  }
  if (message.typing) {
    return `<div class="msg ai">${avatar({ name: 'AI', color: '#C59A4B' }, 'sm')}<div class="typing"><i></i><i></i><i></i></div></div>`;
  }
  if (message.error) {
    return `<div class="msg ai">${avatar({ name: 'AI', color: '#C59A4B' }, 'sm')}<div class="ai-answer"><div class="answer-label">${icon('info')} 没有查到</div><p class="answer-sentence">${esc(message.error)}</p></div></div>`;
  }
  if (message.agent) {
    return `<div class="msg ai">${avatar({ name: 'AI', color: '#C59A4B' }, 'sm')}<div class="bubble">${agentCard(message.agent)}</div></div>`;
  }
  return `<div class="msg ai">${avatar({ name: 'AI', color: '#C59A4B' }, 'sm')}<div class="bubble">${answerCard(message.result)}</div></div>`;
}

function agentCard(result) {
  const plan = result.plan || [];
  const findings = result.findings || [];
  const evidence = result.evidence || [];
  return `<div class="ai-answer agent-answer">
    <div class="agent-topline"><span class="agent-badge">${icon('sparkles', 'icon-sm')} L3 AGENT</span><span>${esc(result.intent_label || '')}</span><span>${result.engine === 'llm' ? `LLM · ${esc(result.llm_model || '')}` : 'RULES FALLBACK'}</span><span>${Math.round(result.duration_ms || 0)} ms</span></div>
    <div class="answer-headline">${esc(result.headline || '')}</div>
    <p class="answer-sentence">${esc(result.summary || '')}</p>
    <div class="agent-plan">${plan.map((step, index) => `<div class="agent-step"><span class="agent-step-index">${index + 1}</span><span>${esc(step.label)}</span><span class="agent-step-ok">${icon('check', 'icon-sm')}</span></div>`).join('')}</div>
    <div class="agent-evidence">${evidence.map((item) => `<span><em>${esc(item.label)}</em><strong>${esc(item.value)}</strong></span>`).join('')}</div>
    <div class="agent-findings">${findings.map((item) => `<div class="agent-finding ${esc(item.tone || 'neutral')}"><strong>${esc(item.title)}</strong><p>${esc(item.text)}</p></div>`).join('')}</div>
    <div class="agent-verification">${icon('shield', 'icon-sm')} ${result.verification?.map(esc).join(' · ') || '只读分析，不改账本'}</div>
    ${result.scope_note ? `<div class="answer-note">${icon('lock')} <span>${esc(result.scope_note)}</span></div>` : ''}
    ${result.memory_used?.length ? `<div class="agent-memory-used">${icon('info', 'icon-sm')} 使用了 ${result.memory_used.length} 条长期记忆</div>` : ''}
    <div class="answer-actions">
      ${(result.actions || []).map((action) => `<a class="btn btn-soft" href="${esc(action.href)}">${esc(action.label)}</a>`).join('')}
    </div>
  </div>`;
}

async function runAgent(goal) {
  const value = String(goal || '').trim();
  if (!value || state.asking) return;
  state.asking = true;
  state.chat.push({ role: 'user', text: value });
  state.chat.push({ role: 'ai', typing: true });
  renderAsk();
  try {
    const result = await api('/agent/run', { method: 'POST', body: { goal: value } });
    state.chat = state.chat.filter((message) => !message.typing);
    state.chat.push({ role: 'ai', agent: result });
  } catch (error) {
    state.chat = state.chat.filter((message) => !message.typing);
    state.chat.push({ role: 'ai', error: error.message });
  } finally {
    state.asking = false;
    renderAsk();
  }
}

function answerCard(result) {
  const rows = result.breakdown || [];
  const max = Math.max(...rows.map((row) => Math.abs(row.amount_cents || 0)), 1);
  const transactions = result.transactions || [];
  return `<div class="ai-answer">
    <div class="answer-label">${icon('sparkles')} ${esc(result.label || '查账结果')} · ${esc(result.period?.label || '')}</div>
    <div class="answer-headline ${/^\d/.test(String(result.headline || '')) ? 'unit' : ''}">${esc(result.headline || '—')}</div>
    <p class="answer-sentence">${esc(result.sentence || '')}</p>
    ${result.scope_note ? `<div class="answer-note">${icon('lock')} <span>${esc(result.scope_note)}</span></div>` : ''}
    ${rows.length ? `<div class="answer-breakdown">${rows.map((row) => {
      const width = Math.max(3, Math.min(100, (Math.abs(row.amount_cents || 0) / max) * 100));
      return `<div class="breakdown-row"><span class="breakdown-label">${esc(row.label)}</span><span class="breakdown-bar"><span style="width:${width}%"></span></span><span class="breakdown-value">${esc(row.value || money(row.amount_cents))}</span><span class="breakdown-meta">${esc(row.meta || '')}</span></div>`;
    }).join('')}</div>` : ''}
    ${transactions.length ? `<div class="answer-txns">${transactions.map((txn) => `<div class="answer-txn"><span>${esc(txn.category_icon || '·')}</span><span class="answer-txn-name">${esc(txn.merchant || txn.item)} · ${dayLabel(txn.date)}</span><span class="answer-txn-amount">${money(txn.amount_cents, 2)}</span></div>`).join('')}</div>` : ''}
    <div class="answer-actions">
      <button class="btn btn-soft" type="button" data-action="ask-suggestion" data-q="这个月和上个月比呢？">${icon('chart', 'icon-sm')} 看环比</button>
      <button class="btn btn-ghost" type="button" data-action="ask-suggestion" data-q="这个月花得最多的是什么？">${icon('sparkles', 'icon-sm')} 看排行</button>
    </div>
  </div>`;
}

async function askQuestion(text) {
  const value = String(text || '').trim();
  if (!value || state.asking) return;
  state.asking = true;
  state.chat.push({ role: 'user', text: value });
  state.chat.push({ role: 'ai', typing: true });
  renderAsk();
  try {
    const result = await api('/query/ask', { method: 'POST', body: { text: value, input: 'text' } });
    state.chat = state.chat.filter((message) => !message.typing);
    state.chat.push({ role: 'ai', result });
  } catch (error) {
    state.chat = state.chat.filter((message) => !message.typing);
    state.chat.push({ role: 'ai', error: error.message });
  } finally {
    state.asking = false;
    renderAsk();
  }
}

function chatVoice() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    toast('当前浏览器不支持语音识别，请直接输入文字。', 'error');
    return;
  }
  if (state.recognition) {
    state.recognition.stop();
    state.recognition = null;
    return;
  }
  const recognition = new SR();
  recognition.lang = 'zh-CN';
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  state.recognition = recognition;
  const status = $('#voice-status');
  if (status) status.innerHTML = `<div class="voice-status"><span class="voice-wave"><i></i><i></i><i></i><i></i></span> 正在听，请说一句话…</div>`;
  recognition.onresult = (event) => {
    const transcript = event.results[0][0].transcript;
    const input = $('#ask-input');
    if (input) input.value = transcript;
    if (status) status.innerHTML = '';
    state.recognition = null;
    if (transcript) askQuestion(transcript);
  };
  recognition.onerror = (event) => {
    state.recognition = null;
    if (status) status.innerHTML = '';
    toast(event.error === 'not-allowed' ? '麦克风权限未开启，请在浏览器设置中允许' : '语音识别没有成功，请重试', 'error');
  };
  recognition.onend = () => {
    state.recognition = null;
    if (status) status.innerHTML = '';
  };
  try {
    recognition.start();
  } catch (error) {
    state.recognition = null;
    toast('语音识别暂不可用，请直接输入文字。', 'error');
  }
}

/* ---------- 提醒页 ---------- */
async function loadReminders() {
  const [reminders, subscriptions] = await Promise.all([
    api('/reminders?status=all'),
    api('/subscriptions')
  ]);
  state.reminders = reminders.items || [];
  state.reminderCounts = reminders.counts || {};
  state.subscriptions = subscriptions.items || [];
}

function renderReminders() {
  const all = state.reminders;
  const filter = state.reminderFilter;
  const items = all.filter((item) => {
    if (filter === 'pending') return item.status === 'pending';
    if (filter === 'done') return ['done', 'ignored', 'muted'].includes(item.status);
    return true;
  });
  const groups = ['repayment', 'subscription', 'budget', 'insight'];
  const counts = {
    pending: all.filter((item) => item.status === 'pending').length,
    high: all.filter((item) => item.status === 'pending' && item.severity === 'high').length,
    subs: state.subscriptions.filter((item) => item.status === 'candidate').length
  };
  const content = `
    <div class="reminder-summary">
      <div class="reminder-stat"><div class="reminder-stat-icon" style="background:var(--gold-soft);color:#8b651f">${icon('bell')}</div><div><span>待处理提醒</span><strong>${counts.pending} <small style="font-size:10px;font-weight:400;color:var(--muted)">条</small></strong></div></div>
      <div class="reminder-stat"><div class="reminder-stat-icon" style="background:var(--coral-soft);color:#a64e35">${icon('alert')}</div><div><span>高优先级</span><strong>${counts.high} <small style="font-size:10px;font-weight:400;color:var(--muted)">条</small></strong></div></div>
      <div class="reminder-stat"><div class="reminder-stat-icon" style="background:var(--mint-soft);color:var(--forest-3)">${icon('repeat')}</div><div><span>疑似订阅</span><strong>${counts.subs} <small style="font-size:10px;font-weight:400;color:var(--muted)">个</small></strong></div></div>
    </div>
    ${subscriptionOverview()}
    <div class="ledger-toolbar">
      <div class="filter-chips">
        <button class="filter-chip ${filter === 'pending' ? 'active' : ''}" type="button" data-action="reminder-filter" data-value="pending">待处理</button>
        <button class="filter-chip ${filter === 'done' ? 'active' : ''}" type="button" data-action="reminder-filter" data-value="done">已处理</button>
        <button class="filter-chip ${filter === 'all' ? 'active' : ''}" type="button" data-action="reminder-filter" data-value="all">全部</button>
      </div>
      <div style="flex:1"></div>
      <button class="btn btn-soft btn-sm" type="button" data-action="read-all">${icon('check', 'icon-sm')} 全部已读</button>
    </div>
    ${items.length ? groups.map((type) => {
      const group = items.filter((item) => item.type === type);
      if (!group.length) return '';
      const labels = { repayment: '还款日', budget: '预算预警', subscription: '订阅侦查', insight: '月度洞察' };
      return `<section class="reminder-group">
        <div class="reminder-group-head"><h3>${labels[type]}</h3><span>${group.length} 条</span></div>
        ${group.map(reminderItem).join('')}
      </section>`;
    }).join('') : `<div class="card"><div class="empty" style="padding:60px 20px"><div class="empty-icon">${icon('bell')}</div><strong>没有这一类提醒</strong><p>可以切换筛选，或重新检查一次。</p><button class="btn btn-soft btn-sm" type="button" data-action="reminder-filter" data-value="all">查看全部</button></div></div>`}
  `;
  $('#app').innerHTML = shell(content, 'reminders', `<button class="btn btn-soft" type="button" data-action="scan-reminders">${icon('refresh', 'icon-sm')} 重新检查</button>`);
  afterShellRender();
}

function subscriptionOverview() {
  const items = state.subscriptions || [];
  const confirmed = items.filter((item) => item.status === 'subscribed').length;
  const candidates = items.filter((item) => item.status === 'candidate').length;
  if (!items.length) {
    return `<section class="card subscription-overview"><div class="subscription-overview-head"><div><h2>订阅侦察</h2><div class="card-sub">导入账单后自动扫描，会员扣款会在这里汇总</div></div><span class="pill">暂无候选</span></div>
      <div class="subscription-empty">${icon('repeat')} 还没有发现订阅。导入微信或支付宝账单后，系统会按月归并品牌扣款。</div></section>`;
  }
  return `<section class="card subscription-overview">
    <div class="subscription-overview-head"><div><h2>订阅侦察</h2><div class="card-sub">已确认 ${confirmed} 个 · 待确认 ${candidates} 个 · 全渠道合并，换微信/支付宝不会拆成两条</div></div><span class="pill ${candidates ? 'amber' : 'green'}">${candidates ? `${candidates} 个待确认` : '已全部确认'}</span></div>
    <div class="subscription-overview-list">${items.map((item) => {
      const isConfirmed = item.status === 'subscribed';
      const isFirst = item.source === 'first_charge';
      const label = isConfirmed ? '已确认' : isFirst ? '首月消费 · 待确认' : '连续多月 · 待确认';
      return `<div class="subscription-overview-item">
        <span class="subscription-overview-icon">${icon('repeat')}</span>
        <div class="subscription-overview-main"><strong>${esc(item.merchant)}</strong><span>${label}${item.last_date ? ` · 最近 ${esc(item.last_date)}` : ''}</span></div>
        <div class="subscription-overview-amount">${money(item.amount_cents, 2)}<span>/ 月</span></div>
        <span class="pill ${isConfirmed ? 'green' : isFirst ? 'amber' : 'coral'}">${isConfirmed ? '监控中' : isFirst ? '可能开了' : '很可能开了'}</span>
        ${isConfirmed ? '' : `<div class="subscription-overview-actions"><button type="button" data-action="subscription-action" data-id="${item.id}" data-op="subscribed">是订阅</button><button type="button" data-action="subscription-action" data-id="${item.id}" data-op="dismissed">不是</button></div>`}
      </div>`;
    }).join('')}</div>
  </section>`;
}

function reminderItem(item) {
  const statusClass = item.status === 'pending' ? (item.severity === 'high' ? 'pending high' : 'pending') : item.status;
  const statusText = { pending: '待处理', read: '已读', done: '已处理', ignored: '已忽略', muted: '已静音' }[item.status] || item.status;
  const candidates = item.type === 'subscription' ? state.subscriptions.filter((sub) => sub.status === 'candidate' && (!item.meta?.subscription_id || sub.id === item.meta.subscription_id)) : [];
  return `<article class="reminder-item ${statusClass}">
    <div class="reminder-item-icon ${esc(item.type)}">${icon(typeIcon(item.type))}</div>
    <div class="reminder-item-body">
      <div class="reminder-item-head"><strong>${esc(item.title)}</strong><time>${relativeTime(item.created_at)} · ${statusText}</time></div>
      <p>${esc(item.body)}</p>
      ${candidates.length && item.status === 'pending' ? `<div class="sub-candidate-box">${candidates.map((sub) => `<div class="sub-candidate"><span>${esc(sub.merchant)} ${sub.source === 'first_charge' ? '<span class="pill amber">首月</span>' : ''}</span><strong>${money(sub.amount_cents, 2)} / 月</strong><span class="mini-actions"><button type="button" data-action="subscription-action" data-id="${sub.id}" data-op="subscribed">是订阅</button><button type="button" data-action="subscription-action" data-id="${sub.id}" data-op="dismissed">不是</button></span></div>`).join('')}</div>` : ''}
      ${item.status === 'pending' ? `<div class="reminder-actions">
        <button class="btn btn-primary" type="button" data-action="reminder-done" data-id="${item.id}">${icon('check')} 已处理</button>
        <button class="btn btn-soft" type="button" data-action="reminder-ignore" data-id="${item.id}">忽略</button>
        <button class="btn btn-ghost" type="button" data-action="reminder-mute" data-id="${item.id}">不再提醒</button>
      </div>` : `<div class="reminder-actions"><span class="pill ${item.status === 'done' ? 'green' : ''}">${statusText}</span></div>`}
    </div>
  </article>`;
}
