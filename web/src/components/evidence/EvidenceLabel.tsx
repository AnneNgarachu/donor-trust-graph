import type { EvidenceLabelName } from './types';

export default function EvidenceLabel({ label }: { label: EvidenceLabelName }) {
  return <span className="evidence-label" data-label={label}>{label}</span>;
}
