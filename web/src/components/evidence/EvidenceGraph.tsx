import {
  BaseEdge, EdgeLabelRenderer, Handle, MarkerType, Panel, Position, ReactFlow, ReactFlowProvider,
  getBezierPath, useReactFlow,
  type Edge, type EdgeProps, type Node, type NodeProps,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { useCallback, useEffect, useMemo, useRef } from 'react';
import KindIcon from './KindIcon';
import { KINDS, type Emphasis, type EvidenceItem, type Journey, type Relationship, type Selection } from './types';

type State = 'selected' | 'on' | 'muted' | 'plain';
type ItemNode = Node<{ item: EvidenceItem; state: State; onSelect: (s: Selection) => void }, 'evidence'>;
type LinkEdge = Edge<{ link: Relationship; state: State; onSelect: (s: Selection) => void }, 'link'>;

const NODE_WIDTH = 210;
const NODE_HEIGHT = 84;
const MARGIN = 28;
const SIDES = [Position.Top, Position.Right, Position.Bottom, Position.Left];
const LINE = { plain: '#6b7385', on: '#2b3ea8', selected: '#2b3ea8', muted: '#c9ced8' };

function EvidenceNode({ data }: NodeProps<ItemNode>) {
  const { item, state, onSelect } = data;
  return (
    <>
      {SIDES.map((side) => (
        <span key={side}>
          <Handle id={`s-${side}`} type="source" position={side} isConnectable={false} />
          <Handle id={`t-${side}`} type="target" position={side} isConnectable={false} />
        </span>
      ))}
      <button type="button" className="graph-node nopan" data-kind={item.kind} data-state={state}
        aria-pressed={state === 'selected'} onClick={() => onSelect({ type: 'node', id: item.id })}>
        <span className="node-kind"><KindIcon kind={item.kind} size={14} />{KINDS[item.kind]}</span>
        <strong>{item.title}</strong>
        <span className="node-meta">{item.meta}</span>
      </button>
    </>
  );
}

function LinkLine(props: EdgeProps<LinkEdge>) {
  const { link, state, onSelect } = props.data!;
  let [path, x, y] = getBezierPath(props);
  // Lines that fan into one item run straight first, so each label sits beside
  // its own starting item and the labels never stack.
  const lead = 126;
  if (props.sourcePosition === Position.Right && props.targetX - props.sourceX > lead) {
    const { sourceX, sourceY, targetX, targetY } = props;
    const bend = sourceX + lead;
    const mid = (bend + targetX) / 2;
    path = `M ${sourceX},${sourceY} L ${bend},${sourceY} C ${mid},${sourceY} ${mid},${targetY} ${targetX},${targetY}`;
    x = sourceX + lead / 2;
    y = sourceY;
  }
  return (
    <>
      <BaseEdge path={path} markerEnd={props.markerEnd} className={`link ${state}`} />
      <EdgeLabelRenderer>
        <button type="button" className="graph-link nodrag nopan" data-state={state}
          aria-pressed={state === 'selected'} aria-label={`Relationship: ${link.label}`}
          style={{ transform: `translate(-50%, -50%) translate(${x}px, ${y}px)` }}
          onClick={() => onSelect({ type: 'edge', id: link.id })}>
          {link.label}
        </button>
      </EdgeLabelRenderer>
    </>
  );
}

const nodeTypes = { evidence: EvidenceNode };
const edgeTypes = { link: LinkLine };

function sides(from: EvidenceItem, to: EvidenceItem) {
  if (Math.abs(to.x - from.x) < 100) {
    return to.y > from.y ? [Position.Bottom, Position.Top] : [Position.Top, Position.Bottom];
  }
  return to.x > from.x ? [Position.Right, Position.Left] : [Position.Left, Position.Right];
}

interface Props {
  journey: Journey;
  step: number;
  selection: Selection;
  emphasised: Emphasis;
  onSelect: (selection: Selection) => void;
}

function Canvas({ journey, step, selection, emphasised, onSelect }: Props) {
  const { fitBounds, zoomIn, zoomOut } = useReactFlow();
  const holder = useRef<HTMLDivElement>(null);
  const muting = emphasised.nodes.size > 0;

  const nodes: ItemNode[] = useMemo(
    () => journey.nodes.filter((n) => n.step <= step).map((item) => ({
      id: item.id,
      type: 'evidence',
      position: { x: item.x, y: item.y },
      data: {
        item,
        onSelect,
        state: selection?.id === item.id ? 'selected' : !muting ? 'plain' : emphasised.nodes.has(item.id) ? 'on' : 'muted',
      },
    })),
    [journey, step, selection, emphasised, muting, onSelect],
  );
  const edges: LinkEdge[] = useMemo(
    () => journey.edges.filter((e) => e.step <= step).map((link) => {
      const [source, target] = sides(
        journey.nodes.find((n) => n.id === link.from)!,
        journey.nodes.find((n) => n.id === link.to)!,
      );
      const state: State = selection?.id === link.id ? 'selected'
        : !muting ? 'plain' : emphasised.edges.has(link.id) ? 'on' : 'muted';
      return {
        id: link.id,
        type: 'link',
        source: link.from,
        target: link.to,
        sourceHandle: `s-${source}`,
        targetHandle: `t-${target}`,
        zIndex: state === 'muted' ? 0 : 1,
        markerEnd: { type: MarkerType.ArrowClosed, color: LINE[state], width: 20, height: 20, markerUnits: 'userSpaceOnUse' },
        data: { link, state, onSelect },
      };
    }),
    [journey, step, selection, emphasised, muting, onSelect],
  );

  // Fit the items visible at this step, from their layout positions, so the
  // result does not depend on when the browser has measured them.
  const fit = useCallback(() => {
    const shown = journey.nodes.filter((n) => n.step <= step);
    const x = Math.min(...shown.map((n) => n.x));
    const y = Math.min(...shown.map((n) => n.y));
    // The margin is part of the bounds, so edge items never touch the frame.
    fitBounds({
      x: x - MARGIN,
      y: y - MARGIN,
      width: Math.max(...shown.map((n) => n.x)) - x + NODE_WIDTH + 2 * MARGIN,
      height: Math.max(...shown.map((n) => n.y)) - y + NODE_HEIGHT + 2 * MARGIN,
    }, { padding: 0 });
  }, [journey, step, fitBounds]);

  useEffect(() => {
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(holder.current!);
    return () => observer.disconnect();
  }, [fit]);

  return (
    <div className="graph-canvas" ref={holder}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
        nodesDraggable={false} nodesConnectable={false} nodesFocusable={false} edgesFocusable={false}
        elementsSelectable={false} zoomOnScroll={false} panOnScroll={false} preventScrolling={false}
        minZoom={0.35} maxZoom={1.6} onPaneClick={() => onSelect(null)} aria-label="Evidence map">
        <Panel position="bottom-right" className="zoom">
          <button type="button" aria-label="Zoom in" onClick={() => zoomIn()}>+</button>
          <button type="button" aria-label="Zoom out" onClick={() => zoomOut()}>−</button>
          <button type="button" onClick={fit}>Fit</button>
        </Panel>
      </ReactFlow>
    </div>
  );
}

export default function EvidenceGraph(props: Props) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}
