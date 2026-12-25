import { SECTIONS } from './data/inventory.js';
import { esc } from './components/learning-drawer.js';
import { mountOcrSection, mountOverviewSection, mountPipelineSection, mountRulesSection, renderHero } from './components/sections-core.js';
import { mountAiSection, mountApiSection, mountDatabaseSection, mountMcpSection, mountSecuritySection } from './components/sections-systems.js';
import { initPresentationMode, mountSimulationSection, mountStackSection } from './components/sections-interactive.js';

function buildSidebar(onJump) {
  const nav = document.getElementById('sidebar-nav');
  let currentGroup = '';
  const parts = [];

  SECTIONS.forEach((sec) => {
    if (sec.group !== currentGroup) {
      currentGroup = sec.group;
      parts.push(`<div class="nav-group-label">${esc(currentGroup)}</div>`);
    }
    parts.push(`
      <button type="button" class="nav-item" data-nav-target="${esc(sec.id)}">
        <span class="nav-num tabular">${esc(sec.num)}</span>
        <span class="nav-label">${esc(sec.label)}</span>
      </button>
    `);
  });

  nav.innerHTML = parts.join('');
  nav.querySelectorAll('[data-nav-target]').forEach((btn) => {
    btn.addEventListener('click', () => {
      onJump(btn.getAttribute('data-nav-target'));
      document.getElementById('sidebar').classList.remove('is-open');
    });
  });
}

function setActiveNav(sectionId) {
  const sec = SECTIONS.find((s) => s.id === sectionId) || SECTIONS[0];
  document.querySelectorAll('[data-nav-target]').forEach((btn) => {
    btn.classList.toggle('active', btn.getAttribute('data-nav-target') === sec.id);
  });
  const bc = document.getElementById('topbar-breadcrumb');
  if (bc) {
    bc.innerHTML = `TradeLoom Architecture / <strong>${esc(sec.num)} · ${esc(sec.label)}</strong>`;
  }
}

function bootstrap() {
  const main = document.getElementById('app-main');
  main.innerHTML =
    renderHero() +
    SECTIONS.map((s) => `<section class="arch-section" id="${esc(s.id)}" aria-label="${esc(s.label)}"></section>`).join('');

  mountOverviewSection(document.getElementById('overview'));
  mountPipelineSection(document.getElementById('pipeline'));
  mountOcrSection(document.getElementById('ocr'));
  mountRulesSection(document.getElementById('rules'));
  mountAiSection(document.getElementById('ai'));
  mountDatabaseSection(document.getElementById('database'));
  mountApiSection(document.getElementById('api'));
  mountMcpSection(document.getElementById('mcp'));
  mountSecuritySection(document.getElementById('security'));
  mountStackSection(document.getElementById('stack'));
  const simApi = mountSimulationSection(document.getElementById('simulation'));
  const presApi = initPresentationMode();

  buildSidebar((id) => {
    const target = document.getElementById(id);
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      setActiveNav(id);
    }
  });

  document.getElementById('sidebar-pres-btn').addEventListener('click', () => presApi.open(0));
  document.getElementById('topbar-pres-btn').addEventListener('click', () => presApi.open(0));
  const heroPres = document.getElementById('hero-pres-btn');
  if (heroPres) heroPres.addEventListener('click', () => presApi.open(0));

  document.getElementById('jump-sim-btn').addEventListener('click', () => {
    setActiveNav('simulation');
    simApi.jumpAndRun();
  });

  document.getElementById('mobile-nav-toggle').addEventListener('click', () => {
    document.getElementById('sidebar').classList.toggle('is-open');
  });

  // Scroll-triggered section reveal + active sidebar scrollspy
  const sections = Array.from(document.querySelectorAll('.arch-section'));
  if ('IntersectionObserver' in window) {
    const revealObs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
          }
        });
      },
      { threshold: 0.05 }
    );

    const spyObs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setActiveNav(entry.target.id);
          }
        });
      },
      { rootMargin: '-25% 0px -65% 0px', threshold: 0 }
    );

    sections.forEach((sec) => {
      revealObs.observe(sec);
      spyObs.observe(sec);
    });
  } else {
    sections.forEach((sec) => sec.classList.add('is-visible'));
  }

  // Ensure top section is visible immediately
  if (sections[0]) sections[0].classList.add('is-visible');
  setActiveNav('overview');
}

bootstrap();
