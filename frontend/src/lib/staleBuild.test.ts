import { expect, it, vi } from 'vitest';
import { reloadWhenBuildIsStale } from './staleBuild';

it('reloads once when a page file is gone, and again only after a pause', () => {
  vi.useFakeTimers();
  sessionStorage.clear();
  const reload = vi.fn();
  reloadWhenBuildIsStale(reload);

  window.dispatchEvent(new Event('vite:preloadError'));
  window.dispatchEvent(new Event('vite:preloadError'));
  expect(reload).toHaveBeenCalledTimes(1);

  vi.advanceTimersByTime(10_000);
  window.dispatchEvent(new Event('vite:preloadError'));
  expect(reload).toHaveBeenCalledTimes(2);
  vi.useRealTimers();
});
