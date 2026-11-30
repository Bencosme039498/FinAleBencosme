import { test, expect, type APIRequestContext } from '@playwright/test';

// API-level contract checks for PLAN §8. Relative assertions only.

function expectError(body: any, code: string) {
  expect(body).toHaveProperty('error');
  expect(body.error.code).toBe(code);
  expect(typeof body.error.message).toBe('string');
  expect(body.error.message.length).toBeGreaterThan(0);
}

const ISO_UTC = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|\+00:00)$/;

async function trade(request: APIRequestContext, data: any) {
  const r = await request.post('/api/portfolio/trade', { data });
  return { status: r.status(), body: await r.json() };
}

function expectPortfolioShape(p: any) {
  for (const k of ['cash_balance', 'positions_value', 'total_value', 'unrealized_pnl']) {
    expect(typeof p[k], k).toBe('number');
  }
  expect(Array.isArray(p.positions)).toBe(true);
  expect(p.total_value).toBeCloseTo(p.cash_balance + p.positions_value, 2);
  for (const pos of p.positions) {
    for (const k of ['quantity', 'avg_cost', 'current_price', 'market_value', 'unrealized_pnl', 'unrealized_pnl_percent']) {
      expect(typeof pos[k], `position.${k}`).toBe('number');
    }
    expect(typeof pos.ticker).toBe('string');
    expect(pos.market_value).toBeCloseTo(pos.quantity * pos.current_price, 2);
  }
}

test.describe('API contract', () => {
  test('health', async ({ request }) => {
    const r = await request.get('/api/health');
    expect(r.status()).toBe(200);
    expect(await r.json()).toEqual({ status: 'ok' });
  });

  test('portfolio + history shapes', async ({ request }) => {
    const r = await request.get('/api/portfolio');
    expect(r.status()).toBe(200);
    expectPortfolioShape(await r.json());

    const h = await request.get('/api/portfolio/history');
    expect(h.status()).toBe(200);
    const { snapshots } = await h.json();
    expect(snapshots.length).toBeGreaterThan(0);
    for (const s of snapshots) {
      expect(typeof s.total_value).toBe('number');
      expect(s.recorded_at).toMatch(ISO_UTC);
    }
    const times = snapshots.map((s: any) => Date.parse(s.recorded_at));
    expect([...times].sort((a, b) => a - b)).toEqual(times);

    const h1 = await request.get('/api/portfolio/history?hours=1');
    expect(h1.status()).toBe(200);
  });

  test('trade round trip and validation errors', async ({ request }) => {
    const before = await (await request.get('/api/portfolio')).json();

    const buy = await trade(request, { ticker: 'v', quantity: 2, side: 'buy' });
    expect(buy.status).toBe(200);
    expect(buy.body.trade).toMatchObject({ ticker: 'V', side: 'buy', quantity: 2 });
    expect(typeof buy.body.trade.id).toBe('string');
    expect(buy.body.trade.executed_at).toMatch(ISO_UTC);
    expectPortfolioShape(buy.body.portfolio);
    expect(buy.body.portfolio.cash_balance).toBeCloseTo(before.cash_balance - 2 * buy.body.trade.price, 2);

    const sell = await trade(request, { ticker: 'V', quantity: 2, side: 'sell' });
    expect(sell.status).toBe(200);
    expect(sell.body.portfolio.cash_balance).toBeCloseTo(
      buy.body.portfolio.cash_balance + 2 * sell.body.trade.price,
      2,
    );

    // Fractional shares rounded to 4dp.
    const frac = await trade(request, { ticker: 'V', quantity: 0.123456, side: 'buy' });
    expect(frac.status).toBe(200);
    expect(frac.body.trade.quantity).toBeCloseTo(0.1235, 6);
    expect((await trade(request, { ticker: 'V', quantity: 0.1235, side: 'sell' })).status).toBe(200);

    // Error codes — none of these may move cash.
    const cashMid = (await (await request.get('/api/portfolio')).json()).cash_balance;

    const side = await trade(request, { ticker: 'AAPL', quantity: 1, side: 'hold' });
    expect(side.status).toBe(400);
    expectError(side.body, 'invalid_side');

    for (const q of [0, -1, 0.00001]) {
      const r = await trade(request, { ticker: 'AAPL', quantity: q, side: 'buy' });
      expect(r.status, `quantity ${q}`).toBe(400);
      expectError(r.body, 'invalid_quantity');
    }

    for (const t of ['123', 'TOOLONGTICKER', 'AB-C']) {
      const r = await trade(request, { ticker: t, quantity: 1, side: 'buy' });
      expect(r.status, `ticker ${t}`).toBe(400);
      expectError(r.body, 'invalid_ticker');
    }

    const broke = await trade(request, { ticker: 'AAPL', quantity: 1_000_000, side: 'buy' });
    expect(broke.status).toBe(400);
    expectError(broke.body, 'insufficient_cash');

    const noShares = await trade(request, { ticker: 'ZZTOP', quantity: 1, side: 'sell' });
    expect(noShares.status).toBe(400);
    expectError(noShares.body, 'insufficient_shares');

    // Pydantic validation → 400 invalid_request (not 422).
    const missing = await request.post('/api/portfolio/trade', { data: { ticker: 'AAPL' } });
    expect(missing.status()).toBe(400);
    expectError(await missing.json(), 'invalid_request');

    const after = await (await request.get('/api/portfolio')).json();
    expect(after.cash_balance).toBeCloseTo(cashMid, 6);
    // A failed trade on a never-held ticker must not leave a position behind.
    expect(after.positions.find((p: any) => p.ticker === 'ZZTOP')).toBeUndefined();
  });

  test('watchlist CRUD and errors', async ({ request }) => {
    const ticker = 'SHOP';
    await request.delete(`/api/watchlist/${ticker}`);

    const list = await (await request.get('/api/watchlist')).json();
    expect(Array.isArray(list.tickers)).toBe(true);
    for (const t of list.tickers) {
      expect(Object.keys(t).sort()).toEqual(['added_at', 'daily_change_percent', 'price', 'session_open', 'ticker'].sort());
    }

    const add = await request.post('/api/watchlist', { data: { ticker: ` ${ticker.toLowerCase()} ` } });
    expect(add.status()).toBe(201);
    const entry = await add.json();
    expect(entry.ticker).toBe(ticker);
    expect(entry.added_at).toMatch(ISO_UTC);
    // Simulator prices new tickers immediately.
    expect(typeof entry.price).toBe('number');

    const dup = await request.post('/api/watchlist', { data: { ticker } });
    expect(dup.status()).toBe(409);
    expectError(await dup.json(), 'already_exists');

    const bad = await request.post('/api/watchlist', { data: { ticker: '1BAD' } });
    expect(bad.status()).toBe(400);
    expectError(await bad.json(), 'invalid_ticker');

    const del = await request.delete(`/api/watchlist/${ticker}`);
    expect(del.status()).toBe(204);

    const missing = await request.delete(`/api/watchlist/${ticker}`);
    expect(missing.status()).toBe(404);
    expectError(await missing.json(), 'not_found');
  });

  test('chat (mock) shapes', async ({ request }) => {
    const r = await request.post('/api/chat', { data: { message: 'sell 5 ZZTOP' } });
    expect(r.status()).toBe(200);
    const body = await r.json();
    expect(body.role).toBe('assistant');
    expect(typeof body.id).toBe('string');
    expect(body.created_at).toMatch(ISO_UTC);
    expect(body.actions.trades[0]).toMatchObject({
      ticker: 'ZZTOP', side: 'sell', quantity: 5, status: 'failed', price: null,
    });
    expect(body.actions.trades[0].error.code).toBe('insufficient_shares');
    expect(body.message).toContain('⚠️');

    const hist = await (await request.get('/api/chat')).json();
    expect(Array.isArray(hist.messages)).toBe(true);
    expect(hist.messages.length).toBeLessThanOrEqual(50);
    const last2 = hist.messages.slice(-2);
    expect(last2[0]).toMatchObject({ role: 'user', actions: null });
    expect(last2[0].message).toContain('sell 5 ZZTOP');
    expect(last2[1]).toMatchObject({ role: 'assistant', id: body.id });
    expect(last2[1].actions).toEqual(body.actions);

    const invalid = await request.post('/api/chat', { data: {} });
    expect(invalid.status()).toBe(400);
    expectError(await invalid.json(), 'invalid_request');
  });

  test('SSE stream sends retry + ticker-keyed snapshots', async ({ page }) => {
    await page.goto('/api/health');
    const event = await page.evaluate(
      () =>
        new Promise<any>((resolve, reject) => {
          const es = new EventSource('/api/stream/prices');
          const timer = setTimeout(() => { es.close(); reject(new Error('no SSE event in 10s')); }, 10_000);
          es.onmessage = (e) => {
            const data = JSON.parse(e.data);
            if (Object.keys(data).length === 0) return;
            clearTimeout(timer);
            es.close();
            resolve(data);
          };
        }),
    );
    expect(event).toHaveProperty('AAPL');
    const a = event.AAPL;
    expect(a.ticker).toBe('AAPL');
    for (const k of ['price', 'previous_price', 'session_open', 'timestamp', 'change', 'change_percent', 'daily_change', 'daily_change_percent']) {
      expect(typeof a[k], k).toBe('number');
    }
    expect(['up', 'down', 'flat']).toContain(a.direction);

    // Raw stream starts with `retry: 1000` and uses single-line `data:` events.
    const head = await page.evaluate(async () => {
      const ctrl = new AbortController();
      const res = await fetch('/api/stream/prices', { signal: ctrl.signal });
      const reader = res.body!.getReader();
      let text = '';
      while (!text.includes('data:')) {
        const { value, done } = await reader.read();
        if (done) break;
        text += new TextDecoder().decode(value);
      }
      ctrl.abort();
      return { text, type: res.headers.get('content-type') };
    });
    expect(head.type).toContain('text/event-stream');
    expect(head.text.trimStart().startsWith('retry: 1000')).toBe(true);
  });
});
