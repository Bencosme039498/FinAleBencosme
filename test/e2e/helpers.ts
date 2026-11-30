import { expect, type Locator, type Page, type APIRequestContext, type Response } from '@playwright/test';

export const DEFAULT_TICKERS = ['AAPL', 'GOOGL', 'MSFT', 'AMZN', 'TSLA', 'NVDA', 'META', 'JPM', 'V', 'NFLX'];

/** Parse "$10,000.00", "-$12.34", "(12.34)", "1,234.5" etc. into a number. */
export function parseMoney(text: string | null | undefined): number {
  if (text == null) return NaN;
  const t = text.replace(/\s/g, '');
  const negative = /^-|^\(|−/.test(t) || /-\$/.test(t);
  const m = t.match(/[0-9][0-9,]*(\.[0-9]+)?/);
  if (!m) return NaN;
  const n = parseFloat(m[0].replace(/,/g, ''));
  return negative ? -n : n;
}

export async function readMoney(locator: Locator): Promise<number> {
  return parseMoney(await locator.innerText());
}

export async function gotoApp(page: Page): Promise<void> {
  await page.goto('/');
  await expect(page.getByTestId('cash-balance')).toBeVisible();
  // Wait until the cash balance has actually loaded (not a placeholder).
  await expect.poll(async () => readMoney(page.getByTestId('cash-balance'))).not.toBeNaN();
}

/** Wait until the visible price text for `ticker` changes at least once. */
export async function expectPriceToTick(page: Page, ticker: string, timeout = 15_000): Promise<void> {
  const price = page.getByTestId(`price-${ticker}`);
  await expect(price).toBeVisible();
  // Wait for an actual number first (may start as "—" before the first SSE event).
  await expect.poll(async () => parseMoney(await price.innerText()), { timeout }).not.toBeNaN();
  const initial = await price.innerText();
  await expect.poll(async () => price.innerText(), { timeout }).not.toBe(initial);
}

export type Tone = 'green' | 'yellow' | 'red' | 'neutral' | 'unknown';

/**
 * Classify an element's state/colour. Looks at semantic attributes and text
 * first (data-status, data-state, aria-label, title, class, text), then falls
 * back to computed colours (background, fill, color, border) of the element
 * and its first descendant.
 */
export async function toneOf(locator: Locator): Promise<Tone> {
  const info = await locator.evaluate((el) => {
    const attrs = ['data-status', 'data-state', 'data-connection', 'data-tone', 'data-pnl', 'aria-label', 'title', 'class']
      .map((a) => el.getAttribute(a) || '')
      .join(' ');
    const nodes: Element[] = [el, ...Array.from(el.querySelectorAll('*')).slice(0, 5)];
    const colors: string[] = [];
    for (const n of nodes) {
      const cs = getComputedStyle(n);
      colors.push(cs.backgroundColor, cs.fill, cs.borderColor, cs.color);
      const svgFill = n.getAttribute('fill');
      if (svgFill) colors.push(svgFill);
    }
    return { attrs, text: (el as HTMLElement).innerText || el.textContent || '', colors };
  });
  const sem = `${info.attrs} ${info.text}`.toLowerCase();
  if (/disconnected|offline|error|closed|failed|fail\b|\bred\b|loss|negative/.test(sem)) return 'red';
  if (/reconnecting|connecting|yellow|pending|warn/.test(sem)) return 'yellow';
  if (/connected|\bopen\b|online|live|executed|applied|success|\bgreen\b|profit|positive/.test(sem)) return 'green';
  for (const c of info.colors) {
    const tone = classifyColor(c);
    if (tone !== 'unknown') return tone;
  }
  return 'unknown';
}

/** Classify a CSS colour string by hue. Transparent/grey → 'unknown'/'neutral'. */
export function classifyColor(css: string): Tone {
  const rgb = parseColor(css);
  if (!rgb) return 'unknown';
  const [r, g, b, a] = rgb;
  if (a === 0) return 'unknown';
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  if (max - min < 30) return 'unknown'; // grey/neutral; keep looking
  let h: number;
  const d = max - min;
  if (max === r) h = ((g - b) / d) % 6;
  else if (max === g) h = (b - r) / d + 2;
  else h = (r - g) / d + 4;
  h = (h * 60 + 360) % 360;
  if (h < 25 || h >= 330) return 'red';
  if (h < 65) return 'yellow';
  if (h < 170) return 'green';
  return 'unknown'; // blue/purple
}

function parseColor(css: string): [number, number, number, number] | null {
  if (!css) return null;
  let m = css.match(/rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)/i);
  if (m) {
    let a = m[4] === undefined ? 1 : parseFloat(m[4]);
    if (m[4]?.endsWith('%')) a = a / 100;
    return [+m[1], +m[2], +m[3], a];
  }
  m = css.match(/^#([0-9a-f]{3,8})$/i);
  if (m) {
    let hex = m[1];
    if (hex.length === 3) hex = hex.split('').map((c) => c + c).join('');
    return [parseInt(hex.slice(0, 2), 16), parseInt(hex.slice(2, 4), 16), parseInt(hex.slice(4, 6), 16), 1];
  }
  return null;
}

/** Fill the trade bar and click buy/sell; returns the parsed trade response. */
export async function tradeViaUI(
  page: Page,
  ticker: string,
  quantity: number,
  side: 'buy' | 'sell',
): Promise<{ status: number; body: any }> {
  await page.getByTestId('trade-ticker').fill(ticker);
  await page.getByTestId('trade-quantity').fill(String(quantity));
  const respPromise = page.waitForResponse(
    (r: Response) => r.url().includes('/api/portfolio/trade') && r.request().method() === 'POST',
  );
  await page.getByTestId(side === 'buy' ? 'trade-buy' : 'trade-sell').click();
  const resp = await respPromise;
  return { status: resp.status(), body: await resp.json() };
}

export async function apiPortfolio(request: APIRequestContext): Promise<any> {
  const r = await request.get('/api/portfolio');
  expect(r.status()).toBe(200);
  return r.json();
}

/** Expect a money display to settle within ±tolerance of `expected`. */
export async function expectMoneyNear(locator: Locator, expected: number, tolerance = 0.011, timeout = 10_000) {
  await expect
    .poll(async () => Math.abs((await readMoney(locator)) - expected), {
      timeout,
      message: `expected ${await locator.innerText().catch(() => '?')} ≈ ${expected.toFixed(2)}`,
    })
    .toBeLessThanOrEqual(tolerance);
}

/** Quantity cell text in a position row contains the quantity as a number. */
export async function positionQuantity(row: Locator): Promise<number[]> {
  const qtyCell = row.locator('[data-testid^="position-qty-"]');
  const text = (await qtyCell.count()) ? await qtyCell.first().innerText() : await row.innerText();
  return (text.match(/-?[0-9][0-9,]*(\.[0-9]+)?/g) || []).map((s) => parseFloat(s.replace(/,/g, '')));
}

/** The watchlist "add ticker" input — tries the conventional test ids, then a placeholder. */
export function watchlistAddInput(page: Page): Locator {
  return page
    .locator(
      [
        '[data-testid="watchlist-add-input"]',
        '[data-testid="watchlist-input"]',
        '[data-testid="watchlist-add"] input',
        '[data-testid="watchlist"] input',
        '[data-testid="watchlist-panel"] input',
      ].join(', '),
    )
    .first();
}

export function watchlistRemoveButton(page: Page, ticker: string): Locator {
  const row = page.getByTestId(`watchlist-row-${ticker}`);
  return page
    .locator(`[data-testid="watchlist-remove-${ticker}"], [data-testid="remove-${ticker}"]`)
    .or(row.getByRole('button', { name: /remove|delete|unwatch|×|✕|x/i }))
    .first();
}

export function heatmap(page: Page): Locator {
  return page
    .locator('[data-testid="portfolio-heatmap"], [data-testid="heatmap"], [data-testid="treemap"]')
    .first();
}

export function pnlChart(page: Page): Locator {
  return page.locator('[data-testid="pnl-chart"], [data-testid="portfolio-chart"], [data-testid="pnl-chart-container"]').first();
}
