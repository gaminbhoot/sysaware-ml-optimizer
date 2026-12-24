import { readSSEStream } from './sse';
import type {
  SystemProfile,
  DiagnosticFinding,
  RuntimeTuningEvent,
  Runtime,
  ModelAnalysis,
  Strategy,
  TelemetryReport,
  FleetNode,
  ModelRecommendation,
  Message
} from '../types';

type DiagnosticEvent =
  | { status: 'analyzing'; message: string }
  | { status: 'complete'; findings: DiagnosticFinding[] };
type StreamError = { status: 'error'; detail: string };

export interface PromptResult {
  optimized_prompt: string;
  removed_words: string[];
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = 'ApiError';
  }
}

export const API_KEY_STORAGE = 'sysaware_api_key';
const DEVICE_TOKEN_STORAGE = 'sysaware_device_token';
export const UNAUTHORIZED_EVENT = 'sysaware:unauthorized';

export interface Device {
  id: number;
  name: string;
  created_at: string;
}

/** A key typed on this device wins over the token it got from a QR code. */
export function getCredential(): { key: string; source: 'key' | 'device' } | null {
  const key = sessionStorage.getItem(API_KEY_STORAGE);
  if (key) return { key, source: 'key' };
  const token = localStorage.getItem(DEVICE_TOKEN_STORAGE);
  return token ? { key: token, source: 'device' } : null;
}

export async function fetchApi(path: string, init?: RequestInit): Promise<Response> {
  const url = new URL(path, window.location.origin);
  if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/')) {
    throw new TypeError('Expected a SysAware API route on this origin.');
  }

  const headers = new Headers(init?.headers);
  const credential = getCredential();
  if (credential) headers.set('X-API-Key', credential.key);
  const response = await fetch(path, { ...init, headers, redirect: 'error' });
  if (response.status === 401 && !init?.signal?.aborted) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  return response;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetchApi(url, init);
  if (!res.ok) {
    let errorDetail = 'An error occurred';
    try {
      const errJson = await res.json();
      errorDetail = errJson.detail || errJson.message || errorDetail;
    } catch {
      // Ignored
    }
    throw new ApiError(res.status, errorDetail);
  }
  return res.json() as Promise<T>;
}

async function postRuntimeAction<T>(action: 'load' | 'unload' | 'sync', runtime: 'lmstudio' | 'ollama', host: string, port: number, modelId?: string | null): Promise<T> {
  return request<T>(`/api/${runtime}/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ host, port, model_id: modelId || null })
  });
}

async function readModelStream<T extends DiagnosticEvent | RuntimeTuningEvent>(
  response: Response,
  onData: (event: T) => void,
  signal?: AbortSignal
): Promise<void> {
  let completed = false;
  await readSSEStream<T | StreamError>(response, (event) => {
    if (event.status === 'error') throw new Error(event.detail);
    if (event.status === 'complete') completed = true;
    onData(event);
  }, signal);
  if (!completed) throw new Error('The stream ended before completion.');
}

export const api = {
  // System Profiler
  async getSystemProfile(): Promise<SystemProfile> {
    const data = await request<{ status: string; profile: SystemProfile }>('/api/system');
    return data.profile;
  },

  // Connected devices
  async listDevices(): Promise<Device[]> {
    return (await request<{ devices: Device[] }>('/api/devices')).devices;
  },

  async createDeviceCode(): Promise<{ url: string; expires_in: number }> {
    return request('/api/devices/code', { method: 'POST' });
  },

  async claimDevice(code: string, name: string): Promise<void> {
    const { token } = await request<{ token: string }>('/api/devices/claim', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, name }),
    });
    localStorage.setItem(DEVICE_TOKEN_STORAGE, token);
    sessionStorage.removeItem(API_KEY_STORAGE);
  },

  async removeDevice(id: number): Promise<void> {
    await request(`/api/devices/${id}`, { method: 'DELETE' });
  },

  // Model Manager
  async getModelRecommendations(): Promise<ModelRecommendation[]> {
    const data = await request<{ status: string; recommendations: ModelRecommendation[] }>('/api/models/recommendations');
    return data.recommendations;
  },

  async listRuntimeModels(runtime: 'lmstudio' | 'ollama', host: string, port: number): Promise<ModelAnalysis[]> {
    const query = new URLSearchParams({ host, port: String(port) });
    const data = await request<{ status: string; models: ModelAnalysis[] }>(`/api/${runtime}/models?${query}`);
    return data.models || [];
  },

  async loadRuntimeModel(runtime: 'lmstudio' | 'ollama', host: string, port: number, modelId: string): Promise<void> {
    await postRuntimeAction<void>('load', runtime, host, port, modelId);
  },

  async unloadRuntimeModel(runtime: 'lmstudio' | 'ollama', host: string, port: number, modelId?: string): Promise<void> {
    await postRuntimeAction<void>('unload', runtime, host, port, modelId);
  },

  async syncRuntimeModel(runtime: 'lmstudio' | 'ollama', host: string, port: number, modelId?: string): Promise<ModelAnalysis> {
    const data = await postRuntimeAction<{ status: string; analysis: ModelAnalysis }>('sync', runtime, host, port, modelId);
    return data.analysis;
  },

  // Prompt Optimization
  async optimizePrompt(prompt: string, intent: string): Promise<{ status: string; result?: PromptResult }> {
    return request<{ status: string; result?: PromptResult }>('/api/prompt/optimize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, intent })
    });
  },

  // Telemetry & Fleet
  async getStreamToken(): Promise<string> {
    const data = await request<{ token: string }>('/api/auth/stream-token', { method: 'POST' });
    return data.token;
  },

  async getTelemetryHistory(): Promise<TelemetryReport[]> {
    const data = await request<{ status: string; history: TelemetryReport[] }>('/api/telemetry/history');
    return data.history;
  },

  async getActiveFleetNodes(): Promise<FleetNode[]> {
    const data = await request<{ status: string; nodes: FleetNode[] }>('/api/fleet/active');
    return data.nodes;
  },

  async removeFleetNode(id: string): Promise<void> {
    await request<void>(`/api/fleet/node/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  async clearTelemetryHistory(range: string): Promise<void> {
    await request<void>(`/api/telemetry/history?range_type=${range}`, { method: 'DELETE' });
  },

  async approveFleetJoin(machineId: string): Promise<void> {
    await request<void>('/api/fleet/join/approve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ machine_id: machineId })
    });
  },

  async rejectFleetJoin(machineId: string): Promise<void> {
    await request<void>('/api/fleet/join/reject', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ machine_id: machineId })
    });
  },

    // Local File Browsing & Model Analysis
  async listModelFiles(directory?: string) {
    const query = directory ? `?${new URLSearchParams({ directory })}` : '';
    return request<{
      parent: string | null;
      can_select_directory: boolean;
      entries: { name: string; path: string; directory: boolean }[];
    }>(`/api/model/files${query}`);
  },

  async analyzeModel(modelPath: string, unsafeLoad: boolean): Promise<{ analysis: ModelAnalysis; strategy: Strategy }> {
    const data = await request<{ status: string; analysis: ModelAnalysis; strategy: Strategy }>('/api/model/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_path: modelPath, unsafe_load: unsafeLoad })
    });
    return data;
  },

  // Streams
  async streamDiagnostic(modelPath: string, unsafeLoad: boolean, onData: (event: DiagnosticEvent) => void, signal?: AbortSignal): Promise<void> {
    const res = await fetchApi('/api/diagnose/custom/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_path: modelPath, unsafe_load: unsafeLoad }),
      signal
    });
    if (!res.ok) throw new ApiError(res.status, 'Diagnostic stream connection failed');
    await readModelStream(res, onData, signal);
  },

  async streamRuntimeTune(modelId: string, connection: NonNullable<ModelAnalysis['runtimeConnection']>, onData: (event: RuntimeTuningEvent) => void, signal?: AbortSignal): Promise<void> {
    const res = await fetchApi('/api/tune/runtime/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model_id: modelId, source: connection.runtime, host: connection.host,
        port: connection.port, system_profile: {},
      }),
      signal
    });
    if (!res.ok) throw new ApiError(res.status, 'Runtime tuning stream connection failed');
    await readModelStream(res, onData, signal);
  },

  async streamChat(
    messages: Message[],
    modelId: string | null,
    host: string,
    port: number,
    runtime: Runtime,
    onData: (data: any) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const res = await fetchApi('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages,
        model_id: modelId,
        host,
        port,
        runtime,
        stream: true
      }),
      signal
    });
    if (!res.ok) {
      let errorDetail = 'Chat stream connection failed';
      try {
        const errJson = await res.json();
        errorDetail = errJson.detail || errJson.message || errorDetail;
      } catch {
        // Ignored
      }
      throw new ApiError(res.status, errorDetail);
    }
    await readSSEStream(res, onData, signal);
  }
};
