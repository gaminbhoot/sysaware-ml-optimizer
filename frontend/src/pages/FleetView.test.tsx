import { render, screen, waitFor, act, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { FleetView } from './FleetView';
import { MemoryRouter } from 'react-router-dom';
import { NotificationProvider } from '../context/NotificationContext';
import { NotificationContainer } from '../components/Notification';

// Mock the API calls
vi.stubGlobal('fetch', vi.fn());

describe('FleetView Robustness', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  const renderWithProviders = (ui: React.ReactNode) => {
    return render(
      <NotificationProvider>
        <MemoryRouter>
          {ui}
          <NotificationContainer />
        </MemoryRouter>
      </NotificationProvider>
    );
  };

  it('renders loading state initially and then data', async () => {
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', history: [] })
    });
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', nodes: [] })
    });

    renderWithProviders(<FleetView />);

    expect(screen.getByRole('heading', { name: /Fleet Status/i })).toBeInTheDocument();
    
    await waitFor(() => {
      expect(screen.getByText('No active nodes detected.')).toBeInTheDocument();
    });
  });

  it('handles API failure gracefully', async () => {
    // Mock a network failure
    (fetch as any).mockRejectedValue(new Error('Network Error'));

    renderWithProviders(<FleetView />);

    expect(screen.getByRole('heading', { name: /Fleet Status/i })).toBeInTheDocument();
    
    // Should show error notification
    await waitFor(() => {
      expect(screen.getByText('Sync Failed')).toBeInTheDocument();
      expect(screen.getByText('Could not connect to the telemetry server. Retrying...')).toBeInTheDocument();
    });
  });

  it('says when the access key is missing', async () => {
    vi.mocked(fetch).mockImplementation(async () => Response.json({ detail: 'Unauthorized' }, { status: 401 }));
    renderWithProviders(<FleetView />);
    expect(await screen.findByText(/needs the access key/)).toBeInTheDocument();
  });

  it('renders active nodes correctly', async () => {
    const mockNodes = [
      {
        machine_id: 'test_machine_linux',
        hardware_profile: { cpu: 'Intel i7', ram_gb: 32 },
        status: 'benchmarking',
        last_seen: new Date().toISOString()
      },
      {
        machine_id: 'other_machine_linux',
        hardware_profile: { cpu: 'Apple M3' },
        status: 'idle',
        last_seen: new Date().toISOString()
      }
    ];

    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', history: [] })
    });
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', nodes: mockNodes })
    });

    renderWithProviders(<FleetView />);

    await waitFor(() => {
      expect(screen.getByText('test')).toBeInTheDocument(); // Machine ID split
      expect(screen.getByText('benchmarking')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by hardware' }), {
      target: { value: 'Apple M3' },
    });
    expect(screen.queryByRole('heading', { name: 'test' })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'other' })).toBeInTheDocument();
  });

  it('handles malformed API response gracefully', async () => {
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', history: null }) // malformed history
    });
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', nodes: undefined }) // missing nodes
    });

    renderWithProviders(<FleetView />);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Fleet Status/i })).toBeInTheDocument();
    });
    
    // Should not crash and show empty state
    expect(screen.getByText('No active nodes detected.')).toBeInTheDocument();
  });

  it('refreshes active nodes when a join request SSE message is received', async () => {
    const joinedNode = {
      machine_id: 'new_node_id',
      hardware_profile: { cpu: 'Apple M3', ram_gb: 24 },
      status: 'active',
      last_seen: new Date().toISOString()
    };

    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', history: [], nodes: [] })
    });
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', history: [], nodes: [] })
    });
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', history: [] })
    });
    (fetch as any).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: 'success', nodes: [joinedNode] })
    });

    renderWithProviders(<FleetView />);

    // Get the EventSource instance created by the component
    // We need to trigger its onmessage handler
    const eventSourceInstance = vi.mocked(EventSource).mock.results[0].value;
    
    await act(async () => {
      eventSourceInstance.onmessage({
        data: JSON.stringify({ type: 'join_request', machine_id: 'new_node_id' })
      });
    });

    await waitFor(() => {
      expect(screen.getByText('new')).toBeInTheDocument();
      expect(screen.getByRole('option', { name: 'Apple M3' })).toBeInTheDocument();
    });
    expect(screen.queryByText('Join Request')).not.toBeInTheDocument();
  });

  it('renders charts tab and switches correctly', async () => {
    (fetch as any).mockResolvedValue({
      ok: true,
      json: async () => ({ status: 'success', history: [], nodes: [] })
    });

    renderWithProviders(<FleetView />);

    const chartsTab = screen.getByText('Charts');
    expect(chartsTab).toBeInTheDocument();

    await act(async () => {
      chartsTab.click();
    });

    await waitFor(() => {
      expect(screen.getByText('Fleet Performance Benchmark')).toBeInTheDocument();
    });
  });

  it('loads committed reports from the hub without marking their nodes online', async () => {
    const report = {
      machine_id: 'offline_worker', hardware_profile: {}, goal: 'balanced',
      latency_range: [2, 3], memory_mb: 8, timestamp: '2026-06-01T00:00:00Z',
    };
    const network = vi.mocked(fetch);
    network.mockResolvedValueOnce(Response.json({ history: [] }));
    network.mockResolvedValueOnce(Response.json({ nodes: [] }));
    network.mockResolvedValueOnce(Response.json({ history: [report] }));
    network.mockResolvedValueOnce(Response.json({ nodes: [] }));
    renderWithProviders(<FleetView />);
    const stream = vi.mocked(EventSource).mock.results[0].value;

    await act(async () => {
      stream.onmessage({ data: JSON.stringify({ type: 'telemetry', data: report }) });
    });

    await waitFor(() => expect(network).toHaveBeenCalledTimes(4));
    expect(screen.getByText('No active nodes detected.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'History tab' }));
    expect(await screen.findByText('Upper latency')).toBeInTheDocument();
  });
});
