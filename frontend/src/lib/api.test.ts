import { afterEach, expect, it, vi } from 'vitest';
import { fetchApi } from './api';

afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('retries an unauthorized API request once after prompting for a key', async () => {
  const keys: (string | null)[] = [];
  const network = vi.fn(async (_url: string, init: RequestInit) => {
    keys.push(new Headers(init.headers).get('X-API-Key'));
    return Response.json({}, { status: 401 });
  });
  vi.stubGlobal('fetch', network);
  const prompt = vi.spyOn(window, 'prompt').mockReturnValue('new-key');
  sessionStorage.setItem('sysaware_api_key', 'old-key');

  expect((await fetchApi('/api/system')).status).toBe(401);
  expect(keys).toEqual(['old-key', 'new-key']);
  expect(prompt).toHaveBeenCalledTimes(1);
});
