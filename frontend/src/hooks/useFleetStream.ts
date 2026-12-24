import { useState, useEffect, useCallback, useRef } from 'react';
import { api, ApiError, getCredential } from '../lib/api';
import type { TelemetryData } from '../components/FleetChart';
import type { SystemProfile } from '../types';

export interface NodeData {
  machine_id: string;
  hardware_profile: SystemProfile;
  status: string;
  last_seen: string;
}

interface UseFleetStreamProps {
  addNotification: (notif: { type: 'success' | 'error' | 'info'; title?: string; message: string }) => void;
}

export function useFleetStream({ addNotification }: UseFleetStreamProps) {
  const [activeNodes, setActiveNodes] = useState<NodeData[]>([]);
  const [history, setHistory] = useState<TelemetryData[]>([]);
  const [isConnected, setIsConnected] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isLoading, setIsLoading] = useState(true);

  const [fetchError, setFetchError] = useState<string | null>(null);

  const refresh = useRef<Promise<void> | null>(null);
  const refreshAgain = useRef(false);
  const lastError = useRef<string | null>(null);

  const fetchData = useCallback(() => {
    if (refresh.current) {
      refreshAgain.current = true;
      return refresh.current;
    }

    setIsRefreshing(true);
    const readSnapshots = async () => {
      do {
        refreshAgain.current = false;
        const [historyResult, nodesResult] = await Promise.allSettled([
          api.getTelemetryHistory(),
          api.getActiveFleetNodes(),
        ]);
        if (historyResult.status === 'fulfilled') setHistory(historyResult.value || []);
        if (nodesResult.status === 'fulfilled') setActiveNodes(nodesResult.value || []);
        setIsLoading(false);

        const error = nodesResult.status === 'rejected' ? String(nodesResult.reason)
          : historyResult.status === 'rejected' ? String(historyResult.reason) : null;
        setFetchError(error);
        const needsKey = nodesResult.status === 'rejected' && nodesResult.reason instanceof ApiError && nodesResult.reason.status === 401;
        if (error && error !== lastError.current) {
          const bothFailed = historyResult.status === 'rejected' && nodesResult.status === 'rejected';
          addNotification({
            type: 'error',
            title: bothFailed ? 'Sync Failed' : 'Fleet API Degraded',
            message: needsKey ? 'This browser needs the access key. Enter it in Settings.'
              : bothFailed ? 'Could not connect to the telemetry server. Retrying...'
              : 'Fleet API temporarily unavailable. Showing last known fleet state.',
          });
        }
        lastError.current = error;
      } while (refreshAgain.current);
    };
    refresh.current = readSnapshots().finally(() => {
      refresh.current = null;
      setIsRefreshing(false);
    });
    return refresh.current;
  }, [addNotification]);

  useEffect(() => {
    let pollInterval: number;
    let reconnectTimeout: number;
    let updateTimeout: number | undefined;
    let eventSource: EventSource | null = null;
    let lastStreamRefresh = 0;
    let disposed = false;

    const startPolling = (ms: number) => {
      clearInterval(pollInterval);
      pollInterval = window.setInterval(fetchData, ms);
    };

    const scheduleRefresh = () => {
      if (updateTimeout !== undefined) return;
      // Coalesce bursts of node and history updates into one snapshot refresh.
      const delay = Math.max(0, 1500 - (Date.now() - lastStreamRefresh));
      updateTimeout = window.setTimeout(() => {
        updateTimeout = undefined;
        lastStreamRefresh = Date.now();
        void fetchData();
      }, delay);
    };

    const connectStream = async () => {
      let token = '';
      try {
        if (getCredential()) token = await api.getStreamToken();
      } catch (error) {
        console.error('Failed to obtain a Fleet stream token:', error);
      }

      if (disposed) return;
      eventSource = new EventSource(token
        ? `/api/telemetry/stream?token=${encodeURIComponent(token)}`
        : '/api/telemetry/stream');

      eventSource.onopen = () => {
        setIsConnected(true);
        startPolling(60000);
        void fetchData();
      };
      eventSource.onerror = () => {
        setIsConnected(false);
        eventSource?.close();
        eventSource = null;
        startPolling(15000);
        reconnectTimeout = window.setTimeout(connectStream, 5000);
      };
      eventSource.onmessage = ({ data }) => {
        try {
          const type = JSON.parse(data)?.type;
          if (type === 'telemetry' || type === 'heartbeat' || type === 'fleet_update' || type === 'join_request') {
            scheduleRefresh();
          }
        } catch (error) {
          console.error('Failed to parse Fleet stream event:', error);
        }
      };
    };

    void fetchData();
    startPolling(15000);
    void connectStream();

    return () => {
      disposed = true;
      eventSource?.close();
      clearInterval(pollInterval);
      clearTimeout(reconnectTimeout);
      clearTimeout(updateTimeout);
    };
  }, [fetchData]);

  const deleteNode = useCallback(async (id: string) => {
    await api.removeFleetNode(id);
    await fetchData();
  }, [fetchData]);

  const clearHistory = useCallback(async (range: string) => {
    await api.clearTelemetryHistory(range);
    await fetchData();
  }, [fetchData]);

  return {
    activeNodes,
    history,
    isConnected,
    isRefreshing,
    isLoading,
    fetchError,
    fetchData,
    deleteNode,
    clearHistory,
  };
}
