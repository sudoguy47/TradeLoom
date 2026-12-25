import { AI_FLOW_EDGES, AI_FLOW_NODES, LLM_PROVIDERS_TABLE, RAG_DETAILS, VERIFIER_LAYERS } from '../data/ai-rag.js';
import { API_ROUTERS, DATA_LINEAGE_STEPS, DB_DOMAIN_CLUSTERS } from '../data/database-api.js';
import { AUTOMATION_STATUS_ITEMS, MCP_FLOW_EDGES, MCP_FLOW_NODES, MCP_RESOURCES, MCP_TOOLS, SECURITY_EDGES, SECURITY_LAYERS } from '../data/mcp-security-stack.js';
import { esc, fmtInline, renderLearningInspector, statusPill } from './learning-drawer.js';
import { bindSvgNodeSelection, renderInteractiveSvg } from './svg-diagram.js';

export function mountAiSection(root) {
  let selectedId = 'ai_validator';

  function render() {
    const selected = AI_FLOW_NODES.find((n) => n.id === selectedId) || AI_FLOW_NODES[0];
    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 05 · AI INVESTIGATION, VERIFIERS &amp; RAG</div>
          <h2 class="section-title">Dual-Brain Architecture: Deterministic Authority + Advisory AI</h2>
          <p class="section-subtitle">
            কেন AI একা রেগুলেটরি কমপ্লায়েন্স নির্ধারণ করতে পারে না? কারণ LLM probabilistic ও hallucinate করতে পারে। TradeLoom-এ ২২-রুলের deterministic engine চূড়ান্ত verdict দেয়, আর on-demand AI শুধু evidence-grounded ব্যাখ্যা তৈরি করে।
          </p>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">AI Investigation &amp; Verification Flow · Click any stage</span>
          <span class="pill pill-disabled"><span class="pill-dot"></span>Offline Default (LLM_PROVIDER="")</span>
        </div>
        <div id="ai-svg-host">
          ${renderInteractiveSvg({
            id: 'ai-flow',
            width: 1044,
            height: 148,
            nodes: AI_FLOW_NODES,
            edges: AI_FLOW_EDGES,
            selectedId,
            animate: true,
            ariaLabel: 'TradeLoom AI investigation and backend verification flow',
          })}
        </div>
      </div>

      <div class="workbench-split">
        <div>${renderLearningInspector(selected)}</div>

        <div style="display:flex;flex-direction:column;gap:16px;">
          <div class="panel">
            <div class="panel-header">
              <span class="panel-title">5-Layer Independent Verification Pipeline</span>
              <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">POST /findings/{id}/verify-independent</span>
            </div>
            <div class="data-table-wrap">
              <table class="data-table">
                <thead>
                  <tr><th>Layer</th><th>Mode</th><th>Runs When</th><th>Responsibility</th></tr>
                </thead>
                <tbody>
                  ${VERIFIER_LAYERS.map(
                    (v) => `
                    <tr>
                      <td class="mono" style="font-weight:600;color:var(--unslop-color-info);">${esc(v.layer)}<br/><span style="color:var(--unslop-color-text);font-weight:500;">${esc(v.name)}</span></td>
                      <td class="mono">${esc(v.mode)}</td>
                      <td class="mono">${esc(v.trigger)}</td>
                      <td>${esc(v.what)}</td>
                    </tr>`
                  ).join('')}
                </tbody>
              </table>
            </div>
          </div>

          <div class="panel">
            <div class="panel-header">
              <span class="panel-title">Deterministic Regulatory RAG (No External Vector DB)</span>
              <span class="pill pill-implemented"><span class="pill-dot"></span>20 Articles · 36 Chunks</span>
            </div>
            <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;font-size:12px;">
              <div><strong>Corpus:</strong> <span class="tabular">${RAG_DETAILS.ucpArticles}</span> UCP 600 articles (${RAG_DETAILS.ucpChunks} chunks) + <span class="tabular">${RAG_DETAILS.isbpGroups}</span> ISBP 821 groups (${RAG_DETAILS.isbpChunks} chunks) + tenant DB custom chunks.</div>
              <div class="code-block">${esc(RAG_DETAILS.retrievalFormula)}</div>
              <div><strong>Storage Architecture:</strong> ${esc(RAG_DETAILS.vectorDbUsed)}</div>
              <div><strong>Active Callers:</strong> ${RAG_DETAILS.activeCallers.map((c) => `<span class="file-chip">${esc(c)}</span>`).join(' ')}</div>
              <div style="color:var(--unslop-color-warning);"><strong>Scope Note:</strong> ${esc(RAG_DETAILS.notUsedIn)}</div>
            </div>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">LLM Providers &amp; Offline Tooling Inventory (All Cloud/Local Providers Configured-Disabled by Default)</span>
          <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">Fernet Encrypted Keys · Circuit Breaker (3 fail / 60s)</span>
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Provider</th><th>Default Model</th><th>Runtime Mode</th><th>Default Status</th><th>Verified Implementation Notes</th></tr>
            </thead>
            <tbody>
              ${LLM_PROVIDERS_TABLE.map(
                (p) => `
                <tr>
                  <td class="mono" style="font-weight:600;">${esc(p.provider)}</td>
                  <td class="mono">${esc(p.defaultModel)}</td>
                  <td>${esc(p.mode)}</td>
                  <td>${statusPill(p.status)}</td>
                  <td style="color:var(--unslop-color-text-muted);">${esc(p.notes)}</td>
                </tr>`
              ).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    bindSvgNodeSelection(root.querySelector('#ai-svg-host'), (id) => {
      selectedId = id;
      render();
    });
  }

  render();
}

export function mountDatabaseSection(root) {
  let activeClusterId = 'core_audit';
  let activeLineageIdx = 0;

  function render() {
    const cluster = DB_DOMAIN_CLUSTERS.find((c) => c.id === activeClusterId) || DB_DOMAIN_CLUSTERS[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 06 · DATABASE &amp; DATA LINEAGE</div>
          <h2 class="section-title">41 SQLAlchemy 2.0 Tables &amp; End-to-End Data Lifecycle</h2>
          <p class="section-subtitle">
            <code>backend/app/models.py</code>-এ থাকা ৪১টি আসল টেবিল ও ১২টি Alembic migration। প্রতিটি টেবিলে UUID string primary key এবং explicit ForeignKey রয়েছে (কোনো implicit ORM <code>relationship()</code> নেই)। লোকালে SQLite এবং Docker/প্রোডাকশনে PostgreSQL 16 চলে।
          </p>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">Interactive Data Lineage Lifecycle (Upload → Findings → Reports)</span>
          <span class="mono tabular" style="font-size:11px;color:var(--unslop-color-text-muted);">Step ${activeLineageIdx + 1} / ${DATA_LINEAGE_STEPS.length}</span>
        </div>
        <div class="sim-packet-bar">
          ${DATA_LINEAGE_STEPS.map(
            (st, i) => `
            <button type="button" class="sim-step-chip ${i === activeLineageIdx ? 'current' : i < activeLineageIdx ? 'done' : ''}" data-lin-idx="${i}">
              ${String(i + 1).padStart(2, '0')} · ${esc(st.table)}
            </button>`
          ).join('')}
        </div>
        <div class="panel-body" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;">
          <div>
            <div class="mono" style="color:var(--unslop-color-info);font-size:12px;">${esc(DATA_LINEAGE_STEPS[activeLineageIdx].stage)}</div>
            <div style="margin-top:4px;">${esc(DATA_LINEAGE_STEPS[activeLineageIdx].desc)}</div>
          </div>
          <div class="filter-bar">
            <button type="button" class="btn btn-sm" id="lin-prev" ${activeLineageIdx === 0 ? 'disabled' : ''}>← Prev</button>
            <button type="button" class="btn btn-sm btn-primary" id="lin-next" ${activeLineageIdx === DATA_LINEAGE_STEPS.length - 1 ? 'disabled' : ''}>Next Table →</button>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">Schema Domain Explorer · 41 Models across 7 Domains</span>
          <div class="tab-strip">
            ${DB_DOMAIN_CLUSTERS.map(
              (c) => `<button type="button" class="tab-btn ${c.id === activeClusterId ? 'active' : ''}" data-db-cluster="${esc(c.id)}">${esc(c.title)} <span class="mono tabular">(${c.count})</span></button>`
            ).join('')}
          </div>
        </div>
        <div class="panel-body" style="padding-bottom:8px;color:var(--unslop-color-text-muted);font-size:13px;">
          ${esc(cluster.descriptionBn)}
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Table Name</th><th>ORM Class</th><th>Primary Key</th><th>Foreign Keys</th><th>Important Fields &amp; Constraints</th></tr>
            </thead>
            <tbody>
              ${cluster.tables
                .map(
                  (t) => `
                  <tr>
                    <td class="mono" style="font-weight:600;color:var(--unslop-color-info);">${esc(t.name)}</td>
                    <td class="mono">${esc(t.cls)}</td>
                    <td class="mono">${esc(t.pk)}</td>
                    <td class="mono" style="color:var(--unslop-color-text-muted);">${t.fks.length ? t.fks.map(esc).join('<br/>') : '— (Root entity)'}</td>
                    <td class="mono" style="color:var(--unslop-color-text-muted);">${esc(t.keys)}</td>
                  </tr>`
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    root.querySelectorAll('[data-lin-idx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeLineageIdx = Number(btn.getAttribute('data-lin-idx'));
        render();
      });
    });
    root.querySelector('#lin-prev').addEventListener('click', () => {
      activeLineageIdx = Math.max(0, activeLineageIdx - 1);
      render();
    });
    root.querySelector('#lin-next').addEventListener('click', () => {
      activeLineageIdx = Math.min(DATA_LINEAGE_STEPS.length - 1, activeLineageIdx + 1);
      render();
    });
    root.querySelectorAll('[data-db-cluster]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeClusterId = btn.getAttribute('data-db-cluster');
        render();
      });
    });
  }

  render();
}

export function mountApiSection(root) {
  let methodFilter = 'ALL';
  let search = '';
  const allEndpoints = API_ROUTERS.flatMap((g) => g.endpoints.map((ep) => ({ ...ep, group: g.group, file: g.file })));
  let selectedKey = `${allEndpoints[0].method}:${allEndpoints[0].path}`;

  function render() {
    const q = search.trim().toLowerCase();
    const filtered = allEndpoints.filter((ep) => {
      if (methodFilter !== 'ALL' && ep.method !== methodFilter) return false;
      if (!q) return true;
      return (
        ep.path.toLowerCase().includes(q) ||
        ep.purpose.toLowerCase().includes(q) ||
        ep.group.toLowerCase().includes(q) ||
        ep.auth.toLowerCase().includes(q)
      );
    });
    const selected = allEndpoints.find((ep) => `${ep.method}:${ep.path}` === selectedKey) || filtered[0] || allEndpoints[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 07 · BACKEND API ARCHITECTURE</div>
          <h2 class="section-title">FastAPI Router &amp; Endpoint Explorer (118 HTTP + 2 MCP Mounts)</h2>
          <p class="section-subtitle">
            ১৬টি রাউটার ও কোর অ্যাপের বাস্তব এন্ডপয়েন্ট ইনভেন্টরি। যেকোনো এন্ডপয়েন্টে ক্লিক করে HTTP method, RBAC auth, Request/Response schema, সোর্স ফাইল এবং যুক্ত সার্ভিস দেখুন।
          </p>
        </div>
        <div class="filter-bar">
          <label for="api-search" class="sr-only">Search API endpoints</label>
          <input id="api-search" class="input" type="search" placeholder="Search path, router, RBAC..." value="${esc(search)}" />
          <div class="tab-strip">
            ${['ALL', 'GET', 'POST', 'PATCH', 'PUT', 'DELETE', 'MOUNT']
              .map((m) => `<button type="button" class="tab-btn ${methodFilter === m ? 'active' : ''}" data-api-method="${m}">${m}</button>`)
              .join('')}
          </div>
        </div>
      </div>

      <div class="workbench-split-wide">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Cataloged Endpoints (<span class="mono tabular">${filtered.length}</span> shown of representative 81 core + full 118 REST inventory)</span>
          </div>
          <div class="data-table-wrap" style="max-height:460px;overflow-y:auto;">
            <table class="data-table">
              <thead>
                <tr><th>Method</th><th>Endpoint Path</th><th>Auth / RBAC</th><th>Purpose</th></tr>
              </thead>
              <tbody>
                ${filtered
                  .map((ep) => {
                    const key = `${ep.method}:${ep.path}`;
                    return `
                    <tr class="${key === selectedKey ? 'selected' : ''}" data-ep-key="${esc(key)}">
                      <td><span class="method-badge method-${esc(ep.method)}">${esc(ep.method)}</span></td>
                      <td class="mono">${esc(ep.path)}</td>
                      <td class="mono" style="color:var(--unslop-color-text-muted);">${esc(ep.auth)}</td>
                      <td>${esc(ep.purpose)}</td>
                    </tr>`;
                  })
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Endpoint Contract Inspector</span>
            <span class="method-badge method-${esc(selected.method)}">${esc(selected.method)}</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;font-size:12px;">
            <div class="code-block">${esc(selected.method)} ${esc(selected.path)}</div>
            <div><strong>Router Group:</strong> ${esc(selected.group)}</div>
            <div><strong>Purpose:</strong> ${esc(selected.purpose)}</div>
            <div><strong>Auth / RBAC Gate:</strong> <span class="mono" style="color:var(--unslop-color-info);">${esc(selected.auth)}</span></div>
            <div><strong>Request Schema / Params:</strong><div class="code-block" style="margin-top:4px;">${esc(selected.req)}</div></div>
            <div><strong>Response Schema:</strong><div class="code-block" style="margin-top:4px;">${esc(selected.res)}</div></div>
            <div><strong>Source Router File:</strong> <span class="file-chip">${esc(selected.file)}</span></div>
            <div><strong>Connected Services:</strong><div class="file-list">${selected.services.map((s) => `<span class="file-chip">${esc(s)}</span>`).join('')}</div></div>
          </div>
        </div>
      </div>
    `;

    const searchInp = root.querySelector('#api-search');
    searchInp.addEventListener('input', (ev) => {
      search = ev.target.value;
      const pos = searchInp.selectionStart;
      render();
      const re = root.querySelector('#api-search');
      if (re) {
        re.focus();
        if (typeof pos === 'number') re.setSelectionRange(pos, pos);
      }
    });
    root.querySelectorAll('[data-api-method]').forEach((btn) => {
      btn.addEventListener('click', () => {
        methodFilter = btn.getAttribute('data-api-method');
        render();
      });
    });
    root.querySelectorAll('[data-ep-key]').forEach((row) => {
      row.addEventListener('click', () => {
        selectedKey = row.getAttribute('data-ep-key');
        render();
      });
    });
  }

  render();
}

export function mountMcpSection(root) {
  let toolMode = 'all';

  function render() {
    const tools = MCP_TOOLS.filter((t) => toolMode === 'all' || t.mode === toolMode);

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 08 · MCP SERVER, CLIENT &amp; AUTOMATION</div>
          <h2 class="section-title">Agentic MCP Governance (23 Tools, 8 Resources) &amp; Opt-In Automation</h2>
          <p class="section-subtitle">
            Official <code>mcp&gt;=2.3.0</code> SDK দিয়ে নির্মিত <code>tradeloom-mcp v1.1.0</code> সার্ভার Streamable HTTP (<code>/mcp</code>), SSE (<code>/mcp-sse</code>) এবং <code>stdio</code>—তিনটি ট্রান্সপোর্টেই সক্রিয়। AI এজেন্ট কখনোই নিজে অনুমোদন (self-approve) দিতে পারে না।
          </p>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">MCP Governance Flow · AI Client → Policy → Revision-Bound Approval → Backend</span>
          <span class="pill pill-implemented"><span class="pill-dot"></span>Active in FastAPI Lifespan</span>
        </div>
        ${renderInteractiveSvg({
          id: 'mcp-flow',
          width: 1158,
          height: 146,
          nodes: MCP_FLOW_NODES,
          edges: MCP_FLOW_EDGES,
          selectedId: 'mcp_gate',
          animate: true,
          ariaLabel: 'MCP client to backend permission and approval flow',
        })}
      </div>

      <div class="workbench-split-wide">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">All 23 Registered MCP Tools (<code>backend/app/mcp/server.py</code>)</span>
            <div class="tab-strip">
              <button type="button" class="tab-btn ${toolMode === 'all' ? 'active' : ''}" data-tool-mode="all">All (23)</button>
              <button type="button" class="tab-btn ${toolMode === 'read' ? 'active' : ''}" data-tool-mode="read">Read (12)</button>
              <button type="button" class="tab-btn ${toolMode === 'write' ? 'active' : ''}" data-tool-mode="write">Write / Action (11)</button>
            </div>
          </div>
          <div class="data-table-wrap" style="max-height:420px;overflow-y:auto;">
            <table class="data-table">
              <thead>
                <tr><th>Tool Name</th><th>R/W</th><th>Min Role</th><th>Rate</th><th>Approval</th><th>Inputs &amp; Description</th></tr>
              </thead>
              <tbody>
                ${tools
                  .map(
                    (t) => `
                    <tr>
                      <td class="mono" style="font-weight:600;color:var(--unslop-color-info);">${esc(t.name)}</td>
                      <td>${t.mode === 'read' ? '<span class="pill pill-info"><span class="pill-dot"></span>Read</span>' : '<span class="pill pill-disabled"><span class="pill-dot"></span>Write</span>'}</td>
                      <td class="mono">${esc(t.role)}</td>
                      <td class="mono tabular">${esc(t.rate)}</td>
                      <td class="mono" style="color:${t.approval === 'REQUIRED' ? 'var(--unslop-color-danger)' : 'var(--unslop-color-text-muted)'};">${esc(t.approval)}</td>
                      <td><span class="mono" style="color:var(--unslop-color-text-muted);">(${esc(t.params)})</span><br/>${esc(t.desc)}</td>
                    </tr>`
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">8 Read-Only MCP Resources</span>
            <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">tradeloom://</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:12px;">
            ${MCP_RESOURCES.map(
              (r) => `
              <div style="padding-bottom:8px;border-bottom:1px solid var(--unslop-color-border);">
                <div class="mono" style="color:var(--unslop-color-info);">${esc(r.uri)}</div>
                <div style="color:var(--unslop-color-text-muted);margin-top:2px;">${esc(r.desc)}</div>
              </div>`
            ).join('')}
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">Automation, Outbound MCP Client &amp; Planned Integrations (Verified Status)</span>
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Capability</th><th>Status</th><th>Source Files</th><th>Bangla Technical Explanation</th></tr>
            </thead>
            <tbody>
              ${AUTOMATION_STATUS_ITEMS.map(
                (a) => `
                <tr>
                  <td style="font-weight:600;">${esc(a.name)}</td>
                  <td>${statusPill(a.status)}</td>
                  <td class="mono" style="color:var(--unslop-color-text-muted);">${esc(a.file)}</td>
                  <td>${fmtInline(a.summaryBn)}</td>
                </tr>`
              ).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    root.querySelectorAll('[data-tool-mode]').forEach((btn) => {
      btn.addEventListener('click', () => {
        toolMode = btn.getAttribute('data-tool-mode');
        render();
      });
    });
  }

  render();
}

export function mountSecuritySection(root) {
  let selectedId = 'sec_auth';

  function render() {
    const selected = SECURITY_LAYERS.find((s) => s.id === selectedId) || SECURITY_LAYERS[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 09 · SECURITY ARCHITECTURE</div>
          <h2 class="section-title">Defense-in-Depth Security Flow &amp; Verified Controls</h2>
          <p class="section-subtitle">
            রিকোয়েস্ট এন্ট্রি থেকে ডেটা এনক্রিপশন ও অডিট ট্রেইল পর্যন্ত ৫ স্তরের নিরাপত্তা। কোনো আসল API key, secret বা credential এখানে প্রদর্শিত হয়নি। প্রতিটি স্তরে ক্লিক করুন।
          </p>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">Interactive Security Request Pipeline · Click any layer</span>
          <span class="mono" style="font-size:11px;color:var(--unslop-color-text-muted);">Gitleaks + Bandit + pip-audit in CI</span>
        </div>
        <div id="sec-svg-host">
          ${renderInteractiveSvg({
            id: 'sec-flow',
            width: 1178,
            height: 146,
            nodes: SECURITY_LAYERS,
            edges: SECURITY_EDGES,
            selectedId,
            animate: true,
            ariaLabel: 'TradeLoom layered security architecture flow',
          })}
        </div>
      </div>

      <div class="workbench-split">
        <div>${renderLearningInspector(selected)}</div>

        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Honest Security Verification Ledger (Implemented vs Partial Gaps)</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;font-size:13px;">
            <div>
              <div style="margin-bottom:6px;">${statusPill('implemented')} <strong style="margin-left:6px;">Verified Active Controls</strong></div>
              <ul style="margin:0;padding-left:18px;color:var(--unslop-color-text-muted);display:flex;flex-direction:column;gap:6px;">
                <li>Argon2id (64 MiB) + single-use refresh token rotation + family reuse theft revocation + <code>token_version</code> invalidation.</li>
                <li>Opt-in TOTP MFA (<code>pyotp</code>) with Fernet-encrypted secrets &amp; 8 SHA-256 recovery codes.</li>
                <li>5-tier RBAC (<code>viewer → owner</code>) + cross-tenant <code>404</code> existence masking + revision-bound MCP approvals.</li>
                <li>Upload extension allowlist, 25 MB cap, magic bytes (<code>%PDF</code>/PNG/JPEG), encrypted/30+ page PDF rejection, <code>is_relative_to()</code> chroot.</li>
                <li><code>SecurityHeadersMiddleware</code> (CSP, HSTS, XFO, nosniff, auth <code>no-store</code>) + HMAC-SHA256 webhook ack replay guard.</li>
              </ul>
            </div>
            <div style="border-top:1px solid var(--unslop-color-border);padding-top:12px;">
              <div style="margin-bottom:6px;">${statusPill('partial')} <strong style="margin-left:6px;">Verified Partial / Known Gaps (From Code Audit)</strong></div>
              <ul style="margin:0;padding-left:18px;color:var(--unslop-color-text-muted);display:flex;flex-direction:column;gap:6px;">
                <li>Frontend stores JWT in <code>localStorage</code> (no <code>HttpOnly</code> cookies; no automatic 401 silent refresh).</li>
                <li>No global API rate limiter (throttling covers login, MFA verify, forgot-password, AI test &amp; MCP tools).</li>
                <li>No private-IP / metadata SSRF blocklist on admin-configured external MCP or LLM base URLs.</li>
                <li>Fernet encryption key is derived directly via <code>SHA-256(SECRET_KEY)</code> (shared with JWT signing).</li>
                <li><code>GET /api/v1/docs/live-stats</code> is public &amp; returns global DB telemetry counts across orgs.</li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    `;

    bindSvgNodeSelection(root.querySelector('#sec-svg-host'), (id) => {
      selectedId = id;
      render();
    });
  }

  render();
}
