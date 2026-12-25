export function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function fmtInline(str) {
  return esc(str).replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
}

export function statusPill(status) {
  const map = {
    implemented: { cls: 'pill-implemented', label: 'Implemented' },
    disabled: { cls: 'pill-disabled', label: 'Configured-Disabled' },
    partial: { cls: 'pill-partial', label: 'Partial / Nuance' },
    planned: { cls: 'pill-planned', label: 'Planned / Offline' },
    critical: { cls: 'pill-danger', label: 'Critical' },
    high: { cls: 'pill-danger', label: 'High' },
    medium: { cls: 'pill-disabled', label: 'Medium' },
    low: { cls: 'pill-info', label: 'Low' },
    pass: { cls: 'pill-implemented', label: 'PASS' },
    potential_discrepancy: { cls: 'pill-danger', label: 'POTENTIAL DISCREPANCY' },
    review_required: { cls: 'pill-disabled', label: 'REVIEW REQUIRED' },
    insufficient_evidence: { cls: 'pill-info', label: 'INSUFFICIENT EVIDENCE' },
  };
  const meta = map[status] || { cls: 'pill-planned', label: status || 'Unknown' };
  return `<span class="pill ${meta.cls}"><span class="pill-dot"></span>${esc(meta.label)}</span>`;
}

export function renderLearningInspector(item) {
  if (!item) {
    return `<div class="learning-panel"><div class="panel-body" style="color:var(--unslop-color-text-muted);">Select a component to inspect its internal design in Bangla + English.</div></div>`;
  }

  const L = item.learning || {};
  const files = (item.files || []).map((f) => `<span class="file-chip">${esc(f)}</span>`).join('');
  const extraRows = [];

  if (item.whyNecessary) {
    extraRows.push(`<div class="io-box"><div class="io-label">Why Necessary</div><div class="io-value">${esc(item.whyNecessary)}</div></div>`);
  }
  if (item.errors || item.recovery) {
    extraRows.push(
      `<div class="io-box"><div class="io-label">Errors & Fallback</div><div class="io-value"><strong>Errors:</strong> ${esc(item.errors || '—')}<br/><strong>Recovery:</strong> ${esc(item.recovery || '—')}</div></div>`
    );
  }

  return `
    <div class="learning-panel">
      <div class="learning-header">
        <div class="learning-title-row">
          <h3 class="learning-title">${esc(item.title || item.name)}</h3>
          ${statusPill(item.status || 'implemented')}
        </div>
        ${item.sub || item.tech ? `<div class="mono" style="font-size:12px;color:var(--unslop-color-text-muted);">${esc(item.sub || item.tech)}</div>` : ''}
        ${files ? `<div class="file-list" aria-label="Source files">${files}</div>` : ''}
      </div>

      ${(item.input || item.output) ? `
      <div class="io-strip">
        <div class="io-box">
          <div class="io-label">Input Data</div>
          <div class="io-value">${esc(item.input || '—')}</div>
        </div>
        <div class="io-box">
          <div class="io-label">Output Produced</div>
          <div class="io-value">${esc(item.output || '—')}</div>
        </div>
        ${extraRows.join('')}
      </div>` : ''}

      <div class="learning-qa-list">
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">01</span>সহজ ভাষায় এটি কী?</div>
          <p class="qa-a">${fmtInline(L.simple)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">02</span>বাস্তবে এটি কী কাজ করে?</div>
          <p class="qa-a">${fmtInline(L.realWork)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">03</span>TradeLoom-এ কেন ব্যবহার করা হয়েছে?</div>
          <p class="qa-a">${fmtInline(L.whyTradeLoom)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">04</span>কীভাবে কাজ করে?</div>
          <p class="qa-a">${fmtInline(L.howItWorks)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">05</span>কোন technology ব্যবহার করা হয়েছে?</div>
          <p class="qa-a mono" style="font-size:12px;">${fmtInline(L.technology)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">06</span>কোন component-এর সাথে যুক্ত?</div>
          <p class="qa-a">${fmtInline(L.connectedTo)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">07</span>একটি বাস্তব উদাহরণ</div>
          <p class="qa-a">${fmtInline(L.example)}</p>
        </div>
        <div class="qa-item">
          <div class="qa-q"><span class="qa-num">08</span>Technical interview-এ কীভাবে ব্যাখ্যা করব?</div>
          <div class="qa-interview">
            <p class="qa-a">${fmtInline(L.interview)}</p>
          </div>
        </div>
      </div>
    </div>
  `;
}
