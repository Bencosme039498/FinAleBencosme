import { test, expect } from '@playwright/test';
import { gotoApp, tradeViaUI, heatmap, pnlChart, classifyColor } from './helpers';

test.describe('portfolio visualization', () => {
  test('heatmap shows positions coloured by P&L and the P&L chart has data', async ({ page, request }) => {
    await gotoApp(page);

    // Make sure there are at least two positions.
    for (const t of ['AMZN', 'META']) {
      const r = await tradeViaUI(page, t, 1, 'buy');
      expect(r.status).toBe(200);
      await expect(page.getByTestId(`position-row-${t}`)).toBeVisible();
    }

    // --- Heatmap ---
    const hm = heatmap(page);
    await expect(hm).toBeVisible();
    const box = await hm.boundingBox();
    expect(box!.width).toBeGreaterThan(50);
    expect(box!.height).toBeGreaterThan(50);

    const portfolio = await (await request.get('/api/portfolio')).json();
    const tickers: string[] = portfolio.positions.map((p: any) => p.ticker);
    for (const t of tickers) await expect(hm).toContainText(t);

    // One tile per position; each tile's colour matches the sign of its P&L.
    // Read colour and P&L sign from the same render (data-pnl) and cross-check the API sign
    // only where |P&L| is large enough not to flip between reads.
    const tiles = hm.locator('[data-testid^="heatmap-cell-"]');
    await expect(tiles).toHaveCount(tickers.length);
    const rendered = await tiles.evaluateAll((els) =>
      els.map((el) => ({
        ticker: (el.getAttribute('data-testid') || '').replace('heatmap-cell-', ''),
        pnl: el.getAttribute('data-pnl'),
        bg: getComputedStyle(el).backgroundColor,
        area: (el as HTMLElement).offsetWidth * (el as HTMLElement).offsetHeight,
      })),
    );
    for (const t of rendered) {
      expect(t.area, `tile ${t.ticker} has area`).toBeGreaterThan(0);
      const tone = classifyColor(t.bg);
      if (tone === 'unknown') continue; // neutral grey for ~0% P&L
      expect(tone, `tile ${t.ticker} colour ${t.bg} vs data-pnl=${t.pnl}`).toBe(t.pnl === 'negative' ? 'red' : 'green');
    }
    const live = (await (await request.get('/api/portfolio')).json()).positions;
    for (const p of live) {
      if (Math.abs(p.unrealized_pnl_percent) < 0.5) continue;
      const t = rendered.find((r) => r.ticker === p.ticker);
      expect(t, `tile for ${p.ticker}`).toBeTruthy();
      expect(t!.pnl).toBe(p.unrealized_pnl > 0 ? 'positive' : 'negative');
    }
    // Sized by weight: the biggest position by market value has the biggest tile.
    const byValue = [...live].sort((x: any, y: any) => y.market_value - x.market_value);
    const largestTile = [...rendered].sort((x, y) => y.area - x.area)[0];
    if (byValue.length > 1 && byValue[0].market_value > 1.2 * byValue[1].market_value) {
      expect(largestTile.ticker).toBe(byValue[0].ticker);
    }

    // --- P&L chart ---
    const history = await (await request.get('/api/portfolio/history')).json();
    expect(Array.isArray(history.snapshots)).toBe(true);
    // Startup snapshot + one per trade at least.
    expect(history.snapshots.length).toBeGreaterThanOrEqual(2);

    const chart = pnlChart(page);
    await expect(chart).toBeVisible();
    const points = await chart.getAttribute('data-points');
    if (points !== null) expect(Number(points)).toBeGreaterThanOrEqual(1);
    const canvas = chart.locator('canvas').first();
    await expect(canvas).toBeVisible();
    const cbox = await canvas.boundingBox();
    expect(cbox!.width).toBeGreaterThan(100);
    expect(cbox!.height).toBeGreaterThan(50);
    // The canvas has actually drawn something (non-uniform pixels).
    const drawn = await chart.evaluate((root) => {
      const canvases = Array.from(root.querySelectorAll('canvas')) as HTMLCanvasElement[];
      for (const c of canvases) {
        const ctx = c.getContext('2d');
        if (!ctx || !c.width || !c.height) continue;
        const data = ctx.getImageData(0, 0, c.width, c.height).data;
        const first = `${data[0]},${data[1]},${data[2]},${data[3]}`;
        for (let i = 4; i < data.length; i += 4 * 97) {
          if (`${data[i]},${data[i + 1]},${data[i + 2]},${data[i + 3]}` !== first) return true;
        }
      }
      return false;
    });
    expect(drawn, 'P&L chart canvas should have drawn content').toBe(true);
  });
});
