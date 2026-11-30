import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_STREAM, applyPriceEvent, usePriceStream } from "./usePriceStream";
import type { PriceUpdate } from "@/lib/types";

const tick = (ticker: string, price: number, timestamp: number): PriceUpdate => ({
  ticker,
  price,
  previous_price: price,
  session_open: 100,
  timestamp,
  change: 0,
  change_percent: 0,
  daily_change: price - 100,
  daily_change_percent: price - 100,
  direction: "flat",
});

describe("applyPriceEvent (sparkline accumulation)", () => {
  it("accumulates per-ticker history across events", () => {
    let s = applyPriceEvent(EMPTY_STREAM, { AAPL: tick("AAPL", 100, 1000), GOOGL: tick("GOOGL", 50, 1000) });
    s = applyPriceEvent(s, { AAPL: tick("AAPL", 101, 1001), GOOGL: tick("GOOGL", 51, 1001) });
    s = applyPriceEvent(s, { AAPL: tick("AAPL", 102, 1002), GOOGL: tick("GOOGL", 52, 1002) });
    expect(s.history.AAPL.map((p) => p.value)).toEqual([100, 101, 102]);
    expect(s.history.GOOGL.map((p) => p.value)).toEqual([50, 51, 52]);
    expect(s.prices.AAPL.price).toBe(102);
  });

  it("drops removed tickers from prices but keeps their history", () => {
    let s = applyPriceEvent(EMPTY_STREAM, { AAPL: tick("AAPL", 100, 1000), TSLA: tick("TSLA", 200, 1000) });
    s = applyPriceEvent(s, { AAPL: tick("AAPL", 101, 1001) });
    expect(Object.keys(s.prices)).toEqual(["AAPL"]);
    expect(s.history.TSLA).toHaveLength(1);
  });

  it("handles an empty snapshot", () => {
    const s = applyPriceEvent(EMPTY_STREAM, {});
    expect(s.prices).toEqual({});
  });
});

class MockEventSource {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 2;
  static instances: MockEventSource[] = [];
  readyState = MockEventSource.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    MockEventSource.instances.push(this);
  }
  close() {
    this.closed = true;
    this.readyState = MockEventSource.CLOSED;
  }
}

describe("usePriceStream connection status", () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal("EventSource", MockEventSource);
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("goes reconnecting -> connected -> reconnecting -> disconnected and retries", () => {
    const { result } = renderHook(() => usePriceStream("/api/stream/prices"));
    expect(result.current.status).toBe("reconnecting");
    const es = MockEventSource.instances[0];
    expect(es.url).toBe("/api/stream/prices");

    act(() => {
      es.readyState = MockEventSource.OPEN;
      es.onopen?.();
    });
    expect(result.current.status).toBe("connected");

    act(() => es.onmessage?.({ data: JSON.stringify({ AAPL: tick("AAPL", 190, 1000) }) }));
    expect(result.current.prices.AAPL.price).toBe(190);
    expect(result.current.history.AAPL).toHaveLength(1);

    act(() => {
      es.readyState = MockEventSource.CONNECTING;
      es.onerror?.();
    });
    expect(result.current.status).toBe("reconnecting");

    act(() => {
      es.readyState = MockEventSource.CLOSED;
      es.onerror?.();
    });
    expect(result.current.status).toBe("disconnected");

    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(MockEventSource.instances).toHaveLength(2);
    expect(result.current.status).toBe("reconnecting");
  });

  it("goes disconnected when the browser goes offline and reconnects when online", () => {
    const { result } = renderHook(() => usePriceStream());
    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    expect(result.current.status).toBe("disconnected");
    expect(MockEventSource.instances[0].closed).toBe(true);
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    expect(MockEventSource.instances).toHaveLength(2);
    act(() => MockEventSource.instances[1].onopen?.());
    expect(result.current.status).toBe("connected");
  });

  it("closes the stream on unmount", () => {
    const { unmount } = renderHook(() => usePriceStream());
    unmount();
    expect(MockEventSource.instances[0].closed).toBe(true);
  });
});
