import { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  MessageCircle, Settings, X
} from 'lucide-react';
import { cn } from '../lib/utils';
import { useStore } from '../context/StoreContext';
import { useNotification } from '../context/NotificationContext';
import { api, type PromptResult } from '../lib/api';
import type { ModelAnalysis } from '../types';
import { ConversationSidebar } from '../components/ConversationSidebar';
import { PromptLab } from '../components/PromptLab';
import { ChatWorkspace } from '../components/ChatWorkspace';
import { useConversations } from '../hooks/useConversations';
import { useChatStream } from '../hooks/useChatStream';

export const Prompts = () => {
  const { modelAnalysis, selectedClient, lmStudioHost, lmStudioPort } = useStore();
  const runtimeName = selectedClient === 'ollama' ? 'Ollama' : 'LM Studio';
  const { addNotification } = useNotification();
  
  // Layout states
  const [isChatOpen, setIsChatOpen] = useState(false);
  const [isLabSidebarOpen, setIsLabSidebarOpen] = useState(() => window.matchMedia('(min-width: 1280px)').matches);
  const [isConversationsSidebarOpen, setIsConversationsSidebarOpen] = useState(() => window.matchMedia('(min-width: 1024px)').matches);

  // System Prompt & Models
  const [selectedModel, setSelectedModel] = useState<string>('');
  const [availableModels, setAvailableModels] = useState<ModelAnalysis[]>([]);
  const [isModelsLoading, setIsModelsLoading] = useState(false);
  const [isLoadingModel, setIsLoadingModel] = useState(false);
  const [isModelDropdownOpen, setIsModelDropdownOpen] = useState(false);
  const [showSystemPromptModal, setShowSystemPromptModal] = useState(false);
  const [tempSystemPrompt, setTempSystemPrompt] = useState('');

  // Conversation title edit
  const [isEditingConversationId, setIsEditingConversationId] = useState<string | null>(null);
  const [editedConversationTitle, setEditedConversationTitle] = useState('');

  // User Message Inline Edit
  const [editingMessageIndex, setEditingMessageIndex] = useState<number | null>(null);
  const [editingMessageText, setEditingMessageText] = useState('');

  // Chat Input
  const [chatInput, setChatInput] = useState('');

  // Lab State
  const [labInput, setLabInput] = useState('');
  const [labIntent, setLabIntent] = useState('general');
  const [labResult, setLabResult] = useState<PromptResult | null>(null);
  const [isOptimizing, setIsOptimizing] = useState(false);

  const [isInlineOptimizing, setIsInlineOptimizing] = useState(false);

  const HARDWARE_SUGGESTIONS = [
    "Optimize context splitting for VRAM",
    "Tweak prompt structure for Apple Silicon",
    "Reduce redundant tokens in diagnostic prompt",
    "Design system prompt for CUDA latency optimization"
  ];

  // Conversations Custom Hook
  const {
    conversations,
    currentChatId,
    setCurrentChatId,
    activeChat,
    chatHistory,
    isInitialState,
    updateActiveChatMessages,
    updateSystemPrompt,
    updateActiveChatModel,
    startNewChat,
    deleteChat,
    renameChat,
    clearAllConversations,
    setConversations
  } = useConversations({
    modelId: modelAnalysis?.model_id || modelAnalysis?.model_name || 'default',
    addNotification
  });

  // Chat Streaming Custom Hook
  const {
    isTyping,
    handleSendMessage: handleSendMessageHook,
    stopGeneration,
    handleEditMessageSubmit: handleEditMessageSubmitHook,
    handleRegenerate
  } = useChatStream({
    currentChatId,
    chatHistory,
    selectedModel,
    modelAnalysis,
    systemPrompt: activeChat?.systemPrompt ?? '',
    isInitialState,
    runtime: selectedClient,
    lmStudioHost,
    lmStudioPort,
    updateActiveChatMessages,
    setConversations,
    addNotification
  });

  const handleInlineOptimize = async () => {
    if (!chatInput.trim() || isInlineOptimizing) return;
    setIsInlineOptimizing(true);
    try {
      const data = await api.optimizePrompt(chatInput, 'general');
      if (!data.result?.optimized_prompt) throw new Error('The optimizer returned no prompt.');
      setChatInput(data.result.optimized_prompt);
      addNotification({ type: 'success', message: 'Prompt optimized.' });
    } catch (e) {
      addNotification({ type: 'error', title: 'Optimization Failed', message: e instanceof Error ? e.message : 'Could not optimize the prompt.' });
    } finally {
      setIsInlineOptimizing(false);
    }
  };

  // Sync selectedModel state when activeChat's modelId updates
  useEffect(() => {
    if (activeChat?.modelId) {
      setSelectedModel(activeChat.modelId);
    }
  }, [currentChatId, activeChat?.modelId]);

  // Fetch available models from backend — always reconcile stale persisted modelId
  const fetchAvailableModels = async () => {
    setIsModelsLoading(true);
    try {
      const host = lmStudioHost || '127.0.0.1';
      const port = lmStudioPort || 1234;
      const models = await api.listRuntimeModels(selectedClient, host, port);
      setAvailableModels(models || []);
      if (models && models.length > 0) {
        const selectedStillValid = selectedModel ? models.some((m: any) => m.model_id === selectedModel) : false;
        const activeStillValid = modelAnalysis?.model_id ? models.some((m: any) => m.model_id === modelAnalysis.model_id) : false;
        if (!selectedModel || !selectedStillValid) {
          // Prefer the currently loaded model if it exists in the list, otherwise smallest chat model
          let nextId: string | null = null;
          if (activeStillValid && modelAnalysis?.model_id) {
            nextId = modelAnalysis.model_id;
          } else {
            const chatModels = models.filter((m: any) => m.model_name && !m.model_name.toLowerCase().includes('embed'));
            const sorted = [...chatModels].sort((a: any, b: any) => (a.num_params || a.size_mb || 0) - (b.num_params || b.size_mb || 0));
            const smallest = sorted[0] || models[0];
            nextId = smallest?.model_id || null;
          }
          if (nextId && nextId !== selectedModel) {
            setSelectedModel(nextId);
            // also heal the persisted conversation's modelId so we don't resurrect stale id
            if (currentChatId) updateActiveChatModel(nextId);
          }
        }
      }
    } catch (err) {
      setAvailableModels([]);
      addNotification({ type: 'error', title: `${runtimeName} Unavailable`, message: err instanceof Error ? err.message : 'Could not list chat models.' });
    } finally {
      setIsModelsLoading(false);
    }
  };

  useEffect(() => {
    if (isChatOpen) {
      fetchAvailableModels();
    }
  }, [isChatOpen, selectedClient, lmStudioHost, lmStudioPort]);

  // Heal stale selection if availableModels arrives after initial render (e.g., cached models load)
  useEffect(() => {
    if (availableModels.length > 0 && selectedModel) {
      const stillValid = availableModels.some((m: any) => m.model_id === selectedModel);
      if (!stillValid) {
        const chatModels = availableModels.filter((m: any) => m.model_name && !m.model_name.toLowerCase().includes('embed'));
        const sorted = [...chatModels].sort((a: any, b: any) => (a.num_params || a.size_mb || 0) - (b.num_params || b.size_mb || 0));
        const smallest = sorted[0] || availableModels[0];
        const nextId = smallest?.model_id;
        if (nextId) {
          setSelectedModel(nextId);
          if (currentChatId) updateActiveChatModel(nextId);
        }
      }
    }
  }, [availableModels, selectedModel, currentChatId]);

  // Handle model change / loading
  const handleModelChange = async (modelId: string) => {
    setIsModelDropdownOpen(false);
    setIsLoadingModel(true);
    addNotification({ type: 'info', message: `Selecting model in ${runtimeName}...` });
    try {
      const host = lmStudioHost || '127.0.0.1';
      const port = lmStudioPort || 1234;
      const model = availableModels.find(candidate => candidate.model_id === modelId);
      if (!model?.loaded) {
        await api.loadRuntimeModel(selectedClient, host, port, model?.base_id || modelId);
      }
      
      setSelectedModel(modelId);
      updateActiveChatModel(modelId);
      addNotification({ type: 'success', message: `Model loaded: ${modelId}` });
    } catch (err: any) {
      console.error("Load failed:", err);
      addNotification({ type: 'error', title: 'Model Load Failed', message: err.message || 'Could not load model.' });
    } finally {
      setIsLoadingModel(false);
    }
  };

  // Optimize prompt inside the Laboratory panel
  const optimizePromptAction = async () => {
    if (!labInput.trim()) return;
    setIsOptimizing(true);
    setLabResult(null);
    try {
      const data = await api.optimizePrompt(labInput, labIntent);
      if (!data.result?.optimized_prompt) throw new Error('The optimizer returned no prompt.');
      setLabResult(data.result);
    } catch (e) {
      addNotification({ type: 'error', title: 'Optimization Failed', message: e instanceof Error ? e.message : 'Could not optimize the prompt.' });
    } finally {
      setIsOptimizing(false);
    }
  };

  const changeLabInput = (input: string) => {
    setLabInput(input);
    setLabResult(null);
  };

  const changeLabIntent = (intent: string) => {
    setLabIntent(intent);
    setLabResult(null);
  };

  const handleSendMessage = async (customMsg?: string) => {
    await handleSendMessageHook(chatInput, () => setChatInput(''), customMsg);
  };

  // Inject lab optimization result into chat input
  const injectToChat = () => {
    if (labResult?.optimized_prompt) {
      if (!isChatOpen) {
        setIsChatOpen(true);
      }
      setChatInput(labResult.optimized_prompt);
      addNotification({ type: 'success', message: 'Ready in chat input.' });
    }
  };

  const handleEditMessageSubmit = (index: number, newText: string) => {
    handleEditMessageSubmitHook(index, newText);
    setEditingMessageIndex(null);
  };

  // Open System Instructions modal
  const openSystemPromptModal = () => {
    setTempSystemPrompt(activeChat?.systemPrompt || '');
    setShowSystemPromptModal(true);
  };

  // Below 1024px the conversation list covers the chat.
  const closeConversationsIfOverlaid = () => {
    if (!window.matchMedia('(min-width: 1024px)').matches) setIsConversationsSidebarOpen(false);
  };

  const saveSystemPrompt = (promptText: string) => {
    updateSystemPrompt(promptText);
    addNotification({ type: 'success', message: 'System instructions saved.' });
    setShowSystemPromptModal(false);
  };

  return (
    <div className={cn(
      "min-h-screen bg-black text-white selection:bg-emerald/30 flex flex-col",
      isChatOpen && "min-h-0 h-[calc(100dvh-5rem)] md:h-dvh overflow-hidden"
    )}>
      
      {/* Background Ambience */}
      <div className="fixed inset-0 pointer-events-none z-0">
        <div className="absolute top-[-10%] right-[-10%] w-[50vw] h-[50vw] bg-emerald/[0.03] blur-[150px] rounded-full" />
        <div className="absolute bottom-[-10%] left-[-10%] w-[40vw] h-[40vw] bg-silver/[0.02] blur-[120px] rounded-full" />
      </div>

      {/* Unified Header */}
      {!isChatOpen && (
        <div className="relative z-10 pt-10 pb-4 md:pt-14 md:pb-6 px-6 md:px-12 max-w-[1800px] mx-auto w-full flex-shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-4xl md:text-6xl font-light tracking-tighter mb-1">
                Prompt <span className="text-white/20 italic">Engine</span>
              </h1>
              <div className="flex items-center gap-3">
                <p className="text-[10px] font-mono text-white/30 uppercase tracking-[0.3em]">Hardware-Aware Optimization Lab</p>
              </div>
            </div>

            <motion.button 
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              onClick={() => setIsChatOpen(!isChatOpen)}
              className={cn(
                "flex items-center gap-3 px-8 py-4 rounded-2xl border transition-all duration-500 shadow-2xl z-20",
                isChatOpen ? "bg-white text-black border-white" : "bg-white/5 text-white border-white/10 hover:bg-white/10 backdrop-blur-xl"
              )}
            >
              <MessageCircle size={16} className={cn("transition-transform duration-500", isChatOpen && "rotate-180")} />
              <span className="text-xs font-mono uppercase tracking-[0.2em]">{isChatOpen ? 'Close Chat' : 'Open Chat'}</span>
            </motion.button>
          </div>
        </div>
      )}

      <div className={cn(
        "relative z-10 flex-1 flex min-h-0 w-full",
        isChatOpen 
          ? "overflow-hidden px-0 pb-0 gap-0 max-w-none"
          : "px-6 md:px-12 pb-8 gap-6 max-w-[1800px] mx-auto"
      )}>
        
        {/* CLOSED CHAT LAYOUT: Center standalone Prompt Lab */}
        {!isChatOpen && (
          <div className="w-full max-w-5xl mx-auto flex flex-col">
            <PromptLab
              isSidebar={false}
              labInput={labInput}
              setLabInput={changeLabInput}
              labIntent={labIntent}
              setLabIntent={changeLabIntent}
              optimizePromptAction={optimizePromptAction}
              isOptimizing={isOptimizing}
              labResult={labResult}
              injectToChat={injectToChat}
              addNotification={addNotification}
            />
          </div>
        )}

        {/* OPEN CHAT LAYOUT: Full-width Chat, left conversations, right sidebar lab */}
        {isChatOpen && (
          <div className="flex-1 flex overflow-hidden w-full h-full gap-0">
            
            {/* Conversation sidebar (Left) */}
            <ConversationSidebar
              conversations={conversations}
              currentChatId={currentChatId}
              setCurrentChatId={(id) => { setCurrentChatId(id); closeConversationsIfOverlaid(); }}
              onClose={() => setIsConversationsSidebarOpen(false)}
              isConversationsSidebarOpen={isConversationsSidebarOpen}
              startNewChat={() => { startNewChat(); closeConversationsIfOverlaid(); }}
              isEditingConversationId={isEditingConversationId}
              setIsEditingConversationId={setIsEditingConversationId}
              editedConversationTitle={editedConversationTitle}
              setEditedConversationTitle={setEditedConversationTitle}
              renameChat={renameChat}
              deleteChat={deleteChat}
              clearAllConversations={clearAllConversations}
            />

            {/* Chat Workspace (Center) */}
            <ChatWorkspace
              activeChat={activeChat}
              chatHistory={chatHistory}
              chatInput={chatInput}
              setChatInput={setChatInput}
              isTyping={isTyping}
              stopGeneration={stopGeneration}
              handleSendMessage={handleSendMessage}
              editingMessageIndex={editingMessageIndex}
              editingMessageText={editingMessageText}
              setEditingMessageIndex={setEditingMessageIndex}
              setEditingMessageText={setEditingMessageText}
              handleEditMessageSubmit={handleEditMessageSubmit}
              handleRegenerate={handleRegenerate}
              selectedModel={selectedModel}
              availableModels={availableModels}
              isModelsLoading={isModelsLoading}
              isLoadingModel={isLoadingModel}
              handleModelChange={handleModelChange}
              isModelDropdownOpen={isModelDropdownOpen}
              setIsModelDropdownOpen={setIsModelDropdownOpen}
              isConversationsSidebarOpen={isConversationsSidebarOpen}
              setIsConversationsSidebarOpen={setIsConversationsSidebarOpen}
              isLabSidebarOpen={isLabSidebarOpen}
              setIsLabSidebarOpen={setIsLabSidebarOpen}
              isInitialState={isInitialState}
              addNotification={addNotification}
              handleInlineOptimize={handleInlineOptimize}
              isInlineOptimizing={isInlineOptimizing}
              openSystemPromptModal={openSystemPromptModal}
              setIsChatOpen={setIsChatOpen}
              HARDWARE_SUGGESTIONS={HARDWARE_SUGGESTIONS}
              updateActiveChatMessages={updateActiveChatMessages}
            />

            {/* Collapsible Laboratory Sidebar (Right) */}
            <AnimatePresence>
              {isLabSidebarOpen && (
                <motion.div
                  initial={{ width: 0, opacity: 0 }}
                  animate={{ width: 420, opacity: 1 }}
                  exit={{ width: 0, opacity: 0 }}
                  transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                  className="flex-shrink-0 max-w-[90vw] h-full overflow-hidden flex flex-col border-l border-white/10 bg-[#0a0a0c] absolute right-0 xl:relative z-20"
                >
                  <PromptLab
                    isSidebar={true}
                    onClose={() => setIsLabSidebarOpen(false)}
                    labInput={labInput}
                    setLabInput={changeLabInput}
                    labIntent={labIntent}
                    setLabIntent={changeLabIntent}
                    optimizePromptAction={optimizePromptAction}
                    isOptimizing={isOptimizing}
                    labResult={labResult}
                    injectToChat={injectToChat}
                    addNotification={addNotification}
                  />
                </motion.div>
              )}
            </AnimatePresence>

          </div>
        )}

      </div>

      {/* System Prompt Modal Overlay */}
      <AnimatePresence>
        {showSystemPromptModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-6">
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="glass-card max-w-lg w-full border border-white/10 overflow-hidden rounded-[32px] shadow-2xl relative"
            >
              <div className="p-6 border-b border-white/5 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <Settings className="text-emerald" size={16} />
                  <span className="text-xs font-mono uppercase tracking-widest text-white">System Instructions</span>
                </div>
                <button 
                  onClick={() => setShowSystemPromptModal(false)}
                  className="p-1.5 hover:bg-white/5 rounded-lg border border-white/5 text-white/40 hover:text-white transition-colors"
                >
                  <X size={14} />
                </button>
              </div>

              <div className="p-6 space-y-4">
                <p className="text-[11px] font-mono text-white/40 leading-relaxed">
                  Provide custom instructions that guide the behavior of the assistant throughout the chat.
                </p>
                <textarea
                  value={tempSystemPrompt}
                  onChange={(e) => setTempSystemPrompt(e.target.value)}
                  placeholder="e.g. You are a senior CUDA engineer. Keep details highly technical..."
                  className="w-full bg-black/40 border border-white/10 rounded-2xl p-4 text-white text-xs font-mono focus:outline-none focus:border-emerald/40 resize-none min-h-[140px] leading-relaxed"
                />
              </div>

              <div className="p-6 border-t border-white/5 flex justify-end gap-3 bg-white/[0.01]">
                <button
                  onClick={() => setShowSystemPromptModal(false)}
                  className="px-4 py-2.5 rounded-xl border border-white/5 bg-white/5 text-[10px] uppercase font-mono tracking-wider hover:bg-white/10 text-white transition-colors"
                >
                  Cancel
                </button>
                <button
                  onClick={() => saveSystemPrompt(tempSystemPrompt)}
                  className="px-4 py-2.5 rounded-xl bg-emerald text-black text-[10px] uppercase font-mono tracking-wider hover:scale-102 active:scale-98 transition-transform font-bold"
                >
                  Save Instructions
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

    </div>
  );
};
