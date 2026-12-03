import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { NotificationProvider, useNotification } from '../context/NotificationContext';
import { StoreProvider, useStore } from '../context/StoreContext';
import { useModelAnalysis } from './useModelAnalysis';

const wrapper = ({ children }: { children: ReactNode }) => (
  <StoreProvider><NotificationProvider>{children}</NotificationProvider></StoreProvider>
);

afterEach(() => vi.unstubAllGlobals());

it.each([
  ['diagnosis', { status: 'error', detail: 'Could not load model' }, 'Could not load model'],
  ['tuning', { status: 'progress', message: 'Testing' }, 'The stream ended before completion.'],
] as const)('reports an incomplete %s and allows retrying', async (workflow, event, message) => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => (
    url === '/api/system'
      ? Response.json({ profile: null })
      : new Response(`data: ${JSON.stringify(event)}\n\n`)
  )));

  const { result } = renderHook(() => ({
    workflow: useModelAnalysis(),
    store: useStore(),
    notifications: useNotification().notifications,
  }), { wrapper });

  act(() => {
    result.current.store.setModelPath('model.safetensors');
    result.current.store.setModelAnalysis({
      model_id: 'model', model_name: 'Model', base_id: 'model', path: 'model.safetensors',
      num_params: 1, trainable_params: 0, size_mb: 1, loaded: true,
      is_external: workflow === 'tuning', external_source: 'lmstudio',
      runtimeConnection: workflow === 'tuning' ? { runtime: 'lmstudio', host: '127.0.0.1', port: 1234 } : undefined,
      layer_types: { Architecture: '', Quantization: '', Format: '' },
    });
  });

  await act(() => workflow === 'diagnosis'
    ? result.current.workflow.runDiagnostics()
    : result.current.workflow.runRuntimeTuner());

  expect(result.current.store.isDiagnosing).toBe(false);
  expect(result.current.store.isRuntimeTuning).toBe(false);
  expect(result.current.notifications).toEqual([
    expect.objectContaining({ type: 'error', message }),
  ]);
});
