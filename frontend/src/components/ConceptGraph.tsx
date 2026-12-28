import { useMemo } from "react";
import { STATUS_META } from "../constants";
import type { ConceptNode, GraphNodeState, TopicPack } from "../types";

interface Props {
  topic: TopicPack;
  nodeStates: Record<string, GraphNodeState>;
  selectedNodeId: string | null;
  activeTargetNodeId: string | null;
  onSelectNode: (nodeId: string) => void;
}

interface PositionedNode {
  concept: ConceptNode;
  x: number;
  y: number;
  level: number;
}

const NODE_W = 166;
const NODE_H = 54;
const COL_GAP = 22;
const ROW_GAP = 42;
const PAD_X = 24;
const PAD_Y = 22;

function computeLayers(concepts: ConceptNode[]): {
  nodes: PositionedNode[];
  width: number;
  height: number;
} {
  const map = new Map(concepts.map((c) => [c.node_id, c]));
  const memo = new Map<string, number>();

  const getDepth = (id: string): number => {
    if (memo.has(id)) return memo.get(id)!;
    const node = map.get(id);
    if (!node || node.prerequisites.length === 0) {
      memo.set(id, 0);
      return 0;
    }
    const d = 1 + Math.max(...node.prerequisites.map((p) => getDepth(p)));
    memo.set(id, d);
    return d;
  };

  const levels = new Map<number, ConceptNode[]>();
  let maxLevel = 0;
  for (const c of concepts) {
    const lv = getDepth(c.node_id);
    maxLevel = Math.max(maxLevel, lv);
    if (!levels.has(lv)) levels.set(lv, []);
    levels.get(lv)!.push(c);
  }

  // Keep consistent horizontal order by priority desc
  for (const group of levels.values()) {
    group.sort((a, b) => b.priority - a.priority || a.label.localeCompare(b.label));
  }

  const maxCols = Math.max(...Array.from(levels.values()).map((g) => g.length), 1);
  const innerWidth = maxCols * NODE_W + (maxCols - 1) * COL_GAP;
  const width = innerWidth + PAD_X * 2;
  const height = (maxLevel + 1) * NODE_H + maxLevel * ROW_GAP + PAD_Y * 2;

  const nodes: PositionedNode[] = [];
  for (let lv = 0; lv <= maxLevel; lv++) {
    const group = levels.get(lv) ?? [];
    const rowWidth = group.length * NODE_W + Math.max(0, group.length - 1) * COL_GAP;
    const startX = (width - rowWidth) / 2;
    const y = PAD_Y + lv * (NODE_H + ROW_GAP);
    group.forEach((concept, idx) => {
      nodes.push({
        concept,
        x: startX + idx * (NODE_W + COL_GAP),
        y,
        level: lv,
      });
    });
  }
  return { nodes, width, height };
}

function wrapLabel(label: string, maxChars = 22): string[] {
  const words = label.split(" ");
  const lines: string[] = [];
  let current = "";
  for (const word of words) {
    const next = current ? `${current} ${word}` : word;
    if (next.length > maxChars && current) {
      lines.push(current);
      current = word;
    } else {
      current = next;
    }
  }
  if (current) lines.push(current);
  return lines.slice(0, 2);
}

export function ConceptGraph({
  topic,
  nodeStates,
  selectedNodeId,
  activeTargetNodeId,
  onSelectNode,
}: Props) {
  const layout = useMemo(() => computeLayers(topic.concepts), [topic]);
  const posMap = useMemo(
    () => new Map(layout.nodes.map((n) => [n.concept.node_id, n])),
    [layout]
  );

  const edges = useMemo(() => {
    const list: { from: PositionedNode; to: PositionedNode; key: string }[] = [];
    for (const target of layout.nodes) {
      for (const preId of target.concept.prerequisites) {
        const src = posMap.get(preId);
        if (src) {
          list.push({ from: src, to: target, key: `${preId}->${target.concept.node_id}` });
        }
      }
    }
    return list;
  }, [layout, posMap]);

  return (
    <div className="graph-canvas-wrap">
      <svg
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        className="concept-graph-svg"
        role="img"
        aria-label={`Live concept graph for ${topic.title}`}
      >
        <defs>
          <marker
            id="rt-arrow"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
          </marker>
        </defs>

        {edges.map(({ from, to, key }) => {
          const x1 = from.x + NODE_W / 2;
          const y1 = from.y + NODE_H;
          const x2 = to.x + NODE_W / 2;
          const y2 = to.y - 3;
          const midY = (y1 + y2) / 2;
          const d = `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`;
          return (
            <path
              key={key}
              d={d}
              fill="none"
              stroke="#cbd5e1"
              strokeWidth={1.6}
              markerEnd="url(#rt-arrow)"
            />
          );
        })}

        {layout.nodes.map(({ concept, x, y }) => {
          const st = nodeStates[concept.node_id];
          const status = st?.status ?? "unexplored";
          const meta = STATUS_META[status];
          const isSelected = selectedNodeId === concept.node_id;
          const isActiveTarget = activeTargetNodeId === concept.node_id;
          const lines = wrapLabel(concept.label);
          const probes = st?.probe_count ?? 0;

          return (
            <g
              key={concept.node_id}
              transform={`translate(${x}, ${y})`}
              className="graph-node-group"
              onClick={() => onSelectNode(concept.node_id)}
              style={{ cursor: "pointer" }}
            >
              {isActiveTarget && (
                <rect
                  x={-4}
                  y={-4}
                  width={NODE_W + 8}
                  height={NODE_H + 8}
                  rx={12}
                  fill="none"
                  stroke="#0d9488"
                  strokeWidth={2}
                  strokeDasharray="4 3"
                  opacity={0.8}
                />
              )}
              <rect
                width={NODE_W}
                height={NODE_H}
                rx={9}
                fill={meta.bg}
                stroke={isSelected ? "#0f2537" : meta.border}
                strokeWidth={isSelected ? 2.4 : 1.5}
              />
              <circle cx={13} cy={14} r={4} fill={meta.dot} />
              <text
                x={NODE_W - 10}
                y={17}
                textAnchor="end"
                fontSize="9.5"
                fontFamily="JetBrains Mono, monospace"
                fill={meta.text}
                opacity={0.85}
              >
                {probes}/{topic.max_probes_per_node}
              </text>
              {lines.length === 1 ? (
                <text
                  x={NODE_W / 2}
                  y={36}
                  textAnchor="middle"
                  fontSize="11.5"
                  fontWeight={600}
                  fill="#0f2537"
                >
                  {lines[0]}
                </text>
              ) : (
                <>
                  <text
                    x={NODE_W / 2}
                    y={30}
                    textAnchor="middle"
                    fontSize="10.8"
                    fontWeight={600}
                    fill="#0f2537"
                  >
                    {lines[0]}
                  </text>
                  <text
                    x={NODE_W / 2}
                    y={43}
                    textAnchor="middle"
                    fontSize="10.8"
                    fontWeight={600}
                    fill="#0f2537"
                  >
                    {lines[1]}
                  </text>
                </>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
