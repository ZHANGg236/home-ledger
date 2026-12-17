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
  } else if (message.method === 'Log.entryAdded') {
    logs.push(`${message.params.entry.level}: ${message.params.entry.text}`);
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
async function evaluate(expression, awaitPromise = true) {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}
async function shot(path) {
  const result = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  fs.writeFileSync(path, Buffer.from(result.data, 'base64'));
}

await send('Page.enable');
await send('Runtime.enable');
await send('Log.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 1000, deviceScaleFactor: 1, mobile: false });
await send('Page.navigate', { url: 'http://127.0.0.1:8765/?demo=a#/home' });
await sleep(3500);

const results = {};
results.homeLoaded = await evaluate(`Boolean(document.querySelector('.hero'))`);
results.initialExpense = await evaluate(`document.querySelector('.hero-amount')?.textContent.trim()`);

// 1) 手动记一笔
await evaluate(`document.querySelector('[data-action="open-add"]')?.click()`);
await sleep(300);
results.addModalOpen = await evaluate(`Boolean(document.querySelector('form[data-form="add-txn"]'))`);
await evaluate(`(() => {
  const form = document.querySelector('form[data-form="add-txn"]');
  form.amount.value = '12.34';
  form.merchant.value = '自动化测试咖啡';
  form.item.value = '端到端测试';
  form.category_id.value = String([...form.querySelectorAll('[data-action="txn-category"]')][0].dataset.id);
  form.requestSubmit();
})()`);
await sleep(1700);
results.addModalClosed = await evaluate(`!document.querySelector('form[data-form="add-txn"]')`);
results.addToast = await evaluate(`[...document.querySelectorAll('.toast')].map((el) => el.textContent).join('|')`);
results.expenseAfterAdd = await evaluate(`document.querySelector('.hero-amount')?.textContent.trim()`);

// 2) 一句话查账
await evaluate(`location.hash = '#/ask'`);
await sleep(500);
results.askPage = await evaluate(`Boolean(document.querySelector('#ask-input'))`);
await evaluate(`(() => { const input = document.querySelector('#ask-input'); input.value = '这个月我俩外卖一共多少？'; input.closest('form').requestSubmit(); })()`);
await sleep(1500);
results.askHeadline = await evaluate(`document.querySelector('.answer-headline')?.textContent.trim()`);
results.askSentence = await evaluate(`document.querySelector('.answer-sentence')?.textContent.trim()`);
await shot('data/ask-answer.png');

// 3) 示例账单导入
await evaluate(`location.hash = '#/home'`);
await sleep(800);
await evaluate(`document.querySelector('[data-action="open-import"]')?.click()`);
await sleep(300);
await evaluate(`document.querySelector('[data-action="import-sample"]')?.click()`);
await sleep(1600);
results.importPreviewCount = await evaluate(`document.querySelectorAll('.import-line').length`);
results.importPreviewText = await evaluate(`document.querySelector('.import-preview-head')?.textContent.replace(/\\s+/g,' ').trim()`);
await shot('data/import-preview.png');
await evaluate(`document.querySelector('[data-action="confirm-import"]')?.click()`);
await sleep(1800);
results.importResult = await evaluate(`document.querySelector('.import-result')?.textContent.replace(/\\s+/g,' ').trim()`);

// 4) 语音草稿
await evaluate(`document.querySelector('[data-action="close-modal"]')?.click()`);
await sleep(200);
await evaluate(`document.querySelector('[data-action="open-add"]')?.click()`);
await sleep(200);
await evaluate(`document.querySelector('[data-action="open-voice"]')?.click()`);
await sleep(250);
await evaluate(`(() => { const t = document.querySelector('#voice-text'); t.value = '昨天在星巴克买咖啡 32 元'; t.closest('form').requestSubmit(); })()`);
await sleep(1000);
results.voiceDraftAmount = await evaluate(`document.querySelector('input[name="amount_yuan"]')?.value`);
results.voiceDraftItem = await evaluate(`document.querySelector('#voice-item')?.value`);
await evaluate(`document.querySelector('form[data-form="voice-confirm"]')?.requestSubmit()`);
await sleep(1500);
results.voiceToast = await evaluate(`[...document.querySelectorAll('.toast')].map((el) => el.textContent).join('|')`);

// 5) 设置与隐私
await evaluate(`location.hash = '#/settings?tab=privacy'`);
await sleep(1200);
results.privacyPage = await evaluate(`Boolean(document.querySelector('form[data-form="privacy-save"]'))`);

// 6) 伙伴视角隐私检查
await evaluate(`localStorage.removeItem('homeledger_token'); location.href = 'http://127.0.0.1:8765/?demo=b#/ledger'`);
await sleep(3500);
results.partnerPage = await evaluate(`document.querySelector('.page-title')?.textContent.trim()`);
results.partnerLeaksMStand = await evaluate(`document.body.innerText.includes('M Stand')`);
results.partnerLeaksProtectedText = await evaluate(`document.body.innerText.includes('伴侣私密')`);
await shot('data/partner-ledger.png');

console.log(JSON.stringify({ results, logs }, null, 2));
ws.close();
