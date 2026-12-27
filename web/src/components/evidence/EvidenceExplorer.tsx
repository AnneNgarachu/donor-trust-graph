import { useCallback, useEffect, useMemo, useState } from 'react';
import DetailPanel from './DetailPanel';
import EvidenceGraph from './EvidenceGraph';
import EvidenceList from './EvidenceList';
import KindIcon from './KindIcon';
import { KINDS, emphasis, type Journey, type Kind, type Selection, type Source } from './types';
import './evidence.css';

type Mode = 'guided' | 'free';

export default function EvidenceExplorer({ journey, sources }: { journey: Journey; sources: Source[] }) {
  const [mode, setMode] = useState<Mode>('guided');
  const [step, setStep] = useState(1);
  const [kind, setKind] = useState<Kind | null>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [view, setView] = useState<'map' | 'list'>('list');
  const last = journey.steps.length;
  const guided = mode === 'guided' ? journey.steps[step - 1] : null;
  const visibleUpTo = guided ? step : last;
  const select = useCallback((next: Selection) => setSelection(next), []);
  const emphasised = useMemo(
    // Muting is skipped when a step covers everything, as the first and last do.
    () => emphasis(journey, selection, guided && step > 1 && step < last ? guided.focus : null, guided ? null : kind),
    [journey, selection, guided, step, last, kind],
  );

  // The list is rendered first (and works without a map); wide screens switch to the map.
  useEffect(() => {
    if (window.matchMedia('(min-width: 62rem)').matches) setView('map');
    const asked = Number(new URLSearchParams(window.location.search).get('step'));
    if (Number.isInteger(asked) && asked >= 1 && asked <= last) setStep(asked);
  }, [last]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setSelection(null);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const go = (next: number) => {
    setStep(next);
    setSelection(null);
  };
  const changeMode = (next: Mode) => {
    setMode(next);
    setKind(null);
    setSelection(null);
  };
  const kinds = (Object.keys(KINDS) as Kind[]).filter((k) => journey.nodes.some((n) => n.kind === k && n.step <= visibleUpTo));

  return (
    <div className="explorer card">
      <div className="toolbar">
        <div className="segmented" role="group" aria-label="How to explore">
          <button type="button" aria-pressed={mode === 'guided'} onClick={() => changeMode('guided')}>Guided tour</button>
          <button type="button" aria-pressed={mode === 'free'} onClick={() => changeMode('free')}>Explore freely</button>
        </div>
        {guided && (
          <ol className="stepper" aria-label="Tour steps">
            {journey.steps.map((s) => (
              <li key={s.number}>
                <button type="button" aria-current={s.number === step ? 'step' : undefined} onClick={() => go(s.number)}>
                  <span className="step-number">{s.number}</span><span className="step-title">{s.title}</span>
                </button>
              </li>
            ))}
          </ol>
        )}
        <div className="segmented view" role="group" aria-label="View">
          <button type="button" aria-pressed={view === 'map'} onClick={() => setView('map')}>Map</button>
          <button type="button" aria-pressed={view === 'list'} onClick={() => setView('list')}>List</button>
        </div>
      </div>

      <div className="takeaway">
        <div aria-live="polite">
          <h2>{guided ? guided.takeaway : 'Everything on one map'}</h2>
          <p>{guided ? guided.text : `${journey.central_insight} Select any item or line to inspect it.`}</p>
        </div>
        {guided && (
          <div className="controls">
            <button type="button" className="button quiet" disabled={step === 1} onClick={() => go(step - 1)}>Back</button>
            {step < last
              ? <button type="button" className="button" onClick={() => go(step + 1)}>Next step</button>
              : <button type="button" className="button" onClick={() => changeMode('free')}>Explore freely</button>}
            <button type="button" className="reset" disabled={step === 1} onClick={() => go(1)}>Reset</button>
          </div>
        )}
      </div>

      {guided && step === last && (
        <ul className="implications">
          {journey.implications.map((item) => (
            <li key={item.title}><strong>{item.title}</strong><span>{item.text}</span></li>
          ))}
        </ul>
      )}

      <div className="legend" role={guided ? undefined : 'group'} aria-label={guided ? 'Legend' : 'Highlight by type'}>
        {!guided && <span className="legend-hint">Highlight:</span>}
        {kinds.map((k) => guided
          ? <span key={k} className="chip" data-kind={k}><KindIcon kind={k} size={15} />{KINDS[k]}</span>
          : (
            <button key={k} type="button" className="chip" data-kind={k} aria-pressed={kind === k}
              onClick={() => { setSelection(null); setKind(kind === k ? null : k); }}>
              <KindIcon kind={k} size={15} />{KINDS[k]}
            </button>
          ))}
      </div>

      {view === 'map' ? (
        <div className="stage">
          <EvidenceGraph journey={journey} step={visibleUpTo} selection={selection} emphasised={emphasised} onSelect={select} />
          <aside className="panel" aria-label="Details" aria-live="polite">
            <DetailPanel journey={journey} sources={sources} step={visibleUpTo} guided={guided} selection={selection} onSelect={select} />
          </aside>
        </div>
      ) : (
        <EvidenceList journey={journey} sources={sources} step={visibleUpTo} guided={guided} selection={selection}
          emphasised={emphasised} onSelect={select} />
      )}
    </div>
  );
}
