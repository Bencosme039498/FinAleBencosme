import { test, expect } from '@playwright/test';
import { DEFAULT_TICKERS, gotoApp, readMoney, expectPriceToTick, toneOf, parseMoney } from './helpers';

// Must run first, against a freshly seeded database (see README).
test.describe('fresh start', () => {
  test('shows default watchlist, $10k cash, and streaming prices', async ({ page }) => {
    await gotoApp(page);

    // 10 default tickers, nothing else.
    const rows = page.locator('[data-testid^="watchlist-row-"]');
    await expect(rows).toHaveCount(DEFAULT_TICKERS.length);
    for (const t of DEFAULT_TICKERS) {
      await expect(page.getByTestId(`watchlist-row-${t}`)).toBeVisible();
    }

    // $10,000.00 cash and total value on a fresh database with no positions.
    await expect(page.getByTestId('cash-balance')).toContainText('10,000.00');
    expect(await readMoney(page.getByTestId('cash-balance'))).toBe(10000);
    await expect.poll(async () => readMoney(page.getByTestId('total-value'))).toBeCloseTo(10000, 2);

    // No positions yet.
    await expect(page.locator('[data-testid^="position-row-"]')).toHaveCount(0);

    // Connection indicator is green and prices are streaming.
    await expect.poll(() => toneOf(page.getByTestId('connection-status')), { timeout: 15_000 }).toBe('green');
    for (const t of DEFAULT_TICKERS) {
      await expect.poll(async () => parseMoney(await page.getByTestId(`price-${t}`).innerText())).toBeGreaterThan(0);
    }
    await expectPriceToTick(page, 'AAPL');
    await expectPriceToTick(page, 'NVDA');
  });
});
