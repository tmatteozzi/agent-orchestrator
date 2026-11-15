"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import Link from "next/link";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  IconArrowUpRight,
  IconCheck,
  IconSparkles,
  IconX,
  type Icon,
} from "@tabler/icons-react";
import { Markdown } from "@/components/markdown";
import { cn } from "@/lib/utils";
import type { ChatMessage } from "./data-types";
import { SUBDISCIPLINES } from "./subdisciplines";

// mock: conversation shown while the orchestrator "runs" the flow. Entries are
// appended by the canvas timeline so the chat stays in sync with the nodes.
export type RunChatEntry =
  | { id: string; kind: "user"; text: string }
  | { id: string; kind: "orchestrator"; text: string; pending?: boolean }
  | {
      id: string;
      kind: "discipline";
      label: string;
      icon: Icon;
      status: "working" | "done";
      result: string;
    };

/** RunChatEntry without its id (Omit distributed over the union). */
export type NewRunChatEntry = RunChatEntry extends infer T
  ? T extends RunChatEntry
    ? Omit<T, "id">
    : never
  : never;

/** Maps persisted chat messages to display entries (all final, "done"). */
export function messagesToEntries(messages: ChatMessage[]): RunChatEntry[] {
  return messages.map((m, i): RunChatEntry => {
    const id = `m${i + 1}`;
    if (m.role === "user") return { id, kind: "user", text: m.content };
    if (m.role === "orchestrator") return { id, kind: "orchestrator", text: m.content };
    return {
      id,
      kind: "discipline",
      label: m.label ?? "",
      icon: SUBDISCIPLINES.find((s) => s.id === m.area)?.icon ?? IconSparkles,
      status: "done",
      result: m.content,
    };
  });
}

const SPRING = { type: "spring", bounce: 0, duration: 0.35 } as const;

/** Width of the desktop panel (px); the canvas reserves this space. */
export const RUN_CHAT_WIDTH = 380;

const WIDE_QUERY = "(min-width: 640px)";

function subscribeWide(cb: () => void) {
  const mq = window.matchMedia(WIDE_QUERY);
  mq.addEventListener("change", cb);
  return () => mq.removeEventListener("change", cb);
}

export function useIsWide() {
  return useSyncExternalStore(
    subscribeWide,
    () => window.matchMedia(WIDE_QUERY).matches,
    () => true,
  );
}

export function TypingDots() {
  const reduce = useReducedMotion();
  return (
    <span className="inline-flex items-center gap-1" aria-hidden="true">
      {["var(--flow-1)", "var(--flow-2)", "var(--flow-3)"].map((c, i) => (
        <motion.span
          key={c}
          className="size-1.5 rounded-full"
          style={{ backgroundColor: c }}
          animate={
            reduce ? undefined : { opacity: [0.35, 1, 0.35], y: [0, -2, 0] }
          }
          transition={
            reduce
              ? undefined
              : {
                  duration: 1,
                  repeat: Infinity,
                  delay: i * 0.15,
                  ease: "easeInOut",
                }
          }
        />
      ))}
    </span>
  );
}

function OrchestratorAvatar({ active }: { active: boolean }) {
  return (
    <span
      className={cn(
        "flex size-7 shrink-0 items-center justify-center rounded-full p-[1.5px]",
        active ? "flow-gradient" : "bg-hairline",
      )}
    >
      <span className="flex size-full items-center justify-center rounded-full bg-accent text-accent-foreground">
        <IconSparkles size={14} aria-hidden="true" />
      </span>
    </span>
  );
}

export function RunChatEntryView({ entry, running }: { entry: RunChatEntry; running: boolean }) {
  if (entry.kind === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl rounded-br-md bg-accent px-3.5 py-2 text-sm text-accent-foreground">
          <span className="sr-only">Vos: </span>
          {entry.text}
        </p>
      </div>
    );
  }
  if (entry.kind === "orchestrator") {
    return (
      <div className="flex items-start gap-2.5">
        <OrchestratorAvatar active={running} />
        <div className="min-w-0 flex-1 pt-1 text-sm">
          <span className="sr-only">Orquestador: </span>
          {entry.pending ? (
            <p>
              {entry.text}
              <span className="ml-2 inline-flex align-middle">
                <TypingDots />
              </span>
            </p>
          ) : (
            <Markdown>{entry.text}</Markdown>
          )}
        </div>
      </div>
    );
  }
  const I = entry.icon;
  const done = entry.status === "done";
  return (
    <div className="ml-9 rounded-xl border border-hairline bg-card/60 p-3">
      <div className="flex items-center gap-2">
        <span className="flex size-6 items-center justify-center rounded-md bg-foreground/5">
          <I size={14} aria-hidden="true" />
        </span>
        <span className="flex-1 truncate text-sm font-medium">
          {entry.label}
        </span>
        {done ? (
          <span className="flex items-center gap-1 text-xs text-muted">
            <IconCheck size={12} aria-hidden="true" />
            Listo
          </span>
        ) : (
          <span className="text-xs text-muted">Trabajando…</span>
        )}
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={entry.status}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="mt-2 text-sm text-muted"
        >
          {done ? <Markdown>{entry.result}</Markdown> : <TypingDots />}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

const GO_TO_CHAT_CLASS =
  "inline-flex h-8 shrink-0 items-center gap-1 rounded-full border border-hairline px-3 text-xs font-medium transition-[background-color,transform,opacity] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:pointer-events-none disabled:opacity-50";

export function RunChatPanel({
  open,
  title,
  entries,
  running,
  chatHref,
  onClose,
}: {
  open: boolean;
  title: string;
  entries: RunChatEntry[];
  running: boolean;
  /** Page of the persisted chat; null while it is still being created. */
  chatHref: string | null;
  onClose: () => void;
}) {
  const reduce = useReducedMotion();
  const wide = useIsWide();
  const logRef = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  // Escape closes (focus is never moved into the panel on open).
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  // Follow new messages unless the user scrolled up to read. Instant jump (the
  // entries themselves animate in) so scroll events never misread intent.
  useEffect(() => {
    const el = logRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [entries]);

  const hidden = reduce
    ? { opacity: 0 }
    : wide
      ? { opacity: 1, x: "calc(100% + 16px)" }
      : { opacity: 1, y: "calc(100% + 120px)" };

  return (
    <AnimatePresence>
      {open && (
        <motion.section
          aria-label="Chat de la ejecución"
          initial={hidden}
          animate={{ opacity: 1, x: 0, y: 0 }}
          exit={hidden}
          transition={reduce ? { duration: 0.15 } : SPRING}
          style={wide ? { width: RUN_CHAT_WIDTH } : undefined}
          className={cn(
            "material-thick absolute z-30 flex flex-col overflow-hidden rounded-2xl border border-hairline shadow-xl",
            // Mobile: sheet above the input (input + hint pill stay visible).
            "inset-x-3 bottom-[104px] top-16",
            // Desktop: floating column under the "Agregar" row.
            "sm:inset-x-auto sm:right-4 sm:bottom-4 sm:top-16",
          )}
        >
          {/* Gradient accent: hairline + soft glow along the top edge. */}
          <span
            aria-hidden="true"
            className="flow-gradient absolute inset-x-0 top-0 h-px"
          />
          <span
            aria-hidden="true"
            className="flow-gradient pointer-events-none absolute inset-x-6 -top-6 h-10 opacity-20 blur-2xl"
          />

          <header className="flex items-start gap-2 border-b border-hairline p-3 pl-4">
            <div className="min-w-0 flex-1">
              <p className="flow-gradient-text text-xs font-semibold">
                Ejecución del flujo
              </p>
              <h2 className="truncate text-sm font-semibold" title={title}>
                {title}
              </h2>
            </div>
            {chatHref ? (
              <Link href={chatHref} className={GO_TO_CHAT_CLASS}>
                Ir al chat
                <IconArrowUpRight size={14} aria-hidden="true" />
              </Link>
            ) : (
              <button
                type="button"
                disabled
                title="Guardando el chat…"
                className={GO_TO_CHAT_CLASS}
              >
                Ir al chat
                <IconArrowUpRight size={14} aria-hidden="true" />
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Cerrar chat"
              className="flex size-8 shrink-0 items-center justify-center rounded-full text-muted transition-[background-color,transform] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <IconX size={16} aria-hidden="true" />
            </button>
          </header>

          <div
            ref={logRef}
            role="log"
            aria-live="polite"
            aria-label="Mensajes"
            onScroll={(e) => {
              const el = e.currentTarget;
              stick.current =
                el.scrollHeight - el.scrollTop - el.clientHeight < 48;
            }}
            className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4"
          >
            <AnimatePresence initial={false}>
              {entries.map((entry) => (
                <motion.div
                  key={entry.id}
                  layout={reduce ? false : "position"}
                  initial={reduce ? { opacity: 0 } : { opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={reduce ? { duration: 0.15 } : SPRING}
                >
                  <RunChatEntryView entry={entry} running={running} />
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        </motion.section>
      )}
    </AnimatePresence>
  );
}
