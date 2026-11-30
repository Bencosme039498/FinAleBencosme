import { test, expect } from '@playwright/test';
import { gotoApp, watchlistAddInput, watchlistRemoveButton, expectPriceToTick } from './helpers';

test.describe('watchlist', () => {
  test('add and remove a ticker via the UI', async ({ page, request }) => {
    const ticker = 'PYPL';
    // Make sure we start without it (in case of reruns against a shared DB).
    await request.delete(`/api/watchlist/${ticker}`);

    await gotoApp(page);
    const row = page.getByTestId(`watchlist-row-${ticker}`);
    await expect(row).toHaveCount(0);
    const before = await page.locator('[data-testid^="watchlist-row-"]').count();

    // Add
    const input = watchlistAddInput(page);
    await input.fill(ticker.toLowerCase()); // backend normalises case
    const addResp = page.waitForResponse((r) => r.url().endsWith('/api/watchlist') && r.request().method() === 'POST');
    await input.press('Enter');
    expect((await addResp).status()).toBe(201);

    await expect(row).toBeVisible();
    await expect(page.locator('[data-testid^="watchlist-row-"]')).toHaveCount(before + 1);
    // Simulator prices new tickers immediately; it should stream like the others.
    await expectPriceToTick(page, ticker);

    // Persisted on the backend
    const list = await (await request.get('/api/watchlist')).json();
    expect(list.tickers.map((t: any) => t.ticker)).toContain(ticker);

    // Remove
    const delResp = page.waitForResponse(
      (r) => r.url().includes(`/api/watchlist/${ticker}`) && r.request().method() === 'DELETE',
    );
    await row.hover();
    await watchlistRemoveButton(page, ticker).click();
    expect((await delResp).status()).toBe(204);
    await expect(row).toHaveCount(0);
    await expect(page.locator('[data-testid^="watchlist-row-"]')).toHaveCount(before);

    // Still gone after reload
    await page.reload();
    await expect(page.getByTestId('watchlist-row-AAPL')).toBeVisible();
    await expect(row).toHaveCount(0);
  });
});
