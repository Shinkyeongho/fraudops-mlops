/**
 * 화면 기록기: 빌드한 화면을 브라우저로 열어 정해진 순서대로 눌러 보고, 단계마다 보이는 것과 보낸 요청을 적는다.
 * - 서버는 쓰지 않는다. 화면 파일은 dist 폴더에서, API 응답은 시나리오의 가짜 서버(mock-server.mjs)에서 준다.
 * - 시각·난수·응답 시간은 고정한다. 그래서 같은 코드는 항상 같은 기록을 남긴다.
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { extname, join } from 'node:path';
import { chromium } from 'playwright';

const ORIGIN = 'http://localhost:5173';
export const NOW = new Date('2026-12-24T10:00:00+09:00');
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };

/**
 * 실행마다 달라지는 값을 고정한다. Worker 타이머는 고정한 시계를 따르지 않으므로 페이지 타이머로 바꾼다.
 * 끝나지 않은 요청의 수는 페이지 안에서 센다. 응답이 도착한 뒤 화면 코드가 그 응답을 받을 때까지 기다리기 위해서다.
 */
function freeze() {
  const real = window.fetch,
    open = (window.recorder = {
      requests: 0,
      turn: () =>
        new Promise(done => {
          const { port1, port2 } = new MessageChannel();
          port1.onmessage = done;
          port2.postMessage(0);
        }),
    });
  window.fetch = async (...request) => {
    open.requests++;
    try {
      const { status, headers, body } = await real(...request).then(async response => ({
        status: response.status,
        headers: response.headers,
        body: await response.arrayBuffer(),
      }));
      return new Response(status === 204 ? null : body, { status, headers });
    } finally {
      void open.turn().then(() => open.requests--);
    }
  };
  let used = 0;
  Math.random = () => 0.5;
  crypto.randomUUID = () => `uuid-${++used}`;
  crypto.getRandomValues = array => array.fill(++used);
  window.Worker = class {
    postMessage([id, ms]) {
      setTimeout(() => this.onmessage({ data: id }), ms);
    }
  };
}

/** 화면에 보이는 것 전부: HTML, 입력칸 값(HTML에 안 남는 것), 주소, 저장소 */
function look() {
  const fields = [...document.querySelectorAll('input, select, textarea')].map(
    field => `${field.type} ${field.type === 'checkbox' || field.type === 'radio' ? field.checked : field.value}`,
  );
  return {
    path: location.pathname + location.search,
    theme: document.documentElement.dataset.theme,
    storage: JSON.stringify([{ ...sessionStorage }, { ...localStorage }]),
    fields,
    text: document.getElementById('root').innerText.replace(/\n+/g, '\n').trim(),
    html: document.getElementById('root').innerHTML,
  };
}

async function send(route, dist, answer, sent) {
  const request = route.request(),
    url = new URL(request.url());
  if (url.origin !== ORIGIN) return route.abort();
  const file = join(dist, url.pathname);
  if (request.resourceType() !== 'fetch') {
    const path = extname(url.pathname) && existsSync(file) ? file : join(dist, 'index.html');
    return route.fulfill({ contentType: TYPES[extname(path)], body: readFileSync(path) });
  }
  const headers = request.headers(),
    key = headers['idempotency-key'];
  sent.push(
    [
      request.method(),
      url.pathname + url.search,
      ...(key ? [`key=${key}`] : []),
      ...(request.postData() ? [request.postData()] : []),
    ].join(' '),
  );
  const response = await answer({
    method: request.method(),
    path: url.pathname,
    query: url.searchParams,
    body: request.postDataJSON(),
  });
  if (response === undefined && existsSync(file))
    return route.fulfill({ contentType: TYPES[extname(file)], body: readFileSync(file) });
  if (response === undefined) throw new Error(`시나리오에 없는 요청: ${request.method()} ${url.pathname}${url.search}`);
  if (response === 'offline') return route.abort();
  const { status = 200, body } = response;
  return route.fulfill(
    status === 204 ? { status } : { status, contentType: 'application/json', body: JSON.stringify(body) },
  );
}

/** 요청이 모두 끝나고 화면이 더 바뀌지 않을 때까지 기다린다. held는 시나리오가 일부러 잡고 있는 응답의 수다. */
async function settle(page, held) {
  for (let turn = 0; turn < 400; turn++) {
    const still = await page.evaluate(async held => {
      const root = document.getElementById('root'),
        before = root?.innerHTML;
      for (let i = 0; i < 12; i++) {
        if (recorder.requests > held) return false;
        await recorder.turn();
      }
      return !!before && before === root.innerHTML;
    }, held());
    if (still) return;
    await new Promise(done => setTimeout(done, 4));
  }
  throw new Error('화면이 멈추지 않음');
}

async function play(browser, dist, scenario, shot) {
  const context = await browser.newContext({
    locale: 'ko-KR',
    timezoneId: 'Asia/Seoul',
    colorScheme: 'light',
    viewport: { width: 1440, height: 900 },
  });
  context.setDefaultTimeout(3000);
  const page = await context.newPage(),
    record = [];
  const server = scenario.server();
  let sent = [],
    errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error' && !message.text().startsWith('Failed to load resource'))
      errors.push(message.text());
  });
  await page.clock.install({ time: NOW.getTime() - 60000 }); // 멈출 시각보다 앞에서 시작해야 한다
  await page.clock.pauseAt(NOW);
  await page.addInitScript(freeze);
  await page.route('**/*', route =>
    send(route, dist, server.answer, sent).catch(error => {
      errors.push(error.message);
      return route.abort().catch(() => {});
    }),
  );
  const held = () => server.held.length;
  // 시계를 1초씩 돌리고 그때마다 응답을 기다린다. 한 번에 돌리면 조회와 만료의 순서가 실행마다 달라진다.
  page.advance = async seconds => {
    for (let second = 0; second < seconds; second++) {
      await page.clock.runFor(1000);
      await settle(page, held);
    }
  };
  const snapshot = async name => {
    await settle(page, held);
    const { html, ...seen } = await page.evaluate(look);
    record.push({ name, ...seen, html, sent: sent.sort(), errors });
    await shot?.(page, `${scenario.name} ${name}`);
    sent = [];
    errors = [];
  };
  await page.goto(ORIGIN + scenario.path);
  await snapshot('open');
  for (const [name, step] of Object.entries(scenario.steps ?? {})) {
    try {
      await step(page, server);
      await snapshot(name);
    } catch (error) {
      throw new Error(`${scenario.name} / ${name}: ${error.message}`);
    }
  }
  await context.close();
  return record;
}

/** {시나리오: [단계별 기록]}. shot(page, 이름)을 주면 단계마다 부른다(화면 사진용). */
export async function record(dist, scenarios, { shot, atOnce = 4, ...launch } = {}) {
  const browser = await chromium.launch(launch),
    result = {},
    waiting = [...scenarios];
  try {
    await Promise.all(
      Array.from({ length: atOnce }, async () => {
        for (let scenario; (scenario = waiting.shift());)
          result[scenario.name] = await play(browser, dist, scenario, shot);
      }),
    );
  } finally {
    await browser.close();
  }
  return Object.fromEntries(scenarios.map(({ name }) => [name, result[name]]));
}

/** 저장할 기록: HTML은 길어서 해시만 남긴다. */
export const summary = result =>
  Object.fromEntries(
    Object.entries(result).map(([name, steps]) => [
      name,
      steps.map(({ html, ...step }) => ({
        ...step,
        html: createHash('sha256').update(html).digest('hex').slice(0, 16),
      })),
    ]),
  );
