"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { PlaceholdersAndVanishInput } from "@/components/ui/placeholders-and-vanish-input";
import { createChatQueue } from "../../chats-context";
import { getOrchestrator } from "../../data-actions";
import type { ChatMessage } from "../../data-types";
import { runGraphFromData, useMockRun } from "../../mock-run";
import { messagesToEntries, RunChatEntryView } from "../../run-chat-panel";

// mock: rotating placeholders for the follow-up input
const PLACEHOLDERS = [
  "Seguí la conversación con el orquestador…",
  "Pedile que profundice en algún resultado…",
  "Sumá un nuevo pedido al flujo…",
];

const SPRING = { type: "spring", bounce: 0, duration: 0.35 } as const;
// Fallback when a server action itself fails (lib/api is server-only).
const CALL_ERROR = "Ocurrió un error, intentá de nuevo";

/**
 * Saved conversation + input to continue it: each message is persisted to
 * this chat and triggers the same mock orchestrator run as the playground,
 * against the user's current (saved) graph.
 */
export function ChatTranscript({
  chatId,
  messages,
}: {
  chatId: string;
  messages: ChatMessage[];
}) {
  const reduce = useReducedMotion();
  const initial = useMemo(() => messagesToEntries(messages), [messages]);
  const { entries, running, pushEntry, run } = useMockRun(initial);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const queue = useMemo(() => createChatQueue(chatId, setError), [chatId]);
  const endRef = useRef<HTMLDivElement>(null);
  const firstScroll = useRef(true);

  // Keep the newest message in view (instant on load, smooth afterwards).
  useEffect(() => {
    const smooth = !firstScroll.current && !reduce;
    firstScroll.current = false;
    endRef.current?.scrollIntoView({
      block: "end",
      behavior: smooth ? "smooth" : "auto",
    });
  }, [entries, reduce]);

  const busy = running || loading;

  const send = async (value: string) => {
    if (busy) return;
    setError(null);
    pushEntry({ kind: "user", text: value });
    queue.append({ role: "user", content: value });
    setLoading(true);
    const res = await getOrchestrator().catch(() => ({
      ok: false as const,
      error: CALL_ERROR,
    }));
    setLoading(false);
    if (!res.ok) {
      setError(`No se pudo cargar el flujo: ${res.error}`);
      return;
    }
    void run(runGraphFromData(res.data), {
      sink: queue,
      message: value,
      chatId,
      onError: setError,
    });
  };

  return (
    <div className="flex flex-col gap-4 pb-24 md:pb-0">
      {entries.length === 0 ? (
        <p className="text-sm text-muted">Este chat no tiene mensajes.</p>
      ) : (
        <div
          role="log"
          aria-live="polite"
          aria-label="Mensajes"
          className="flex flex-col gap-3"
        >
          <AnimatePresence initial={false}>
            {entries.map((entry) => (
              <motion.div
                key={entry.id}
                initial={reduce ? { opacity: 0 } : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={reduce ? { duration: 0.15 } : SPRING}
              >
                <RunChatEntryView entry={entry} running={running} />
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      )}

      {/* Mobile: fixed to the viewport bottom; desktop: sticky in the scroller. */}
      <div className="fixed inset-x-0 bottom-0 z-20 flex flex-col gap-2 bg-gradient-to-t from-background via-background/90 to-transparent px-4 pt-6 pb-[max(1rem,env(safe-area-inset-bottom))] md:sticky md:inset-x-auto md:-mx-1 md:px-1">
        {error && (
          <p
            role="alert"
            className="material-thin mx-auto rounded-full px-3 py-1 text-xs text-red-600 dark:text-red-400"
          >
            {error}
          </p>
        )}
        <PlaceholdersAndVanishInput
          placeholders={PLACEHOLDERS}
          onSubmit={(value) => void send(value)}
          disabled={busy}
          ariaLabel="Seguí la conversación con el orquestador"
        />
      </div>
      <div ref={endRef} aria-hidden="true" />
    </div>
  );
}
