import { StrictMode } from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { NotificationProvider } from '../context/NotificationContext';
import { DevicePairing } from '../components/settings/DevicePairing';
import { fetchApi } from '../lib/api';
import { Pair } from './Pair';

afterEach(() => {
  vi.useRealTimers();
  sessionStorage.clear();
  localStorage.clear();
  window.location.hash = '';
});

const renderPair = () => render(
  <StrictMode><MemoryRouter initialEntries={['/pair']}><Routes>
    <Route path="/pair" element={<Pair />} />
    <Route path="/prompt" element={<p>Chat page</p>} />
  </Routes></MemoryRouter></StrictMode>,
);

it('connects with the scanned code once and uses the new token', async () => {
  const network = vi.fn<typeof fetch>(async () => Response.json({ token: 'device-token' }));
  vi.stubGlobal('fetch', network);
  window.location.hash = 'one-time-code';
  renderPair();
  expect(await screen.findByText('Chat page')).toBeInTheDocument();
  expect(network).toHaveBeenCalledTimes(1);
  expect(JSON.parse(String(network.mock.calls[0][1]?.body)).code).toBe('one-time-code');

  await fetchApi('/api/system');
  expect(new Headers(network.mock.calls[1][1]?.headers).get('X-API-Key')).toBe('device-token');
});

it('explains what to do when the code no longer works', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'This code was already used or has expired.' }, { status: 400 })));
  renderPair();
  expect(await screen.findByRole('alert')).toHaveTextContent('Add a device');
});

it('shows a QR code until a device connects, and can remove the device', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let devices: object[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'DELETE') devices = [];
    if (url.endsWith('/code')) return Response.json({ url: 'http://192.168.1.5:8000/pair#code', expires_in: 300 });
    return Response.json({ devices });
  }));
  render(<NotificationProvider><DevicePairing /></NotificationProvider>);
  fireEvent.click(screen.getByRole('button', { name: 'Add a device' }));
  expect(await screen.findByTitle('QR code that connects a device')).toBeInTheDocument();

  devices = [{ id: 1, name: 'iPhone', created_at: '2026-12-24T00:00:00Z' }];
  await act(() => vi.advanceTimersByTimeAsync(2100));
  expect(screen.queryByTitle('QR code that connects a device')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Remove iPhone' }));
  await vi.waitFor(() => expect(screen.queryByText('iPhone')).not.toBeInTheDocument());
});
