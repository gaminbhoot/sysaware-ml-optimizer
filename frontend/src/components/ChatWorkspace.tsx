import { useRef, useEffect } from 'react';
import { Sidebar, Settings, Trash2, WandSparkles, X, Bot } from 'lucide-react';
import { cn } from '../lib/utils';
import { TextSkeleton } from './ui/Skeleton';
import { MessageBubble } from './chat/MessageBubble';
import { ChatInputArea } from './chat/ChatInputArea';
import { useStore } from '../context/StoreContext';
import type { Message, Conversation } from '../types';

interface ChatWorkspaceProps {
  activeChat: Conversation | undefined;
  addNotification: (n: any) => void;
  availableModels: any[];
  chatHistory: Message[];
  chatInput: string;
  editingMessageIndex: number | null;
  editingMessageText: string;
  handleEditMessageSubmit: (idx: number, text: string) => void;
  handleInlineOptimize: () => Promise<void>;
  handleModelChange: (id: string) => Promise<void>;
  handleRegenerate: (idx: number) => void;
  handleSendMessage: (customMsg?: string) => Promise<void>;
  HARDWARE_SUGGESTIONS: string[];
  isConversationsSidebarOpen: boolean;
  isInitialState: boolean;
  isInlineOptimizing: boolean;
  isLabSidebarOpen: boolean;
  isLoadingModel: boolean;
  isModelDropdownOpen: boolean;
  isModelsLoading: boolean;
  isTyping: boolean;
  openSystemPromptModal: () => void;
  selectedModel: string;
  setChatInput: (input: string) => void;
  setEditingMessageIndex: (idx: number | null) => void;
  setEditingMessageText: (text: string) => void;
  setIsChatOpen: (open: boolean) => void;
  setIsConversationsSidebarOpen: (open: boolean) => void;
  setIsLabSidebarOpen: (open: boolean) => void;
  setIsModelDropdownOpen: (open: boolean) => void;
  stopGeneration: () => void;
  updateActiveChatMessages: (msgs: Message[]) => void;
}

export const ChatWorkspace = ({
  activeChat,
  addNotification,
  availableModels,
  chatHistory,
  chatInput,
  editingMessageIndex,
  editingMessageText,
  handleEditMessageSubmit,
  handleInlineOptimize,
  handleModelChange,
  handleRegenerate,
  handleSendMessage,
  HARDWARE_SUGGESTIONS: _HARDWARE_SUGGESTIONS,
  isConversationsSidebarOpen,
  isInitialState,
  isInlineOptimizing,
  isLabSidebarOpen,
  isLoadingModel,
  isModelDropdownOpen,
  isModelsLoading,
  isTyping,
  openSystemPromptModal,
  selectedModel,
  setChatInput,
  setEditingMessageIndex,
  setEditingMessageText,
  setIsChatOpen,
  setIsConversationsSidebarOpen,
  setIsLabSidebarOpen,
  setIsModelDropdownOpen,
  stopGeneration,
  updateActiveChatMessages
}: ChatWorkspaceProps) => {
  const { displayName } = useStore();
  const chatEndRef = useRef<HTMLDivElement>(null);

  // Scroll to bottom when history or typing changes
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chatHistory, isTyping]);

  const parseThinking = (text: string) => {
    const thinkRegex = /<think>([\s\S]*?)<\/think>/;
    const match = text.match(thinkRegex);
    if (match) {
      return {
        thinking: match[1],
        content: text.replace(thinkRegex, '').trim(),
        isThinking: false
      };
    }
    
    if (text.includes('<think>')) {
      const parts = text.split('<think>');
      return {
        thinking: parts[1] || '',
        content: '',
        isThinking: true
      };
    }
    
    return {
      thinking: '',
      content: text,
      isThinking: false
    };
  };

  return (
    <div className="flex-1 flex flex-col overflow-hidden h-full bg-black relative z-10">

      {/* Gemini-style bottom glow */}
      <div className="absolute inset-0 bg-black pointer-events-none z-0" />
      <div className="absolute inset-x-0 bottom-0 h-[45vh] bg-gradient-to-t from-[#0f172a]/70 via-[#0f172a]/15 to-transparent pointer-events-none z-0" />
      <div className="absolute inset-x-0 bottom-0 h-[280px] bg-gradient-to-t from-[#1e293b]/30 to-transparent blur-[40px] pointer-events-none z-0" />

      {/* Chat Header — Gemini minimal */}
      <div className={cn(
        "flex items-center justify-between relative z-20 transition-all",
        isInitialState
          ? "p-4 px-5 bg-transparent border-transparent"
          : "p-3 px-5 border-b border-white/[0.06] bg-black/40 backdrop-blur-md"
      )}>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setIsConversationsSidebarOpen(!isConversationsSidebarOpen)}
            className="w-8 h-8 rounded-full bg-white/[0.06] hover:bg-white/[0.10] flex items-center justify-center text-white/60 hover:text-white transition-all"
            title="Toggle sidebar"
          >
            <Sidebar size={14} />
          </button>
          {!isInitialState && (
            <div className="hidden md:flex flex-col ml-1">
              <span className="text-[12px] font-normal text-white/70 leading-tight">
                {activeChat ? activeChat.title : 'New chat'}
              </span>
            </div>
          )}
        </div>

        {/* Center sparkle — only on empty state like Gemini */}
        {isInitialState && (
          <div className="absolute left-1/2 -translate-x-1/2 flex items-center justify-center">
            <div className="w-6 h-6 rounded-full bg-gradient-to-br from-[#4a9eff] via-[#a855f7] to-[#f59e0b] opacity-80 blur-[0.5px]" style={{ clipPath: 'polygon(50% 0%, 61% 35%, 100% 50%, 61% 65%, 50% 100%, 39% 65%, 0% 50%, 39% 35%)' }} />
          </div>
        )}

        <div className="flex items-center gap-2">
          <button
            onClick={openSystemPromptModal}
            className="w-8 h-8 rounded-full bg-white/[0.06] hover:bg-white/[0.10] flex items-center justify-center text-white/50 hover:text-white transition-all"
            title="System Instructions"
          >
            <Settings size={14} />
          </button>
          {!isInitialState && (
            <>
              <button
                onClick={() => {
                  if (isTyping) stopGeneration();
                  updateActiveChatMessages([{ role: 'assistant', content: 'Session reset.' }]);
                }}
                className="w-8 h-8 rounded-full bg-white/[0.06] hover:bg-white/[0.10] flex items-center justify-center text-white/50 hover:text-white transition-all"
                title="Clear Chat"
              >
                <Trash2 size={14} />
              </button>
              <button
                onClick={() => setIsLabSidebarOpen(!isLabSidebarOpen)}
                className={cn(
                  "w-8 h-8 rounded-full flex items-center justify-center transition-all",
                  isLabSidebarOpen
                    ? "bg-emerald/15 text-emerald ring-1 ring-emerald/30"
                    : "bg-white/[0.06] text-white/60 hover:bg-white/[0.10] hover:text-white"
                )}
                title="Prompt enhancer"
                aria-pressed={isLabSidebarOpen}
              >
                <WandSparkles size={16} />
              </button>
            </>
          )}
          <button
            onClick={() => setIsChatOpen(false)}
            className="flex w-8 h-8 rounded-full bg-white/[0.06] hover:bg-white/[0.10] items-center justify-center text-white/50 hover:text-white transition-all"
            title="Close Chat"
          >
            <X size={16} />
          </button>
        </div>
      </div>

      {/* Message List */}
      <div className="flex-1 overflow-y-auto scrollbar-hide relative z-10">
        {isInitialState ? (
          <div className="flex flex-col items-center justify-center h-full w-full max-w-2xl mx-auto text-center px-6 -mt-16">
            <h1 className="text-[32px] md:text-[40px] font-light tracking-tight text-white leading-[1.15] font-sans">
              {displayName ? `Hi ${displayName},` : 'Hi,'}
            </h1>
            <h2 className="text-[32px] md:text-[40px] font-light tracking-tight text-white/90 leading-[1.15] mb-16">
              What's on your mind?
            </h2>
            {/* suggestions removed for Gemini empty state — kept in context for future */}
          </div>
        ) : (
          <div className="p-6 md:p-10 space-y-10 max-w-3xl mx-auto w-full flex-grow flex flex-col">
            {chatHistory.map((msg, i) => {
              const isUser = msg.role === 'user';
              const parsed = parseThinking(msg.content);

              return (
                <MessageBubble
                  key={i}
                  msg={msg}
                  i={i}
                  isUser={isUser}
                  parsed={parsed}
                  editingMessageIndex={editingMessageIndex}
                  setEditingMessageIndex={setEditingMessageIndex}
                  editingMessageText={editingMessageText}
                  setEditingMessageText={setEditingMessageText}
                  handleEditMessageSubmit={handleEditMessageSubmit}
                  handleRegenerate={handleRegenerate}
                  addNotification={addNotification}
                  chatHistory={chatHistory}
                  isPending={isTyping && i === chatHistory.length - 1}
                />
              );
            })}
            {isTyping && chatHistory[chatHistory.length-1]?.role === 'user' && (
              <div className="flex gap-6 w-full max-w-[85%] md:max-w-[75%]">
                <div className="w-9 h-9 rounded-full bg-white/[0.06] border border-white/[0.06] flex items-center justify-center text-white/60 shadow-md shrink-0 mt-1">
                  <Bot size={16} />
                </div>
                <div className="bg-transparent p-4 px-1 rounded-none border-0 text-sm w-full">
                  <TextSkeleton label="Waiting for the reply" />
                </div>
              </div>
            )}
          </div>
        )}
        <div ref={chatEndRef} />
      </div>

      {/* Chat Input */}
      <ChatInputArea
        chatInput={chatInput}
        setChatInput={setChatInput}
        handleInlineOptimize={handleInlineOptimize}
        isInlineOptimizing={isInlineOptimizing}
        handleSendMessage={handleSendMessage}
        isTyping={isTyping}
        stopGeneration={stopGeneration}
        selectedModel={selectedModel}
        availableModels={availableModels}
        isLoadingModel={isLoadingModel}
        isModelsLoading={isModelsLoading}
        handleModelChange={handleModelChange}
        isModelDropdownOpen={isModelDropdownOpen}
        setIsModelDropdownOpen={setIsModelDropdownOpen}
        addNotification={addNotification}
      />

    </div>
  );
};
