"use server";

import {
  ApiUnavailableError,
  GENERIC_ERROR,
  UNAVAILABLE_ERROR,
  apiFetch,
  getErrorDetail,
} from "@/lib/api";
import { getSessionToken } from "@/lib/session";
import { groupProposal } from "./builder-groups";
import { getDefaultSkill } from "./default-skills";
import type {
  ActionResult,
  ApplyResult,
  BuilderMessage,
  BuilderNode,
  BuilderProposal,
  BuilderReply,
  ChatDetail,
  ChatMessage,
  ChatSummary,
  Graph,
  GraphEdge,
  GraphNode,
  OrchestratorData,
  OrgContextEntry,
  Skill,
} from "./data-types";

// Never throws to the client: failures come back as { ok: false, error }.
async function call<T>(path: string, init: RequestInit = {}): Promise<ActionResult<T>> {
  const token = await getSessionToken();
  if (!token) return { ok: false, error: "No autenticado" };
  try {
    const res = await apiFetch(path, { ...init, token });
    if (!res.ok) return { ok: false, error: await getErrorDetail(res) };
    if (res.status === 204) return { ok: true, data: undefined as T };
    return { ok: true, data: (await res.json()) as T };
  } catch (e) {
    return {
      ok: false,
      error: e instanceof ApiUnavailableError ? UNAVAILABLE_ERROR : GENERIC_ERROR,
    };
  }
}

function map<T, U>(r: ActionResult<T>, fn: (d: T) => U): ActionResult<U> {
  return r.ok ? { ok: true, data: fn(r.data) } : r;
}

// --- snake_case <-> camelCase ---

type ApiSkill = { id: string; name: string; content: string; created_at: string };
type ApiNode = Omit<GraphNode, "color"> & { color?: GraphNode["color"]; skills?: ApiSkill[] };
type ApiEdge = {
  id: string;
  source: string;
  target: string;
  source_handle: string | null;
  target_handle: string | null;
};
type ApiMessage = {
  role: ChatMessage["role"];
  content: string;
  label?: string | null;
  area?: string | null;
  status?: ChatMessage["status"];
};
type ApiChat = { id: string; title: string; created_at: string };

const toSkill = (s: ApiSkill): Skill => ({
  id: s.id,
  name: s.name,
  content: s.content,
  createdAt: s.created_at,
});
const toEdge = (e: ApiEdge): GraphEdge => ({
  id: e.id,
  source: e.source,
  target: e.target,
  sourceHandle: e.source_handle ?? null,
  targetHandle: e.target_handle ?? null,
});
const toChat = (c: ApiChat): ChatSummary => ({
  id: c.id,
  title: c.title,
  createdAt: c.created_at,
});
const toMessage = (m: ApiMessage): ChatMessage => ({
  role: m.role,
  content: m.content,
  label: m.label ?? null,
  area: m.area ?? null,
  status: m.status ?? null,
});
const fromMessage = (m: ChatMessage) => ({
  role: m.role,
  content: m.content,
  label: m.label ?? null,
  area: m.area ?? null,
  status: m.status ?? null,
});

// --- orchestrator / graph ---

export async function getOrchestrator(): Promise<ActionResult<OrchestratorData>> {
  const r = await call<{ nodes: ApiNode[]; edges: ApiEdge[] }>("/orchestrator");
  return map(r, (d) => ({
    nodes: d.nodes.map((n) => ({
      id: n.id,
      type: n.type,
      area: n.area ?? null,
      title: n.title ?? null,
      color: n.color ?? null,
      position: n.position,
      skills: (n.skills ?? []).map(toSkill),
    })),
    edges: d.edges.map(toEdge),
  }));
}

export async function saveGraph(graph: Graph): Promise<ActionResult<void>> {
  const body = {
    nodes: graph.nodes.map((n) => ({
      id: n.id,
      type: n.type,
      area: n.area,
      title: n.title,
      color: n.color ?? null,
      position: { x: n.position.x, y: n.position.y },
    })),
    edges: graph.edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      source_handle: e.sourceHandle,
      target_handle: e.targetHandle,
    })),
  };
  const r = await call<unknown>("/orchestrator/graph", {
    method: "PUT",
    body: JSON.stringify(body),
  });
  return map(r, () => undefined);
}

// --- skills ---

export async function addSkill(
  nodeId: string,
  skill: { name: string; content: string },
): Promise<ActionResult<Skill>> {
  const r = await call<ApiSkill>(
    `/orchestrator/nodes/${encodeURIComponent(nodeId)}/skills`,
    { method: "POST", body: JSON.stringify({ name: skill.name, content: skill.content }) },
  );
  return map(r, toSkill);
}

export async function deleteSkill(nodeId: string, skillId: string): Promise<ActionResult<void>> {
  return call<void>(
    `/orchestrator/nodes/${encodeURIComponent(nodeId)}/skills/${encodeURIComponent(skillId)}`,
    { method: "DELETE" },
  );
}

// --- chats ---

export async function listChats(): Promise<ActionResult<ChatSummary[]>> {
  return map(await call<ApiChat[]>("/chats"), (cs) => cs.map(toChat));
}

export async function getChat(id: string): Promise<ActionResult<ChatDetail>> {
  const r = await call<ApiChat & { messages: ApiMessage[] }>(
    `/chats/${encodeURIComponent(id)}`,
  );
  return map(r, (c) => ({ ...toChat(c), messages: c.messages.map(toMessage) }));
}

export async function createChat(
  title: string,
  messages: ChatMessage[],
): Promise<ActionResult<ChatSummary>> {
  const r = await call<ApiChat>("/chats", {
    method: "POST",
    body: JSON.stringify({ title, messages: messages.map(fromMessage) }),
  });
  return map(r, toChat);
}

export async function appendChatMessage(
  chatId: string,
  message: ChatMessage,
): Promise<ActionResult<void>> {
  const r = await call<unknown>(`/chats/${encodeURIComponent(chatId)}/messages`, {
    method: "POST",
    body: JSON.stringify(fromMessage(message)),
  });
  return map(r, () => undefined);
}

// --- "Crear con IA" ---

export async function builderChat(messages: BuilderMessage[]): Promise<ActionResult<BuilderReply>> {
  return call<BuilderReply>("/orchestrator/builder", {
    method: "POST",
    body: JSON.stringify({
      messages: messages.map((m) => ({
        role: m.role,
        content: m.content,
        proposal: m.proposal ?? null,
      })),
    }),
  });
}

/** Horizontal space per node (w-60 card + gap) and between area groups. */
const SLOT_W = 270;
const GROUP_GAP = 60;
const LEAD_Y = 220;
const SPECIALIST_Y = 440;
/** Half the width of the cards (orchestrator ~160px, subdiscipline w-60). */
const ORCH_HALF_W = 80;
const NODE_HALF_W = 120;

function slug(text: string) {
  return (
    text
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 60) || "nodo"
  );
}

function contextSkill(proposal: BuilderProposal, node: BuilderProposal["nodes"][number]) {
  const name = `contexto-${slug(node.title)}`;
  const body = [`# Rol en este orquestador`, node.purpose, node.skill ?? ""]
    .filter((s) => s.trim())
    .join("\n\n");
  const content = [
    "---",
    `name: ${name}`,
    `description: Contexto de "${proposal.name}", generado con Crear con IA.`,
    "---",
    "",
    body,
  ].join("\n");
  return { name, content };
}

/**
 * Replaces the user's graph with the proposal as a two-level tree: area leads in a
 * row under the orchestrator, each lead's specialists in a row under it. Every node
 * gets its area's default skill and, when the AI wrote one, a context skill.
 */
export async function applyBuilderProposal(
  proposal: BuilderProposal,
): Promise<ActionResult<ApplyResult>> {
  const nodes: GraphNode[] = [
    {
      id: "orchestrator",
      type: "orchestrator",
      area: null,
      title: null,
      color: null,
      position: { x: 0, y: 0 },
    },
  ];
  const edges: GraphEdge[] = [];
  const created: { id: string; node: BuilderNode }[] = [];
  const add = (node: BuilderNode, center: number, y: number, parentId: string) => {
    const id = `${node.area}-${crypto.randomUUID()}`;
    nodes.push({
      id,
      type: "subdiscipline",
      area: node.area,
      title: node.title,
      color: node.color,
      position: { x: center - NODE_HALF_W, y },
    });
    edges.push({
      id: `xy-edge__${parentId}-${id}`,
      source: parentId,
      target: id,
      sourceHandle: "bottom",
      targetHandle: "top",
    });
    created.push({ id, node });
    return id;
  };

  const groups = groupProposal(proposal.nodes);
  const widths = groups.map((g) => Math.max(1, g.specialists.length) * SLOT_W);
  const total = widths.reduce((a, b) => a + b, 0) + GROUP_GAP * (groups.length - 1);
  let left = ORCH_HALF_W - total / 2;
  groups.forEach((g, i) => {
    const leadId = add(g.lead, left + widths[i] / 2, LEAD_Y, "orchestrator");
    g.specialists.forEach((s, j) => add(s, left + SLOT_W * (j + 0.5), SPECIALIST_Y, leadId));
    left += widths[i] + GROUP_GAP;
  });

  const saved = await saveGraph({ nodes, edges });
  if (!saved.ok) return saved;

  const results = await Promise.all(
    created.map(async ({ id, node }) => {
      const skills = [
        getDefaultSkill(node.area),
        node.purpose || node.skill ? contextSkill(proposal, node) : undefined,
      ].filter((s) => s !== undefined);
      let failed = 0;
      for (const s of skills) {
        if (!(await addSkill(id, { name: s.name, content: s.content })).ok) failed += 1;
      }
      return failed;
    }),
  );
  return { ok: true, data: { failedSkills: results.reduce((a, b) => a + b, 0) } };
}

// --- organization context (shared memory) ---

type ApiContext = {
  key: string;
  title: string;
  content: string;
  source: OrgContextEntry["source"];
  chat_id: string | null;
  updated_at: string;
};

const toContext = (c: ApiContext): OrgContextEntry => ({
  key: c.key,
  title: c.title,
  content: c.content,
  source: c.source,
  chatId: c.chat_id,
  updatedAt: c.updated_at,
});

export async function getOrgContext(): Promise<ActionResult<OrgContextEntry[]>> {
  return map(await call<ApiContext[]>("/orchestrator/context"), (d) => d.map(toContext));
}

export async function saveOrgContext(
  key: string,
  content: string,
): Promise<ActionResult<OrgContextEntry>> {
  return map(
    await call<ApiContext>(`/orchestrator/context/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),
    toContext,
  );
}

export async function deleteOrgContext(key: string): Promise<ActionResult<void>> {
  return call(`/orchestrator/context/${encodeURIComponent(key)}`, { method: "DELETE" });
}
