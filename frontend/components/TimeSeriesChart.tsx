"use client";

import { useEffect, useRef } from "react";
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { PricePoint } from "@/lib/types";

interface Props {
  /** Strictly ascending, unique per-second points. */
  data: readonly PricePoint[];
  /** Changing the key resets the series (e.g. a different ticker). */
  seriesKey: string;
  color: string;
  kind?: "area" | "line";
  testId?: string;
}

const pad = (n: number) => String(n).padStart(2, "0");
const fmtTime = (t: Time) => {
  const d = new Date((t as number) * 1000);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
};

function hexToRgba(hex: string, alpha: number) {
  const m = hex.replace("#", "");
  const n = parseInt(m, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** Thin wrapper around Lightweight Charts with incremental updates. */
export function TimeSeriesChart({ data, seriesKey, color, kind = "area", testId }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Area"> | ISeriesApi<"Line"> | null>(null);
  const stateRef = useRef<{ key: string | null; lastTime: number | null }>({ key: null, lastTime: null });

  // Create chart once.
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#7d8899",
        fontFamily: "JetBrains Mono, Consolas, Menlo, monospace",
        fontSize: 10,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: "rgba(35, 45, 59, 0.6)" },
        horzLines: { color: "rgba(35, 45, 59, 0.6)" },
      },
      rightPriceScale: { borderColor: "#232d3b" },
      timeScale: {
        borderColor: "#232d3b",
        timeVisible: true,
        secondsVisible: true,
        tickMarkFormatter: (t: Time) => fmtTime(t),
      },
      localization: { timeFormatter: fmtTime },
      crosshair: { mode: CrosshairMode.Magnet },
    });
    chartRef.current = chart;
    const state = stateRef.current;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      state.key = null;
      state.lastTime = null;
    };
  }, []);

  // (Re)create the series when kind changes; recolor when color changes.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const series =
      kind === "area"
        ? chart.addSeries(AreaSeries, {
            lineColor: color,
            topColor: hexToRgba(color, 0.28),
            bottomColor: hexToRgba(color, 0.02),
            lineWidth: 2,
            priceLineVisible: true,
          })
        : chart.addSeries(LineSeries, { color, lineWidth: 2, priceLineVisible: false });
    seriesRef.current = series;
    stateRef.current = { key: null, lastTime: null };
    return () => {
      if (chartRef.current) chart.removeSeries(series);
      seriesRef.current = null;
    };
  }, [kind, color]);

  // Push data: full reset on key change, incremental update otherwise.
  useEffect(() => {
    const series = seriesRef.current;
    const chart = chartRef.current;
    if (!series || !chart) return;
    const st = stateRef.current;
    const toLwc = (p: PricePoint) => ({ time: p.time as UTCTimestamp, value: p.value });
    const last = data[data.length - 1];
    if (st.key !== seriesKey || st.lastTime == null || !last || last.time < st.lastTime) {
      series.setData(data.map(toLwc));
      chart.timeScale().fitContent();
    } else {
      for (let i = data.length - 1; i >= 0 && data[i].time >= st.lastTime; i--) {
        // walk back to the first point at/after lastTime, then apply in order
        if (i === 0 || data[i - 1].time < st.lastTime) {
          for (let j = i; j < data.length; j++) series.update(toLwc(data[j]));
          break;
        }
      }
    }
    st.key = seriesKey;
    st.lastTime = last ? last.time : null;
  }, [data, seriesKey, kind, color]);

  return <div ref={containerRef} data-testid={testId} data-points={data.length} className="h-full w-full" />;
}
