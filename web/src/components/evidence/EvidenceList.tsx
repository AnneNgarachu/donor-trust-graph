import DetailPanel from './DetailPanel';
import KindIcon from './KindIcon';
import { KINDS, type Emphasis, type Journey, type Selection, type Source, type Step } from './types';

interface Props {
  journey: Journey;
  sources: Source[];
  step: number;
  guided: Step | null;
  selection: Selection;
  emphasised: Emphasis;
  onSelect: (selection: Selection) => void;
}

/** The same content as the map, in reading order: the default on small screens. */
export default function EvidenceList({ journey, sources, step, guided, selection, emphasised, onSelect }: Props) {
  const title = (id: string) => journey.nodes.find((n) => n.id === id)!.title;
  // In a guided step the list shows that step's items first.
  const shown = journey.nodes.filter((n) => n.step <= step);
  const rank = (id: string) => (guided && !guided.focus.includes(id) ? 1 : 0);
  const ordered = [...shown].sort((a, b) => rank(a.id) - rank(b.id));
  return (
    <ol className="evidence-list">
      {ordered.map((node) => {
        const links = journey.edges.filter((e) => e.from === node.id && e.step <= step);
        const open = selection?.type === 'node' && selection.id === node.id;
        const muted = !selection && emphasised.nodes.size > 0 && !emphasised.nodes.has(node.id);
        return (
          <li key={node.id} data-kind={node.kind} data-muted={muted}>
            <button type="button" className="list-item" aria-expanded={open}
              onClick={() => onSelect(open ? null : { type: 'node', id: node.id })}>
              <span className="node-kind"><KindIcon kind={node.kind} size={14} />{KINDS[node.kind]}</span>
              <strong>{node.title}</strong>
              <span className="node-meta">{node.meta}</span>
              {links.map((e) => (
                <span key={e.id} className="list-link">→ {e.label}: {title(e.to)}</span>
              ))}
              <span aria-hidden="true" className="toggle">{open ? '−' : '+'}</span>
            </button>
            {open && (
              <DetailPanel journey={journey} sources={sources} step={step} guided={guided}
                selection={selection} onSelect={onSelect} />
            )}
          </li>
        );
      })}
    </ol>
  );
}
