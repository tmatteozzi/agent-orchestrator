"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { appendChatMessage, createChat, listChats } from "./data-actions";
import type { ChatMessage, ChatSummary } from "./data-types";

export type Chat = ChatSummary & { time: string };

export type ChatHandle = {
  /** Queues a message; persisted in order after the chat is created. */
  append: (message: ChatMessage) => void;
  /** Resolves with the persisted chat id (null if creation failed). */
  ready: Promise<string | null>;
};

/**
 * Appends messages to an existing chat strictly in order (same promise chain
 * as a ChatHandle). Failures are reported but don't stop later messages.
 */
export function createChatQueue(
  chatId: string,
  onError: (error: string) => void,
): Pick<ChatHandle, "append"> {
  let chain: Promise<void> = Promise.resolve();
  return {
    append(message) {
      chain = chain.then(async () => {
        const res = await appendChatMessage(chatId, message).catch(() => ({
          ok: false as const,
          error: "No se pudo guardar el mensaje",
        }));
        if (!res.ok) onError(res.error);
      });
    },
  };
}

type ChatsContextValue = {
  chats: Chat[];
  error: string | null;
  startChat: (title: string, firstMessage: ChatMessage) => ChatHandle;
};

const TEMP_PREFIX = "tmp-";
export const isTempChatId = (id: string) => id.startsWith(TEMP_PREFIX);

/** Relative label for the sidebar ("Ahora", "Hace 5 min", "Ayer", ...). */
function formatChatTime(createdAt: string, now: number): string {
  const d = new Date(createdAt);
  const diff = now - d.getTime();
  if (Number.isNaN(diff) || diff < 60_000) return "Ahora";
  if (diff < 3_600_000) return `Hace ${Math.floor(diff / 60_000)} min`;
  const day = (t: Date) => new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime();
  const days = Math.round((day(new Date(now)) - day(d)) / 86_400_000);
  if (days <= 0) return "Hoy";
  if (days === 1) return "Ayer";
  if (days < 7) return `Hace ${days} días`;
  return d.toLocaleDateString("es", { day: "numeric", month: "short" });
}

const ChatsContext = createContext<ChatsContextValue | null>(null);

let counter = 0;

export function ChatsProvider({ children }: { children: React.ReactNode }) {
  const [list, setList] = useState<ChatSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  // null until mounted so the first client render matches the server one.
  const [now, setNow] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    void listChats().then((res) => {
      if (cancelled) return;
      setNow(Date.now());
      if (!res.ok) return setError(res.error);
      // Keep chats started before the load finished (temp or already saved).
      setList((cur) => [...cur, ...res.data.filter((c) => !cur.some((x) => x.id === c.id))]);
    });
    const id = setInterval(() => setNow(Date.now()), 60_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  const startChat = useCallback((title: string, firstMessage: ChatMessage): ChatHandle => {
    const clean = (title.trim().replace(/\s+/g, " ") || "Chat").slice(0, 500);
    counter += 1;
    const tempId = `${TEMP_PREFIX}${counter}`;
    setList((cs) => [{ id: tempId, title: clean, createdAt: new Date().toISOString() }, ...cs]);
    setNow(Date.now());

    // Create first, then every appended message, strictly in order.
    let realId: string | null = null;
    const ready = createChat(clean, [firstMessage])
      .catch(() => ({ ok: false as const, error: "No se pudo guardar el chat" }))
      .then((res) => {
        if (!res.ok) {
          setError(res.error);
          return null;
        }
        realId = res.data.id;
        setList((cs) => cs.map((c) => (c.id === tempId ? { ...c, id: res.data.id } : c)));
        return realId;
      });
    let chain: Promise<void> = ready.then(() => undefined);
    return {
      ready,
      append(message) {
        chain = chain.then(async () => {
          if (!realId) return;
          const res = await appendChatMessage(realId, message);
          if (!res.ok) setError(res.error);
        });
      },
    };
  }, []);

  const chats = useMemo<Chat[]>(
    () => list.map((c) => ({ ...c, time: now === null ? "" : formatChatTime(c.createdAt, now) })),
    [list, now],
  );
  const value = useMemo(
    () => ({ chats, error, startChat }),
    [chats, error, startChat],
  );
  return <ChatsContext.Provider value={value}>{children}</ChatsContext.Provider>;
}

export function useChats() {
  const ctx = useContext(ChatsContext);
  if (!ctx) throw new Error("useChats must be used within ChatsProvider");
  return ctx;
}
