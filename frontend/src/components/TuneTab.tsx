import { Zap, RefreshCcw, Activity } from 'lucide-react';
import type { ModelAnalysis, RuntimeBenchmarkSample, RuntimeTuningProgress } from '../types';

const TEST_LABELS: Record<RuntimeBenchmarkSample['test'], string> = {
  single: 'One request',
  concurrent: 'Two requests at once',
  long_prompt: 'Long prompt',
};

interface TuneTabProps {
  modelAnalysis: ModelAnalysis | null;
  isRuntimeTuning: boolean;
  runtimeTuningProgress: RuntimeTuningProgress[];
  runtimeSamples: RuntimeBenchmarkSample[];
  runRuntimeTuner: () => Promise<void>;
}

export const TuneTab = ({
  modelAnalysis,
  isRuntimeTuning,
  runtimeTuningProgress,
  runtimeSamples,
  runRuntimeTuner,
}: TuneTabProps) => (
  <div className="glass-card p-10">
    {!modelAnalysis?.runtimeConnection ? (
      <div className="py-20 flex flex-col items-center text-center">
        <Zap size={48} className="text-white/10 mb-6" />
        <h3 className="text-xl font-light mb-2">Connect a runtime model</h3>
        <p className="text-sm text-white/40 max-w-sm">Sync a loaded LM Studio or Ollama model in Inspect to benchmark it.</p>
      </div>
    ) : (
      <div className="flex flex-col gap-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h3 className="text-2xl font-light mb-2">Runtime Benchmark</h3>
            <p className="text-sm text-white/40">Measures real speed with one request, two at once, and a long prompt.</p>
          </div>
          <button
            onClick={runRuntimeTuner}
            disabled={isRuntimeTuning}
            className="flex items-center gap-3 px-8 py-4 bg-emerald text-black rounded-xl font-mono text-[10px] uppercase tracking-widest disabled:opacity-50"
          >
            {isRuntimeTuning ? <RefreshCcw size={16} className="animate-spin" /> : <Activity size={16} />}
            {isRuntimeTuning ? 'Benchmarking…' : 'Run Benchmark'}
          </button>
        </div>

        {runtimeSamples.length > 0 && (
          <div className="grid grid-cols-[repeat(auto-fit,minmax(11rem,1fr))] gap-4">
            {runtimeSamples.map(sample => (
              <div key={sample.test} className="bg-white/[0.03] border border-white/5 rounded-2xl p-6">
                <p className="text-sm text-white/60">{TEST_LABELS[sample.test]}</p>
                <p className="text-xl font-mono my-3 whitespace-nowrap">{sample.tokens_per_second.toFixed(1)} tok/s</p>
                <p className="text-xs text-white/60">First token in {sample.time_to_first_token_seconds.toFixed(2)} s</p>
                {sample.concurrency > 1 && <p className="text-xs text-white/60">{sample.combined_tokens_per_second.toFixed(1)} tok/s combined</p>}
              </div>
            ))}
          </div>
        )}

        {runtimeTuningProgress.length > 0 && (
          <div role="log" className="bg-black/40 border border-white/5 rounded-2xl p-6 space-y-2 font-mono text-xs text-white/60">
            {runtimeTuningProgress.map((event, index) => <p key={index}>{event.message}</p>)}
          </div>
        )}
      </div>
    )}
  </div>
);
