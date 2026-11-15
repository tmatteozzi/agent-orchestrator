"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  IconBolt,
  IconEye,
  IconPlus,
  IconTrash,
  IconUpload,
  IconX,
  type Icon,
} from "@tabler/icons-react";
import { useIsWide } from "./run-chat-panel";
import { addSkill, deleteSkill } from "./data-actions";
import type { Skill } from "./data-types";

export type { Skill };

const MAX_SKILL_BYTES = 200 * 1024;

type SkillMap = Record<string, Skill[]>;
const EMPTY: Skill[] = Object.freeze([]) as unknown as Skill[];

// In-memory store, filled by the canvas after loading the orchestrator.
const listeners = new Set<() => void>();
let skillMap: SkillMap = {};

function writeMap(next: SkillMap) {
  skillMap = next;
  listeners.forEach((l) => l());
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

export function useNodeSkills(nodeId: string): Skill[] {
  return useSyncExternalStore(
    subscribe,
    () => skillMap[nodeId] ?? EMPTY,
    () => EMPTY,
  );
}

export function getNodeSkills(nodeId: string): Skill[] {
  return skillMap[nodeId] ?? EMPTY;
}

export function setAllSkills(map: SkillMap): void {
  writeMap(map);
}

/** Returns an error message, or null on success. */
export async function addNodeSkill(
  nodeId: string,
  skill: { name: string; content: string },
  flush: () => Promise<boolean>,
): Promise<string | null> {
  if (new TextEncoder().encode(skill.content).length > MAX_SKILL_BYTES) {
    return "La skill supera el máximo de 200 KB";
  }
  // The node may have been created moments ago: persist the graph first.
  if (!(await flush())) return "No se pudo guardar el nodo antes de agregar la skill";
  const res = await addSkill(nodeId, skill);
  if (!res.ok) return res.error;
  writeMap({ ...skillMap, [nodeId]: [...(skillMap[nodeId] ?? []), res.data] });
  return null;
}

export async function removeNodeSkill(
  nodeId: string,
  skillId: string,
): Promise<string | null> {
  const res = await deleteSkill(nodeId, skillId);
  if (!res.ok) return res.error;
  const next = (skillMap[nodeId] ?? []).filter((s) => s.id !== skillId);
  const { [nodeId]: _drop, ...rest } = skillMap;
  void _drop;
  writeMap(next.length ? { ...rest, [nodeId]: next } : rest);
  return null;
}

export function deleteNodeSkills(nodeIds: string[]): void {
  if (!nodeIds.some((id) => id in skillMap)) return;
  const next: SkillMap = { ...skillMap };
  for (const id of nodeIds) delete next[id];
  writeMap(next);
}

function readFileText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result ?? ""));
    r.onerror = () => reject(r.error);
    r.readAsText(file);
  });
}

const noopSubscribe = () => () => {};
/** true on the client, false during SSR (portal target only exists client-side). */
function useIsClient() {
  return useSyncExternalStore(
    noopSubscribe,
    () => true,
    () => false,
  );
}

const SPRING = { type: "spring", bounce: 0, duration: 0.35 } as const;
const FOCUSABLE =
  'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])';

export type SkillsTarget = {
  id: string;
  label: string;
  description: string;
  icon: Icon;
  /** Element to return focus to on close (the chip that opened it). */
  returnFocus: HTMLElement | null;
};

const FIELD =
  "rounded-xl border border-hairline bg-transparent px-3 py-2 text-sm placeholder:text-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const ICON_BTN =
  "flex size-7 shrink-0 items-center justify-center rounded-full text-muted transition-[background-color,transform] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function SkillsBody({
  nodeId,
  flush,
}: {
  nodeId: string;
  flush: () => Promise<boolean>;
}) {
  const skills = useNodeSkills(nodeId);
  const [openId, setOpenId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [content, setContent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const canAdd = name.trim() !== "" && content.trim() !== "";

  const onFiles = async (files: FileList | null) => {
    if (!files) return;
    const list = [...files];
    if (fileRef.current) fileRef.current.value = "";
    setBusy(true);
    const failed: string[] = [];
    let serverError: string | null = null;
    for (const f of list) {
      try {
        const text = await readFileText(f);
        if (!text.trim()) throw new Error("empty");
        const err = await addNodeSkill(
          nodeId,
          { name: f.name.replace(/\.[^.]+$/, "") || f.name, content: text },
          flush,
        );
        if (err) {
          serverError = err;
          break;
        }
      } catch {
        failed.push(f.name);
      }
    }
    setBusy(false);
    setError(
      serverError ??
        (failed.length
          ? `No se pudo leer o está vacío: ${failed.join(", ")}`
          : null),
    );
  };

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canAdd || busy) return;
    setBusy(true);
    const err = await addNodeSkill(
      nodeId,
      { name: name.trim(), content: content.trim() },
      flush,
    );
    setBusy(false);
    setError(err);
    if (!err) {
      setName("");
      setContent("");
    }
  };

  const onRemove = async (skillId: string) => {
    setBusy(true);
    setError(await removeNodeSkill(nodeId, skillId));
    setBusy(false);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
      <section aria-labelledby="skills-list-title">
        <h3
          id="skills-list-title"
          className="mb-2 text-xs font-medium text-muted"
        >
          {skills.length} {skills.length === 1 ? "skill" : "skills"}
        </h3>
        {skills.length === 0 ? (
          <p className="px-2 py-2 text-sm text-muted">
            Todavía no hay skills en este nodo.
          </p>
        ) : (
          <ul className="flex flex-col gap-1">
            {skills.map((s) => (
              <li key={s.id} className="rounded-xl px-2 py-2">
                <div className="flex items-center gap-3">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-foreground/5">
                    <IconBolt size={14} aria-hidden="true" />
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col leading-tight">
                    <span className="truncate text-sm font-medium">
                      {s.name}
                    </span>
                    <span className="truncate text-xs text-muted">
                      {s.content.replace(/\s+/g, " ").trim()}
                    </span>
                  </span>
                  <button
                    type="button"
                    aria-label={`Ver ${s.name}`}
                    aria-expanded={openId === s.id}
                    onClick={() => setOpenId(openId === s.id ? null : s.id)}
                    className={ICON_BTN}
                  >
                    <IconEye size={16} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Eliminar ${s.name}`}
                    onClick={() => void onRemove(s.id)}
                    disabled={busy}
                    className={`${ICON_BTN} disabled:opacity-50`}
                  >
                    <IconTrash size={16} aria-hidden="true" />
                  </button>
                </div>
                {openId === s.id && (
                  <pre className="mt-2 max-h-48 overflow-y-auto whitespace-pre-wrap break-words rounded-xl bg-foreground/5 p-3 font-mono text-xs">
                    {s.content}
                  </pre>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section
        aria-labelledby="skills-upload-title"
        className="flex flex-col gap-2"
      >
        <h3
          id="skills-upload-title"
          className="text-xs font-medium text-muted"
        >
          Agregar skill
        </h3>
        <input
          ref={fileRef}
          type="file"
          accept=".md,.markdown,.txt,text/plain,text/markdown"
          multiple
          hidden
          onChange={(e) => void onFiles(e.target.files)}
        />
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          disabled={busy}
          className="flex flex-col items-center gap-1 rounded-2xl border border-dashed border-foreground/25 px-4 py-6 text-center transition-[background-color,transform] duration-100 hover:bg-foreground/[0.03] active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <IconUpload size={20} className="text-muted" aria-hidden="true" />
          <span className="text-sm font-medium">Cargá un archivo</span>
          <span className="text-xs text-muted">.md, .txt o texto plano</span>
        </button>
        {error && (
          <p role="alert" className="text-xs text-red-500">
            {error}
          </p>
        )}
        <form onSubmit={(e) => void onSubmit(e)} className="flex flex-col gap-2">
          <label htmlFor="skill-name" className="sr-only">
            Nombre de la skill
          </label>
          <input
            id="skill-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Nombre de la skill"
            className={FIELD}
          />
          <label htmlFor="skill-content" className="sr-only">
            Contenido de la skill
          </label>
          <textarea
            id="skill-content"
            rows={5}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="Pegá o escribí el contenido"
            className={`${FIELD} resize-none`}
          />
          <button
            type="submit"
            disabled={!canAdd || busy}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-full bg-accent px-4 text-sm font-medium text-accent-foreground transition-transform duration-100 active:scale-[0.97] disabled:opacity-50 disabled:active:scale-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-background"
          >
            <IconPlus size={16} aria-hidden="true" />
            Agregar skill
          </button>
        </form>
      </section>
    </div>
  );
}

export function SkillsDialog({
  target,
  onClose,
  flush,
}: {
  target: SkillsTarget | null;
  onClose: () => void;
  flush: () => Promise<boolean>;
}) {
  const reduce = useReducedMotion();
  const wide = useIsWide();
  const isClient = useIsClient();
  const panelRef = useRef<HTMLDivElement>(null);
  const returnRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!target) return;
    returnRef.current = target.returnFocus;
    panelRef.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    // Capture phase on window so Escape closes only the dialog (not the chat
    // panel listening on document underneath), and Tab stays inside.
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !panelRef.current) return;
      const els = [
        ...panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE),
      ];
      if (els.length === 0) return;
      const first = els[0];
      const last = els[els.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [target, onClose]);

  const I = target?.icon;
  const hidden = reduce
    ? { opacity: 0 }
    : wide
      ? { opacity: 0, scale: 0.96 }
      : { opacity: 1, y: "100%" };

  if (!isClient) return null;
  return createPortal(
    <AnimatePresence
      onExitComplete={() => {
        returnRef.current?.focus();
        returnRef.current = null;
      }}
    >
      {target && I && (
        <motion.div
          key="skills-dialog"
          className="fixed inset-0 z-[200] flex items-end justify-center sm:items-center sm:p-4"
          initial={{ opacity: 1 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 1 }}
        >
          <motion.div
            aria-hidden="true"
            className="absolute inset-0 bg-black/40"
            onClick={onClose}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: reduce ? 0.15 : 0.2 }}
          />
          <motion.div
            ref={panelRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="skills-dialog-title"
            aria-describedby="skills-dialog-desc"
            initial={hidden}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={hidden}
            transition={reduce ? { duration: 0.15 } : SPRING}
            className="material-thick relative flex max-h-[85dvh] w-full flex-col overflow-hidden rounded-t-3xl border border-hairline shadow-2xl sm:max-w-md sm:rounded-3xl"
          >
            <span
              aria-hidden="true"
              className="flow-gradient absolute inset-x-0 top-0 h-px"
            />
            <header className="flex items-start gap-3 border-b border-hairline p-4">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-foreground/5">
                <I size={20} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h2
                  id="skills-dialog-title"
                  className="text-base font-semibold"
                >
                  Skills de {target.label}
                </h2>
                <p id="skills-dialog-desc" className="text-sm text-muted">
                  {target.description}
                </p>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Cerrar"
                data-autofocus
                className="flex size-8 shrink-0 items-center justify-center rounded-full text-muted transition-[background-color,transform] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <IconX size={16} aria-hidden="true" />
              </button>
            </header>

            <SkillsBody key={target.id} nodeId={target.id} flush={flush} />
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
