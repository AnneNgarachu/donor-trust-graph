export type EvidenceLabelName =
  | 'primary source'
  | 'AI response'
  | 'retrieved source'
  | 'grounded citation'
  | 'our judgement';

export type Kind = 'document' | 'study' | 'person' | 'organisation' | 'correction';

export interface Source { id: string; title: string; url: string; accessed: string }

export interface EvidenceItem {
  id: string;
  step: number;
  kind: Kind;
  label: EvidenceLabelName;
  x: number;
  y: number;
  title: string;
  meta: string;
  detail: string;
  quote: string;
  source: string;
}

export interface Relationship { id: string; from: string; to: string; step: number; label: string; explain: string }

export interface Step { number: number; title: string; takeaway: string; text: string; focus: string[]; evidence: string }

export interface Journey {
  id: string;
  title: string;
  headline: string;
  central_insight: string;
  question: string;
  summary: string;
  minutes: number;
  review_status: string;
  nodes: EvidenceItem[];
  edges: Relationship[];
  steps: Step[];
  implications: { title: string; text: string; step: number }[];
  headline_figures: { node: string; label: string; value: number }[];
  correction_figures: { label: string; before: string; after: string; changed: boolean }[];
  qualifications: string[];
}

export type Selection = { type: 'node' | 'edge'; id: string } | null;

export const KINDS: Record<Kind, string> = {
  document: 'Document',
  study: 'Study',
  person: 'Researcher',
  organisation: 'Organisation',
  correction: 'Correction',
};

/** What to emphasise: everything in `nodes`, and lines in `edges`. Empty means no muting. */
export interface Emphasis { nodes: Set<string>; edges: Set<string> }

export function emphasis(journey: Journey, selection: Selection, focus: string[] | null, kind: Kind | null): Emphasis {
  let nodes: string[] = focus ?? [];
  let edges = journey.edges.filter((e) => nodes.includes(e.from) && nodes.includes(e.to));
  if (kind) {
    nodes = journey.nodes.filter((n) => n.kind === kind).map((n) => n.id);
    edges = [];
  }
  if (selection?.type === 'node') {
    edges = journey.edges.filter((e) => e.from === selection.id || e.to === selection.id);
    nodes = [selection.id, ...edges.flatMap((e) => [e.from, e.to])];
  } else if (selection?.type === 'edge') {
    edges = journey.edges.filter((e) => e.id === selection.id);
    nodes = edges.flatMap((e) => [e.from, e.to]);
  }
  return { nodes: new Set(nodes), edges: new Set(edges.map((e) => e.id)) };
}
