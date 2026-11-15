"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { IconFileText, IconRefresh, IconSparkles, IconWand } from "@tabler/icons-react";
import { Markdown } from "@/components/markdown";
import { PlaceholdersAndVanishInput } from "@/components/ui/placeholders-and-vanish-input";
import { cn } from "@/lib/utils";
import { groupProposal } from "../builder-groups";
import { applyBuilderProposal, builderChat } from "../data-actions";
import type { BuilderMessage, BuilderNode, BuilderProposal } from "../data-types";
import { COLOR_STYLES } from "../node-colors";
import { TypingDots } from "../run-chat-panel";
import { SUBDISCIPLINES } from "../subdisciplines";

const PLACEHOLDERS = [
  "Ej: una tienda online de ropa que vende por Instagram…",
  "Ej: un estudio contable que quiere conseguir clientes…",
  "Ej: el lanzamiento de una app de turnos para peluquerías…",
];
const SUGGESTIONS = [
  "Tengo una cafetería de barrio y quiero atraer más clientes",
  "Voy a lanzar una tienda online y necesito ordenar marketing y temas legales",
  "Quiero un equipo para validar el modelo de negocio de una startup SaaS",
];
const STORAGE_KEY = "crear-con-ia:v1";
const SPRING = { type: "spring", bounce: 0, duration: 0.35 } as const;
// Fallback when a server action itself fails (lib/api is server-only).
const CALL_ERROR = "Ocurrió un error, intentá de nuevo";

// The conversation survives navigating away and back (per tab only).
function loadMessages(): BuilderMessage[] {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    const data: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(data) ? (data as BuilderMessage[]) : [];
  } catch {
    return [];
  }
}
function saveMessages(messages: BuilderMessage[]) {
  try {
    if (messages.length) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {}
}

function AiAvatar({ active }: { active: boolean }) {
  return (
    <span
      className={cn(
        "flex size-7 shrink-0 items-center justify-center rounded-full p-[1.5px]",
        active ? "flow-gradient" : "bg-hairline",
      )}
    >
      <span className="flex size-full items-center justify-center rounded-full bg-accent text-accent-foreground">
        <IconWand size={14} aria-hidden="true" />
      </span>
    </span>
  );
}

const BUTTON =
  "inline-flex h-9 items-center justify-center gap-1.5 rounded-full px-4 text-sm font-medium transition-[background-color,transform,opacity] duration-100 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:pointer-events-none disabled:opacity-50";

function NodeRow({ node, nested }: { node: BuilderNode; nested?: boolean }) {
  const d = SUBDISCIPLINES.find((s) => s.id === node.area);
  const Icon = d?.icon ?? IconSparkles;
  const color = node.color ? COLOR_STYLES[node.color] : null;
  return (
    <div className="flex items-start gap-3">
      <span
        className={cn(
          "flex shrink-0 items-center justify-center rounded-lg",
          nested ? "size-7" : "size-8",
          color ? color.icon : "bg-foreground/5",
        )}
      >
        <Icon size={nested ? 14 : 16} aria-hidden="true" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className="text-sm font-medium">{node.title}</span>
          <span className="text-xs text-muted">{d?.label ?? node.area}</span>
        </div>
        {node.purpose && <p className="text-sm text-muted">{node.purpose}</p>}
        {node.skill && (
          <details className="mt-1 text-xs">
            <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-muted hover:text-foreground">
              <IconFileText size={12} aria-hidden="true" />
              Skill de contexto
            </summary>
            <Markdown className="mt-2 rounded-lg bg-foreground/5 p-3 text-xs text-muted">
              {node.skill}
            </Markdown>
          </details>
        )}
      </div>
    </div>
  );
}

function ProposalCard({
  proposal,
  latest,
  disabled,
  onApply,
}: {
  proposal: BuilderProposal;
  latest: boolean;
  disabled: boolean;
  onApply: (p: BuilderProposal) => Promise<void>;
}) {
  const [confirming, setConfirming] = useState(false);
  const [applying, setApplying] = useState(false);
  const groups = groupProposal(proposal.nodes);

  const apply = async () => {
    setApplying(true);
    await onApply(proposal);
    setApplying(false);
    setConfirming(false);
  };

  return (
    <section
      aria-label={`Propuesta: ${proposal.name}`}
      className={cn(
        "ml-9 overflow-hidden rounded-2xl border bg-card/60",
        latest ? "border-hairline" : "border-hairline opacity-70",
      )}
    >
      <header className="flex flex-col gap-0.5 border-b border-hairline px-4 py-3">
        <p className="text-xs font-medium text-muted">
          {latest ? "Propuesta" : "Propuesta anterior"} · {groups.length}{" "}
          {groups.length === 1 ? "área" : "áreas"} · {proposal.nodes.length}{" "}
          {proposal.nodes.length === 1 ? "nodo" : "nodos"}
        </p>
        <h2 className="font-semibold">{proposal.name}</h2>
        {proposal.summary && <p className="text-sm text-muted">{proposal.summary}</p>}
      </header>
      <ul className="flex flex-col divide-y divide-hairline">
        {groups.map(({ lead, specialists }, i) => (
          <li key={i} className="flex flex-col gap-3 px-4 py-3">
            <NodeRow node={lead} />
            {specialists.length > 0 && (
              <ul
                aria-label={`Especialistas de ${lead.title}`}
                className="ml-4 flex flex-col gap-3 border-l border-hairline pl-4"
              >
                {specialists.map((n, j) => (
                  <li key={j}>
                    <NodeRow node={n} nested />
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-hairline px-4 py-3">
        {confirming ? (
          <>
            <p className="mr-auto text-xs text-muted">
              Reemplaza el orquestador actual del lienzo y sus skills.
            </p>
            <button
              type="button"
              onClick={() => setConfirming(false)}
              disabled={applying}
              className={cn(BUTTON, "border border-hairline hover:bg-foreground/5")}
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={() => void apply()}
              disabled={applying}
              className={cn(BUTTON, "bg-accent text-accent-foreground hover:opacity-90")}
            >
              {applying ? "Aplicando…" : "Sí, reemplazar"}
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={() => setConfirming(true)}
            disabled={disabled}
            className={cn(BUTTON, "bg-accent text-accent-foreground hover:opacity-90")}
          >
            <IconWand size={16} aria-hidden="true" />
            Aplicar al lienzo
          </button>
        )}
      </footer>
    </section>
  );
}

/** "Crear con IA": chat with the builder endpoint and apply its proposals. */
export function BuilderChat() {
  const reduce = useReducedMotion();
  const router = useRouter();
  const [messages, setMessages] = useState<BuilderMessage[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  // sessionStorage only exists in the browser: read it after mount.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time restore from storage
    setMessages(loadMessages());
    setLoaded(true);
  }, []);
  useEffect(() => {
    if (loaded) saveMessages(messages);
  }, [messages, loaded]);
  useEffect(() => {
    if (messages.length || pending) {
      endRef.current?.scrollIntoView({ block: "end", behavior: reduce ? "auto" : "smooth" });
    }
  }, [messages, pending, reduce]);

  const send = async (value: string) => {
    const text = value.trim();
    if (!text || pending) return;
    setError(null);
    const next: BuilderMessage[] = [...messages, { role: "user", content: text }];
    setMessages(next);
    setPending(true);
    const res = await builderChat(next).catch(() => ({ ok: false as const, error: CALL_ERROR }));
    setPending(false);
    if (!res.ok) {
      setError(res.error);
      return;
    }
    setMessages((ms) => [
      ...ms,
      { role: "assistant", content: res.data.reply, proposal: res.data.proposal },
    ]);
  };

  const apply = async (proposal: BuilderProposal) => {
    setError(null);
    const res = await applyBuilderProposal(proposal).catch(() => ({
      ok: false as const,
      error: CALL_ERROR,
    }));
    if (!res.ok) {
      setError(`No se pudo aplicar la propuesta: ${res.error}`);
      return;
    }
    if (res.data.failedSkills > 0) {
      setError(
        `El orquestador se creó, pero no se pudieron cargar ${res.data.failedSkills} skills.`,
      );
    }
    router.push("/dashboard");
  };

  const reset = () => {
    setMessages([]);
    setError(null);
  };

  const lastProposal = messages.findLastIndex((m) => m.proposal);

  return (
    <div className="flex flex-col gap-4 pb-24 md:pb-0">
      {loaded && messages.length === 0 && !pending ? (
        <div className="flex flex-col gap-3 rounded-2xl bg-card p-5 shadow-sm ring-1 ring-hairline">
          <div className="flex items-center gap-2.5">
            <AiAvatar active={false} />
            <p className="text-sm">
              ¿Para qué querés el orquestador? Contame del negocio o proyecto y qué tareas le vas
              a pedir.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 pl-9">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => void send(s)}
                className="rounded-full border border-hairline px-3 py-1.5 text-left text-xs transition-[background-color,transform] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                {s}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div role="log" aria-live="polite" aria-label="Conversación" className="flex flex-col gap-3">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={reset}
              disabled={pending}
              className="inline-flex h-8 items-center gap-1 rounded-full border border-hairline px-3 text-xs font-medium transition-[background-color,transform] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
            >
              <IconRefresh size={14} aria-hidden="true" />
              Empezar de nuevo
            </button>
          </div>
          <AnimatePresence initial={false}>
            {messages.map((m, i) => (
              <motion.div
                key={i}
                initial={reduce ? { opacity: 0 } : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={reduce ? { duration: 0.15 } : SPRING}
                className="flex flex-col gap-3"
              >
                {m.role === "user" ? (
                  <div className="flex justify-end">
                    <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent px-3.5 py-2 text-sm text-accent-foreground">
                      <span className="sr-only">Vos: </span>
                      {m.content}
                    </p>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start gap-2.5">
                      <AiAvatar active={false} />
                      <div className="min-w-0 flex-1 pt-1 text-sm">
                        <span className="sr-only">IA: </span>
                        <Markdown>{m.content}</Markdown>
                      </div>
                    </div>
                    {m.proposal && (
                      <ProposalCard
                        proposal={m.proposal}
                        latest={i === lastProposal}
                        disabled={pending}
                        onApply={apply}
                      />
                    )}
                  </>
                )}
              </motion.div>
            ))}
            {pending && (
              <motion.div
                key="pending"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="flex items-center gap-2.5"
              >
                <AiAvatar active />
                <span className="text-sm text-muted">Pensando</span>
                <TypingDots />
              </motion.div>
            )}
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
          disabled={pending}
          ariaLabel="Contale a la IA para qué querés el orquestador"
        />
      </div>
      <div ref={endRef} aria-hidden="true" />
    </div>
  );
}
