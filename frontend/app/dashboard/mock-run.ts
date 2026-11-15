"use client";

// Shared orchestrator run. Used by the playground canvas and by the chat page
// to continue a conversation. It consumes the NDJSON event stream from
// /api/orchestrator/run, owns the timeline of chat entries and persists each
// entry once it is final; visual side effects (node highlighting, stopwatch,
// hints) are left to optional callbacks.

import { useCallback, useEffect, useRef, useState } from "react";
import type { ChatMessage, OrchestratorData } from "./data-types";
import type { NewRunChatEntry, RunChatEntry } from "./run-chat-panel";
import { SUBDISCIPLINES } from "./subdisciplines";

export const ORCHESTRATOR_ID = "orchestrator";

/** "a", "a y b", "a, b y c" */
function joinEs(items: string[]) {
  return items.length <= 1
    ? (items[0] ?? "")
    : `${items.slice(0, -1).join(", ")} y ${items[items.length - 1]}`;
}

/** 00:07.3 */
export function formatElapsed(ms: number) {
  const tenths = Math.floor(ms / 100);
  const m = Math.floor(tenths / 600);
  const sec = Math.floor((tenths % 600) / 10);
  return `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}.${tenths % 10}`;
}

/** Minimal graph the run needs: subdiscipline nodes + all edges. */
export type RunGraph = {
  /** Subdiscipline nodes only (the orchestrator is `ORCHESTRATOR_ID`). */
  nodes: { id: string; area: string; title: string }[];
  edges: { id: string; source: string; target: string }[];
};

/** Saved graph -> RunGraph, with the same validation as the canvas loader. */
export function runGraphFromData(data: OrchestratorData): RunGraph {
  const nodes = data.nodes
    .filter(
      (n) =>
        n.type === "subdiscipline" &&
        typeof n.title === "string" &&
        SUBDISCIPLINES.some((s) => s.id === n.area),
    )
    .map((n) => ({ id: n.id, area: n.area as string, title: n.title as string }));
  const ids = new Set([ORCHESTRATOR_ID, ...nodes.map((n) => n.id)]);
  const edges = data.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  return { nodes, edges };
}

/**
 * Reachable subdisciplines (BFS) and, for any of them, the edge ids from the
 * orchestrator down to it. The backend's orchestrator decides who works.
 */
function planRun(graph: RunGraph) {
  // BFS from the orchestrator. Edges are traversed in both directions so the
  // flow always fans out from it, whichever handle the user dragged from.
  const areaOf = new Map(graph.nodes.map((n) => [n.id, n]));
  const parent = new Map<string, { from: string; edgeId: string }>();
  const order: string[] = [];
  const seen = new Set([ORCHESTRATOR_ID]);
  const queue = [ORCHESTRATOR_ID];
  while (queue.length) {
    const cur = queue.shift()!;
    for (const e of graph.edges) {
      const next =
        e.source === cur ? e.target : e.target === cur ? e.source : null;
      if (!next || seen.has(next)) continue;
      seen.add(next);
      queue.push(next);
      parent.set(next, { from: cur, edgeId: e.id });
      if (areaOf.has(next)) order.push(next);
    }
  }
  if (order.length === 0) return null;

  // Edges from the orchestrator down to a node (through any unpicked
  // intermediates, which stay idle).
  const pathTo = (id: string) => {
    const path: string[] = [];
    for (let n = id; n !== ORCHESTRATOR_ID; ) {
      const p = parent.get(n);
      if (!p) break;
      path.unshift(p.edgeId);
      n = p.from;
    }
    return path;
  };
  return { pathTo };
}

/** Where finished entries are persisted (e.g. a ChatHandle). */
export type ChatSink = { append: (message: ChatMessage) => void };

export type OrchestratorRunStatus = "thinking" | "coordinating" | "done";

export type RunOptions = {
  /** Receives every final entry, in order (null: don't persist). */
  sink: ChatSink | null;
  /** Nothing reachable from the orchestrator. */
  onEmpty?: () => void;
  /** The run starts (the orchestrator is deciding who works). */
  onStart?: () => void;
  /** The orchestrator picked these subdiscipline node ids. */
  onPlan?: (picked: ReadonlySet<string>) => void;
  onOrchestrator?: (status: OrchestratorRunStatus) => void;
  /** A node starts / finishes; `path` = edge ids from the orchestrator. */
  onNodeStatus?: (id: string, status: "working" | "done", path: string[]) => void;
  /** Total run time (ms), right before the closing message. */
  onFinish?: (ms: number) => void;
  /** The user's message (the backend runs the saved graph with it). */
  message: string;
  /** Existing chat to continue (omit for a new one). */
  chatId?: string | null;
  /** The run failed; the timeline is stopped and `running` is reset. */
  onError?: (message: string) => void;
};

type RunEvent =
  | {
      type: "plan";
      /** In execution order; `task` = what the orchestrator assigned to the node. */
      nodes: { id: string; area: string; title: string; task?: string | null }[];
      /** Why the orchestrator split the work this way. */
      reason?: string | null;
      /** Organization context sections the nodes received. */
      context?: string[];
    }
  | { type: "context"; updated: { key: string; title: string }[] }
  | { type: "node_start"; node_id: string }
  | { type: "node_delta"; node_id: string; text: string }
  | { type: "node_done"; node_id: string; text: string }
  | { type: "summary"; text: string }
  | { type: "error"; message: string };

const GENERIC_ERROR = "Ocurrió un error, intentá de nuevo";

/** User entries are persisted by the caller (they start / continue a chat). */
function toMessage(entry: RunChatEntry, area?: string): ChatMessage | null {
  if (entry.kind === "orchestrator" && !entry.pending) {
    return { role: "orchestrator", content: entry.text };
  }
  if (entry.kind === "discipline" && entry.status === "done") {
    return {
      role: "discipline",
      content: entry.result,
      label: entry.label,
      area: area ?? null,
      status: "done",
    };
  }
  return null;
}

/**
 * Orchestrator run: chat entries driven by the backend event stream. `initial` seeds
 * the entries (e.g. a saved conversation); new ids continue after them.
 */
export function useMockRun(initial: RunChatEntry[] = []) {
  const [entries, setEntries] = useState<RunChatEntry[]>(initial);
  const [running, setRunning] = useState(false);
  const seq = useRef(initial.length);
  const meta = useRef(new Map<string, { entry: RunChatEntry; area?: string }>());
  const sink = useRef<ChatSink | null>(null);
  const abort = useRef<AbortController | null>(null);

  const cancel = useCallback(() => {
    abort.current?.abort();
    abort.current = null;
  }, []);
  useEffect(() => cancel, [cancel]);

  const persist = useCallback((entry: RunChatEntry, area?: string) => {
    const message = sink.current && toMessage(entry, area);
    if (message) sink.current!.append(message);
  }, []);

  const pushEntry = useCallback(
    (entry: NewRunChatEntry, area?: string) => {
      seq.current += 1;
      const id = `m${seq.current}`;
      const full = { ...entry, id } as RunChatEntry;
      meta.current.set(id, { entry: full, area });
      setEntries((es) => [...es, full]);
      persist(full, area); // no-op while still pending / working
      return id;
    },
    [persist],
  );

  const patchEntry = useCallback(
    (id: string, patch: Partial<RunChatEntry>) => {
      const m = meta.current.get(id);
      if (m) {
        const next = { ...m.entry, ...patch } as RunChatEntry;
        meta.current.set(id, { ...m, entry: next });
        if (!toMessage(m.entry, m.area)) persist(next, m.area);
      }
      setEntries((es) =>
        es.map((e) => (e.id === id ? ({ ...e, ...patch } as RunChatEntry) : e)),
      );
    },
    [persist],
  );

  /** Aborts any run in flight and starts a fresh, empty conversation. */
  const reset = useCallback(() => {
    cancel();
    meta.current.clear();
    seq.current = 0;
    sink.current = null;
    setEntries([]);
    setRunning(false);
  }, [cancel]);

  /** Runs `graph` through the backend and streams the result (callers check `running`). */
  const run = useCallback(
    async (graph: RunGraph, opts: RunOptions) => {
      cancel();
      sink.current = opts.sink;
      const plan = planRun(graph);
      if (!plan) {
        opts.onEmpty?.();
        pushEntry({
          kind: "orchestrator",
          text: "No hay subdisciplinas conectadas al orquestador. Conectalas y volvé a intentarlo.",
        });
        return;
      }
      const { pathTo } = plan;
      const controller = new AbortController();
      const { signal } = controller;
      abort.current = controller;

      const start = performance.now();
      opts.onStart?.();
      setRunning(true);
      opts.onOrchestrator?.("thinking");
      const thinkingId = pushEntry({
        kind: "orchestrator",
        text: "Analizando tu pedido…",
        pending: true,
      });

      const planned = new Map<string, { area: string; title: string }>();
      const entryIds = new Map<string, string>();
      let thinking = true;
      let finished = false;
      // No node was needed: the orchestrator answers itself in the summary.
      let direct = false;

      const fail = (message: string) => {
        setRunning(false);
        opts.onOrchestrator?.("done");
        if (thinking) patchEntry(thinkingId, { pending: false });
        opts.onError?.(message);
      };

      const handle = (ev: RunEvent) => {
        switch (ev.type) {
          case "plan": {
            ev.nodes.forEach((n) => planned.set(n.id, n));
            thinking = false;
            opts.onOrchestrator?.("coordinating");
            patchEntry(thinkingId, { pending: false });
            direct = ev.nodes.length === 0;
            if (direct) break;
            opts.onPlan?.(new Set(ev.nodes.map((n) => n.id)));
            const context = ev.context ?? [];
            const blocks = [
              `Voy a coordinar con ${joinEs(ev.nodes.map((n) => n.title))}.` +
                (ev.reason ? ` ${ev.reason}` : ""),
            ];
            const assigned = ev.nodes.filter((n) => n.task);
            if (assigned.length) {
              blocks.push(
                assigned.map((n, i) => `${i + 1}. **${n.title}**: ${n.task}`).join("\n"),
              );
            }
            if (context.length) {
              blocks.push(`Les paso el contexto de la organización: ${joinEs(context)}.`);
            }
            // Markdown: the task list needs its own block.
            pushEntry({ kind: "orchestrator", text: blocks.join("\n\n") });
            break;
          }
          case "context": {
            if (!ev.updated.length) break;
            pushEntry({
              kind: "orchestrator",
              text: `Guardé lo nuevo en el contexto de la organización (${joinEs(
                ev.updated.map((u) => u.title),
              )}). Lo van a usar las próximas tareas.`,
            });
            break;
          }
          case "node_start": {
            const node = planned.get(ev.node_id);
            const d = SUBDISCIPLINES.find((x) => x.id === node?.area);
            if (!node || !d) break;
            opts.onNodeStatus?.(ev.node_id, "working", pathTo(ev.node_id));
            entryIds.set(
              ev.node_id,
              pushEntry(
                {
                  kind: "discipline",
                  label:
                    node.title === d.label && d.short
                      ? `${d.label} · ${d.short}`
                      : node.title,
                  icon: d.icon,
                  status: "working",
                  result: "",
                },
                node.area,
              ),
            );
            break;
          }
          case "node_delta": {
            const id = entryIds.get(ev.node_id);
            const m = id && meta.current.get(id);
            // Only status "done" entries are persisted, so deltas stay local.
            if (id && m && m.entry.kind === "discipline") {
              patchEntry(id, { result: m.entry.result + ev.text });
            }
            break;
          }
          case "node_done": {
            const id = entryIds.get(ev.node_id);
            if (!id) break;
            opts.onNodeStatus?.(ev.node_id, "done", pathTo(ev.node_id));
            const d = SUBDISCIPLINES.find((x) => x.id === planned.get(ev.node_id)?.area);
            patchEntry(id, { status: "done", result: ev.text || d?.description || "" });
            break;
          }
          case "summary": {
            finished = true;
            const ms = performance.now() - start;
            opts.onFinish?.(ms);
            opts.onOrchestrator?.("done");
            setRunning(false);
            pushEntry({
              kind: "orchestrator",
              // Blank line: the summary is Markdown and may open with a list or heading.
              text: direct
                ? ev.text
                : `Listo. Resumen del flujo en ${formatElapsed(ms)}:\n\n${ev.text}`,
            });
            break;
          }
          case "error":
            finished = true;
            fail(ev.message || GENERIC_ERROR);
            break;
        }
      };

      try {
        const res = await fetch("/api/orchestrator/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: opts.message,
            chat_id: opts.chatId ?? undefined,
          }),
          signal,
        });
        if (!res.ok || !res.body) {
          const body = await res.json().catch(() => null);
          finished = true;
          fail(typeof body?.detail === "string" ? body.detail : GENERIC_ERROR);
          return;
        }
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        for (;;) {
          const { done, value } = await reader.read();
          buf += decoder.decode(value, { stream: !done });
          const lines = buf.split("\n");
          buf = done ? "" : lines.pop()!;
          for (const line of lines) {
            if (signal.aborted) return;
            if (line.trim()) handle(JSON.parse(line) as RunEvent);
          }
          if (done) break;
        }
        if (!finished && !signal.aborted) fail(GENERIC_ERROR);
      } catch {
        if (!finished && !signal.aborted) fail(GENERIC_ERROR);
      } finally {
        if (abort.current === controller) abort.current = null;
      }
    },
    [cancel, pushEntry, patchEntry],
  );

  return { entries, running, pushEntry, reset, run };
}
