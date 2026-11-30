import { test, expect } from '@playwright/test';
import { gotoApp, readMoney, tradeViaUI, expectMoneyNear, positionQuantity } from './helpers';

test.describe('buy', () => {
  test('buying shares decreases cash and shows a position', async ({ page, request }) => {
    const ticker = 'MSFT';
    const qty = 3;
    await gotoApp(page);

    const cash = page.getByTestId('cash-balance');
    const cashBefore = await readMoney(cash);
    const totalBefore = await readMoney(page.getByTestId('total-value'));
    const existing = (await (await request.get('/api/portfolio')).json()).positions.find((p: any) => p.ticker === ticker);
    const qtyBefore = existing ? existing.quantity : 0;

    const { status, body } = await tradeViaUI(page, ticker, qty, 'buy');
    expect(status).toBe(200);
    expect(body.trade).toMatchObject({ ticker, side: 'buy', quantity: qty });
    const fill = body.trade.price;
    expect(fill).toBeGreaterThan(0);

    // Cash decreases by exactly quantity × fill price.
    await expectMoneyNear(cash, cashBefore - qty * fill);
    expect(body.portfolio.cash_balance).toBeCloseTo(cashBefore - qty * fill, 2);

    // Position row appears with the new quantity.
    const row = page.getByTestId(`position-row-${ticker}`);
    await expect(row).toBeVisible();
    await expect.poll(async () => positionQuantity(row)).toContain(qtyBefore + qty);

    // A market fill is value-neutral: total value stays close to what it was (prices drift a little).
    const total = await readMoney(page.getByTestId('total-value'));
    expect(Math.abs(total - totalBefore) / totalBefore).toBeLessThan(0.05);

    // Backend agrees.
    const portfolio = await (await request.get('/api/portfolio')).json();
    const pos = portfolio.positions.find((p: any) => p.ticker === ticker);
    expect(pos.quantity).toBeCloseTo(qtyBefore + qty, 4);
  });
});
