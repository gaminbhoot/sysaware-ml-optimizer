const RELOADED_AT = 'sysaware_stale_reload_at';

/**
 * A page left open across a rebuild asks for script files that no longer exist.
 * Reload once to pick up the new build; the pause stops a reload loop if a file is really missing.
 */
export function reloadWhenBuildIsStale(reload = () => window.location.reload()) {
  window.addEventListener('vite:preloadError', () => {
    if (Date.now() - Number(sessionStorage.getItem(RELOADED_AT)) < 10_000) return;
    sessionStorage.setItem(RELOADED_AT, String(Date.now()));
    reload();
  });
}
