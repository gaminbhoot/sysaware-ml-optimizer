import { afterEach, expect, it, vi } from 'vitest';
import { fetchApi, UNAUTHORIZED_EVENT } from './api';

afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('sends the saved key and announces an unauthorized response', async () => {
  const network = vi.fn<typeof fetch>(async () => Response.json({}, { status: 401 }));
  vi.stubGlobal('fetch', network);
  const unauthorized = vi.fn();
  window.addEventListener(UNAUTHORIZED_EVENT, unauthorized, { once: true });
  sessionStorage.setItem('sysaware_api_key', 'saved-key');

  expect((await fetchApi('/api/system')).status).toBe(401);
  expect(new Headers(network.mock.calls[0][1]?.headers).get('X-API-Key')).toBe('saved-key');
  expect(network).toHaveBeenCalledTimes(1);
  expect(unauthorized).toHaveBeenCalledTimes(1);
});
