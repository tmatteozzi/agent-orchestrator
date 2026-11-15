// Shared client-side types for the dashboard server actions (data-actions.ts).

export type Skill = {
  id: string;
  name: string;
  content: string;
  /** ISO timestamp from the server. */
  createdAt: string;
};

/** Palette keys persisted in flow_nodes.color (null = sin color). */
export const NODE_COLORS = [
  "red",
  "orange",
  "yellow",
  "green",
  "teal",
  "blue",
  "purple",
  "pink",
] as const;
export type NodeColor = (typeof NODE_COLORS)[number];

export type GraphNode = {
  id: string;
  type: "orchestrator" | "subdiscipline";
  area: string | null;
  title: string | null;
  color: NodeColor | null;
  position: { x: number; y: number };
};

export type GraphEdge = {
  id: string;
  source: string;
  target: string;
  sourceHandle: string | null;
  targetHandle: string | null;
};

export type Graph = { nodes: GraphNode[]; edges: GraphEdge[] };

export type OrchestratorData = {
  nodes: (GraphNode & { skills: Skill[] })[];
  edges: GraphEdge[];
};

export type ChatSummary = { id: string; title: string; createdAt: string };

export type ChatMessage = {
  role: "user" | "orchestrator" | "discipline";
  content: string;
  label?: string | null;
  area?: string | null;
  status?: "working" | "done" | null;
};

export type ChatDetail = ChatSummary & { messages: ChatMessage[] };

/** Organization memory: "org" (profile) or an area id from SUBDISCIPLINES. */
export type OrgContextEntry = {
  key: string;
  title: string;
  /** Markdown. */
  content: string;
  /** "ai": written by a run; "manual": edited by the user. */
  source: "manual" | "ai";
  /** Chat whose run last wrote it. */
  chatId: string | null;
  /** ISO timestamp from the server. */
  updatedAt: string;
};

export type ActionResult<T> = { ok: true; data: T } | { ok: false; error: string };

// --- "Crear con IA" ---

export type BuilderNode = {
  /** Id inside the proposal. */
  key: string;
  /** Key of the area lead this node hangs from; null = connected to the orchestrator. */
  parent: string | null;
  area: string;
  title: string;
  color: NodeColor | null;
  /** One sentence: what this specialist does in this orchestrator. */
  purpose: string;
  /** Context skill (Markdown) written by the AI for this node, if any. */
  skill: string | null;
};

export type BuilderProposal = { name: string; summary: string; nodes: BuilderNode[] };

export type BuilderMessage = {
  role: "user" | "assistant";
  content: string;
  proposal?: BuilderProposal | null;
};

export type BuilderReply = { reply: string; proposal: BuilderProposal | null };

/** Result of applying a proposal: how many skills could not be created. */
export type ApplyResult = { failedSkills: number };
