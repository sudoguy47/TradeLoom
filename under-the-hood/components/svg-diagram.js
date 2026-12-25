import { esc } from './learning-drawer.js';

function edgePath(a, b) {
  const ax = a.x + a.w / 2;
  const ay = a.y + a.h / 2;
  const bx = b.x + b.w / 2;
  const by = b.y + b.h / 2;

  const dx = bx - ax;
  const dy = by - ay;

  let sx = ax;
  let sy = ay;
  let tx = bx;
  let ty = by;

  if (Math.abs(dx) >= Math.abs(dy)) {
    sx = dx >= 0 ? a.x + a.w : a.x;
    tx = dx >= 0 ? b.x : b.x + b.w;
    const mx = (sx + tx) / 2;
    const isFlat = Math.abs(sy - ty) < 8;
    return {
      d: `M ${sx} ${sy} C ${mx} ${sy}, ${mx} ${ty}, ${tx} ${ty}`,
      lx: mx,
      ly: isFlat ? sy - 16 : (sy + ty) / 2,
    };
  }

  sy = dy >= 0 ? a.y + a.h : a.y;
  ty = dy >= 0 ? b.y : b.y + b.h;
  const my = (sy + ty) / 2;
  return {
    d: `M ${sx} ${sy} C ${sx} ${my}, ${tx} ${my}, ${tx} ${ty}`,
    lx: (sx + tx) / 2,
    ly: my,
  };
}

function statusStroke(status) {
  if (status === 'implemented') return 'var(--unslop-color-success)';
  if (status === 'disabled') return 'var(--unslop-color-warning)';
  if (status === 'partial') return 'var(--unslop-color-info)';
  return 'var(--unslop-color-text-muted)';
}

export function renderInteractiveSvg({
  id,
  width,
  height,
  nodes,
  edges,
  selectedId,
  animate = true,
  ariaLabel = 'Interactive architecture diagram',
}) {
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const markerId = `${id}-arrow`;
  const markerOptId = `${id}-arrow-opt`;

  const edgeLabels = [];

  const edgeMarkup = edges
    .map((e) => {
      const a = byId[e.from];
      const b = byId[e.to];
      if (!a || !b) return '';
      const { d, lx, ly } = edgePath(a, b);
      const isRelated = selectedId && (e.from === selectedId || e.to === selectedId);
      const cls = [
        'svg-edge',
        e.type === 'optional' ? 'edge-optional' : 'edge-primary',
        isRelated ? 'edge-active' : '',
      ]
        .filter(Boolean)
        .join(' ');
      const pulseCls = e.type === 'optional' ? 'svg-flow-pulse pulse-warning' : isRelated ? 'svg-flow-pulse pulse-accent' : 'svg-flow-pulse';

      if (e.label) {
        const labelText = e.label;
        const pillW = Math.max(40, labelText.length * 5.6 + 12);
        const pillH = 15;
        edgeLabels.push(`
          <g pointer-events="none">
            <rect x="${(lx - pillW / 2).toFixed(1)}" y="${(ly - pillH / 2 - 2).toFixed(1)}" width="${pillW.toFixed(1)}" height="${pillH}" rx="3" fill="var(--unslop-color-background)" stroke="${isRelated ? 'var(--accent-border)' : 'var(--unslop-color-border)'}" stroke-width="0.9" />
            <text x="${lx.toFixed(1)}" y="${(ly + 1).toFixed(1)}" text-anchor="middle" fill="${isRelated ? 'var(--unslop-color-text)' : 'var(--unslop-color-text-muted)'}" font-size="8.5" font-family="var(--unslop-font-mono)">${esc(labelText)}</text>
          </g>
        `);
      }

      return `
        <g>
          <path d="${d}" class="${cls}" marker-end="url(#${e.type === 'optional' ? markerOptId : markerId})" />
          ${animate ? `<path d="${d}" class="${pulseCls}" />` : ''}
        </g>
      `;
    })
    .join('');

  const nodeMarkup = nodes
    .map((n) => {
      const selected = n.id === selectedId;
      const cls = [
        'svg-node',
        selected ? 'is-selected' : '',
        n.status === 'disabled' ? 'node-disabled' : '',
      ]
        .filter(Boolean)
        .join(' ');
      const dotColor = statusStroke(n.status);
      return `
        <g class="${cls}" data-node-id="${esc(n.id)}" role="button" tabindex="0" aria-label="${esc(n.title)} — ${esc(n.sub || '')}" aria-pressed="${selected ? 'true' : 'false'}">
          <rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="6" class="svg-node-box" />
          <circle cx="${n.x + 12}" cy="${n.y + 20}" r="3.5" fill="${dotColor}" />
          <text x="${n.x + 22}" y="${n.y + 24}" class="svg-node-title">${esc(n.title)}</text>
          <text x="${n.x + 12}" y="${n.y + 44}" class="svg-node-sub">${esc(n.sub || '')}</text>
        </g>
      `;
    })
    .join('');

  return `
    <div class="diagram-canvas">
      <svg class="diagram-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(ariaLabel)}">
        <defs>
          <marker id="${markerId}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="var(--unslop-color-info)" />
          </marker>
          <marker id="${markerOptId}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="var(--unslop-color-warning)" />
          </marker>
        </defs>
        ${edgeMarkup}
        ${nodeMarkup}
        ${edgeLabels.join('')}
      </svg>
    </div>
  `;
}

export function bindSvgNodeSelection(container, onSelect) {
  container.querySelectorAll('[data-node-id]').forEach((el) => {
    const pick = () => onSelect(el.getAttribute('data-node-id'));
    el.addEventListener('click', pick);
    el.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        pick();
      }
    });
  });
}
