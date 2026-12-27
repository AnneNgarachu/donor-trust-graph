import type { Kind } from './types';

const PATHS: Record<Kind, string> = {
  document: 'M5 2h7l4 4v12H5zM12 2v4h4M8 10h5M8 14h5',
  study: 'M7 2h6M8 2v6l-4 8a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l-4-8V2M6 13h8',
  person: 'M10 10a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM3 18c0-4 3-6 7-6s7 2 7 6',
  organisation: 'M4 18V3h8v15M12 8h4v10M2 18h16M7 6h2M7 9h2M7 12h2',
  correction: 'M4 16l1-4 9-9 3 3-9 9zM12 5l3 3M11 18h6',
};

export default function KindIcon({ kind, size = 18 }: { kind: Kind; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="kind-icon">
      <path d={PATHS[kind]} />
    </svg>
  );
}
