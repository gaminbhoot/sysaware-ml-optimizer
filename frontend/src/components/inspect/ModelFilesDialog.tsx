import { useState } from 'react';
import { File, FolderOpen } from 'lucide-react';
import { api } from '../../lib/api';
import { SkeletonList } from '../ui/Skeleton';
import { Modal } from '../ui/Modal';

export function ModelFilesDialog({ onSelect }: { onSelect: (path: string) => void }) {
  const [open, setOpen] = useState(false);
  const [directory, setDirectory] = useState<string>();
  const [listing, setListing] = useState<Awaited<ReturnType<typeof api.listModelFiles>>>();
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function browse(path?: string) {
    setDirectory(path);
    setListing(undefined);
    setError('');
    setLoading(true);
    try {
      setListing(await api.listModelFiles(path));
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Could not list model files.');
    } finally {
      setLoading(false);
    }
  }

  function select(path: string) {
    onSelect(path);
    setOpen(false);
  }

  return (
    <>
      <button
        onClick={() => { setOpen(true); void browse(); }}
        className="flex items-center gap-2 px-5 h-10 rounded-xl border border-white/10 bg-white/5 text-white text-xs hover:bg-white/10"
      >
        <FolderOpen size={14} /> Browse
      </button>
      <Modal isOpen={open} onClose={() => setOpen(false)} title="Browse model files">
        {directory && (
          <div className="flex items-center gap-3 mb-4 text-sm">
            <button disabled={loading} onClick={() => void browse(listing?.parent ?? undefined)}>Back</button>
            <p className="truncate text-white/60" title={directory}>{directory}</p>
          </div>
        )}
        {loading && <SkeletonList label="Loading model files" count={4} className="space-y-2 mb-2" itemClassName="h-9" />}
        {error && <p role="alert" className="text-rose-300">{error}</p>}
        {listing && (
          <>
            {listing.entries.length === 0 && (
              <p className="text-sm text-white/60">
                {directory ? 'This directory is empty.' : 'No model directories are available on this server.'}
              </p>
            )}
            <ul className="max-h-64 overflow-y-auto space-y-2">
              {listing.entries.map(entry => (
                <li key={entry.path}>
                  <button
                    onClick={() => entry.directory ? void browse(entry.path) : select(entry.path)}
                    className="flex items-center gap-2 w-full rounded-lg p-2 text-left text-sm hover:bg-white/10"
                  >
                    {entry.directory ? <FolderOpen size={16} /> : <File size={16} />}
                    <span className="truncate">{entry.name}</span>
                  </button>
                </li>
              ))}
            </ul>
            {directory && listing.can_select_directory && (
              <button onClick={() => select(directory)} className="mt-4 px-4 py-2 rounded-lg bg-white text-black">
                Use this model folder
              </button>
            )}
          </>
        )}
      </Modal>
    </>
  );
}
