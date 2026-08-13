import { useState, useEffect, useCallback } from 'react';
import type { Conversation, Message } from '../types';

interface UseConversationsProps {
  modelId: string | null;
  addNotification: (notif: { type: 'success' | 'error' | 'info'; title?: string; message: string }) => void;
}

const STORAGE_KEY = 'sysaware_prompt_conversations_v2';
const STORAGE_ACTIVE_KEY = 'sysaware_prompt_active_chat_id_v2';
const LEGACY_KEY = 'sysaware_prompt_conversations';
const LEGACY_ACTIVE_KEY = 'sysaware_prompt_active_chat_id';
const MAX_CONVERSATIONS = 20;
const MAX_MESSAGES_PER_CONV = 100;
const STALE_DAYS = 30;

function loadInitialConversations(): Conversation[] {
  // Try v2 first
  const v2 = localStorage.getItem(STORAGE_KEY);
  if (v2) {
    try {
      const parsed = JSON.parse(v2);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    } catch (e) {
      console.error('Failed to parse v2 conversations:', e);
    }
  }
  // Migrate legacy if present
  const legacy = localStorage.getItem(LEGACY_KEY);
  if (legacy) {
    try {
      const parsed = JSON.parse(legacy) as Conversation[];
      if (Array.isArray(parsed) && parsed.length > 0) {
        const now = Date.now();
        const cutoff = now - STALE_DAYS * 24 * 60 * 60 * 1000;
        // Keep only recent conversations (<STALE_DAYS) and cap them
        const filtered = parsed
          .filter(c => {
            const ts = (c as any).createdAt || 0;
            // keep if timestamp missing? treat as stale
            if (!ts) return false;
            return ts > cutoff;
          })
          .slice(0, MAX_CONVERSATIONS)
          .map(c => ({
            ...c,
            // cap messages per conversation
            messages: Array.isArray(c.messages) ? c.messages.slice(-MAX_MESSAGES_PER_CONV) : [],
          }));
        if (filtered.length > 0) {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(filtered));
          // carry over active id if still valid
          const legacyActive = localStorage.getItem(LEGACY_ACTIVE_KEY);
          if (legacyActive && filtered.find(c => c.id === legacyActive)) {
            localStorage.setItem(STORAGE_ACTIVE_KEY, legacyActive);
          }
          return filtered;
        }
      }
    } catch (e) {
      console.error('Failed to migrate legacy conversations:', e);
    }
    // Legacy was stale/empty — clear it so it never re-migrates
    localStorage.removeItem(LEGACY_KEY);
    localStorage.removeItem(LEGACY_ACTIVE_KEY);
  }
  return [];
}

function loadInitialActiveId(conversations: Conversation[]): string | null {
  const v2 = localStorage.getItem(STORAGE_ACTIVE_KEY);
  if (v2 && conversations.find(c => c.id === v2)) return v2;
  return null;
}

export function useConversations({ modelId, addNotification }: UseConversationsProps) {
  // Conversations State (localStorage backed, versioned)
  const [conversations, setConversations] = useState<Conversation[]>(() => loadInitialConversations());

  const [currentChatId, setCurrentChatId] = useState<string | null>(() => {
    const convs = loadInitialConversations();
    return loadInitialActiveId(convs);
  });

  // Initialize a default conversation if list is empty
  useEffect(() => {
    if (conversations.length === 0) {
      const defaultId = Math.random().toString(36).substring(2, 9);
      const newChat: Conversation = {
        id: defaultId,
        title: 'Hardware Optimization Chat',
        messages: [
          { role: 'assistant', content: 'Inference engine established. How can I assist with your current hardware configuration?' }
        ],
        systemPrompt: 'You are SysAware Assistant, a hardware-aware AI. Provide concise, accurate technical advice.',
        modelId: modelId || 'default',
        createdAt: Date.now()
      };
      setConversations([newChat]);
      setCurrentChatId(defaultId);
    } else if (!currentChatId || !conversations.find(c => c.id === currentChatId)) {
      setCurrentChatId(conversations[0].id);
    }
  }, [conversations.length, currentChatId, modelId]);

  // Persist conversations (capped)
  useEffect(() => {
    const capped = conversations.slice(0, MAX_CONVERSATIONS).map(c => ({
      ...c,
      messages: c.messages.slice(-MAX_MESSAGES_PER_CONV),
    }));
    // Avoid feedback loop if we capped but state still has uncapped version — only persist capped
    localStorage.setItem(STORAGE_KEY, JSON.stringify(capped));
  }, [conversations]);

  // Persist active conversation id
  useEffect(() => {
    if (currentChatId) {
      localStorage.setItem(STORAGE_ACTIVE_KEY, currentChatId);
    } else {
      localStorage.removeItem(STORAGE_ACTIVE_KEY);
    }
  }, [currentChatId]);

  // Resolve active conversation
  const activeChat = conversations.find(c => c.id === currentChatId);
  const chatHistory = activeChat ? activeChat.messages : [];
  const isInitialState = chatHistory.length === 0 || (
    chatHistory.length === 1 && 
    chatHistory[0].role === 'assistant' && 
    (chatHistory[0].content.includes('Inference engine established') || chatHistory[0].content.includes('Session reset.'))
  );

  // Helper: Update messages list on active conversation
  const updateActiveChatMessages = useCallback((newMessages: Message[]) => {
    if (!currentChatId) return;
    setConversations(prev => prev.map(c => {
      if (c.id === currentChatId) {
        return { ...c, messages: newMessages };
      }
      return c;
    }));
  }, [currentChatId]);

  // Update system prompt on active conversation
  const updateSystemPrompt = useCallback((promptText: string) => {
    if (!currentChatId) return;
    setConversations(prev => prev.map(c => {
      if (c.id === currentChatId) {
        return { ...c, systemPrompt: promptText };
      }
      return c;
    }));
  }, [currentChatId]);

  // Update selected model on active conversation
  const updateActiveChatModel = useCallback((newModelId: string) => {
    if (!currentChatId) return;
    setConversations(prev => prev.map(c => {
      if (c.id === currentChatId) {
        return { ...c, modelId: newModelId };
      }
      return c;
    }));
  }, [currentChatId]);

  // Conversation Management Helpers
  const startNewChat = useCallback(() => {
    const defaultId = Math.random().toString(36).substring(2, 9);
    const newChat: Conversation = {
      id: defaultId,
      title: `Conversation ${conversations.length + 1}`,
      messages: [
        { role: 'assistant', content: 'Inference engine established. How can I assist with your current hardware configuration?' }
      ],
      systemPrompt: 'You are SysAware Assistant, a hardware-aware AI. Provide concise, accurate technical advice.',
      modelId: modelId || 'default',
      createdAt: Date.now()
    };
    setConversations(prev => [newChat, ...prev]);
    setCurrentChatId(defaultId);
    addNotification({ type: 'info', message: 'New conversation started.' });
  }, [conversations.length, modelId, addNotification]);

  const deleteChat = useCallback((id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setConversations(prev => {
      const filtered = prev.filter(c => c.id !== id);
      if (id === currentChatId) {
        if (filtered.length > 0) {
          setCurrentChatId(filtered[0].id);
        } else {
          setCurrentChatId(null);
        }
      }
      return filtered;
    });
    addNotification({ type: 'success', message: 'Conversation deleted.' });
  }, [currentChatId, addNotification]);

  const renameChat = useCallback((id: string, newTitle: string) => {
    if (!newTitle.trim()) return;
    setConversations(prev => prev.map(c => {
      if (c.id === id) {
        return { ...c, title: newTitle.trim() };
      }
      return c;
    }));
  }, []);

  const clearAllConversations = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY);
    localStorage.removeItem(STORAGE_ACTIVE_KEY);
    localStorage.removeItem(LEGACY_KEY);
    localStorage.removeItem(LEGACY_ACTIVE_KEY);
    const defaultId = Math.random().toString(36).substring(2, 9);
    const newChat: Conversation = {
      id: defaultId,
      title: 'Hardware Optimization Chat',
      messages: [
        { role: 'assistant', content: 'Inference engine established. How can I assist with your current hardware configuration?' }
      ],
      systemPrompt: 'You are SysAware Assistant, a hardware-aware AI. Provide concise, accurate technical advice.',
      modelId: modelId || 'default',
      createdAt: Date.now()
    };
    setConversations([newChat]);
    setCurrentChatId(defaultId);
    addNotification({ type: 'success', message: 'All conversations cleared. Fresh session started.' });
  }, [modelId, addNotification]);

  return {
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
  };
}
