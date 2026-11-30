"use client";

import { useEffect, useState } from "react";
import { appendPoint } from "@/lib/series";
import type { ConnectionStatus, PriceMap, PricePoint, PriceUpdate } from "@/lib/types";

export const STREAM_URL = "/api/stream/prices";

export interface StreamState {
  prices: PriceMap;
  /** Per-ticker price series accumulated since page load (per-second buckets). */
  history: Record<string, readonly PricePoint[]>;
}

export const EMPTY_STREAM: StreamState = { prices: {}, history: {} };

/**
 * Pure reducer for one SSE event (a snapshot of every tracked ticker).
 * Tickers absent from the snapshot are dropped from `prices`; their history
 * is kept so a re-added ticker doesn't lose its chart.
 */
export function applyPriceEvent(state: StreamState, data: Record<string, PriceUpdate>): StreamState {
  const history = { ...state.history };
  const prices: PriceMap = {};
  for (const [ticker, u] of Object.entries(data)) {
    if (!u || typeof u.price !== "number") continue;
    prices[ticker] = u;
    history[ticker] = appendPoint(history[ticker] ?? [], u.timestamp, u.price);
  }
  return { prices, history };
}

const RECONNECT_DELAY_MS = 2000;

/**
 * Connects to the SSE price stream with EventSource. Status:
 * - connected: stream open
 * - reconnecting: connecting / browser auto-retrying
 * - disconnected: stream closed for good or browser offline (we retry manually)
 */
export function usePriceStream(url: string = STREAM_URL) {
  const [state, setState] = useState<StreamState>(EMPTY_STREAM);
  const [status, setStatus] = useState<ConnectionStatus>("reconnecting");

  useEffect(() => {
    let es: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let disposed = false;

    const clearRetry = () => {
      if (retryTimer) clearTimeout(retryTimer);
      retryTimer = null;
    };

    const close = () => {
      if (es) {
        es.onopen = null;
        es.onmessage = null;
        es.onerror = null;
        es.close();
        es = null;
      }
    };

    const connect = () => {
      clearRetry();
      close();
      if (disposed) return;
      setStatus("reconnecting");
      const source = new EventSource(url);
      es = source;
      source.onopen = () => setStatus("connected");
      source.onmessage = (ev: MessageEvent<string>) => {
        let data: Record<string, PriceUpdate>;
        try {
          data = JSON.parse(ev.data);
        } catch {
          return;
        }
        setStatus("connected");
        setState((s) => applyPriceEvent(s, data));
      };
      source.onerror = () => {
        if (source.readyState === EventSource.CLOSED) {
          // Browser gave up (e.g. non-SSE error response) — retry ourselves.
          setStatus("disconnected");
          close();
          retryTimer = setTimeout(connect, RECONNECT_DELAY_MS);
        } else {
          setStatus("reconnecting");
        }
      };
    };

    const onOffline = () => {
      clearRetry();
      close();
      setStatus("disconnected");
    };
    const onOnline = () => connect();

    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    connect();

    return () => {
      disposed = true;
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
      clearRetry();
      close();
    };
  }, [url]);

  return { ...state, status };
}
