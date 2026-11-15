import type { BuilderNode } from "./data-types";

/** Area leads with their specialists; a parent that is not a lead makes the node a lead. */
export type ProposalGroup = { lead: BuilderNode; specialists: BuilderNode[] };

export function groupProposal(nodes: BuilderNode[]): ProposalGroup[] {
  const leadKeys = new Set(nodes.filter((n) => !n.parent).map((n) => n.key));
  const isSpecialist = (n: BuilderNode) => !!n.parent && leadKeys.has(n.parent);
  return nodes
    .filter((n) => !isSpecialist(n))
    .map((lead) => ({
      lead,
      specialists: lead.parent
        ? []
        : nodes.filter((n) => isSpecialist(n) && n.parent === lead.key),
    }));
}
