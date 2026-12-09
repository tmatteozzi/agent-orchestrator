"use client";

import "@xyflow/react/dist/style.css";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type DragEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import {
  addEdge,
  BaseEdge,
  ConnectionMode,
  ControlButton,
  Controls,
  getBezierPath,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useConnection,
  useInternalNode,
  useNodesState,
  useReactFlow,
  type Connection,
  type ConnectionLineComponentProps,
  type Edge,
  type EdgeProps,
  type EdgeTypes,
  type InternalNode,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  IconBan,
  IconBolt,
  IconCheck,
  IconClock,
  IconPencil,
  IconPointer,
  IconPlus,
  IconSparkles,
  IconTrash,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { PlaceholdersAndVanishInput } from "@/components/ui/placeholders-and-vanish-input";
import { useChats, type ChatHandle } from "./chats-context";
import { formatElapsed, useMockRun } from "./mock-run";
import { SUBDISCIPLINES } from "./subdisciplines";
import { getDefaultSkill } from "./default-skills";
import { getOrchestrator, saveGraph } from "./data-actions";
import type {
  Graph,
  NodeColor,
  OrchestratorData,
} from "./data-types";
import { NODE_COLORS } from "./data-types";
import { COLOR_STYLES } from "./node-colors";
import {
  addNodeSkill,
  deleteNodeSkills,
  getNodeSkills,
  setAllSkills,
  SkillsDialog,
  useNodeSkills,
  type SkillsTarget,
} from "./skills-dialog";
import {
  RUN_CHAT_WIDTH,
  RunChatPanel,
  useIsWide,
} from "./run-chat-panel";

// mock: rotating placeholders for the prompt input
const PLACEHOLDERS = [
  "Pedile al orquestador una campaña de lanzamiento…",
  "Armá un checklist legal para vender online…",
  "Definí segmentos de clientes para el CRM…",
  "Proponé un esquema de propuesta de valor…",
];

type OrchestratorStatus = "idle" | "thinking" | "coordinating" | "done";
type NodeStatus = "working" | "done";
type RunState = {
  orchestrator: OrchestratorStatus;
  nodeStatus: Record<string, NodeStatus>;
  /** Nodes picked for the current run; others are dimmed while it's shown. */
  picked: ReadonlySet<string> | null;
};
/** Data of each subdiscipline node instance (several per area allowed). */
type AreaData = { area: string; title: string; color?: NodeColor | null };

/** Opens the skills dialog for a node instance (chip on each node card). */
const SkillsContext = createContext<(id: string, el: HTMLElement) => void>(
  () => {},
);

/** Inline title editing: which node is being renamed and how to commit. */
const RenameContext = createContext<{
  renamingId: string | null;
  finishRename: (id: string, title: string) => void;
}>({ renamingId: null, finishRename: () => {} });

const RunContext = createContext<RunState>({
  orchestrator: "idle",
  nodeStatus: {},
  picked: null,
});

const NODE_MS = 300;
// Fallback when a server action itself fails (lib/api is server-only).
const CALL_ERROR = "Ocurrió un error, intentá de nuevo";

// Scope limits of the workspace (same as the backend): up to 14 agents in a
// two-level hierarchy (area leads under the orchestrator, specialists under a lead).
const MAX_AGENTS = 14;
const MAX_DEPTH = 2;
const AGENTS_LIMIT_HINT = `El espacio de trabajo admite hasta ${MAX_AGENTS} agentes`;
const DEPTH_LIMIT_HINT =
  "La jerarquía admite dos niveles: líderes de área y sus especialistas";

const agentCount = (nodes: Node[]) =>
  nodes.filter((n) => n.type === "subdiscipline").length;

/** Depth of the deepest node reachable from the orchestrator (edges either way). */
function maxDepth(edges: { source: string; target: string }[]) {
  const depth = new Map([["orchestrator", 0]]);
  const queue = ["orchestrator"];
  let max = 0;
  while (queue.length) {
    const cur = queue.shift()!;
    for (const e of edges) {
      const other =
        e.source === cur ? e.target : e.target === cur ? e.source : null;
      if (other === null || depth.has(other)) continue;
      const d = depth.get(cur)! + 1;
      depth.set(other, d);
      max = Math.max(max, d);
      queue.push(other);
    }
  }
  return max;
}

function newNodeId(area: string) {
  const rand =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
  return `${area}-${rand}`;
}

const DND_TYPE = "application/reactflow";
const SPRING = { type: "spring", bounce: 0, duration: 0.35 } as const;

const FADE_Y = (reduce: boolean | null) =>
  reduce
    ? { initial: { opacity: 0 }, animate: { opacity: 1 }, exit: { opacity: 0 } }
    : {
        initial: { opacity: 0, y: 4 },
        animate: { opacity: 1, y: 0 },
        exit: { opacity: 0, y: -4 },
      };

// One handle at the midpoint of every side. With ConnectionMode.Loose every
// handle can start or end a connection; edges themselves are "floating" and
// attach to whichever sides face each other, so the handle used doesn't matter.
const SIDES = [
  { id: "top", position: Position.Top },
  { id: "right", position: Position.Right },
  { id: "bottom", position: Position.Bottom },
  { id: "left", position: Position.Left },
] as const;

// "Easy connect": while a connection is being dragged, every other node hides
// its dots and exposes one invisible handle covering the whole card, so
// dropping anywhere on it (border or body) connects.
function useConnectTarget(id: string) {
  return useConnection((c) =>
    c.inProgress
      ? {
          connecting: true,
          isSource: c.fromNode.id === id,
          hovered: c.toNode?.id === id && c.fromNode.id !== id,
        }
      : { connecting: false, isSource: false, hovered: false },
  );
}

/** Whole-node drop target; inert (pointer-events none) unless a drag is on. */
function BodyHandle({ active }: { active: boolean }) {
  return (
    <Handle
      id="body"
      type="source"
      position={Position.Top}
      isConnectableStart={false}
      className={cn(
        "top-0! left-0! size-full! min-h-0! min-w-0! transform-none! rounded-[inherit]! border-0! bg-transparent! opacity-0!",
        active
          ? "pointer-events-auto! z-10 cursor-crosshair!"
          : "pointer-events-none!",
      )}
    />
  );
}

/** Dashed outline on every valid target; solid ring on the hovered one. */
function targetClasses(t: ReturnType<typeof useConnectTarget>) {
  if (!t.connecting || t.isSource) return null;
  return t.hovered
    ? "ring-2 ring-foreground ring-offset-2 ring-offset-background"
    : "outline outline-1 outline-dashed outline-offset-4 outline-foreground/35";
}

function SideHandles({
  connectable,
  hidden = false,
}: {
  connectable: boolean;
  /** Hidden while this node is a drop target of an in-progress connection. */
  hidden?: boolean;
}) {
  return SIDES.map((side) => (
    <Handle
      key={side.id}
      id={side.id}
      type="source"
      position={side.position}
      isConnectable={connectable}
      className={cn(
        "size-3! rounded-full! border! border-foreground/40! bg-card! transition-[opacity,scale] duration-150",
        // Invisible 28px hit area around the 12px dot.
        "after:absolute after:-inset-2 after:rounded-full after:content-['']",
        connectable && !hidden
          ? "opacity-30 group-hover:opacity-100 hover:scale-125"
          : "pointer-events-none opacity-0",
      )}
    />
  ));
}

type Rect = { x: number; y: number; w: number; h: number };

function rectOf(n: InternalNode): Rect {
  return {
    x: n.internals.positionAbsolute.x,
    y: n.internals.positionAbsolute.y,
    w: n.measured.width ?? 0,
    h: n.measured.height ?? 0,
  };
}

/** Picks the facing sides of two rects and returns their midpoints. */
function facingSides(a: Rect, b: Rect) {
  const ac = { x: a.x + a.w / 2, y: a.y + a.h / 2 };
  const bc = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  const dx = bc.x - ac.x;
  const dy = bc.y - ac.y;
  // Prefer left/right sides whenever the nodes are side by side (nodes are
  // wide and short, and a flow reads left→right); go vertical only when they
  // overlap horizontally or are much further apart vertically. This keeps
  // edges from piling onto the same top/bottom midpoint as vertical chains.
  const gapX = Math.abs(dx) - (a.w + b.w) / 2;
  const gapY = Math.abs(dy) - (a.h + b.h) / 2;
  const horizontal =
    gapX > 0
      ? gapY <= 2 * gapX
      : gapY > 0
        ? false
        : Math.abs(dx) / Math.max(a.w + b.w, 1) >=
          Math.abs(dy) / Math.max(a.h + b.h, 1);
  if (horizontal) {
    const dir = dx >= 0 ? 1 : -1;
    return {
      sx: ac.x + (dir * a.w) / 2,
      sy: ac.y,
      sp: dir > 0 ? Position.Right : Position.Left,
      tx: bc.x - (dir * b.w) / 2,
      ty: bc.y,
      tp: dir > 0 ? Position.Left : Position.Right,
    };
  }
  const dir = dy >= 0 ? 1 : -1;
  return {
    sx: ac.x,
    sy: ac.y + (dir * a.h) / 2,
    sp: dir > 0 ? Position.Bottom : Position.Top,
    tx: bc.x,
    ty: bc.y - (dir * b.h) / 2,
    tp: dir > 0 ? Position.Top : Position.Bottom,
  };
}

type EdgeRun = { status?: "active" | "traversed"; reduce?: boolean };
type FlowEdge = Edge<EdgeRun>;

// Deliberate exception to the monochrome palette: only edges touched by a
// mock run get the red → violet → blue gradient (tokens --flow-1/2/3).
function FloatingEdge({
  id,
  source,
  target,
  markerEnd,
  style,
  data,
}: EdgeProps<FlowEdge>) {
  const s = useInternalNode(source);
  const t = useInternalNode(target);
  if (!s || !t) return null;
  const f = facingSides(rectOf(s), rectOf(t));
  const [path] = getBezierPath({
    sourceX: f.sx,
    sourceY: f.sy,
    sourcePosition: f.sp,
    targetX: f.tx,
    targetY: f.ty,
    targetPosition: f.tp,
  });
  const status = data?.status;
  if (!status) {
    return <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />;
  }

  const active = status === "active";
  const flowing = active && !data?.reduce;
  // Gradient spans half the edge and repeats, so translating it by exactly
  // one span per cycle reads as color flowing from source to target.
  const hx = (f.tx - f.sx) / 2;
  const hy = (f.ty - f.sy) / 2;
  const gid = `flow-grad-${id.replace(/[^\w-]/g, "_")}`;
  const stroke = `url(#${gid})`;
  return (
    <>
      <defs>
        <linearGradient
          id={gid}
          gradientUnits="userSpaceOnUse"
          x1={f.sx}
          y1={f.sy}
          x2={f.sx + hx}
          y2={f.sy + hy}
          spreadMethod="repeat"
        >
          <stop offset="0" style={{ stopColor: "var(--flow-1)" }} />
          <stop offset="0.33" style={{ stopColor: "var(--flow-2)" }} />
          <stop offset="0.66" style={{ stopColor: "var(--flow-3)" }} />
          <stop offset="1" style={{ stopColor: "var(--flow-1)" }} />
          {flowing && (
            <animateTransform
              attributeName="gradientTransform"
              type="translate"
              from="0 0"
              to={`${hx} ${hy}`}
              dur="1.2s"
              repeatCount="indefinite"
            />
          )}
        </linearGradient>
      </defs>
      {active && (
        <path
          d={path}
          fill="none"
          stroke={stroke}
          strokeWidth={8}
          strokeLinecap="round"
          opacity={0.35}
          style={{ filter: "blur(4px)" }}
          className="pointer-events-none"
        />
      )}
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        className="flow-edge-colored"
        style={{
          ...style,
          stroke,
          strokeWidth: active ? 2.5 : 2,
          strokeDasharray: "none",
        }}
      />
    </>
  );
}

function FloatingConnectionLine({
  fromNode,
  toNode,
  toX,
  toY,
}: ConnectionLineComponentProps) {
  if (!fromNode) return null;
  // Over a valid target node, snap to the facing side of its border (the same
  // point the final floating edge will use); otherwise follow the pointer.
  const target =
    toNode && toNode.id !== fromNode.id
      ? rectOf(toNode)
      : { x: toX, y: toY, w: 0, h: 0 };
  const f = facingSides(rectOf(fromNode), target);
  const endX = f.tx;
  const endY = f.ty;
  const [path] = getBezierPath({
    sourceX: f.sx,
    sourceY: f.sy,
    sourcePosition: f.sp,
    targetX: endX,
    targetY: endY,
    targetPosition: f.tp,
  });
  return (
    <g>
      <path
        d={path}
        fill="none"
        stroke="var(--foreground)"
        strokeWidth={1.5}
        strokeDasharray="5 5"
      />
      <circle cx={endX} cy={endY} r={3} fill="var(--foreground)" />
    </g>
  );
}

/** Arrowheads in the monochrome palette (theme-aware via CSS variables). */
function ArrowMarkers() {
  const marker = (id: string, fill: string) => (
    <marker
      id={id}
      viewBox="0 0 10 10"
      refX="9"
      refY="5"
      markerWidth="10"
      markerHeight="10"
      markerUnits="userSpaceOnUse"
      orient="auto-start-reverse"
    >
      <path d="M0,0 L10,5 L0,10 z" style={{ fill }} />
    </marker>
  );
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute size-0">
      <defs>
        {marker("flow-arrow", "var(--muted)")}
        {marker("flow-arrow-active", "var(--foreground)")}
        {marker("flow-arrow-flow", "var(--flow-3)")}
      </defs>
    </svg>
  );
}

const edgeTypes: EdgeTypes = { floating: FloatingEdge };

function OrchestratorNode({ id, selected, isConnectable }: NodeProps) {
  const reduce = useReducedMotion();
  const { orchestrator } = useContext(RunContext);
  const target = useConnectTarget(id);
  const label =
    orchestrator === "thinking"
      ? "Pensando…"
      : orchestrator === "coordinating"
        ? "Coordinando…"
        : orchestrator === "done"
          ? "Completado"
          : "Orquestador";
  return (
    <div
      className={cn(
        "group relative flex items-center gap-3 rounded-2xl bg-accent px-4 py-3 text-accent-foreground shadow-lg transition-[scale] duration-200",
        selected &&
          "ring-2 ring-foreground/40 ring-offset-2 ring-offset-background",
        targetClasses(target),
        target.hovered && !reduce && "scale-[1.02]",
      )}
    >
      {(orchestrator === "thinking" || orchestrator === "coordinating") && (
        <motion.span
          aria-hidden="true"
          className="pointer-events-none absolute -inset-1 rounded-2xl border-2 border-foreground/40"
          animate={
            reduce
              ? undefined
              : { opacity: [0.9, 0.2, 0.9], scale: [1, 1.04, 1] }
          }
          transition={
            reduce
              ? undefined
              : { duration: 1.4, repeat: Infinity, ease: "easeInOut" }
          }
        />
      )}
      <IconSparkles size={22} aria-hidden="true" />
      <div className="flex flex-col leading-tight">
        <span className="text-sm font-semibold">Agente orquestador</span>
        <span className="relative h-4 overflow-hidden text-xs opacity-70">
          <AnimatePresence mode="wait" initial={false}>
            <motion.span
              key={orchestrator}
              {...FADE_Y(reduce)}
              transition={reduce ? { duration: 0.15 } : SPRING}
              className="flex items-center gap-1"
            >
              {label}
              {orchestrator === "done" && (
                <IconCheck size={12} aria-hidden="true" />
              )}
            </motion.span>
          </AnimatePresence>
        </span>
      </div>
      <SideHandles
        connectable={isConnectable}
        hidden={target.connecting && !target.isSource}
      />
      <BodyHandle
        active={isConnectable && target.connecting && !target.isSource}
      />
    </div>
  );
}

/** Inline title input; Enter/blur commits, Escape reverts. */
function TitleInput({
  value,
  onDone,
}: {
  value: string;
  onDone: (title: string) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus();
    ref.current?.select();
  }, []);
  return (
    <input
      ref={ref}
      defaultValue={value}
      aria-label="Título del nodo"
      maxLength={60}
      onBlur={(e) => onDone(e.currentTarget.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
        if (e.key === "Escape") {
          e.stopPropagation();
          e.currentTarget.value = value;
          e.currentTarget.blur();
        }
      }}
      className="nodrag nopan w-full rounded-md bg-foreground/5 px-1 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-accent"
    />
  );
}

function SubdisciplineNode({ id, data, selected, isConnectable }: NodeProps) {
  const reduce = useReducedMotion();
  const { nodeStatus, picked } = useContext(RunContext);
  const status = nodeStatus[id];
  const dimmed = picked !== null && !picked.has(id);
  const target = useConnectTarget(id);
  const openSkills = useContext(SkillsContext);
  const { renamingId, finishRename } = useContext(RenameContext);
  const skillCount = useNodeSkills(id).length;
  const { area, title, color } = data as AreaData;
  const colorStyle = color ? COLOR_STYLES[color] : null;
  const d = SUBDISCIPLINES.find((s) => s.id === area);
  if (!d) return null;
  const I = d.icon;
  const renamed = title !== d.label;
  return (
    <motion.div
      initial={false}
      animate={{
        opacity: dimmed ? 0.45 : 1,
        scale: reduce ? 1 : target.hovered ? 1.02 : 1,
      }}
      transition={
        reduce ? { duration: 0.15 } : { ...SPRING, duration: NODE_MS / 1000 }
      }
      data-dimmed={dimmed || undefined}
      className={cn(
        "group relative flex w-60 items-center gap-2.5 rounded-xl border border-hairline bg-card px-3 py-2 shadow-sm",
        status === "working" && "ring-2 ring-foreground/40",
        status === "done" && "ring-1 ring-foreground/20",
        selected && "ring-2 ring-foreground/40",
        targetClasses(target),
      )}
    >
      {colorStyle && (
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute inset-y-2 left-0 w-1 rounded-full",
            colorStyle.bar,
          )}
        />
      )}
      <span
        className={cn(
          "flex size-7 shrink-0 items-center justify-center rounded-lg",
          colorStyle ? colorStyle.icon : "bg-foreground/5",
        )}
      >
        <I size={16} aria-hidden="true" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col leading-tight">
        {renamingId === id ? (
          <TitleInput value={title} onDone={(t) => finishRename(id, t)} />
        ) : (
          <span className="truncate text-sm font-medium">
            {title}
            {!renamed && d.short && (
              <span className="text-muted"> · {d.short}</span>
            )}
          </span>
        )}
        {/* Renamed nodes still show their area so instances stay legible. */}
        <span className="truncate text-xs text-muted">
          {renamed ? `${d.label} · ${d.description}` : d.description}
        </span>
        {/* nodrag/nopan: clicking the chip never drags the node or pans. */}
        <button
          type="button"
          onClick={(e) => openSkills(id, e.currentTarget)}
          aria-label={`Ver skills de ${title} (${skillCount})`}
          className="nodrag nopan pointer-events-auto mt-1.5 inline-flex w-fit items-center gap-1 rounded-full border border-hairline px-2 py-0.5 text-[11px] font-medium text-muted transition-[background-color,color,transform] duration-100 hover:bg-foreground/5 hover:text-foreground active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <IconBolt size={12} aria-hidden="true" />
          {skillCount === 1 ? "1 skill" : `${skillCount} skills`}
        </button>
      </div>
      <AnimatePresence mode="wait" initial={false}>
        {status && (
          <motion.span
            key={status}
            {...FADE_Y(reduce)}
            transition={reduce ? { duration: 0.15 } : SPRING}
            className="flex shrink-0 items-center gap-1 rounded-full bg-foreground/5 px-2 py-0.5 text-[10px] font-medium"
          >
            {status === "working" ? (
              <>
                <motion.span
                  aria-hidden="true"
                  className="size-1.5 rounded-full bg-foreground"
                  animate={reduce ? undefined : { opacity: [1, 0.3, 1] }}
                  transition={
                    reduce
                      ? undefined
                      : { duration: 1, repeat: Infinity, ease: "easeInOut" }
                  }
                />
                Trabajando…
              </>
            ) : (
              <>
                <IconCheck size={11} aria-hidden="true" />
                Listo
              </>
            )}
          </motion.span>
        )}
      </AnimatePresence>
      <SideHandles
        connectable={isConnectable}
        hidden={target.connecting && !target.isSource}
      />
      <BodyHandle
        active={isConnectable && target.connecting && !target.isSource}
      />
    </motion.div>
  );
}

const nodeTypes: NodeTypes = {
  orchestrator: OrchestratorNode,
  subdiscipline: SubdisciplineNode,
};

const MENU_ITEM =
  "flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-sm transition-[background-color,transform] duration-100 hover:bg-foreground/5 focus-visible:bg-foreground/5 focus-visible:outline-none active:scale-[0.98]";

/**
 * Floating menu (Agregar dropdown and right-click menus). Closes on outside
 * pointerdown or Escape; arrow keys move between items.
 */
function FloatingMenu({
  label,
  style,
  onClose,
  children,
}: {
  label: string;
  style: CSSProperties;
  onClose: () => void;
  children: ReactNode;
}) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const items = () => [
      ...(ref.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? []),
    ];
    items()[0]?.focus();
    const onDown = (e: PointerEvent) => {
      const t = e.target as Element | null;
      if (ref.current?.contains(t) || t?.closest("[data-menu-anchor]")) return;
      onClose();
    };
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      const els = items();
      if (els.length === 0) return;
      e.preventDefault();
      const i = els.indexOf(document.activeElement as HTMLElement);
      const step = e.key === "ArrowDown" ? 1 : -1;
      els[(i + step + els.length) % els.length].focus();
    };
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [onClose]);
  const hidden = reduce ? { opacity: 0 } : { opacity: 0, scale: 0.96 };
  return (
    <motion.div
      ref={ref}
      role="menu"
      aria-label={label}
      style={style}
      initial={hidden}
      animate={{ opacity: 1, scale: 1 }}
      exit={hidden}
      transition={reduce ? { duration: 0.15 } : { ...SPRING, duration: 0.2 }}
      onContextMenu={(e) => e.preventDefault()}
      className="material-thick absolute z-40 flex w-64 max-w-[calc(100%-2rem)] flex-col gap-0.5 rounded-2xl border border-hairline p-1.5 shadow-xl"
    >
      {children}
    </motion.div>
  );
}

/** Area catalog as menu items; click adds, drag drops it on the canvas. */
function AreaItems({ onPick }: { onPick: (area: string) => void }) {
  return SUBDISCIPLINES.map((d) => {
    const I = d.icon;
    return (
      <button
        key={d.id}
        type="button"
        role="menuitem"
        draggable
        onDragStart={(e) => {
          e.dataTransfer.setData(DND_TYPE, d.id);
          e.dataTransfer.effectAllowed = "move";
        }}
        onClick={() => onPick(d.id)}
        className={MENU_ITEM}
      >
        <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-foreground/5">
          <I size={16} aria-hidden="true" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col leading-tight">
          <span className="truncate font-medium">
            {d.label}
            {d.short && <span className="text-muted"> · {d.short}</span>}
          </span>
          <span className="truncate text-xs text-muted">{d.description}</span>
        </span>
      </button>
    );
  });
}

/** "Color" row of the node menus: 8 swatches plus "sin color". */
function ColorSwatches({
  current,
  onPick,
}: {
  current: NodeColor | null;
  onPick: (color: NodeColor | null) => void;
}) {
  const base =
    "flex size-5 shrink-0 items-center justify-center rounded-full transition-transform duration-100 active:scale-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-foreground focus-visible:ring-offset-2 focus-visible:ring-offset-background";
  const ring = "ring-2 ring-foreground ring-offset-2 ring-offset-background";
  return (
    <div className="px-2.5 pb-1.5 pt-1">
      <p className="pb-1.5 text-xs text-muted">Color</p>
      <div className="flex flex-wrap items-center gap-1.5 px-0.5">
        {NODE_COLORS.map((c) => (
          <button
            key={c}
            type="button"
            role="menuitem"
            aria-label={`Color: ${COLOR_STYLES[c].label}`}
            aria-current={current === c ? "true" : undefined}
            onClick={() => onPick(c)}
            className={cn(base, COLOR_STYLES[c].bar, current === c && ring)}
          />
        ))}
        <button
          type="button"
          role="menuitem"
          aria-label="Sin color"
          aria-current={current === null ? "true" : undefined}
          onClick={() => onPick(null)}
          className={cn(
            base,
            "border border-foreground/30 text-muted",
            current === null && ring,
          )}
        >
          <IconBan size={12} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

type MenuState =
  | { kind: "add" }
  | { kind: "pane"; x: number; y: number; flow: { x: number; y: number } }
  | { kind: "node"; x: number; y: number; nodeId: string; ids: string[]; current: NodeColor | null }
  | {
      kind: "selection";
      x: number;
      y: number;
      ids: string[];
      current: NodeColor | null;
    };

/** Node size (w-60 card) used to center new nodes on a point. */
const NODE_HALF = { x: 120, y: 32 };

/** Converts the server graph to React Flow, dropping anything that no longer validates. */
function graphToFlow(data: OrchestratorData): {
  nodes: Node[];
  edges: Edge[];
  skills: Record<string, OrchestratorData["nodes"][number]["skills"]>;
} {
  const orch = data.nodes.find((n) => n.id === "orchestrator");
  const areas = data.nodes.filter(
    (n) =>
      n.type === "subdiscipline" &&
      typeof n.title === "string" &&
      SUBDISCIPLINES.some((s) => s.id === n.area),
  );
  const nodes: Node[] = [
    { ...INITIAL_NODES[0], position: orch?.position ?? { x: 0, y: 0 } },
    ...areas.map((n) => ({
      id: n.id,
      type: "subdiscipline",
      position: n.position,
      data: {
        area: n.area,
        title: n.title,
        color: n.color,
      } satisfies Record<string, unknown>,
    })),
  ];
  const ids = new Set(nodes.map((n) => n.id));
  const edges: Edge[] = data.edges
    .filter((e) => ids.has(e.source) && ids.has(e.target))
    .map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      sourceHandle: e.sourceHandle,
      targetHandle: e.targetHandle,
    }));
  const skills: Record<string, OrchestratorData["nodes"][number]["skills"]> = {};
  for (const n of data.nodes) {
    if (ids.has(n.id) && n.skills.length) skills[n.id] = n.skills;
  }
  return { nodes, edges, skills };
}

/** React Flow state -> payload for the server (also the dirty-check snapshot). */
function toGraph(nodes: Node[], edges: Edge[]): Graph {
  return {
    nodes: nodes.map((n) => {
      const data = n.data as Partial<AreaData>;
      return n.type === "subdiscipline"
        ? {
            id: n.id,
            type: "subdiscipline" as const,
            area: data.area ?? null,
            title: data.title ?? null,
            color: data.color ?? null,
            position: { x: n.position.x, y: n.position.y },
          }
        : {
            id: n.id,
            type: "orchestrator" as const,
            area: null,
            title: null,
            color: null,
            position: { x: n.position.x, y: n.position.y },
          };
    }),
    edges: edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      sourceHandle: e.sourceHandle ?? null,
      targetHandle: e.targetHandle ?? null,
    })),
  };
}

const INITIAL_NODES: Node[] = [
  {
    id: "orchestrator",
    type: "orchestrator",
    position: { x: 0, y: 0 },
    data: {},
    deletable: false,
  },
];
const INITIAL_EDGES: Edge[] = [];
const HISTORY_LIMIT = 50;
type Snapshot = { nodes: Node[]; edges: Edge[] };
type Clipboard = Snapshot & {
  skills: Record<string, { name: string; content: string }[]>;
  pastes: number;
};
const FIT_VIEW_OPTIONS = { maxZoom: 1, padding: 0.3 };

function Canvas() {
  const reduce = useReducedMotion();
  // The flow lives on the server; local state is saved debounced on change.
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>(INITIAL_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(INITIAL_EDGES);
  const { screenToFlowPosition, fitView, getNode, deleteElements } =
    useReactFlow();
  const wide = useIsWide();
  const [hint, setHint] = useState<string | null>(null);
  const [selectTool, setSelectTool] = useState(false);
  const canvasRef = useRef<HTMLDivElement>(null);

  // `restored` stays false until the server flow is loaded, so the initial
  // (empty) graph is never saved over the real one.
  const restored = useRef(false);
  const [syncError, setSyncError] = useState<{
    kind: "load" | "save";
    message: string;
  } | null>(null);
  const snapshot = useRef<{ graph: Graph; json: string } | null>(null);
  const lastSaved = useRef<string | null>(null);
  const saveChain = useRef<Promise<boolean>>(Promise.resolve(true));
  const saveTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  // Saves are serialized; each one sends the latest snapshot, and is skipped
  // when it equals the last successfully saved payload.
  const enqueueSave = useCallback((): Promise<boolean> => {
    const run = async () => {
      const snap = snapshot.current;
      if (!restored.current || !snap) return false;
      if (snap.json === lastSaved.current) return true;
      try {
        const res = await saveGraph(snap.graph);
        if (!res.ok) {
          setSyncError({ kind: "save", message: res.error });
          return false;
        }
        lastSaved.current = snap.json;
        setSyncError(null);
        return true;
      } catch {
        setSyncError({ kind: "save", message: CALL_ERROR });
        return false;
      }
    };
    const p = saveChain.current.then(run);
    saveChain.current = p;
    return p;
  }, []);

  /** Saves now (skipping the debounce); resolves true when the server has the latest graph. */
  const flushGraph = useCallback(() => {
    clearTimeout(saveTimer.current);
    return enqueueSave();
  }, [enqueueSave]);

  // ponytail: undo/redo snapshots only nodes+edges. Skills aren't part of
  // history: undoing a node deletion restores the node without its skills,
  // because the backend cascade already deleted them.
  const live = useRef<Snapshot>({ nodes, edges });
  useEffect(() => {
    live.current = { nodes, edges };
  }, [nodes, edges]);
  const past = useRef<Snapshot[]>([]);
  const future = useRef<Snapshot[]>([]);
  const dragStart = useRef<Snapshot | null>(null);
  const clipboard = useRef<Clipboard | null>(null);
  const pendingSkillCopies = useRef<
    {
      newId: string;
      skills: { name: string; content: string }[];
      /** true for an area's default skill (new node), false for paste copies. */
      isDefault?: boolean;
    }[]
  >([]);
  const pushPast = useCallback((snap: Snapshot) => {
    past.current.push(snap);
    if (past.current.length > HISTORY_LIMIT) past.current.shift();
    future.current = [];
  }, []);
  /** Call right before a user change that should be undoable. */
  const record = useCallback(() => {
    if (restored.current) pushPast(live.current);
  }, [pushPast]);
  const commitDrag = useCallback(() => {
    const start = dragStart.current;
    dragStart.current = null;
    if (!start) return;
    const cur = new Map(live.current.nodes.map((n) => [n.id, n.position]));
    const moved = start.nodes.some((n) => {
      const p = cur.get(n.id);
      return p && (p.x !== n.position.x || p.y !== n.position.y);
    });
    if (moved) pushPast(start);
  }, [pushPast]);
  const startDrag = useCallback(() => {
    dragStart.current = live.current;
  }, []);
  const restore = useCallback(
    (snap: Snapshot) => {
      const keep = new Set(snap.nodes.map((n) => n.id));
      const gone = live.current.nodes
        .filter((n) => !keep.has(n.id))
        .map((n) => n.id);
      live.current = snap;
      setNodes(snap.nodes);
      setEdges(snap.edges);
      deleteNodeSkills(gone);
    },
    [setNodes, setEdges],
  );
  const undo = useCallback(() => {
    const prev = past.current.pop();
    if (!prev) return;
    future.current.push(live.current);
    restore(prev);
  }, [restore]);
  const redo = useCallback(() => {
    const next = future.current.pop();
    if (!next) return;
    past.current.push(live.current);
    restore(next);
  }, [restore]);

  const copySelection = useCallback(() => {
    const picked = live.current.nodes.filter(
      (n) => n.selected && n.type === "subdiscipline",
    );
    if (picked.length === 0) return false;
    const ids = new Set(picked.map((n) => n.id));
    const skills: Clipboard["skills"] = {};
    for (const id of ids) {
      const list = getNodeSkills(id);
      if (list.length) {
        skills[id] = list.map((s) => ({ name: s.name, content: s.content }));
      }
    }
    clipboard.current = {
      nodes: picked,
      edges: live.current.edges.filter(
        (e) => ids.has(e.source) && ids.has(e.target),
      ),
      skills,
      pastes: 0,
    };
    return true;
  }, []);
  const paste = useCallback(() => {
    const clip = clipboard.current;
    if (!clip) return false;
    if (agentCount(live.current.nodes) + clip.nodes.length > MAX_AGENTS) {
      setHint(AGENTS_LIMIT_HINT);
      return true;
    }
    clip.pastes += 1;
    const offset = 40 * clip.pastes;
    record();
    const idMap = new Map<string, string>();
    const fresh: Node[] = clip.nodes.map((n) => {
      const data = n.data as AreaData;
      const id = newNodeId(data.area);
      idMap.set(n.id, id);
      return {
        id,
        type: n.type,
        position: { x: n.position.x + offset, y: n.position.y + offset },
        data: { ...data },
        selected: true,
      };
    });
    const freshEdges: Edge[] = clip.edges.map((e) => {
      const source = idMap.get(e.source)!;
      const target = idMap.get(e.target)!;
      return {
        id: `xy-edge__${source}-${target}`,
        source,
        target,
        sourceHandle: e.sourceHandle,
        targetHandle: e.targetHandle,
      };
    });
    for (const [oldId, skills] of Object.entries(clip.skills)) {
      pendingSkillCopies.current.push({ newId: idMap.get(oldId)!, skills });
    }
    setNodes((ns) => [
      ...ns.map((n) => (n.selected ? { ...n, selected: false } : n)),
      ...fresh,
    ]);
    setEdges((es) => [
      ...es.map((e) => (e.selected ? { ...e, selected: false } : e)),
      ...freshEdges,
    ]);
    return true;
  }, [record, setNodes, setEdges]);

  useEffect(() => {
    const graph = toGraph(nodes, edges);
    snapshot.current = { graph, json: JSON.stringify(graph) };
    // Pasted nodes' skills (and new nodes' default skill) are created once
    // the graph holding them is the current snapshot (flushGraph saves it
    // first, so the nodes exist).
    const copies = pendingSkillCopies.current;
    if (copies.length) {
      pendingSkillCopies.current = [];
      void (async () => {
        let failedCopy = false;
        let failedDefault = false;
        for (const { newId, skills, isDefault } of copies) {
          for (const skill of skills) {
            if (await addNodeSkill(newId, skill, flushGraph)) {
              if (isDefault) failedDefault = true;
              else failedCopy = true;
            }
          }
        }
        if (failedCopy) setHint("No se pudieron copiar algunas skills");
        else if (failedDefault)
          setHint("No se pudo cargar la skill por defecto del nodo");
      })();
    }
    if (!restored.current || snapshot.current.json === lastSaved.current) return;
    const t = setTimeout(() => void enqueueSave(), 250);
    saveTimer.current = t;
    return () => clearTimeout(t);
  }, [nodes, edges, enqueueSave, flushGraph]);

  const fetchFlow = () =>
    getOrchestrator().catch(() => ({ ok: false as const, error: CALL_ERROR }));
  const applyFlow = useCallback(
    (res: Awaited<ReturnType<typeof fetchFlow>>) => {
      if (!res.ok) {
        setSyncError({ kind: "load", message: res.error });
        return;
      }
      const flow = graphToFlow(res.data);
      lastSaved.current = JSON.stringify(toGraph(flow.nodes, flow.edges));
      restored.current = true;
      past.current = [];
      future.current = [];
      setAllSkills(flow.skills);
      setNodes(flow.nodes);
      setEdges(flow.edges);
      setSyncError(null);
      requestAnimationFrame(() => void fitView(FIT_VIEW_OPTIONS));
    },
    [setNodes, setEdges, fitView],
  );
  useEffect(() => {
    void getOrchestrator()
      .catch(() => ({ ok: false as const, error: CALL_ERROR }))
      .then(applyFlow);
  }, [applyFlow]);

  const retrySync = () => {
    if (syncError?.kind === "load") {
      setSyncError(null);
      void fetchFlow().then(applyFlow);
    } else {
      void flushGraph();
    }
  };

  // Warn when leaving with unsaved (pending or failed) changes.
  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (restored.current && snapshot.current?.json !== lastSaved.current) {
        e.preventDefault();
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, []);

  // Context menus / Agregar dropdown, and inline renaming.
  const [menu, setMenu] = useState<MenuState | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const finishRename = useCallback(
    (id: string, raw: string) => {
      setRenamingId(null);
      const cur = live.current.nodes.find((n) => n.id === id);
      if (cur) {
        const data = cur.data as AreaData;
        const fallback =
          SUBDISCIPLINES.find((s) => s.id === data.area)?.label ?? data.title;
        if ((raw.trim() || fallback) !== data.title) record();
      }
      setNodes((ns) =>
        ns.map((n) => {
          if (n.id !== id) return n;
          const data = n.data as AreaData;
          const fallback =
            SUBDISCIPLINES.find((s) => s.id === data.area)?.label ?? data.title;
          const title = raw.trim() || fallback;
          return title === data.title ? n : { ...n, data: { ...data, title } };
        }),
      );
    },
    [setNodes, record],
  );
  const renameContext = useMemo(
    () => ({ renamingId, finishRename }),
    [renamingId, finishRename],
  );

  // mock: run chat panel (right column on desktop, sheet on mobile)
  const [chatOpen, setChatOpen] = useState(false);
  const [chatTitle, setChatTitle] = useState("");
  // mock: shared run timeline (entries + persistence of final entries)
  const { entries, running, pushEntry, reset: resetEntries, run } = useMockRun();
  // Persistence of the current run's chat: entries are saved once final, in order.
  const chatHandle = useRef<ChatHandle | null>(null);
  // Real id of the run's chat (null while it is still being created).
  const [chatId, setChatId] = useState<string | null>(null);
  const closeChat = useCallback(() => setChatOpen(false), []);

  // mock: skills dialog for a discipline
  const [skillsTarget, setSkillsTarget] = useState<SkillsTarget | null>(null);
  const openSkills = useCallback(
    (id: string, el: HTMLElement | null) => {
      const data = getNode(id)?.data as AreaData | undefined;
      const d = SUBDISCIPLINES.find((s) => s.id === data?.area);
      if (!data || !d) return;
      setSkillsTarget({
        id,
        label:
          data.title === d.label && d.short
            ? `${d.label} (${d.short})`
            : data.title,
        description: d.description,
        icon: d.icon,
        returnFocus: el,
      });
    },
    [getNode],
  );
  const closeSkills = useCallback(() => setSkillsTarget(null), []);

  // Shift the graph into the area left of the chat panel (desktop) and back.
  const firstFit = useRef(true);
  useEffect(() => {
    if (firstFit.current) {
      firstFit.current = false;
      return;
    }
    if (!wide) return; // mobile sheet overlays the canvas; nothing to refit
    void fitView({
      maxZoom: 1,
      duration: reduce ? 0 : 450,
      padding: chatOpen
        ? {
            top: "80px",
            bottom: "110px",
            left: "48px",
            right: `${RUN_CHAT_WIDTH + 48}px`,
          }
        : FIT_VIEW_OPTIONS.padding,
    });
  }, [chatOpen, wide, fitView, reduce]);
  const { startChat } = useChats();

  // mock: run state (canvas highlighting); the timeline lives in useMockRun
  const [orchestrator, setOrchestrator] = useState<OrchestratorStatus>("idle");
  const [nodeStatus, setNodeStatus] = useState<Record<string, NodeStatus>>({});
  const [activeEdges, setActiveEdges] = useState<ReadonlySet<string>>(
    new Set(),
  );
  const [picked, setPicked] = useState<ReadonlySet<string> | null>(null);
  // mock: stopwatch (performance.now based; ticks only while running)
  const [elapsed, setElapsed] = useState(0);
  const runStart = useRef(0);
  const [traversed, setTraversed] = useState<ReadonlySet<string>>(new Set());

  const resetRun = useCallback(() => {
    setOrchestrator("idle");
    setNodeStatus({});
    setActiveEdges(new Set());
    setTraversed(new Set());
    setPicked(null);
    setElapsed(0);
  }, []);

  useEffect(() => {
    if (!running) return;
    // Numbers aren't motion, but tick once per second under reduced motion.
    const id = setInterval(
      () => setElapsed(performance.now() - runStart.current),
      reduce ? 1000 : 100,
    );
    return () => clearInterval(id);
  }, [running, reduce]);

  const defaultEdgeOptions = useMemo(
    () => ({ type: "floating", animated: !reduce }),
    [reduce],
  );

  const runContext = useMemo<RunState>(
    () => ({ orchestrator, nodeStatus, picked }),
    [orchestrator, nodeStatus, picked],
  );

  const renderedEdges = useMemo(
    () =>
      edges.map((e): FlowEdge => {
        // Idle: monochrome dashed; the dash only flows when motion is allowed.
        const base: FlowEdge = {
          ...e,
          type: "floating",
          animated: !reduce,
          markerEnd: "flow-arrow",
          data: undefined,
          style: {
            stroke: "var(--muted)",
            strokeWidth: 1.5,
            strokeDasharray: "5 5",
          },
        };
        const status = activeEdges.has(e.id)
          ? "active"
          : traversed.has(e.id)
            ? "traversed"
            : undefined;
        if (!status) return base;
        return {
          ...base,
          animated: false,
          className: status === "active" ? "edge-active" : undefined,
          markerEnd: "flow-arrow-flow",
          data: { status, reduce: !!reduce },
        };
      }),
    [edges, activeEdges, traversed, reduce],
  );

  useEffect(() => {
    if (!hint) return;
    const t = setTimeout(() => setHint(null), 4000);
    return () => clearTimeout(t);
  }, [hint]);

  const starting = useRef(false);
  const startRun = async (value: string) => {
    // The chat is always created (even with nothing connected or mid-run);
    // only a run that actually starts keeps appending to it.
    const handle = startChat(value, { role: "user", content: value });
    if (running || starting.current) return;
    starting.current = true;
    chatHandle.current = handle;
    setChatId(null);
    void handle.ready.then((id) => {
      if (chatHandle.current === handle) setChatId(id);
    });
    resetEntries();
    resetRun();
    setHint(null);

    // mock: fresh conversation for this prompt
    setChatTitle(value);
    setChatOpen(true);
    pushEntry({ kind: "user", text: value });

    // The backend runs the saved graph, so save it first; it also records the
    // run against its chat, so wait for the chat to exist.
    const [saved, chatId] = await Promise.all([flushGraph(), handle.ready]);
    starting.current = false;
    if (!saved) {
      setHint("No se pudo guardar el flujo, intentá de nuevo");
      return;
    }

    void run(
      {
        nodes: nodes
          .filter((n) => n.type === "subdiscipline")
          .map((n) => {
            const d = n.data as AreaData;
            return { id: n.id, area: d.area, title: d.title };
          }),
        edges,
      },
      {
        sink: handle,
        onEmpty: () => setHint("Conectá subdisciplinas al orquestador"),
        onStart: () => {
          runStart.current = performance.now();
          setElapsed(0);
          // Nothing dimmed while the orchestrator decides who works.
          setPicked(null);
        },
        onPlan: setPicked,
        onOrchestrator: setOrchestrator,
        onNodeStatus: (id, status, path) => {
          setNodeStatus((s) => ({ ...s, [id]: status }));
          if (status === "working") {
            setActiveEdges(new Set(path));
          } else {
            setActiveEdges(new Set());
            setTraversed((s) => new Set([...s, ...path]));
          }
        },
        onFinish: setElapsed,
        message: value,
        chatId,
        onError: setHint,
      },
    );
  };

  // Normalize direction so arrows point away from the orchestrator: if the
  // target is already reachable from it (or is it) and the source isn't, swap.
  const onConnect = useCallback(
    (c: Connection) => {
      const es = live.current.edges;
      const reach = new Set(["orchestrator"]);
      let grew = true;
      while (grew) {
        grew = false;
        for (const e of es) {
          if (reach.has(e.source) !== reach.has(e.target)) {
            reach.add(e.source);
            reach.add(e.target);
            grew = true;
          }
        }
      }
      const flip =
        c.source === "orchestrator"
          ? false
          : c.target === "orchestrator" ||
            (reach.has(c.target) && !reach.has(c.source));
      const conn = flip
        ? {
            source: c.target,
            target: c.source,
            sourceHandle: c.targetHandle,
            targetHandle: c.sourceHandle,
          }
        : c;
      const next = addEdge(conn, es);
      if (next.length === es.length) return;
      if (maxDepth(next) > MAX_DEPTH) {
        setHint(DEPTH_LIMIT_HINT);
        return;
      }
      record();
      setEdges((cur) => addEdge(conn, cur));
    },
    [setEdges, record],
  );
  // No self-loops and at most one edge per pair of nodes (either direction).
  const isValidConnection = useCallback(
    (c: Connection | Edge) =>
      c.source !== c.target &&
      !edges.some(
        (e) =>
          (e.source === c.source && e.target === c.target) ||
          (e.source === c.target && e.target === c.source),
      ),
    [edges],
  );

  /** Adds a new instance of an area; `position` is the node's center. */
  const addDiscipline = useCallback(
    (area: string, position: { x: number; y: number }) => {
      const d = SUBDISCIPLINES.find((s) => s.id === area);
      if (!d) return;
      if (agentCount(live.current.nodes) >= MAX_AGENTS) {
        setHint(AGENTS_LIMIT_HINT);
        return;
      }
      const node: Node = {
        id: newNodeId(area),
        type: "subdiscipline",
        position: { x: position.x - NODE_HALF.x, y: position.y - NODE_HALF.y },
        data: { area, title: d.label } satisfies AreaData,
      };
      record();
      // Every new node starts with its area's default skill (removable later).
      const skill = getDefaultSkill(area);
      if (skill) {
        pendingSkillCopies.current.push({
          newId: node.id,
          skills: [{ name: skill.name, content: skill.content }],
          isDefault: true,
        });
      }
      setNodes((ns) => [...ns, node]);
    },
    [setNodes, record],
  );

  const onDragOver = (e: DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    // Dropping back onto the menu itself should not add a node behind it.
    if ((e.target as HTMLElement).closest("[role=menu]")) return;
    const id = e.dataTransfer.getData(DND_TYPE);
    if (!id) return;
    setMenu(null);
    addDiscipline(id, screenToFlowPosition({ x: e.clientX, y: e.clientY }));
  };

  /** "Agregar": new node near the center of the visible canvas, staggered. */
  const addAtCenter = (area: string) => {
    setMenu(null);
    const r = canvasRef.current?.getBoundingClientRect();
    if (!r) return;
    const p = screenToFlowPosition({
      x: r.left + r.width / 2,
      y: r.top + r.height / 2,
    });
    const offset = ((nodes.length - 1) % 8) * 24;
    // Below center (the orchestrator usually sits there); a fixed x shift went off-screen on narrow canvases.
    addDiscipline(area, { x: p.x + offset, y: p.y + 130 + offset });
  };

  /** Menu position relative to the canvas, clamped so it stays on screen. */
  const menuPoint = (e: { clientX: number; clientY: number }, h: number) => {
    const r = canvasRef.current?.getBoundingClientRect();
    if (!r) return { x: e.clientX, y: e.clientY };
    return {
      x: Math.max(8, Math.min(e.clientX - r.left, r.width - 264)),
      y: Math.max(8, Math.min(e.clientY - r.top, r.height - h)),
    };
  };
  const onPaneContextMenu = (e: ReactMouseEvent | MouseEvent) => {
    e.preventDefault();
    setRenamingId(null);
    setMenu({
      kind: "pane",
      ...menuPoint(e, 420),
      flow: screenToFlowPosition({ x: e.clientX, y: e.clientY }),
    });
  };
  const onNodeContextMenu = (e: ReactMouseEvent, node: Node) => {
    e.preventDefault();
    // The orchestrator is fixed (can't be deleted or renamed).
    if (node.type !== "subdiscipline") {
      setMenu(null);
      return;
    }
    const ids = node.selected
      ? live.current.nodes
          .filter((n) => n.selected && n.type === "subdiscipline")
          .map((n) => n.id)
      : [node.id];
    setMenu({
      kind: "node",
      ...menuPoint(e, 210),
      nodeId: node.id,
      ids,
      current: (node.data as AreaData).color ?? null,
    });
  };
  // After a box selection the selection rect sits over the nodes, so the
  // right-click lands here instead of on a node.
  const onSelectionContextMenu = (e: ReactMouseEvent, picked: Node[]) => {
    e.preventDefault();
    const ids = picked.filter((n) => n.type === "subdiscipline").map((n) => n.id);
    if (ids.length === 0) {
      setMenu(null);
      return;
    }
    const colors = new Set(
      picked.map((n) => (n.data as AreaData).color ?? null),
    );
    setMenu({
      kind: "selection",
      ...menuPoint(e, 170),
      ids,
      current: colors.size === 1 ? [...colors][0] : null,
    });
  };
  const applyColor = useCallback(
    (ids: string[], color: NodeColor | null) => {
      const set = new Set(ids);
      const isTarget = (n: Node) => set.has(n.id) && n.type === "subdiscipline";
      const changes = live.current.nodes.some(
        (n) => isTarget(n) && ((n.data as AreaData).color ?? null) !== color,
      );
      if (!changes) return;
      record();
      setNodes((ns) =>
        ns.map((n) => (isTarget(n) ? { ...n, data: { ...n.data, color } } : n)),
      );
    },
    [record, setNodes],
  );
  const pickColor = (ids: string[], color: NodeColor | null) => {
    setMenu(null);
    applyColor(ids, color);
  };
  const removeNode = (id: string) => {
    setMenu(null);
    // Native API: also drops connected edges and fires onNodesDelete.
    void deleteElements({ nodes: [{ id }] });
  };
  // Every deletion path (Backspace/Delete, menu, edge removal) is undoable.
  const onBeforeDelete = useCallback(
    async ({ nodes: ns, edges: es }: { nodes: Node[]; edges: Edge[] }) => {
      if (ns.length || es.length) record();
      return true;
    },
    [record],
  );
  // Any deletion path (menu or Backspace/Delete) takes the node's skills along.
  const onNodesDelete = useCallback(
    (deleted: Node[]) => deleteNodeSkills(deleted.map((n) => n.id)),
    [],
  );

  // Undo/redo/copy/paste shortcuts (ignored while typing or in a dialog).
  useEffect(() => {
    if (skillsTarget) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || !(e.metaKey || e.ctrlKey)) return;
      const el = (e.target instanceof Element ? e.target : null) ??
        document.activeElement;
      if (el?.closest("input, textarea, select, [contenteditable]")) return;
      const k = e.key.toLowerCase();
      let handled = true;
      if (k === "z") (e.shiftKey ? redo : undo)();
      else if (k === "y") redo();
      // Leave native copy alone when the user has selected page text.
      else if (k === "c")
        handled = !window.getSelection()?.toString() && copySelection();
      else if (k === "v") handled = paste();
      else handled = false;
      if (handled) e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [skillsTarget, undo, redo, copySelection, paste]);

  // Stopwatch pill (top-center) is shown while running and after completion.
  const timerKind: "running" | "done" | null = running
    ? "running"
    : orchestrator === "done"
      ? "done"
      : null;
  const timerHidden = reduce ? { opacity: 0 } : { opacity: 0, y: -24 };

  return (
    <SkillsContext.Provider value={openSkills}>
      <RunContext.Provider value={runContext}>
       <RenameContext.Provider value={renameContext}>
        <div
          ref={canvasRef}
          className={cn(
            "flow-canvas absolute inset-0",
            selectTool && "flow-canvas--select",
          )}
          role="region"
          aria-label="Lienzo del flujo de agentes"
          onDragOver={onDragOver}
          onDrop={onDrop}
        >
          <ArrowMarkers />
          <ReactFlow
            style={{ width: "100%", height: "100%" }}
            nodes={nodes}
            edges={renderedEdges}
            nodeTypes={nodeTypes}
            colorMode="system"
            edgeTypes={edgeTypes}
            connectionMode={ConnectionMode.Loose}
            connectionLineComponent={FloatingConnectionLine}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            isValidConnection={isValidConnection}
            defaultEdgeOptions={defaultEdgeOptions}
            fitView
            fitViewOptions={FIT_VIEW_OPTIONS}
            minZoom={0.4}
            maxZoom={1.5}
            deleteKeyCode={["Backspace", "Delete"]}
            onBeforeDelete={onBeforeDelete}
            onNodesDelete={onNodesDelete}
            onPaneContextMenu={onPaneContextMenu}
            onNodeContextMenu={onNodeContextMenu}
            onPaneClick={closeMenu}
            onMoveStart={closeMenu}
            onNodeDragStart={() => {
              closeMenu();
              startDrag();
            }}
            onNodeDragStop={commitDrag}
            onSelectionDragStart={startDrag}
            onSelectionDragStop={commitDrag}
            onSelectionContextMenu={onSelectionContextMenu}
            multiSelectionKeyCode="Shift"
            selectionOnDrag={selectTool}
            panOnDrag={selectTool ? [1] : true}
            zoomOnScroll
          >
            {/* Hidden under the mobile chat sheet, which covers the canvas. */}
            {(wide || !chatOpen) && (
              <Controls
                showInteractive={false}
                position="top-left"
                className="flow-controls material-thin overflow-hidden rounded-xl border border-hairline shadow-sm"
                aria-label="Controles de zoom"
              >
                <ControlButton
                  onClick={() => setSelectTool((v) => !v)}
                  aria-pressed={selectTool}
                  aria-label="Herramienta de selección"
                  title="Seleccionar"
                >
                  <IconPointer size={16} aria-hidden="true" />
                </ControlButton>
              </Controls>
            )}
          </ReactFlow>

          <button
            type="button"
            data-menu-anchor
            aria-haspopup="menu"
            aria-expanded={menu?.kind === "add"}
            onClick={() =>
              setMenu((m) => (m?.kind === "add" ? null : { kind: "add" }))
            }
            className="material-thin absolute right-4 top-4 z-10 inline-flex h-9 items-center gap-2 rounded-full border border-hairline px-4 text-sm font-medium transition-transform active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground"
          >
            <IconPlus size={16} aria-hidden="true" />
            Agregar
          </button>

          <AnimatePresence>
            {menu?.kind === "add" && (
              <FloatingMenu
                key="add"
                label="Agregar subdisciplina"
                style={{ right: 16, top: 56, transformOrigin: "top right" }}
                onClose={closeMenu}
              >
                <p className="px-2.5 pb-1 pt-1.5 text-xs text-muted">
                  Elegí un área o arrastrala al lienzo
                </p>
                <AreaItems onPick={addAtCenter} />
              </FloatingMenu>
            )}
            {menu?.kind === "pane" && (
              <FloatingMenu
                key={`pane-${menu.x}-${menu.y}`}
                label="Crear nodo"
                style={{
                  left: menu.x,
                  top: menu.y,
                  transformOrigin: "top left",
                }}
                onClose={closeMenu}
              >
                <p className="px-2.5 pb-1 pt-1.5 text-xs text-muted">
                  Crear nodo acá
                </p>
                <AreaItems
                  onPick={(area) => {
                    setMenu(null);
                    addDiscipline(area, menu.flow);
                  }}
                />
              </FloatingMenu>
            )}
            {menu?.kind === "node" && (
              <FloatingMenu
                key={`node-${menu.nodeId}`}
                label="Acciones del nodo"
                style={{
                  left: menu.x,
                  top: menu.y,
                  transformOrigin: "top left",
                }}
                onClose={closeMenu}
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenu(null);
                    setRenamingId(menu.nodeId);
                  }}
                  className={MENU_ITEM}
                >
                  <IconPencil size={16} aria-hidden="true" />
                  Renombrar
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenu(null);
                    openSkills(menu.nodeId, null);
                  }}
                  className={MENU_ITEM}
                >
                  <IconBolt size={16} aria-hidden="true" />
                  Skills
                </button>
                <ColorSwatches
                  current={menu.current}
                  onPick={(c) => pickColor(menu.ids, c)}
                />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => removeNode(menu.nodeId)}
                  className={cn(MENU_ITEM, "text-red-600 dark:text-red-400")}
                >
                  <IconTrash size={16} aria-hidden="true" />
                  Eliminar
                </button>
              </FloatingMenu>
            )}
            {menu?.kind === "selection" && (
              <FloatingMenu
                key={`selection-${menu.x}-${menu.y}`}
                label="Acciones de la selección"
                style={{
                  left: menu.x,
                  top: menu.y,
                  transformOrigin: "top left",
                }}
                onClose={closeMenu}
              >
                <ColorSwatches
                  current={menu.current}
                  onPick={(c) => pickColor(menu.ids, c)}
                />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenu(null);
                    void deleteElements({ nodes: menu.ids.map((id) => ({ id })) });
                  }}
                  className={cn(MENU_ITEM, "text-red-600 dark:text-red-400")}
                >
                  <IconTrash size={16} aria-hidden="true" />
                  {menu.ids.length === 1
                    ? "Eliminar nodo"
                    : `Eliminar ${menu.ids.length} nodos`}
                </button>
              </FloatingMenu>
            )}
          </AnimatePresence>

          {/* Stopwatch: mirrors the chat input's material at the top-center, on
            the same row as the zoom controls and "Agregar" (h-9, top-4). On
            narrow screens the label collapses to icon + time so it fits between
            them. role="timer" keeps screen readers from announcing every tick. */}
          <div
            className={cn(
              "pointer-events-none absolute inset-x-0 top-4 z-20 flex justify-center px-16 transition-[right] duration-300 ease-out motion-reduce:transition-none",
              chatOpen && "sm:right-[412px] sm:px-4",
            )}
          >
            <AnimatePresence>
              {timerKind && (
                <motion.div
                  role="timer"
                  aria-label={
                    timerKind === "running"
                      ? "Cronómetro del flujo"
                      : `Completado en ${formatElapsed(elapsed)}`
                  }
                  initial={timerHidden}
                  animate={{ opacity: 1, y: 0 }}
                  exit={timerHidden}
                  transition={reduce ? { duration: 0.15 } : SPRING}
                  className="material-thin shadow-input inline-flex h-9 items-center gap-2 rounded-full border border-hairline px-4 text-sm font-medium"
                >
                  {timerKind === "running" ? (
                    <IconClock
                      size={16}
                      className="shrink-0 text-muted"
                      aria-hidden="true"
                    />
                  ) : (
                    <IconCheck
                      size={16}
                      className="shrink-0"
                      aria-hidden="true"
                    />
                  )}
                  <span className="hidden whitespace-nowrap sm:inline">
                    {timerKind === "running"
                      ? "Ejecutando flujo ·"
                      : "Completado en"}
                  </span>
                  <span className="tabular-nums">{formatElapsed(elapsed)}</span>
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          <RunChatPanel
            open={chatOpen}
            title={chatTitle || "Ejecución del flujo"}
            entries={entries}
            running={running}
            chatHref={chatId ? `/dashboard/chats/${chatId}` : null}
            onClose={closeChat}
          />

          {/* With the chat open (desktop) the input re-centers in the space left
            of the panel: 380px panel + 16px gutter + 16px edge = 412px. */}
          <div
            className={cn(
              "pointer-events-none absolute inset-x-0 bottom-4 z-20 flex flex-col items-center gap-2 px-4 transition-[right] duration-300 ease-out motion-reduce:transition-none",
              chatOpen && "sm:right-[412px]",
            )}
          >
            {syncError && (
              <p
                role="alert"
                className="material-thin pointer-events-auto flex items-center gap-2 rounded-full px-3 py-1 text-xs text-red-600 dark:text-red-400"
              >
                {syncError.kind === "load"
                  ? "No se pudo cargar el flujo"
                  : "No se pudieron guardar los cambios"}
                {`: ${syncError.message}`}
                <button
                  type="button"
                  onClick={retrySync}
                  className="font-medium underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  Reintentar
                </button>
              </p>
            )}
            <div aria-live="polite" className="flex min-h-6 items-end">
              <AnimatePresence mode="wait">
                {hint && (
                  <motion.p
                    key={hint}
                    {...FADE_Y(reduce)}
                    transition={reduce ? { duration: 0.15 } : SPRING}
                    className="material-thin rounded-full px-3 py-1 text-xs text-muted"
                  >
                    {hint}
                  </motion.p>
                )}
              </AnimatePresence>
            </div>
            <div className="pointer-events-auto w-full max-w-xl">
              <PlaceholdersAndVanishInput
                placeholders={PLACEHOLDERS}
                onSubmit={startRun}
                disabled={running}
                ariaLabel="Pedile algo al orquestador"
              />
            </div>
          </div>
        </div>
        <SkillsDialog
          target={skillsTarget}
          onClose={closeSkills}
          flush={flushGraph}
        />
       </RenameContext.Provider>
      </RunContext.Provider>
    </SkillsContext.Provider>
  );
}

export function FlowCanvas() {
  return (
    <ReactFlowProvider>
      <Canvas />
    </ReactFlowProvider>
  );
}
