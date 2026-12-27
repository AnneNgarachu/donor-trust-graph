import EvidenceLabel from './EvidenceLabel';
import KindIcon from './KindIcon';
import { KINDS, type EvidenceItem, type Journey, type Selection, type Source, type Step } from './types';

interface Props {
  journey: Journey;
  sources: Source[];
  selection: Selection;
  step: number;
  /** The guided step, or null when exploring freely. */
  guided: Step | null;
  onSelect: (selection: Selection) => void;
}

function Quote({ node, sources }: { node: EvidenceItem; sources: Source[] }) {
  const source = sources.find((s) => s.id === node.source)!;
  return (
    <figure>
      <blockquote>“{node.quote}”</blockquote>
      <figcaption>
        <a href={source.url} target="_blank" rel="noreferrer">{source.title} (opens in a new tab)</a>
        <span>Checked {source.accessed}</span>
      </figcaption>
    </figure>
  );
}

export default function DetailPanel({ journey, sources, selection, step, guided, onSelect }: Props) {
  const find = (id: string) => journey.nodes.find((n) => n.id === id)!;
  const node = selection?.type === 'node' ? find(selection.id) : undefined;
  const edge = selection?.type === 'edge' ? journey.edges.find((e) => e.id === selection.id) : undefined;
  const back = (
    <button type="button" className="panel-close" onClick={() => onSelect(null)}>
      ← {guided ? 'Back to this step' : 'Back to summary'}
    </button>
  );
  const chip = (item: EvidenceItem) => (
    <span className="chip" data-kind={item.kind}><KindIcon kind={item.kind} size={15} />{KINDS[item.kind]}</span>
  );

  if (node) {
    const links = journey.edges.filter((e) => e.step <= step && (e.from === node.id || e.to === node.id));
    return (
      <div className="detail">
        {back}
        <div className="chips">{chip(node)}<EvidenceLabel label={node.label} /></div>
        <h3>{node.title}</h3>
        <p className="detail-meta">{node.meta}</p>
        <p>{node.detail}</p>
        <Quote node={node} sources={sources} />
        {links.length > 0 && (
          <>
            <h4>Connections</h4>
            <ul className="connections">
              {links.map((e) => (
                <li key={e.id}>
                  <button type="button" onClick={() => onSelect({ type: 'edge', id: e.id })}>
                    {find(e.from).title} <em>{e.label}</em> {find(e.to).title}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    );
  }

  if (edge) {
    return (
      <div className="detail">
        {back}
        <p className="detail-meta">Relationship</p>
        <h3>{find(edge.from).title} <em>{edge.label}</em> {find(edge.to).title}</h3>
        <p>{edge.explain}</p>
        <h4>Check both ends</h4>
        <ul className="connections">
          {[edge.from, edge.to].map((id) => (
            <li key={id}><button type="button" onClick={() => onSelect({ type: 'node', id })}>Inspect {find(id).title} →</button></li>
          ))}
        </ul>
      </div>
    );
  }

  const key = find(guided ? guided.evidence : 'study');
  return (
    <div className="detail">
      <p className="detail-meta">{guided ? 'Key evidence for this step' : 'Where to begin'}</p>
      {!guided && <p>Pick anything on the map. The study in the middle is what every document leads back to.</p>}
      <div className="chips">{chip(key)}<EvidenceLabel label={key.label} /></div>
      <h3>{key.title}</h3>
      <Quote node={key} sources={sources} />
      <button type="button" className="button quiet" onClick={() => onSelect({ type: 'node', id: key.id })}>
        Inspect this evidence
      </button>
    </div>
  );
}
