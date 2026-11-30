"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "@/lib/api";
import { formatPrice, formatQty } from "@/lib/format";
import type { ChatActions, ChatMessage } from "@/lib/types";

export const NOT_CONFIGURED_NOTICE =
  "AI chat is not configured — set OPENROUTER_API_KEY or LLM_MOCK=true";

interface Props {
  loadHistory?: () => Promise<{ messages: ChatMessage[] }>;
  send?: (message: string) => Promise<ChatMessage>;
  /** Called after every assistant reply (actions may have changed portfolio/watchlist). */
  onReply?: (reply: ChatMessage) => void;
  collapsed: boolean;
  onToggle: () => void;
}

export function ChatPanel({
  loadHistory = api.getChat,
  send = api.sendChat,
  onReply,
  collapsed,
  onToggle,
}: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    loadHistory()
      .then((r) => {
        if (!cancelled) setMessages((cur) => (cur.length ? cur : r.messages ?? []));
      })
      .catch(() => {
        /* history is best-effort */
      });
    return () => {
      cancelled = true;
    };
  }, [loadHistory]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, loading, collapsed]);

  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const text = input.trim();
    if (!text || loading) return;
    const optimistic: ChatMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      message: text,
      actions: null,
      created_at: new Date().toISOString(),
    };
    setMessages((m) => [...m, optimistic]);
    setInput("");
    setLoading(true);
    setError(null);
    try {
      const reply = await send(text);
      setNotice(null);
      setMessages((m) => [...m, reply]);
      onReply?.(reply);
    } catch (err) {
      if (err instanceof ApiError && err.code === "llm_not_configured") {
        setNotice(NOT_CONFIGURED_NOTICE);
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setLoading(false);
    }
  };

  if (collapsed) {
    return (
      <aside className="panel flex flex-col items-center py-2 w-10 shrink-0" aria-label="AI assistant (collapsed)">
        <button
          type="button"
          data-testid="chat-toggle"
          onClick={onToggle}
          title="Open AI assistant"
          className="flex flex-col items-center gap-2 text-accent hover:text-fg"
        >
          <span className="text-lg leading-none">‹</span>
          <span className="panel-title text-accent [writing-mode:vertical-rl]">FinAle Bencosme AI</span>
        </button>
      </aside>
    );
  }

  return (
    <aside className="panel flex flex-col h-full w-full" aria-label="AI assistant">
      <div className="flex items-center gap-2 px-3 h-8 border-b border-line shrink-0">
        <span className="h-1.5 w-1.5 rounded-full bg-accent" />
        <h2 className="panel-title text-accent">FinAle Bencosme AI</h2>
        <span className="panel-title text-dim">copilot</span>
        <button
          type="button"
          data-testid="chat-toggle"
          onClick={onToggle}
          title="Collapse"
          className="ml-auto text-muted hover:text-fg text-lg leading-none"
        >
          ›
        </button>
      </div>

      <div ref={scrollRef} className="flex-1 overflow-y-auto px-3 py-3 space-y-3" data-testid="chat-log">
        {messages.length === 0 && !loading && (
          <div className="text-muted text-xs leading-relaxed">
            <p className="mb-2">Ask about your portfolio, or tell me to trade:</p>
            <ul className="space-y-1 num text-[11px] text-dim">
              <li>› How concentrated is my portfolio?</li>
              <li>› Buy 5 NVDA</li>
              <li>› Add PYPL to my watchlist</li>
            </ul>
          </div>
        )}
        {messages.map((m) => (
          <MessageBubble key={m.id} msg={m} />
        ))}
        {loading && (
          <div data-testid="chat-loading" className="flex items-center gap-1 text-accent" aria-label="Assistant is thinking">
            <span className="typing-dot">●</span>
            <span className="typing-dot">●</span>
            <span className="typing-dot">●</span>
          </div>
        )}
      </div>

      {notice && (
        <p data-testid="chat-notice" role="status" className="mx-3 mb-2 rounded border border-accent/40 bg-accent/10 px-2 py-1.5 text-[11.5px] text-accent">
          {notice}
        </p>
      )}
      {error && (
        <p data-testid="chat-error" role="alert" className="mx-3 mb-2 rounded border border-down/40 bg-down/10 px-2 py-1.5 text-[11.5px] text-down">
          {error}
        </p>
      )}

      <form onSubmit={submit} className="border-t border-line p-2 flex gap-2 shrink-0">
        <input
          data-testid="chat-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Message FinAle Bencosme…"
          aria-label="Chat message"
          className="flex-1 min-w-0 bg-bg border border-line rounded px-2 py-1.5 placeholder:text-dim focus:outline-none focus:border-purple"
        />
        <button
          type="submit"
          data-testid="chat-send"
          disabled={loading || !input.trim()}
          className="px-3 py-1.5 rounded bg-purple hover:bg-purple-hi text-white font-medium disabled:opacity-40"
        >
          Send
        </button>
      </form>
    </aside>
  );
}

function MessageBubble({ msg }: { msg: ChatMessage }) {
  const isUser = msg.role === "user";
  return (
    <div data-testid="chat-message" data-role={msg.role} className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      <span className="panel-title text-[9px] mb-0.5 text-dim">{isUser ? "You" : "FinAle Bencosme"}</span>
      <div
        className={`max-w-[92%] whitespace-pre-wrap break-words rounded px-2.5 py-1.5 text-[12.5px] leading-relaxed ${
          isUser ? "bg-blue/15 border border-blue/30 text-fg" : "bg-panel-2 border border-line text-fg"
        }`}
      >
        {msg.message}
      </div>
      {msg.actions && <ActionChips actions={msg.actions} />}
    </div>
  );
}

export function ActionChips({ actions }: { actions: ChatActions }) {
  const trades = actions.trades ?? [];
  const changes = actions.watchlist_changes ?? [];
  if (trades.length === 0 && changes.length === 0) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {changes.map((c, i) => {
        const ok = c.status === "applied";
        return (
          <Chip key={`w${i}`} ok={ok} status={c.status} title={c.error ? `${c.error.code}: ${c.error.message}` : undefined}>
            {c.action === "add" ? "+" : "−"} WATCH {c.ticker}
            {!ok && c.error ? ` · ${c.error.code}` : ""}
          </Chip>
        );
      })}
      {trades.map((t, i) => {
        const ok = t.status === "executed";
        return (
          <Chip key={`t${i}`} ok={ok} status={t.status} title={t.error ? `${t.error.code}: ${t.error.message}` : undefined}>
            {t.side.toUpperCase()} {formatQty(t.quantity)} {t.ticker}
            {ok && t.price != null ? ` @ ${formatPrice(t.price)}` : ""}
            {!ok && t.error ? ` · ${t.error.code}` : ""}
          </Chip>
        );
      })}
    </div>
  );
}

function Chip({
  ok,
  status,
  title,
  children,
}: {
  ok: boolean;
  status: string;
  title?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      data-testid="chat-action"
      data-status={status}
      title={title}
      className={`num inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-[10.5px] ${
        ok ? "border-up/50 bg-up/10 text-up" : "border-down/50 bg-down/10 text-down"
      }`}
    >
      <span>{ok ? "✓" : "✕"}</span>
      {children}
    </span>
  );
}
