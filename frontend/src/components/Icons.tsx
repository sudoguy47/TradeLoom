import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;
const base = (props: P) => ({
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  width: 18,
  height: 18,
  ...props,
});

export const Icons = {
  dashboard: (p: P) => (
    <svg {...base(p)}><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></svg>
  ),
  audits: (p: P) => (
    <svg {...base(p)}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6" /><path d="M9.5 14l2 2 3.5-4.5" /></svg>
  ),
  documents: (p: P) => (
    <svg {...base(p)}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6" /><path d="M9 13h6M9 17h6" /></svg>
  ),
  reports: (p: P) => (
    <svg {...base(p)}><path d="M4 19V5" /><path d="M4 19h16" /><path d="M9 16v-6M13 16V8M17 16v-3" /></svg>
  ),
  team: (p: P) => (
    <svg {...base(p)}><circle cx="9" cy="8" r="3.2" /><path d="M3.5 20c.7-3.4 2.8-5 5.5-5s4.8 1.6 5.5 5" /><circle cx="17.2" cy="9.5" r="2.6" /><path d="M15.5 15.2c2.6.3 4.2 2.1 4.8 4.8" /></svg>
  ),
  settings: (p: P) => (
    <svg {...base(p)}><circle cx="12" cy="12" r="3.2" /><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.03-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.56-1.03 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h0a1.7 1.7 0 0 0 1.03-1.56V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1.03 1.56h0a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v0a1.7 1.7 0 0 0 1.56 1.03H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1Z" /></svg>
  ),
  search: (p: P) => (
    <svg {...base(p)}><circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" /></svg>
  ),
  upload: (p: P) => (
    <svg {...base(p)}><path d="M12 16V4" /><path d="m7 9 5-5 5 5" /><path d="M4 20h16" /></svg>
  ),
  download: (p: P) => (
    <svg {...base(p)}><path d="M12 4v12" /><path d="m7 11 5 5 5-5" /><path d="M4 20h16" /></svg>
  ),
  plus: (p: P) => (
    <svg {...base(p)}><path d="M12 5v14M5 12h14" /></svg>
  ),
  x: (p: P) => (
    <svg {...base(p)}><path d="M6 6l12 12M18 6L6 18" /></svg>
  ),
  check: (p: P) => (
    <svg {...base(p)}><path d="M4.5 12.5l5 5L19.5 7" /></svg>
  ),
  alert: (p: P) => (
    <svg {...base(p)}><path d="M12 3 2.5 20h19L12 3z" /><path d="M12 10v4.5M12 17.5h.01" /></svg>
  ),
  info: (p: P) => (
    <svg {...base(p)}><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></svg>
  ),
  chevronRight: (p: P) => (
    <svg {...base(p)}><path d="m9 6 6 6-6 6" /></svg>
  ),
  chevronDown: (p: P) => (
    <svg {...base(p)}><path d="m6 9 6 6 6-6" /></svg>
  ),
  trash: (p: P) => (
    <svg {...base(p)}><path d="M4 7h16" /><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" /><path d="M6.5 7l1 13a2 2 0 0 0 2 1.8h5a2 2 0 0 0 2-1.8l1-13" /></svg>
  ),
  menu: (p: P) => (
    <svg {...base(p)}><path d="M4 7h16M4 12h16M4 17h16" /></svg>
  ),
  shield: (p: P) => (
    <svg {...base(p)}><path d="M12 3l7.5 3v5c0 5-3.2 8.4-7.5 10-4.3-1.6-7.5-5-7.5-10V6L12 3z" /><path d="M9.5 12l2 2 3.5-4" /></svg>
  ),
  refresh: (p: P) => (
    <svg {...base(p)}><path d="M20 11A8 8 0 1 0 12 19a8.5 8.5 0 0 0 6.4-3" /><path d="M20 5v6h-6" /></svg>
  ),
  fileText: (p: P) => (
    <svg {...base(p)}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6" /><path d="M9 13h6M9 17h6" /></svg>
  ),
  columns: (p: P) => (
    <svg {...base(p)}><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16M15 4v16" /></svg>
  ),
  layers: (p: P) => (
    <svg {...base(p)}><path d="m12 3 9 5-9 5-9-5 9-5z" /><path d="m3 13 9 5 9-5" /></svg>
  ),
  sparkles: (p: P) => (
    <svg {...base(p)}><path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3L12 3z" /><path d="M19 4v4M21 6h-4M5 18v2M6 19H4" /></svg>
  ),
  bell: (p: P) => (
    <svg {...base(p)}><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.73 21a2 2 0 0 1-3.46 0" /></svg>
  ),
  flask: (p: P) => (
    <svg {...base(p)}><path d="M9.5 2h5M10 2v5.5L4.8 18.6A2 2 0 0 0 6.6 21.5h10.8a2 2 0 0 0 1.8-2.9L14 7.5V2" /><path d="M7.2 14.5h9.6" /></svg>
  ),
  sliders: (p: P) => (
    <svg {...base(p)}><path d="M3.5 6h9M16.5 6h4M3.5 12h3M10.5 12h10M3.5 18h11M18.5 18h2" /><circle cx="14.5" cy="6" r="2" /><circle cx="8.5" cy="12" r="2" /><circle cx="16.5" cy="18" r="2" /></svg>
  ),
  monitor: (p: P) => (
    <svg {...base(p)}><rect x="3" y="4" width="18" height="12" rx="2" /><path d="M8.5 20h7M12 16v4" /></svg>
  ),
  eye: (p: P) => (
    <svg {...base(p)}><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" /><circle cx="12" cy="12" r="3" /></svg>
  ),
  eyeOff: (p: P) => (
    <svg {...base(p)}><path d="M4 4l16 16M10.6 6.1A9.8 9.8 0 0 1 12 6c6 0 9.5 6 9.5 6a17.6 17.6 0 0 1-3 3.7M6.6 7.3A16.9 16.9 0 0 0 2.5 12S6 18 12 18c1.2 0 2.3-.2 3.3-.6" /></svg>
  ),
  moon: (p: P) => (
    <svg {...base(p)}><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" /></svg>
  ),
  sun: (p: P) => (
    <svg {...base(p)}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" /></svg>
  ),
};
