import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { NotificationProvider } from '../context/NotificationContext';
import { StoreProvider } from '../context/StoreContext';
import { Layout } from '../components/Layout';
import { fetchApi } from '../lib/api';
import { Settings } from './Settings';

const Protected = () => <button onClick={() => void fetchApi('/api/system')}>Load data</button>;

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init: RequestInit) =>
    Response.json({ devices: [] }, { status: new Headers(init.headers).get('X-API-Key') === 'right-key' ? 200 : 401 })));
});
afterEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

it('asks for a key when the server refuses access, then returns to the page', async () => {
  render(
    <NotificationProvider><StoreProvider><MemoryRouter initialEntries={['/model']}><Routes>
      <Route element={<Layout />}>
        <Route path="/model" element={<Protected />} />
        <Route path="/settings" element={<Settings />} />
      </Route>
    </Routes></MemoryRouter></StoreProvider></NotificationProvider>,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Load data' }));

  const input = await screen.findByLabelText('Access key');
  fireEvent.change(input, { target: { value: 'wrong-key' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));
  expect(await screen.findByText(/needs a valid API key/)).toBeInTheDocument();

  fireEvent.change(input, { target: { value: 'right-key' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));
  expect(await screen.findByRole('button', { name: 'Load data' })).toBeInTheDocument();
});
