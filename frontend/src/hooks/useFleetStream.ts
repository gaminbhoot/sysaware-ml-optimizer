import { useState, useEffect, useCallback } from 'react';
import { api } from '../lib/api';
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
  const [pendingNode, setPendingNode] = useState<string | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const [fetchError, setFetchError] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const results = await Promise.allSettled([
        api.getTelemetryHistory(),
        api.getActiveFleetNodes()
      ]);
      const historyResult = results[0];
      const nodesResult = results[1];
      let hasError = false;
      if (historyResult.status === 'fulfilled') {
        setHistory(historyResult.value || []);
        setFetchError(null);
      } else {
        hasError = true;
        console.error('Failed to fetch telemetry history:', historyResult.reason);
      }
      if (nodesResult.status === 'fulfilled') {
        setActiveNodes(nodesResult.value || []);
        if (!hasError) setFetchError(null);
      } else {
        hasError = true;
        console.error('Failed to fetch fleet nodes:', nodesResult.reason);
      }
      if (hasError) {
        const msg = (nodesResult.status === 'rejected' ? String((nodesResult as any).reason) : '') || (historyResult.status === 'rejected' ? String((historyResult as any).reason) : 'Unknown error');
        setFetchError(msg);
        // Retain last known good state; show degraded banner but keep legacy title for test compat
        const bothFailed = historyResult.status === 'rejected' && nodesResult.status === 'rejected';
        addNotification({
          type: 'error',
          title: bothFailed ? 'Sync Failed' : 'Fleet API Degraded',
          message: bothFailed ? 'Could not connect to the telemetry server. Retrying...' : 'Fleet API temporarily unavailable — showing last known fleet state.'
        });
      }
    } catch (e) {
      setFetchError(String(e));
      addNotification({
        type: 'error',
        title: 'Sync Failed',
        message: 'Could not connect to the telemetry server. Retrying...'
      });
    } finally {
      setIsRefreshing(false);
    }
  }, [addNotification]);

  useEffect(() => {
    let pollInterval: number;
    let eventSource: EventSource | null = null;
    let reconnectTimeout: number;
    let disposed = false;

    const connectStream = async () => {
      if (eventSource) eventSource.close();
      
      let token = '';
      try {
        const apiKey = sessionStorage.getItem('sysaware_api_key');
        if (apiKey) {
          token = await api.getStreamToken();
        }
      } catch (e) {
        console.error("Failed to retrieve short-lived stream token:", e);
      }

      if (disposed) return;
      const url = token ? `/api/telemetry/stream?token=${encodeURIComponent(token)}` : '/api/telemetry/stream';
      eventSource = new EventSource(url);
      
      eventSource.onopen = () => {
        setIsConnected(true);
        stopPolling();
        startPolling(60000); // Slow fallback polling
        fetchData(); // Immediate fetch on connect
      };

      eventSource.onerror = () => {
        setIsConnected(false);
        stopPolling();
        startPolling(15000); // Revert to faster polling on error
        if (eventSource) {
          eventSource.close();
          eventSource = null;
        }
        reconnectTimeout = window.setTimeout(connectStream, 5000);
      };

      eventSource.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          
          if (!message || typeof message !== 'object') return;

          if (message.type === 'telemetry') {
            const data = message.data;
            if (!data || !data.machine_id) {
              console.warn("Received malformed telemetry message", message);
              return;
            }

            setHistory(prev => {
              const updated = [data, ...prev.filter(h =>
                !(h.machine_id === data.machine_id && h.timestamp === data.timestamp)
              )];
              return updated.slice(0, 100);
            });
            
            setActiveNodes(prev => {
              const nodeIndex = prev.findIndex(n => n.machine_id === data.machine_id);
              const now = new Date().toISOString();
              if (nodeIndex === -1) {
                // Upsert: brand-new node seen via SSE — insert so it appears without refresh
                const profile = (data.hardware_profile as SystemProfile | undefined) || (data.hardware_profile as any) || {};
                const newNode: NodeData = {
                  machine_id: data.machine_id,
                  hardware_profile: profile as SystemProfile,
                  status: 'active',
                  last_seen: now,
                };
                return [...prev, newNode];
              }
              const updated = [...prev];
              updated[nodeIndex] = {
                ...updated[nodeIndex],
                // Preserve existing hardware_profile if SSE payload lacks it
                hardware_profile: (data.hardware_profile as SystemProfile | undefined) || updated[nodeIndex].hardware_profile,
                last_seen: now,
                status: 'active'
              };
              return updated;
            });
          } else if (message.type === 'heartbeat' && message.data?.machine_id) {
            const heartbeat = message.data;
            setActiveNodes(prev => {
              const node = prev.find(item => item.machine_id === heartbeat.machine_id);
              if (node && node.last_seen > heartbeat.last_seen) return prev;
              const next = {
                ...heartbeat,
                hardware_profile: heartbeat.hardware_profile ?? node?.hardware_profile ?? {},
              };
              return node
                ? prev.map(item => item === node ? next : item)
                : [...prev, next];
            });
          } else if (message.type === 'join_request') {
            // Deprecated modal flow — nodes are now auto-approved on join.
            // Refresh so the new active node appears without waiting for the
            // 15 s fallback poll.
            if (message.machine_id) {
              fetchData();
            }
          } else if (message.type === 'fleet_update') {
            // New node just joined or hardware changed — refresh the list.
            fetchData();
          }
        } catch (e) {
          console.error("Failed to parse SSE message", e);
        }
      };
    };

    const startPolling = (ms = 15000) => {
      stopPolling();
      pollInterval = window.setInterval(fetchData, ms);
    };

    const stopPolling = () => {
      if (pollInterval) clearInterval(pollInterval);
    };

    fetchData(); // Initial fetch
    connectStream();

    return () => {
      disposed = true;
      if (eventSource) eventSource.close();
      stopPolling();
      clearTimeout(reconnectTimeout);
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

  const respondToJoinRequest = useCallback(async (id: string, approve: boolean) => {
    if (approve) {
      await api.approveFleetJoin(id);
    } else {
      await api.rejectFleetJoin(id);
    }
    setPendingNode(null);
    if (approve) {
      await fetchData();
    }
  }, [fetchData]);

  return {
    activeNodes,
    history,
    pendingNode,
    isConnected,
    isRefreshing,
    fetchError,
    setPendingNode,
    fetchData,
    deleteNode,
    clearHistory,
    respondToJoinRequest
  };
}
