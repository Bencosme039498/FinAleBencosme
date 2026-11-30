import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ChatPanel, NOT_CONFIGURED_NOTICE } from "./ChatPanel";
import { ApiError } from "@/lib/api";
import type { ChatMessage } from "@/lib/types";

const reply: ChatMessage = {
  id: "a1",
  role: "assistant",
  message: "Placing an order to buy 5 NVDA and sell 100 TSLA.\n\n⚠️ Could not sell 100 TSLA: insufficient_shares (you hold 0).",
  actions: {
    trades: [
      { ticker: "NVDA", side: "buy", quantity: 5, status: "executed", price: 135.2, error: null },
      { ticker: "TSLA", side: "sell", quantity: 100, status: "failed", price: null, error: { code: "insufficient_shares", message: "you hold 0" } },
    ],
    watchlist_changes: [{ ticker: "PYPL", action: "add", status: "applied", error: null }],
  },
  created_at: "2026-11-27T14:00:00Z",
};

const noHistory = () => Promise.resolve({ messages: [] as ChatMessage[] });

describe("ChatPanel", () => {
  it("restores history on mount", async () => {
    const loadHistory = vi.fn().mockResolvedValue({
      messages: [
        { id: "u1", role: "user", message: "hi", actions: null, created_at: "" },
        { ...reply, id: "a0" },
      ],
    });
    render(<ChatPanel loadHistory={loadHistory} send={vi.fn()} collapsed={false} onToggle={vi.fn()} />);
    const msgs = await screen.findAllByTestId("chat-message");
    expect(msgs).toHaveLength(2);
    expect(msgs[0]).toHaveAttribute("data-role", "user");
    expect(screen.getAllByTestId("chat-action")).toHaveLength(3);
  });

  it("shows a loading indicator, then the reply with green/red action chips", async () => {
    let resolve!: (m: ChatMessage) => void;
    const send = vi.fn(() => new Promise<ChatMessage>((r) => (resolve = r)));
    const onReply = vi.fn();
    render(<ChatPanel loadHistory={noHistory} send={send} onReply={onReply} collapsed={false} onToggle={vi.fn()} />);

    await userEvent.type(screen.getByTestId("chat-input"), "Buy 5 NVDA");
    await userEvent.click(screen.getByTestId("chat-send"));

    expect(send).toHaveBeenCalledWith("Buy 5 NVDA");
    expect(screen.getByTestId("chat-loading")).toBeInTheDocument();
    expect(screen.getByTestId("chat-send")).toBeDisabled();
    expect(screen.getAllByTestId("chat-message")).toHaveLength(1); // optimistic user message
    expect(screen.getByTestId("chat-input")).toHaveValue("");

    resolve(reply);
    await waitFor(() => expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument());
    expect(onReply).toHaveBeenCalledWith(reply);

    const msgs = screen.getAllByTestId("chat-message");
    expect(msgs).toHaveLength(2);
    expect(msgs[1]).toHaveTextContent("Could not sell 100 TSLA");

    const chips = screen.getAllByTestId("chat-action");
    const statuses = chips.map((c) => c.getAttribute("data-status"));
    expect(statuses).toEqual(["applied", "executed", "failed"]);
    expect(chips[1]).toHaveTextContent("BUY 5 NVDA @ 135.20");
    expect(chips[1].className).toMatch(/text-up/);
    expect(chips[2]).toHaveTextContent("insufficient_shares");
    expect(chips[2].className).toMatch(/text-down/);
  });

  it("shows the not-configured notice on 503 llm_not_configured", async () => {
    const send = vi.fn().mockRejectedValue(new ApiError(503, "llm_not_configured", "not configured"));
    render(<ChatPanel loadHistory={noHistory} send={send} collapsed={false} onToggle={vi.fn()} />);
    await userEvent.type(screen.getByTestId("chat-input"), "hello");
    await userEvent.click(screen.getByTestId("chat-send"));
    expect(await screen.findByTestId("chat-notice")).toHaveTextContent(NOT_CONFIGURED_NOTICE);
  });

  it("shows an error on llm_error", async () => {
    const send = vi.fn().mockRejectedValue(new ApiError(502, "llm_error", "LLM provider failed"));
    render(<ChatPanel loadHistory={noHistory} send={send} collapsed={false} onToggle={vi.fn()} />);
    await userEvent.type(screen.getByTestId("chat-input"), "hello{Enter}");
    expect(await screen.findByTestId("chat-error")).toHaveTextContent("LLM provider failed");
  });

  it("collapses to a toggle strip", async () => {
    const onToggle = vi.fn();
    render(<ChatPanel loadHistory={noHistory} send={vi.fn()} collapsed onToggle={onToggle} />);
    expect(screen.queryByTestId("chat-input")).not.toBeInTheDocument();
    await userEvent.click(screen.getByTestId("chat-toggle"));
    expect(onToggle).toHaveBeenCalled();
  });
});
