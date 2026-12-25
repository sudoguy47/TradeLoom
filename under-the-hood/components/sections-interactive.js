import { PRESENTATION_SLIDES, SIMULATION_SCENARIOS, TECH_STACK_ITEMS } from '../data/mcp-security-stack.js';
import { esc, fmtInline, statusPill } from './learning-drawer.js';

export function mountStackSection(root) {
  let category = 'All';
  let selectedIdx = 0;

  const categories = ['All', ...Array.from(new Set(TECH_STACK_ITEMS.map((t) => t.category)))];

  function render() {
    const filtered = TECH_STACK_ITEMS.filter((t) => category === 'All' || t.category === category);
    const active = filtered[selectedIdx] || filtered[0] || TECH_STACK_ITEMS[0];

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 10 · TECHNOLOGY STACK EXPLORER</div>
          <h2 class="section-title">Verified Technology Inventory &amp; Trade-Off Analysis</h2>
          <p class="section-subtitle">
            শুধুমাত্র প্রকৃত সোর্স কোডে ব্যবহৃত টেকনোলজি। প্রতিটি প্রযুক্তির কাজ, TradeLoom-এ ব্যবহারের কারণ, বিকল্প টেকনোলজি, কেন এটি যুক্তিসঙ্গত, কোড লোকেশন এবং সংযুক্ত কম্পোনেন্ট দেখুন।
          </p>
        </div>
        <div class="tab-strip">
          ${categories
            .map((c) => `<button type="button" class="tab-btn ${category === c ? 'active' : ''}" data-stack-cat="${esc(c)}">${esc(c)}</button>`)
            .join('')}
        </div>
      </div>

      <div class="workbench-split-wide">
        <div class="panel">
          <div class="panel-header">
            <span class="panel-title">Technologies (<span class="mono tabular">${filtered.length}</span>) · Click row to inspect trade-offs</span>
          </div>
          <div class="data-table-wrap">
            <table class="data-table">
              <thead>
                <tr><th>Technology</th><th>Category</th><th>Status</th><th>What it does (Bangla)</th></tr>
              </thead>
              <tbody>
                ${filtered
                  .map(
                    (t, idx) => `
                    <tr class="${t.name === active.name ? 'selected' : ''}" data-stack-idx="${idx}">
                      <td style="font-weight:600;color:var(--unslop-color-info);">${esc(t.name)}</td>
                      <td class="mono">${esc(t.category)}</td>
                      <td>${statusPill(t.status)}</td>
                      <td>${fmtInline(t.whatBn)}</td>
                    </tr>`
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="learning-panel">
          <div class="learning-header">
            <div class="learning-title-row">
              <h3 class="learning-title">${esc(active.name)}</h3>
              ${statusPill(active.status)}
            </div>
            <div class="mono" style="font-size:12px;color:var(--unslop-color-text-muted);">${esc(active.category)}</div>
          </div>
          <div class="learning-qa-list">
            <div class="qa-item"><div class="qa-q"><span class="qa-num">01</span>What it does</div><p class="qa-a">${fmtInline(active.whatBn)}</p></div>
            <div class="qa-item"><div class="qa-q"><span class="qa-num">02</span>Why TradeLoom uses it</div><p class="qa-a">${fmtInline(active.whyTradeLoom)}</p></div>
            <div class="qa-item"><div class="qa-q"><span class="qa-num">03</span>Alternative technologies</div><p class="qa-a mono" style="font-size:12px;">${esc(active.alternatives)}</p></div>
            <div class="qa-item"><div class="qa-q"><span class="qa-num">04</span>Why this option makes sense</div><p class="qa-a">${fmtInline(active.whyMakesSense)}</p></div>
            <div class="qa-item"><div class="qa-q"><span class="qa-num">05</span>Where it is used in codebase</div><p class="qa-a mono" style="font-size:12px;">${esc(active.where)}</p></div>
            <div class="qa-item"><div class="qa-q"><span class="qa-num">06</span>How it connects with other components</div><p class="qa-a">${fmtInline(active.connects)}</p></div>
          </div>
        </div>
      </div>
    `;

    root.querySelectorAll('[data-stack-cat]').forEach((btn) => {
      btn.addEventListener('click', () => {
        category = btn.getAttribute('data-stack-cat');
        selectedIdx = 0;
        render();
      });
    });
    root.querySelectorAll('[data-stack-idx]').forEach((row) => {
      row.addEventListener('click', () => {
        selectedIdx = Number(row.getAttribute('data-stack-idx'));
        render();
      });
    });
  }

  render();
}

export function mountSimulationSection(root) {
  let scenarioId = SIMULATION_SCENARIOS[0].id;
  let stepIdx = 0;
  let running = false;
  let speedMs = 1700;
  let timer = null;

  function stop() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    running = false;
  }

  function start() {
    stop();
    const sc = SIMULATION_SCENARIOS.find((s) => s.id === scenarioId) || SIMULATION_SCENARIOS[0];
    if (stepIdx >= sc.steps.length - 1) stepIdx = 0;
    running = true;
    render();
    timer = setInterval(() => {
      const curSc = SIMULATION_SCENARIOS.find((s) => s.id === scenarioId) || SIMULATION_SCENARIOS[0];
      if (stepIdx < curSc.steps.length - 1) {
        stepIdx += 1;
        render();
      } else {
        stop();
        render();
      }
    }, speedMs);
  }

  function render() {
    const sc = SIMULATION_SCENARIOS.find((s) => s.id === scenarioId) || SIMULATION_SCENARIOS[0];
    const step = sc.steps[stepIdx] || sc.steps[0];
    const pct = Math.round(((stepIdx + 1) / sc.steps.length) * 100);

    root.innerHTML = `
      <div class="section-header">
        <div>
          <div class="section-kicker">SECTION 11 · COMPLETE END-TO-END SIMULATION</div>
          <h2 class="section-title">Interactive Document Journey Simulator</h2>
          <p class="section-subtitle">
            <strong>Run Document Journey</strong> বাটনে ক্লিক করে দেখুন একটি কাল্পনিক ট্রেড ডকুমেন্ট কীভাবে TradeLoom-এর বাস্তব আর্কিটেকচারের প্রতিটি ধাপ অতিক্রম করে। এটি সম্পূর্ণ ব্রাউজার-ভিত্তিক সিমুলেশন—কোনো প্রোডাকশন ডাটাবেজ পরিবর্তন হয় না।
          </p>
        </div>
        <div class="filter-bar">
          <button type="button" class="btn btn-primary" id="sim-run-btn">${running ? 'Pause Journey' : 'Run Document Journey'}</button>
          <button type="button" class="btn btn-sm" id="sim-step-prev" ${stepIdx === 0 ? 'disabled' : ''}>← Step</button>
          <button type="button" class="btn btn-sm" id="sim-step-next" ${stepIdx === sc.steps.length - 1 ? 'disabled' : ''}>Step →</button>
          <button type="button" class="btn btn-sm" id="sim-speed">${speedMs === 1700 ? 'Speed: 1×' : 'Speed: 2×'}</button>
          <button type="button" class="btn btn-sm" id="sim-reset">Reset</button>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <div class="filter-bar" style="flex:1;">
            <label for="sim-scenario-sel" class="sr-only">Simulation Scenario</label>
            <select id="sim-scenario-sel" class="select" style="min-width:300px;max-width:100%;">
              ${SIMULATION_SCENARIOS.map(
                (s) => `<option value="${esc(s.id)}" ${s.id === scenarioId ? 'selected' : ''}>${esc(s.name)}</option>`
              ).join('')}
            </select>
            <span class="pill pill-info"><span class="pill-dot"></span>Illustrative Sample Data · Read-Only</span>
          </div>
          <span class="mono tabular" style="font-size:12px;color:var(--unslop-color-text-muted);">Step ${stepIdx + 1} / ${sc.steps.length} (${pct}%)</span>
        </div>

        <div class="pres-progress"><div class="pres-progress-fill" style="width:${pct}%;"></div></div>

        <div class="sim-packet-bar" role="tablist" aria-label="Simulation steps">
          ${sc.steps
            .map(
              (st, idx) => `
              <button type="button" class="sim-step-chip ${idx === stepIdx ? 'current' : idx < stepIdx ? 'done' : ''}" data-sim-step="${idx}">
                ${esc(st.stage)}
              </button>`
            )
            .join('')}
        </div>

        <div class="panel-body" style="display:flex;flex-direction:column;gap:16px;">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:12px;">
            <div>
              <div class="mono" style="font-size:12px;color:var(--unslop-color-info);">CURRENT STAGE · ${esc(step.component)}</div>
              <h3 style="margin:4px 0 6px;font-size:18px;font-weight:600;">${esc(step.stage)}</h3>
              <p class="prose-measure" style="margin:0;color:var(--unslop-color-text-muted);font-size:13px;">${esc(sc.summaryBn)}</p>
            </div>
            <div class="panel" style="padding:10px 14px;background-color:var(--unslop-color-background);">
              <div class="mono" style="font-size:10px;color:var(--unslop-color-text-muted);text-transform:uppercase;">Next Destination</div>
              <div class="mono" style="font-size:12px;color:var(--unslop-color-success);margin-top:2px;">→ ${esc(step.next)}</div>
            </div>
          </div>

          <div class="sim-io-grid">
            <div class="panel" style="background-color:var(--unslop-color-background);">
              <div class="panel-header"><span class="panel-title mono">Input Data</span></div>
              <div class="panel-body"><pre class="code-block" style="border:none;padding:0;">${esc(JSON.stringify(step.input, null, 2))}</pre></div>
            </div>

            <div class="panel" style="background-color:var(--unslop-color-background);">
              <div class="panel-header"><span class="panel-title mono">Processing Operation</span></div>
              <div class="panel-body" style="font-size:13px;line-height:1.6;">
                <p style="margin:0 0 10px;">${esc(step.operation)}</p>
                <div class="file-chip">${esc(step.component)}</div>
              </div>
            </div>

            <div class="panel" style="background-color:var(--unslop-color-background);">
              <div class="panel-header"><span class="panel-title mono">Output Produced</span></div>
              <div class="panel-body"><pre class="code-block" style="border:none;padding:0;">${esc(JSON.stringify(step.output, null, 2))}</pre></div>
            </div>
          </div>
        </div>
      </div>
    `;

    root.querySelector('#sim-run-btn').addEventListener('click', () => {
      if (running) {
        stop();
        render();
      } else {
        start();
      }
    });
    root.querySelector('#sim-step-prev').addEventListener('click', () => {
      stop();
      stepIdx = Math.max(0, stepIdx - 1);
      render();
    });
    root.querySelector('#sim-step-next').addEventListener('click', () => {
      stop();
      stepIdx = Math.min(sc.steps.length - 1, stepIdx + 1);
      render();
    });
    root.querySelector('#sim-speed').addEventListener('click', () => {
      speedMs = speedMs === 1700 ? 850 : 1700;
      if (running) start();
      else render();
    });
    root.querySelector('#sim-reset').addEventListener('click', () => {
      stop();
      stepIdx = 0;
      render();
    });
    root.querySelector('#sim-scenario-sel').addEventListener('change', (ev) => {
      stop();
      scenarioId = ev.target.value;
      stepIdx = 0;
      render();
    });
    root.querySelectorAll('[data-sim-step]').forEach((btn) => {
      btn.addEventListener('click', () => {
        stop();
        stepIdx = Number(btn.getAttribute('data-sim-step'));
        render();
      });
    });
  }

  render();

  return {
    jumpAndRun() {
      root.scrollIntoView({ behavior: 'smooth', block: 'start' });
      start();
    },
  };
}

export function initPresentationMode() {
  const overlay = document.getElementById('presentation-overlay');
  const stageEl = document.getElementById('pres-stage');
  const slideEl = document.getElementById('pres-slide-content');
  const notesEl = document.getElementById('pres-notes-panel');
  const counterEl = document.getElementById('pres-slide-counter');
  const progressEl = document.getElementById('pres-progress-fill');
  const timerEl = document.getElementById('pres-timer');
  const prevBtn = document.getElementById('pres-prev');
  const nextBtn = document.getElementById('pres-next');
  const closeBtn = document.getElementById('pres-close');
  const toggleNotesBtn = document.getElementById('pres-toggle-notes');
  const resetTimerBtn = document.getElementById('pres-timer-reset');

  let isOpen = false;
  let slideIdx = 0;
  let showNotes = true;
  let seconds = 0;
  let clock = null;

  function formatTime(sec) {
    const m = String(Math.floor(sec / 60)).padStart(2, '0');
    const s = String(sec % 60).padStart(2, '0');
    return `${m}:${s}`;
  }

  function startClock() {
    if (clock) clearInterval(clock);
    clock = setInterval(() => {
      seconds += 1;
      timerEl.textContent = formatTime(seconds);
    }, 1000);
  }

  function stopClock() {
    if (clock) {
      clearInterval(clock);
      clock = null;
    }
  }

  function renderSlide() {
    const slide = PRESENTATION_SLIDES[slideIdx];
    const total = PRESENTATION_SLIDES.length;
    counterEl.textContent = `Slide ${String(slideIdx + 1).padStart(2, '0')} / ${String(total).padStart(2, '0')}`;
    progressEl.style.width = `${((slideIdx + 1) / total) * 100}%`;
    prevBtn.disabled = slideIdx === 0;
    nextBtn.textContent = slideIdx === total - 1 ? 'Finish' : 'Next →';

    stageEl.classList.toggle('with-notes', showNotes);
    notesEl.style.display = showNotes ? 'flex' : 'none';

    slideEl.innerHTML = `
      <div class="mono" style="font-size:12px;color:var(--unslop-color-info);">${esc(slide.kicker)}</div>
      <h2 class="pres-slide-title">${esc(slide.title)}</h2>
      <p style="margin:0;font-size:18px;color:var(--unslop-color-text-muted);max-width:60ch;">${esc(slide.subtitle)}</p>

      <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;">
        ${slide.stats
          .map(
            (st) => `
            <div class="metric-cell">
              <div class="metric-val tabular" style="font-size:20px;">${esc(st.value)}</div>
              <div class="metric-label">${esc(st.label)}</div>
            </div>`
          )
          .join('')}
      </div>

      <ul class="pres-bullets">
        ${slide.bullets.map((b) => `<li>${fmtInline(b)}</li>`).join('')}
      </ul>
    `;

    notesEl.innerHTML = `
      <div class="mono" style="font-size:11px;color:var(--unslop-color-info);text-transform:uppercase;">Speaker Notes · Slide ${esc(slide.num)}</div>
      <p style="margin:0;font-size:14px;line-height:1.7;color:var(--unslop-color-text);">${fmtInline(slide.speakerNotes)}</p>
      <div style="margin-top:auto;padding-top:16px;border-top:1px solid var(--unslop-color-border);font-size:12px;color:var(--unslop-color-text-muted);">
        <strong>3–5 Minute Pacing Guide:</strong> Keep each slide to ~25–30 seconds. Use arrow keys or Space to advance smoothly.
      </div>
    `;
  }

  function open(startAt = 0) {
    slideIdx = startAt;
    isOpen = true;
    overlay.classList.add('is-open');
    document.body.style.overflow = 'hidden';
    renderSlide();
    startClock();
    closeBtn.focus();
  }

  function close() {
    isOpen = false;
    overlay.classList.remove('is-open');
    document.body.style.overflow = '';
    stopClock();
  }

  prevBtn.addEventListener('click', () => {
    if (slideIdx > 0) {
      slideIdx -= 1;
      renderSlide();
    }
  });
  nextBtn.addEventListener('click', () => {
    if (slideIdx < PRESENTATION_SLIDES.length - 1) {
      slideIdx += 1;
      renderSlide();
    } else {
      close();
    }
  });
  closeBtn.addEventListener('click', close);
  toggleNotesBtn.addEventListener('click', () => {
    showNotes = !showNotes;
    renderSlide();
  });
  resetTimerBtn.addEventListener('click', () => {
    seconds = 0;
    timerEl.textContent = '00:00';
  });

  document.addEventListener('keydown', (ev) => {
    const tag = (ev.target && ev.target.tagName || '').toLowerCase();
    const typing = tag === 'input' || tag === 'textarea' || tag === 'select';

    if (!isOpen) {
      if (!typing && (ev.key === 'p' || ev.key === 'P')) {
        ev.preventDefault();
        open(0);
      }
      return;
    }

    if (ev.key === 'Escape') {
      ev.preventDefault();
      close();
    } else if (ev.key === 'ArrowRight' || ev.key === ' ') {
      ev.preventDefault();
      if (slideIdx < PRESENTATION_SLIDES.length - 1) {
        slideIdx += 1;
        renderSlide();
      }
    } else if (ev.key === 'ArrowLeft') {
      ev.preventDefault();
      if (slideIdx > 0) {
        slideIdx -= 1;
        renderSlide();
      }
    } else if (ev.key === 'n' || ev.key === 'N') {
      ev.preventDefault();
      showNotes = !showNotes;
      renderSlide();
    }
  });

  return { open, close };
}
