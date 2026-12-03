import { createContext, useContext, useState } from "react";
import type { ReactNode, Dispatch, SetStateAction } from "react";
import type { SystemProfile, ModelAnalysis, Strategy, DiagnosticFinding, RuntimeBenchmarkSample, RuntimeTuningProgress, Runtime } from "../types";

interface StoreState {
  systemProfile: SystemProfile | null;
  setSystemProfile: Dispatch<SetStateAction<SystemProfile | null>>;
  modelAnalysis: ModelAnalysis | null;
  setModelAnalysis: Dispatch<SetStateAction<ModelAnalysis | null>>;
  strategy: Strategy | null;
  setStrategy: Dispatch<SetStateAction<Strategy | null>>;
  modelPath: string;
  setModelPath: Dispatch<SetStateAction<string>>;
  goal: string;
  setGoal: Dispatch<SetStateAction<string>>;
  lmStudioHost: string;
  setLmStudioHost: Dispatch<SetStateAction<string>>;
  lmStudioPort: number;
  setLmStudioPort: Dispatch<SetStateAction<number>>;
  selectedClient: Runtime;
  setSelectedClient: Dispatch<SetStateAction<Runtime>>;
  // Live Tuning State
  isTuning: boolean;
  setIsTuning: Dispatch<SetStateAction<boolean>>;
  tuningProgress: string;
  setTuningProgress: Dispatch<SetStateAction<string>>;
  tuningCandidates: any[];
  setTuningCandidates: Dispatch<SetStateAction<any[]>>;
  winningConfig: any;
  setWinningConfig: Dispatch<SetStateAction<any>>;
  // Path A: Diagnostic State
  isDiagnosing: boolean;
  setIsDiagnosing: Dispatch<SetStateAction<boolean>>;
  diagnosticFindings: DiagnosticFinding[] | null;
  setDiagnosticFindings: Dispatch<SetStateAction<DiagnosticFinding[] | null>>;
  // Path B: Runtime Tuner State
  isRuntimeTuning: boolean;
  setIsRuntimeTuning: Dispatch<SetStateAction<boolean>>;
  runtimeTuningProgress: RuntimeTuningProgress[];
  setRuntimeTuningProgress: Dispatch<SetStateAction<RuntimeTuningProgress[]>>;
  runtimeSamples: RuntimeBenchmarkSample[];
  setRuntimeSamples: Dispatch<SetStateAction<RuntimeBenchmarkSample[]>>;
  availableModels: ModelAnalysis[];
  setAvailableModels: Dispatch<SetStateAction<ModelAnalysis[]>>;
}

const StoreContext = createContext<StoreState | undefined>(undefined);

export const StoreProvider = ({ children }: { children: ReactNode }) => {
  const [systemProfile, setSystemProfile] = useState<SystemProfile | null>(null);
  const [modelAnalysis, setModelAnalysis] = useState<ModelAnalysis | null>(null);
  const [strategy, setStrategy] = useState<Strategy | null>(null);
  const [modelPath, setModelPath] = useState("");
  const [goal, setGoal] = useState("latency");
  const [lmStudioHost, setLmStudioHost] = useState("127.0.0.1");
  const [lmStudioPort, setLmStudioPort] = useState(1234);
  const [selectedClient, setSelectedClient] = useState<Runtime>('lmstudio');
  
  // Live Tuning
  const [isTuning, setIsTuning] = useState(false);
  const [tuningProgress, setTuningProgress] = useState("Idle");
  const [tuningCandidates, setTuningCandidates] = useState<any[]>([]);
  const [winningConfig, setWinningConfig] = useState<any>(null);

  // Path A
  const [isDiagnosing, setIsDiagnosing] = useState(false);
  const [diagnosticFindings, setDiagnosticFindings] = useState<DiagnosticFinding[] | null>(null);

  // Path B
  const [isRuntimeTuning, setIsRuntimeTuning] = useState(false);
  const [runtimeTuningProgress, setRuntimeTuningProgress] = useState<RuntimeTuningProgress[]>([]);
  const [runtimeSamples, setRuntimeSamples] = useState<RuntimeBenchmarkSample[]>([]);

  const [availableModels, setAvailableModels] = useState<ModelAnalysis[]>([]);

  return (
    <StoreContext.Provider value={{
      systemProfile, setSystemProfile,
      modelAnalysis, setModelAnalysis,
      strategy, setStrategy,
      modelPath, setModelPath,
      goal, setGoal,
      lmStudioHost, setLmStudioHost,
      lmStudioPort, setLmStudioPort,
      selectedClient, setSelectedClient,
      isTuning, setIsTuning,
      tuningProgress, setTuningProgress,
      tuningCandidates, setTuningCandidates,
      winningConfig, setWinningConfig,
      isDiagnosing, setIsDiagnosing,
      diagnosticFindings, setDiagnosticFindings,
      isRuntimeTuning, setIsRuntimeTuning,
      runtimeTuningProgress, setRuntimeTuningProgress,
      runtimeSamples, setRuntimeSamples,
      availableModels, setAvailableModels
    }}>
      {children}
    </StoreContext.Provider>
  );
};

export const useStore = () => {
  const context = useContext(StoreContext);
  if (!context) throw new Error("useStore must be used within StoreProvider");
  return context;
};
