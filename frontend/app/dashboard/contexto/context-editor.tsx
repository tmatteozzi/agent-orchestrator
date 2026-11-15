"use client";

import { useState } from "react";
import Link from "next/link";
import {
  IconBuildingStore,
  IconPencil,
  IconSparkles,
  IconTrash,
  type Icon,
} from "@tabler/icons-react";
import { Markdown } from "@/components/markdown";
import { cn } from "@/lib/utils";
import { deleteOrgContext, saveOrgContext } from "../data-actions";
import type { OrgContextEntry } from "../data-types";
import { SUBDISCIPLINES } from "../subdisciplines";

// Same sections (and order) as the backend's app/ai/context.py SECTIONS.
const SECTIONS: { key: string; title: string; hint: string; icon: Icon }[] = [
  {
    key: "org",
    title: "Perfil de la organización",
    hint: "Qué hacen, rubro, público, ubicación, etapa y objetivos. Se completa con lo que contás en tus pedidos.",
    icon: IconBuildingStore,
  },
  ...SUBDISCIPLINES.map((d) => ({
    key: d.id,
    title: d.label,
    hint: `Se completa cuando un nodo de ${d.label} resuelve una tarea.`,
    icon: d.icon,
  })),
];

const MAX_CHARS = 6000;
// Fallback when a server action itself fails (lib/api is server-only).
const CALL_ERROR = "Ocurrió un error, intentá de nuevo";

const BUTTON =
  "inline-flex h-8 items-center justify-center gap-1.5 rounded-full px-3 text-xs font-medium transition-[background-color,transform,opacity] duration-100 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:pointer-events-none disabled:opacity-50";

const dateFormat = new Intl.DateTimeFormat("es-AR", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

function Meta({ entry }: { entry: OrgContextEntry }) {
  const when = dateFormat.format(new Date(entry.updatedAt));
  if (entry.source === "manual") return <>Editado por vos · {when}</>;
  return (
    <>
      <IconSparkles size={12} aria-hidden="true" className="inline align-[-1px]" /> Actualizado
      por el orquestador · {when}
      {entry.chatId && (
        <>
          {" · "}
          <Link
            href={`/dashboard/chats/${entry.chatId}`}
            className="underline underline-offset-2 hover:text-foreground"
          >
            ver chat
          </Link>
        </>
      )}
    </>
  );
}

function Section({
  section,
  entry,
  onChange,
}: {
  section: (typeof SECTIONS)[number];
  entry: OrgContextEntry | undefined;
  onChange: (key: string, entry: OrgContextEntry | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const Icon = section.icon;
  const inputId = `context-${section.key}`;

  const edit = () => {
    setDraft(entry?.content ?? "");
    setError(null);
    setEditing(true);
  };

  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch {
      setError(CALL_ERROR);
    } finally {
      setBusy(false);
    }
  };

  const save = () =>
    act(async () => {
      const content = draft.trim();
      if (!content) {
        if (entry) await remove();
        else setEditing(false);
        return;
      }
      const r = await saveOrgContext(section.key, content);
      if (!r.ok) return setError(r.error);
      onChange(section.key, r.data);
      setEditing(false);
    });

  const remove = async () => {
    const r = await deleteOrgContext(section.key);
    if (!r.ok) return setError(r.error);
    onChange(section.key, null);
    setEditing(false);
  };

  return (
    <section
      aria-labelledby={`${inputId}-title`}
      className="flex flex-col gap-3 rounded-2xl bg-card p-5 shadow-sm ring-1 ring-hairline"
    >
      <header className="flex items-start gap-3">
        <span
          className={cn(
            "flex size-8 shrink-0 items-center justify-center rounded-lg",
            entry ? "bg-accent text-accent-foreground" : "bg-foreground/5 text-muted",
          )}
        >
          <Icon size={16} aria-hidden="true" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <h2 id={`${inputId}-title`} className="font-semibold">
            {section.title}
          </h2>
          {/* The date is formatted in the viewer's time zone (may differ from SSR). */}
          <p className="text-xs text-muted" suppressHydrationWarning>
            {entry ? <Meta entry={entry} /> : section.hint}
          </p>
        </div>
        {!editing && (
          <div className="flex shrink-0 gap-1">
            <button
              type="button"
              onClick={edit}
              aria-label={`${entry ? "Editar" : "Escribir"} ${section.title}`}
              className={cn(BUTTON, "border border-hairline hover:bg-foreground/5")}
            >
              <IconPencil size={14} aria-hidden="true" />
              <span className="hidden sm:inline">{entry ? "Editar" : "Escribir"}</span>
            </button>
            {entry && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void act(remove)}
                aria-label={`Borrar ${section.title}`}
                className={cn(BUTTON, "px-2 text-muted hover:bg-foreground/5 hover:text-red-500")}
              >
                <IconTrash size={14} aria-hidden="true" />
              </button>
            )}
          </div>
        )}
      </header>

      {editing ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
          className="flex flex-col gap-2"
        >
          <label htmlFor={inputId} className="sr-only">
            Contenido de {section.title}
          </label>
          <textarea
            id={inputId}
            autoFocus
            value={draft}
            maxLength={MAX_CHARS}
            onChange={(e) => setDraft(e.target.value)}
            rows={8}
            placeholder={"- Un dato o decisión por línea\n- En Markdown"}
            className="w-full resize-y rounded-xl border border-hairline bg-background p-3 font-mono text-xs leading-relaxed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <div className="flex items-center justify-end gap-2">
            <span className="mr-auto text-xs text-muted">
              {draft.length}/{MAX_CHARS}
            </span>
            <button
              type="button"
              onClick={() => setEditing(false)}
              disabled={busy}
              className={cn(BUTTON, "hover:bg-foreground/5")}
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={busy}
              className={cn(BUTTON, "bg-accent text-accent-foreground")}
            >
              {busy ? "Guardando…" : "Guardar"}
            </button>
          </div>
        </form>
      ) : (
        entry && <Markdown className="text-sm text-muted">{entry.content}</Markdown>
      )}
      {error && (
        <p role="alert" className="text-xs text-red-500">
          {error}
        </p>
      )}
    </section>
  );
}

export function ContextEditor({ initial }: { initial: OrgContextEntry[] }) {
  const [entries, setEntries] = useState(() => new Map(initial.map((e) => [e.key, e])));
  const filled = SECTIONS.filter((s) => entries.has(s.key)).length;

  const onChange = (key: string, entry: OrgContextEntry | null) =>
    setEntries((prev) => {
      const next = new Map(prev);
      if (entry) next.set(key, entry);
      else next.delete(key);
      return next;
    });

  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs font-medium text-muted">
        {filled} de {SECTIONS.length} secciones con contenido
      </p>
      {SECTIONS.map((s) => (
        <Section key={s.key} section={s} entry={entries.get(s.key)} onChange={onChange} />
      ))}
    </div>
  );
}
