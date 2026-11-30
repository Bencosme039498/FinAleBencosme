import { test, expect } from '@playwright/test';
import { gotoApp, toneOf, expectPriceToTick } from './helpers';

test.describe('SSE resilience', () => {
  test('connection indicator leaves green when offline and recovers; prices resume', async ({ page, context }) => {
    await gotoApp(page);
    const status = page.getByTestId('connection-status');
    await expect.poll(() => toneOf(status), { timeout: 15_000 }).toBe('green');
    await expectPriceToTick(page, 'AAPL');

    await context.setOffline(true);
    await expect.poll(() => toneOf(status), { timeout: 20_000 }).not.toBe('green');
    // While offline the price should stop changing.
    const frozen = await page.getByTestId('price-AAPL').innerText();
    await page.waitForTimeout(1500);
    expect(await page.getByTestId('price-AAPL').innerText()).toBe(frozen);

    await context.setOffline(false);
    await expect.poll(() => toneOf(status), { timeout: 20_000 }).toBe('green');
    await expectPriceToTick(page, 'AAPL', 20_000);
  });
});
