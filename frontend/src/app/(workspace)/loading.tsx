/**
 * Instant swap feedback for workspace navigations: shown inside the persistent
 * shell (main content area only) while the next page's chunk/data loads, so
 * clicking a sidebar option changes the view immediately instead of leaving
 * the previous page frozen with no response.
 */
export default function WorkspaceLoading() {
  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6" aria-busy="true">
      <span className="sr-only">Loading page…</span>
      <div aria-hidden="true" className="motion-reduce:animate-none animate-pulse">
        <div className="h-7 w-56 rounded-md bg-surface-elevated" />
        <div className="mt-2.5 h-3.5 w-80 max-w-full rounded bg-surface-elevated" />
        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="card h-[132px]" />
          ))}
        </div>
        <div className="card mt-4 h-64 motion-reduce:animate-none" />
      </div>
    </div>
  );
}
