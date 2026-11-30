import { sparklinePoints } from "@/lib/series";
import type { PricePoint } from "@/lib/types";

interface Props {
  points: readonly PricePoint[];
  width?: number;
  height?: number;
  maxPoints?: number;
  color: string;
  testId?: string;
}

/** Tiny inline SVG polyline of the most recent prices. */
export function Sparkline({ points, width = 80, height = 24, maxPoints = 120, color, testId }: Props) {
  const values = points.slice(-maxPoints).map((p) => p.value);
  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      data-testid={testId}
      data-points={values.length}
      aria-hidden="true"
      className="block"
    >
      {values.length > 1 && (
        <polyline
          points={sparklinePoints(values, width, height, 2)}
          fill="none"
          stroke={color}
          strokeWidth={1.25}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}
