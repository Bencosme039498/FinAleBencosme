import { test, expect } from '@playwright/test';
import { gotoApp, readMoney, tradeViaUI, expectMoneyNear, positionQuantity } from './helpers';

test.describe('sell', () => {
  test('partial then full sell increases cash and updates/removes the position', async ({ page, request }) => {
    const ticker = 'JPM';
    await gotoApp(page);
    const cash = page.getByTestId('cash-balance');
    const row = page.getByTestId(`position-row-${ticker}`);

    // Establish a known position of 4 shares (relative to whatever exists).
    const existing = (await (await request.get('/api/portfolio')).json()).positions.find((p: any) => p.ticker === ticker);
    const start = existing ? existing.quantity : 0;
    const buy = await tradeViaUI(page, ticker, 4, 'buy');
    expect(buy.status).toBe(200);
    const held = start + 4;
    await expect(row).toBeVisible();

    // Partial sell
    let cashBefore = await readMoney(cash);
    const sell1 = await tradeViaUI(page, ticker, 1, 'sell');
    expect(sell1.status).toBe(200);
    expect(sell1.body.trade).toMatchObject({ ticker, side: 'sell', quantity: 1 });
    await expectMoneyNear(cash, cashBefore + 1 * sell1.body.trade.price);
    await expect(row).toBeVisible();
    await expect.poll(async () => positionQuantity(row)).toContain(held - 1);

    // Selling more than held fails with insufficient_shares and changes nothing.
    cashBefore = await readMoney(cash);
    const tooMany = await tradeViaUI(page, ticker, held + 100, 'sell');
    expect(tooMany.status).toBe(400);
    expect(tooMany.body.error.code).toBe('insufficient_shares');
    await page.waitForTimeout(500);
    expect(await readMoney(cash)).toBeCloseTo(cashBefore, 2);
    await expect(row).toBeVisible();

    // Full sell → row disappears
    cashBefore = await readMoney(cash);
    const sell2 = await tradeViaUI(page, ticker, held - 1, 'sell');
    expect(sell2.status).toBe(200);
    await expectMoneyNear(cash, cashBefore + (held - 1) * sell2.body.trade.price);
    await expect(row).toHaveCount(0);

    const portfolio = await (await request.get('/api/portfolio')).json();
    expect(portfolio.positions.find((p: any) => p.ticker === ticker)).toBeUndefined();
  });
});
