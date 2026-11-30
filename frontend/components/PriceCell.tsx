"use client";

import { useEffect, useRef, useState } from "react";
import { formatPrice } from "@/lib/format";

export const FLASH_HOLD_MS = 120;

interface Props {
  price: number | null | undefined;
  className?: string;
  testId?: string;
}

/**
 * Renders a price that briefly flashes green/red when it changes. The flash
 * class is applied instantly and removed after FLASH_HOLD_MS; the CSS
 * transition on .price-cell then fades the highlight over ~500ms.
 */
export function PriceCell({ price, className = "", testId }: Props) {
  const prev = useRef<number | null | undefined>(price);
  const [flash, setFlash] = useState<"up" | "down" | null>(null);

  useEffect(() => {
    const before = prev.current;
    prev.current = price;
    if (price == null || before == null || price === before) return;
    setFlash(price > before ? "up" : "down");
    const t = setTimeout(() => setFlash(null), FLASH_HOLD_MS);
    return () => clearTimeout(t);
  }, [price]);

  const flashClass = flash === "up" ? "flash-up" : flash === "down" ? "flash-down" : "";
  return (
    <span
      data-testid={testId}
      data-flash={flash ?? undefined}
      className={`price-cell num px-1 ${flashClass} ${className}`}
    >
      {formatPrice(price)}
    </span>
  );
}
