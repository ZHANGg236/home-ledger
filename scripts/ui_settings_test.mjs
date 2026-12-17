import fs from 'node:fs';
import http from 'node:http';

function getJson(path) {
  return new Promise((resolve, reject) => {
    http.get({ host: '127.0.0.1', port: 9222, path }, (res) => {
      let body = '';
      res.on('data', (chunk) => (body += chunk));
      res.on('end', () => resolve(JSON.parse(body)));
    }).on('error', reject);
  });
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const pages = await getJson('/json/list');
const page = pages.find((item) => item.type === 'page' && item.url.includes('127.0.0.1:8765'));
const ws = new WebSocket(page.webSocketDebuggerUrl);
let nextId = 1;
const pending = new Map();
const logs = [];
ws.onmessage = (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(JSON.stringify(message.error)));
    else resolve(message.result);
  } else if (message.method === 'Runtime.exceptionThrown') {
    logs.push(`EXCEPTION ${message.params.exceptionDetails.text} ${message.params.exceptionDetails.exception?.description || ''}`);
  } else if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
    logs.push(`console.error: ${message.params.args.map((arg) => arg.value || arg.description).join(' ')}`);
  }
};
await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
function send(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}
async function shot(path) {
  const result = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  fs.writeFileSync(path, Buffer.from(result.data, 'base64'));
}
await send('Page.enable');
await send('Runtime.enable');
await send('Network.enable');
await send('Network.setCacheDisabled', { cacheDisabled: true });
await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 1000, deviceScaleFactor: 1, mobile: false });
await evaluate(`(async () => { const regs = await navigator.serviceWorker.getRegistrations(); await Promise.all(regs.map((r) => r.unregister())); if (window.caches) { const keys = await caches.keys(); await Promise.all(keys.map((k) => caches.delete(k))); } localStorage.clear(); })()`);
await send('Page.navigate', { url: 'http://127.0.0.1:8765/?demo=a#/family' });
await sleep(3500);
const results = {};
results.familyLoaded = await evaluate(`document.querySelector('.page-title')?.textContent.trim()`);
await evaluate(`(() => { const form = document.querySelector('form[data-form="privacy-save"]'); if (!form) return; const radio = form.querySelector('input[value="shared"]'); radio.checked = true; form.requestSubmit(); })()`);
await sleep(900);
results.privacyToast = await evaluate(`[...document.querySelectorAll('.toast')].map((el) => el.textContent).join('|')`);

await evaluate(`location.hash = '#/settings?tab=accounts'`);
await sleep(900);
results.accountsPage = await evaluate(`document.querySelectorAll('.account-card').length`);
await evaluate(`document.querySelector('[data-action="open-account"]')?.click()`);
await sleep(300);
results.accountModal = await evaluate(`Boolean(document.querySelector('form[data-form="account-save"]'))`);
await evaluate(`(() => { const f = document.querySelector('form[data-form="account-save"]'); f.alias.value = '测试银行信用卡'; f.tail_no.value = '8899'; f.repayment_day.value = '20'; f.bill.value = '1234.56'; f.requestSubmit(); })()`);
await sleep(1300);
results.accountToast = await evaluate(`[...document.querySelectorAll('.toast')].map((el) => el.textContent).join('|')`);
results.accountCount = await evaluate(`document.querySelectorAll('.account-card').length`);
results.accountExists = await evaluate(`document.body.innerText.includes('测试银行信用卡')`);

await evaluate(`location.hash = '#/settings?tab=budget'`);
await sleep(900);
results.budgetLoaded = await evaluate(`Boolean(document.querySelector('form[data-form="budget-save"]'))`);
await evaluate(`(() => { const f = document.querySelector('form[data-form="budget-save"]'); f.total.value = '20000'; f.requestSubmit(); })()`);
await sleep(1100);
results.budgetToast = await evaluate(`[...document.querySelectorAll('.toast')].map((el) => el.textContent).join('|')`);
results.budgetBadge = await evaluate(`document.querySelector('.settings-card-head .pill')?.textContent.replace(/\\s+/g,' ').trim()`);

await evaluate(`location.hash = '#/ask'`);
await sleep(700);
await evaluate(`(() => { const input = document.querySelector('#ask-input'); input.value = '信用卡什么时候还？'; input.closest('form').requestSubmit(); })()`);
await sleep(1200);
results.repayQuery = await evaluate(`document.querySelector('.answer-headline')?.textContent.trim()`);
results.repaySentence = await evaluate(`document.querySelector('.answer-sentence')?.textContent.trim()`);
await shot('data/repay-answer.png');

// 手机视口聊天页
await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
await evaluate(`location.hash = '#/ask'`);
await sleep(900);
results.mobileScrollWidth = await evaluate(`document.documentElement.scrollWidth`);
results.mobileChatHeight = await evaluate(`document.querySelector('.chat-card')?.getBoundingClientRect().height`);
results.mobileComposerVisible = await evaluate(`(() => { const el = document.querySelector('.composer-box'); if (!el) return false; const r = el.getBoundingClientRect(); return r.bottom <= innerHeight + 1 && r.top >= 0; })()`);
await shot('data/mobile-ask.png');
console.log(JSON.stringify({ results, logs }, null, 2));
ws.close();
