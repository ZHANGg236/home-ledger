import fs from 'node:fs';
import http from 'node:http';

const targetUrl = process.argv[2] || 'http://127.0.0.1:8765/?demo=a#/home';
const outFile = process.argv[3] || 'data/cdp.png';
const width = Number(process.argv[4] || 390);
const height = Number(process.argv[5] || 844);

function getJson(path) {
  return new Promise((resolve, reject) => {
    http.get({ host: '127.0.0.1', port: 9222, path }, (res) => {
      let body = '';
      res.on('data', (chunk) => (body += chunk));
      res.on('end', () => resolve(JSON.parse(body)));
    }).on('error', reject);
  });
}

const pages = await getJson('/json/list');
let page = pages.find((item) => item.type === 'page' && item.url.includes('127.0.0.1:8765'));
if (!page) {
  page = await getJson(`/json/new?${encodeURIComponent(targetUrl)}`);
}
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
  } else if (message.method === 'Runtime.consoleAPICalled') {
    if (message.params.type === 'error') logs.push(`console.error: ${message.params.args.map((arg) => arg.value || arg.description).join(' ')}`);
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
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

await send('Page.enable');
await send('Runtime.enable');
await send('Log.enable');
await send('Network.enable');
await send('Network.setCacheDisabled', { cacheDisabled: true });
await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: true });
await send('Page.navigate', { url: targetUrl });
await sleep(1500);
await send('Page.reload', { ignoreCache: true });
await sleep(3500);
const evalResult = await send('Runtime.evaluate', {
  expression: `JSON.stringify({innerWidth,innerHeight,scrollWidth:document.documentElement.scrollWidth,scrollHeight:document.documentElement.scrollHeight,bodyWidth:document.body.getBoundingClientRect().width,heroWidth:document.querySelector('.hero')?.getBoundingClientRect().width,topbarRight:document.querySelector('.topbar-right')?.getBoundingClientRect().toJSON(),errors:window.__errors||[]})`,
  returnByValue: true
});
console.log(evalResult.result.value);
console.log(logs.join('\n'));
const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
fs.writeFileSync(outFile, Buffer.from(shot.data, 'base64'));
ws.close();
