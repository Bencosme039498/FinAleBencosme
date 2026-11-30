import { test, expect, type Page } from '@playwright/test';
import { gotoApp, readMoney, toneOf, expectMoneyNear } from './helpers';

// Runs against LLM_MOCK=true (see PLAN §9 mock rules).

async function sendChat(page: Page, text: string) {
  const respPromise = page.waitForResponse((r) => r.url().endsWith('/api/chat') && r.request().method() === 'POST');
  await page.getByTestId('chat-input').fill(text);
  await page.getByTestId('chat-send').click();
  const resp = await respPromise;
  expect(resp.status()).toBe(200);
  return resp.json();
}

test.describe('AI chat (mock)', () => {
  test('"buy 1 AAPL" executes a trade and shows a green action chip', async ({ page }) => {
    await gotoApp(page);
    const cash = page.getByTestId('cash-balance');
    const cashBefore = await readMoney(cash);
    const messagesBefore = await page.getByTestId('chat-message').count();
    const actionsBefore = await page.getByTestId('chat-action').count();

    const body = await sendChat(page, 'buy 1 AAPL');
    expect(body.role).toBe('assistant');
    expect(body.message).toContain('Buying 1 AAPL');
    expect(body.actions.trades).toHaveLength(1);
    const trade = body.actions.trades[0];
    expect(trade).toMatchObject({ ticker: 'AAPL', side: 'buy', quantity: 1, status: 'executed', error: null });

    // User + assistant messages appear.
    await expect(page.getByTestId('chat-message')).toHaveCount(messagesBefore + 2);
    await expect(page.getByTestId('chat-message').last()).toContainText('Buying 1 AAPL');

    // Inline confirmation chip, green.
    await expect(page.getByTestId('chat-action')).toHaveCount(actionsBefore + 1);
    const chip = page.getByTestId('chat-action').last();
    await expect(chip).toContainText('AAPL');
    expect(await toneOf(chip)).toBe('green');

    // Portfolio refreshed after the chat action.
    await expectMoneyNear(cash, cashBefore - trade.price);
    await expect(page.getByTestId('position-row-AAPL')).toBeVisible();
  });

  test('a failing action shows a red chip and a failure note', async ({ page }) => {
    await gotoApp(page);
    const cash = page.getByTestId('cash-balance');
    const cashBefore = await readMoney(cash);
    const actionsBefore = await page.getByTestId('chat-action').count();

    // Never held → insufficient_shares.
    const body = await sendChat(page, 'sell 100 NFLX');
    expect(body.message).toContain('Selling 100 NFLX');
    expect(body.message).toContain('⚠️');
    const trade = body.actions.trades[0];
    expect(trade.status).toBe('failed');
    expect(trade.price).toBeNull();
    expect(trade.error.code).toBe('insufficient_shares');

    await expect(page.getByTestId('chat-action')).toHaveCount(actionsBefore + 1);
    const chip = page.getByTestId('chat-action').last();
    await expect(chip).toContainText('NFLX');
    expect(await toneOf(chip)).toBe('red');
    await expect(page.getByTestId('chat-message').last()).toContainText('Could not');

    // Nothing changed.
    await page.waitForTimeout(500);
    expect(await readMoney(cash)).toBeCloseTo(cashBefore, 2);
  });

  test('plain message gets the mock reply and history survives reload', async ({ page }) => {
    await gotoApp(page);
    const body = await sendChat(page, 'hello there');
    expect(body.message).toBe('Mock response: I received your message.');
    expect(body.actions.trades).toEqual([]);
    expect(body.actions.watchlist_changes).toEqual([]);
    await expect(page.getByTestId('chat-message').last()).toContainText('Mock response');

    await page.reload();
    await expect(page.getByTestId('chat-message').last()).toContainText('Mock response', { timeout: 10_000 });
    await expect(page.getByTestId('chat-message').filter({ hasText: 'hello there' })).toHaveCount(1);
  });

  test('"watch PYPL" adds a watchlist row via chat', async ({ page, request }) => {
    await request.delete('/api/watchlist/PYPL');
    await gotoApp(page);
    const body = await sendChat(page, 'watch PYPL');
    expect(body.actions.watchlist_changes[0]).toMatchObject({ ticker: 'PYPL', action: 'add', status: 'applied' });
    await expect(page.getByTestId('watchlist-row-PYPL')).toBeVisible();
    // cleanup
    await sendChat(page, 'unwatch PYPL');
    await expect(page.getByTestId('watchlist-row-PYPL')).toHaveCount(0);
  });
});
