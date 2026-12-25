import { HERO_METRICS, STATUS_LEGEND, SYSTEM_OVERVIEW_EDGES, SYSTEM_OVERVIEW_NODES } from '../data/inventory.js';
import { DOCUMENT_FIELD_CATALOG, OCR_EDGES, OCR_MOCK_BOXES, OCR_PIPELINE_NODES, PIPELINE_STAGES } from '../data/pipeline.js';
import { DOC_RELATIONSHIP_EDGES, DOC_RELATIONSHIP_NODES, IMPLEMENTED_RULES, RULE_SIMULATOR_SCENARIOS } from '../data/rules.js';
import { esc, renderLearningInspector, statusPill } from './learning-drawer.js';
import { bindSvgNodeSelection, renderInteractiveSvg } from './svg-diagram.js';

export function renderHero() {
  return `
    <section class="hero-panel" aria-label="TradeLoom Under the Hood Introduction">
      <div>
        <div class="hero-eyebrow">
          <span>TRADELOOM · INTERACTIVE ENGINEERING EXPLORER</span>
        </div>
        <h1 class="hero-title">TradeLoom — Under the Hood</h1>
        <p class="hero-desc">
          TradeLoom কীভাবে ভেতর থেকে কাজ করে তার সম্পূর্ণ source-code-verified ইন্টারেক্টিভ লার্নিং এনভায়রনমেন্ট।
          যেকোনো component, pipeline stage, OCR bounding box, UCP 600 রুল বা API endpoint-এ ক্লিক করুন—সহজ বাংলায় (English technical terms সহ) এর ইঞ্জিনিয়ারিং ডিজাইন ও interview ব্যাখ্যা দেখুন।
        </p>
        <div class="hero-actions">
          <a href="#overview" class="btn btn-primary">Explore System Overview</a>
          <a href="#simulation" class="btn">Run Document Journey</a>
          <button type="button" class="btn" id="hero-pres-btn">Open Presentation Mode</button>
        </div>
      </div>

      <div class="hero-metrics">
        ${HERO_METRICS.map(
          (m) => `
          <div class="metric-cell">
            <div class="metric-val tabular">${esc(m.value)}</div>
            <div class="metric-label">${esc(m.label)}</div>
          </div>`
        ).join('')}
      </div>

      <div class="status-legend">
        <span class="mono" style="color:var(--unslop-color-text);">VERIFIED STATUS LEGEND:</span>
        ${STATUS_LEGEND.map((s) => `<span class="pill ${s.cls}"><span class="pill-dot"></span>${esc(s.label)}</span>`).join('')}
      </div>
    </section>
  `;
}

export function mountOverviewSection(root) {
  let selectedId = 'rule_engine';
  let animateFlow = true;

  function render() {
    const selected = SYSTEM_OVERVIEW_NODES.find((n) => n.id === selectedId) || SYSTEM_OVERVIEW_NODES[0];
    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 01 · SYSTEM OVERVIEW</div>
          <h2 class="section-title">Complete Verified TradeLoom Architecture</h2>
          <p class="section-subtitle">
            শুধুমাত্র কোডবেজে বাস্তবে বিদ্যমান component ও ডেটা-ফ্লো দেখানো হয়েছে। সলিড নীল লাইন সক্রিয় ডিফল্ট ফ্লো এবং ড্যাশড হলুদ লাইন optional/configured-disabled পাথ নির্দেশ করে। যেকোনো ব্লকে ক্লিক করুন।
          </p>
        </div>
        <div class="filter-bar">
          <button type="button" class="btn btn-sm" id="ov-toggle-anim">${animateFlow ? 'Pause Flow Pulse' : 'Play Flow Pulse'}</button>
        </div>
      </div>

      <div class="workbench-split">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Interactive Topology · Click any node to inspect</span>
            <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">10 Verified Subsystems · 14 Real Connections</span>
          </div>
          <div id="ov-svg-host">
            ${renderInteractiveSvg({
              id: 'sys-overview',
              width: 1170,
              height: 338,
              nodes: SYSTEM_OVERVIEW_NODES,
              edges: SYSTEM_OVERVIEW_EDGES,
              selectedId,
              animate: animateFlow,
              ariaLabel: 'TradeLoom complete system architecture diagram',
            })}
          </div>
        </div>

        <div>${renderLearningInspector(selected)}</div>
      </div>
    `;

    root.querySelector('#ov-toggle-anim').addEventListener('click', () => {
      animateFlow = !animateFlow;
      render();
    });
    bindSvgNodeSelection(root.querySelector('#ov-svg-host'), (id) => {
      selectedId = id;
      render();
    });
  }

  render();
}

export function mountPipelineSection(root) {
  let activeIdx = 0;
  let playing = false;
  let timer = null;
  let selectedDocType = 'lc';

  function stopTimer() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    playing = false;
  }

  function render() {
    const stage = PIPELINE_STAGES[activeIdx];
    const docSchema = DOCUMENT_FIELD_CATALOG.find((d) => d.type === selectedDocType) || DOCUMENT_FIELD_CATALOG[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 02 · DOCUMENT PROCESSING PIPELINE</div>
          <h2 class="section-title">10-Stage Verified Trade Document Journey</h2>
          <p class="section-subtitle">
            <code>routers/documents.py</code>, <code>services/extraction.py</code>, <code>services/audit_service.py</code> এবং <code>services/comparison.py</code> থেকে যাচাইকৃত প্রকৃত ক্রম। Play চাপুন অথবা প্রতিটি ধাপে ক্লিক করে Input, Processing, Output, Error ও Fallback দেখুন।
          </p>
        </div>
        <div class="filter-bar">
          <button type="button" class="btn btn-sm" id="pipe-prev" ${activeIdx === 0 ? 'disabled' : ''}>← Prev</button>
          <button type="button" class="btn btn-sm btn-primary" id="pipe-play">${playing ? 'Pause Sequence' : 'Animate Pipeline'}</button>
          <button type="button" class="btn btn-sm" id="pipe-next" ${activeIdx === PIPELINE_STAGES.length - 1 ? 'disabled' : ''}>Next →</button>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">Stage <span class="mono tabular">${esc(stage.index)} / 10</span> · ${esc(stage.name)}</span>
          ${statusPill(stage.status)}
        </div>
        <div class="pipeline-track" role="tablist" aria-label="Document processing pipeline stages">
          ${PIPELINE_STAGES.map(
            (s, i) => `
            <button type="button" class="stage-node ${i === activeIdx ? 'active' : i < activeIdx ? 'visited' : ''}" data-stage-idx="${i}" role="tab" aria-selected="${i === activeIdx}">
              <span class="stage-index tabular">${esc(s.index)}</span>
              <span class="stage-name">${esc(s.short)}</span>
              <span class="stage-tech">${esc(s.tech)}</span>
            </button>`
          ).join('')}
        </div>
      </div>

      <div class="workbench-split">
        <div>${renderLearningInspector(stage)}</div>

        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Supported Extracted Fields · 7 Trade Document Types</span>
            <span class="mono tabular" style="font-size:11px;color:var(--unslop-color-text-muted);">${esc(docSchema.count)}</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;">
            <div class="tab-strip" role="tablist">
              ${DOCUMENT_FIELD_CATALOG.map(
                (d) => `<button type="button" class="tab-btn ${d.type === selectedDocType ? 'active' : ''}" data-doc-type="${esc(d.type)}">${esc(d.title)}</button>`
              ).join('')}
            </div>
            <div style="font-size:12px;color:var(--unslop-color-text-muted);">
              <strong style="color:var(--unslop-color-text);">Extractor:</strong> <span class="mono">${esc(docSchema.extractor)}</span><br/>
              <strong style="color:var(--unslop-color-text);">Method:</strong> ${esc(docSchema.method)}
            </div>
            <div class="file-list">
              ${docSchema.fields.map((f) => `<span class="file-chip" style="color:var(--unslop-color-text);">${esc(f)}</span>`).join('')}
            </div>
            <div style="font-size:12px;color:var(--unslop-color-text-muted);border-top:1px solid var(--unslop-color-border);padding-top:12px;">
              <strong>Stage Processing Details:</strong> ${esc(stage.processing)}
            </div>
          </div>
        </div>
      </div>
    `;

    root.querySelectorAll('[data-stage-idx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        stopTimer();
        activeIdx = Number(btn.getAttribute('data-stage-idx'));
        render();
      });
    });

    root.querySelector('#pipe-prev').addEventListener('click', () => {
      stopTimer();
      activeIdx = Math.max(0, activeIdx - 1);
      render();
    });
    root.querySelector('#pipe-next').addEventListener('click', () => {
      stopTimer();
      activeIdx = Math.min(PIPELINE_STAGES.length - 1, activeIdx + 1);
      render();
    });
    root.querySelector('#pipe-play').addEventListener('click', () => {
      if (playing) {
        stopTimer();
        render();
      } else {
        playing = true;
        timer = setInterval(() => {
          activeIdx = (activeIdx + 1) % PIPELINE_STAGES.length;
          render();
        }, 2100);
        render();
      }
    });
    root.querySelectorAll('[data-doc-type]').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedDocType = btn.getAttribute('data-doc-type');
        render();
      });
    });
  }

  render();
}

export function mountOcrSection(root) {
  let selectedNodeId = 'ocr_preprocess';
  let selectedBoxId = 'total';
  let showRawScan = false;

  function render() {
    const node = OCR_PIPELINE_NODES.find((n) => n.id === selectedNodeId) || OCR_PIPELINE_NODES[0];
    const box = OCR_MOCK_BOXES.find((b) => b.id === selectedBoxId) || OCR_MOCK_BOXES[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 03 · OCR DEEP DIVE</div>
          <h2 class="section-title">How TradeLoom Reads Scanned Trade Documents</h2>
          <p class="section-subtitle">
            OCR (Optical Character Recognition) হলো এমন একটি প্রযুক্তি, যা scanned PDF বা image থেকে text শনাক্ত করে। TradeLoom-এ এটি <code>PyMuPDF</code> (&lt;40 char threshold), <code>OpenCV</code> (Otsu deskew + LAB CLAHE), এবং <code>rapidocr-onnxruntime</code> দিয়ে চলে।
          </p>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">OCR Pipeline · Click any stage to inspect</span>
          <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">rapidocr-onnxruntime · 200 DPI · CPU ONNX</span>
        </div>
        <div id="ocr-svg-host">
          ${renderInteractiveSvg({
            id: 'ocr-flow',
            width: 1018,
            height: 148,
            nodes: OCR_PIPELINE_NODES,
            edges: OCR_EDGES,
            selectedId: selectedNodeId,
            animate: true,
            ariaLabel: 'TradeLoom OCR processing stages diagram',
          })}
        </div>
      </div>

      <div class="workbench-split">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Interactive Bounding-Box Inspector · Scanned Commercial Invoice (Illustrative)</span>
            <button type="button" class="btn btn-sm" id="ocr-toggle-scan">
              ${showRawScan ? 'Apply OpenCV Deskew + CLAHE' : 'Preview Raw Skewed Scan (-1.9°)'}
            </button>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;">
            <div class="ocr-canvas-wrap">
              <div class="ocr-doc-sheet ${showRawScan ? 'is-raw-skew' : ''}" aria-label="Mock scanned commercial invoice with interactive bounding boxes">
                <svg viewBox="0 0 620 430" width="100%" height="100%" style="display:block;">
                  <rect x="0" y="0" width="620" height="430" fill="var(--unslop-color-surface-elevated)" />
                  <text x="28" y="42" fill="var(--unslop-color-text)" font-size="16" font-weight="600" font-family="var(--unslop-font-sans)">COMMERCIAL INVOICE</text>
                  <text x="28" y="60" fill="var(--unslop-color-text-muted)" font-size="10" font-family="var(--unslop-font-mono)">Page 1 of 1 · Scanned 200 DPI (1654×2339 px)</text>
                  <line x1="28" y1="74" x2="592" y2="74" stroke="var(--unslop-color-border)" stroke-width="1" />

                  <text x="415" y="54" fill="var(--unslop-color-text)" font-size="11" font-family="var(--unslop-font-mono)">INV-2026-0042</text>
                  <text x="415" y="96" fill="var(--unslop-color-text)" font-size="11" font-family="var(--unslop-font-mono)">LC-2026-00117</text>

                  <text x="44" y="106" fill="var(--unslop-color-text-muted)" font-size="9" font-family="var(--unslop-font-mono)">EXPORTER / BENEFICIARY</text>
                  <text x="44" y="136" fill="var(--unslop-color-text)" font-size="12">Apex Knitwear Exports Ltd.</text>

                  <text x="44" y="160" fill="var(--unslop-color-text-muted)" font-size="9" font-family="var(--unslop-font-mono)">BUYER / APPLICANT</text>
                  <text x="44" y="190" fill="var(--unslop-color-text)" font-size="12">Nordic Apparel Imports GmbH</text>

                  <line x1="28" y1="226" x2="592" y2="226" stroke="var(--unslop-color-border)" stroke-width="1" />
                  <text x="44" y="242" fill="var(--unslop-color-text-muted)" font-size="9" font-family="var(--unslop-font-mono)">DESCRIPTION OF GOODS</text>
                  <text x="410" y="242" fill="var(--unslop-color-text-muted)" font-size="9" font-family="var(--unslop-font-mono)">QUANTITY</text>
                  <text x="515" y="242" fill="var(--unslop-color-text-muted)" font-size="9" font-family="var(--unslop-font-mono)">UNIT</text>

                  <text x="44" y="272" fill="var(--unslop-color-text)" font-size="11.5">100% Cotton Knitted Men T-Shirts, 180 GSM</text>
                  <text x="410" y="272" fill="var(--unslop-color-text)" font-size="11.5" font-family="var(--unslop-font-mono)">10,000 PCS</text>
                  <text x="515" y="272" fill="var(--unslop-color-text)" font-size="11.5" font-family="var(--unslop-font-mono)">$5.20</text>

                  <line x1="28" y1="316" x2="592" y2="316" stroke="var(--unslop-color-border)" stroke-width="1" />
                  <text x="44" y="356" fill="var(--unslop-color-text-muted)" font-size="10" font-family="var(--unslop-font-mono)">PORT OF LOADING: CHITTAGONG · INCOTERMS: FOB</text>
                  <text x="415" y="356" fill="var(--unslop-color-text)" font-size="13" font-weight="600" font-family="var(--unslop-font-mono)">USD 52,000.00</text>
                </svg>

                ${OCR_MOCK_BOXES.map(
                  (b) => `
                  <button
                    type="button"
                    class="ocr-bbox ${b.id === selectedBoxId ? 'active' : ''} ${b.validationStatus === 'needs_review' ? 'bbox-warn' : ''}"
                    style="left:${b.rectPct.left}%;top:${b.rectPct.top}%;width:${b.rectPct.width}%;height:${b.rectPct.height}%;"
                    data-bbox-id="${esc(b.id)}"
                    aria-label="${esc(b.field)}: ${esc(b.raw)}"
                  >
                    <span class="ocr-bbox-tag">${esc(b.field)}</span>
                  </button>`
                ).join('')}
              </div>
            </div>

            <div class="panel" style="background-color:var(--unslop-color-background);">
              <div class="panel-header">
                <span class="panel-title mono">${esc(box.field)}</span>
                ${statusPill(box.validationStatus === 'verified' ? 'implemented' : 'disabled')}
              </div>
              <div class="panel-body" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;font-size:12px;">
                <div><span style="color:var(--unslop-color-text-muted);">Raw OCR Text:</span><br/><code class="mono">${esc(box.raw)}</code></div>
                <div><span style="color:var(--unslop-color-text-muted);">Normalized Value:</span><br/><code class="mono">${esc(box.normalized)}</code></div>
                <div><span style="color:var(--unslop-color-text-muted);">200-DPI BBox [x0,y0,x1,y1]:</span><br/><code class="mono tabular">[${box.bbox200.join(', ')}]</code></div>
                <div><span style="color:var(--unslop-color-text-muted);">RapidOCR Box Conf / Match:</span><br/><code class="mono tabular">${box.ocrConf} · ${esc(box.matchType)}</code></div>
                <div style="grid-column:1 / -1;color:var(--unslop-color-text-muted);border-top:1px solid var(--unslop-color-border);padding-top:8px;">
                  ${esc(box.note)}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div>${renderLearningInspector(node)}</div>
      </div>
    `;

    bindSvgNodeSelection(root.querySelector('#ocr-svg-host'), (id) => {
      selectedNodeId = id;
      render();
    });
    root.querySelector('#ocr-toggle-scan').addEventListener('click', () => {
      showRawScan = !showRawScan;
      render();
    });
    root.querySelectorAll('[data-bbox-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedBoxId = btn.getAttribute('data-bbox-id');
        render();
      });
    });
  }

  render();
}

export function mountRulesSection(root) {
  let activeScenarioId = 'AMT-001';
  let scenarioValues = {};
  let categoryFilter = 'all';
  let selectedRuleId = 'AMT-001';

  RULE_SIMULATOR_SCENARIOS.forEach((sc) => {
    scenarioValues[sc.id] = Object.fromEntries(sc.fields.map((f) => [f.key, f.value]));
  });

  function render() {
    const scenario = RULE_SIMULATOR_SCENARIOS.find((s) => s.id === activeScenarioId) || RULE_SIMULATOR_SCENARIOS[0];
    const evalResult = scenario.evaluate(scenarioValues[scenario.id]);
    const filteredRules = IMPLEMENTED_RULES.filter((r) => categoryFilter === 'all' || r.category === categoryFilter);
    const activeRule = IMPLEMENTED_RULES.find((r) => r.id === selectedRuleId) || IMPLEMENTED_RULES[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 04 · TRADE COMPLIANCE RULE ENGINE</div>
          <h2 class="section-title">Deterministic UCP 600 &amp; ISBP 821 Engine (22 Rules + 2 Checks)</h2>
          <p class="section-subtitle">
            <strong>UCP 600</strong> (Uniform Customs and Practice for Documentary Credits) হলো ICC-র আন্তর্জাতিক ব্যাংকিং আইন এবং <strong>ISBP 821</strong> হলো ব্যাংক এক্সামিনারদের প্র্যাকটিক্যাল চেকলিস্ট। নিচের ২২টি রুল ও ২টি structural check সম্পূর্ণ LLM-মুক্ত Python কোডে চলে।
          </p>
        </div>
      </div>

      <div class="workbench-split">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">7-Document Cross-Verification Topology (LC at Center)</span>
            <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">ComparisonContext · Latest Version per Type</span>
          </div>
          ${renderInteractiveSvg({
            id: 'doc-rel-graph',
            width: 904,
            height: 324,
            nodes: DOC_RELATIONSHIP_NODES,
            edges: DOC_RELATIONSHIP_EDGES,
            selectedId: 'doc_lc',
            animate: true,
            ariaLabel: 'Seven trade document compliance relationship graph',
          })}
        </div>

        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Interactive Rule Execution Sandbox</span>
            <span class="pill pill-info"><span class="pill-dot"></span>Illustrative Inputs · Real Rule Logic</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:14px;">
            <div class="filter-bar">
              <label for="rule-sc-select" class="sr-only">Select rule scenario</label>
              <select id="rule-sc-select" class="select" style="width:100%;">
                ${RULE_SIMULATOR_SCENARIOS.map(
                  (s) => `<option value="${esc(s.id)}" ${s.id === activeScenarioId ? 'selected' : ''}>${esc(s.name)}</option>`
                ).join('')}
              </select>
            </div>
            <p class="prose-measure" style="margin:0;font-size:13px;color:var(--unslop-color-text-muted);">${esc(scenario.descriptionBn)}</p>
            <div class="rule-sandbox-grid">
              ${scenario.fields
                .map(
                  (f) => `
                  <div class="field-group">
                    <label for="sim-f-${esc(f.key)}">${esc(f.label)}</label>
                    <input
                      id="sim-f-${esc(f.key)}"
                      class="input tabular"
                      type="${esc(f.type)}"
                      value="${esc(scenarioValues[scenario.id][f.key])}"
                      data-sim-field="${esc(f.key)}"
                    />
                  </div>`
                )
                .join('')}
            </div>

            <div class="panel" style="background-color:var(--unslop-color-background);">
              <div class="panel-header">
                <span class="panel-title mono">Deterministic Verdict · ${esc(scenario.ref)}</span>
                ${statusPill(evalResult.outcome)}
              </div>
              <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:12px;">
                <div class="code-block">${esc(evalResult.formula)}</div>
                <div><strong>Finding Output:</strong> ${esc(evalResult.finding)}</div>
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                  <span class="mono" style="color:var(--unslop-color-text-muted);">Source: ${esc(scenario.file)}</span>
                  ${evalResult.severity !== 'none' ? statusPill(evalResult.severity) : '<span class="pill pill-implemented"><span class="pill-dot"></span>No Finding Created</span>'}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">All 22 Implemented Rules + 2 Structural Checks (Source-Code Verified)</span>
          <div class="tab-strip">
            ${['all', 'financial', 'goods', 'party', 'reference', 'date', 'shipment', 'insurance', 'document', 'structural']
              .map(
                (cat) => `<button type="button" class="tab-btn ${categoryFilter === cat ? 'active' : ''}" data-rule-cat="${cat}">${cat}</button>`
              )
              .join('')}
          </div>
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Rule ID</th>
                <th>Compliance Rule</th>
                <th>UCP 600 / ISBP 821</th>
                <th>Default Severity</th>
                <th>Deterministic Logic</th>
                <th>Implementation File</th>
              </tr>
            </thead>
            <tbody>
              ${filteredRules
                .map(
                  (r) => `
                  <tr class="${r.id === selectedRuleId ? 'selected' : ''}" data-rule-row="${esc(r.id)}">
                    <td class="mono tabular" style="font-weight:600;color:var(--unslop-color-info);">${esc(r.id)}</td>
                    <td>${esc(r.title)}</td>
                    <td class="mono">${esc(r.ref)}</td>
                    <td>${statusPill(r.severity)}</td>
                    <td class="mono" style="color:var(--unslop-color-text-muted);">${esc(r.logic)}</td>
                    <td class="mono" style="color:var(--unslop-color-text-muted);">${esc(r.file)}</td>
                  </tr>`
                )
                .join('')}
            </tbody>
          </table>
        </div>
        <div class="panel-body" style="border-top:1px solid var(--unslop-color-border);font-size:12px;color:var(--unslop-color-text-muted);">
          <strong style="color:var(--unslop-color-text);">Selected Rule (${esc(activeRule.id)}):</strong>
          Documents compared: <span class="mono">${esc(activeRule.docs.join(', '))}</span> · Implementation: <span class="mono">${esc(activeRule.file)}</span>
        </div>
      </div>
    `;

    root.querySelector('#rule-sc-select').addEventListener('change', (ev) => {
      activeScenarioId = ev.target.value;
      render();
    });
    root.querySelectorAll('[data-sim-field]').forEach((inp) => {
      inp.addEventListener('input', (ev) => {
        scenarioValues[scenario.id][inp.getAttribute('data-sim-field')] = ev.target.value;
        const pos = inp.selectionStart;
        const id = inp.id;
        render();
        const refocused = root.querySelector(`#${id}`);
        if (refocused) {
          refocused.focus();
          if (typeof pos === 'number' && refocused.type === 'text') refocused.setSelectionRange(pos, pos);
        }
      });
    });
    root.querySelectorAll('[data-rule-cat]').forEach((btn) => {
      btn.addEventListener('click', () => {
        categoryFilter = btn.getAttribute('data-rule-cat');
        render();
      });
    });
    root.querySelectorAll('[data-rule-row]').forEach((row) => {
      row.addEventListener('click', () => {
        selectedRuleId = row.getAttribute('data-rule-row');
        render();
      });
    });
  }

  render();
}
