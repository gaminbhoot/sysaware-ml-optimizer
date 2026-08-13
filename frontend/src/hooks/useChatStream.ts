import { useState, useRef, useCallback, useEffect } from 'react';
import { api } from '../lib/api';
import { parseThinkingTags } from '../lib/thinking';
import type { Message, Conversation } from '../types';

interface UseChatStreamProps {
  currentChatId: string | null;
  chatHistory: Message[];
  selectedModel: string;
  modelAnalysis: any;
  lmStudioHost: string;
  lmStudioPort: number;
  updateActiveChatMessages: (newMessages: Message[]) => void;
  setConversations: React.Dispatch<React.SetStateAction<Conversation[]>>;
  addNotification: (notif: { type: 'success' | 'error' | 'info'; title?: string; message: string }) => void;
}

export function useChatStream({
  currentChatId,
  chatHistory,
  selectedModel,
  modelAnalysis,
  lmStudioHost,
  lmStudioPort,
  updateActiveChatMessages,
  setConversations,
  addNotification
}: UseChatStreamProps) {
  const [isTyping, setIsTyping] = useState(false);
  const abortControllerRef = useRef<AbortController | null>(null);

  // Clean up abort controller on unmount
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  const triggerChatStream = useCallback(async (historyToSend: Message[]) => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    setIsTyping(true);

    const requestHistory = [...historyToSend];
    // Find active chat to append system prompt if it exists
    let systemPrompt = '';
    setConversations(prev => {
      const active = prev.find(c => c.id === currentChatId);
      if (active?.systemPrompt) {
        systemPrompt = active.systemPrompt;
      }
      return prev;
    });

    if (systemPrompt) {
      requestHistory.unshift({ role: 'system', content: systemPrompt });
    }

    let assistantMsg: Message = {
      role: 'assistant',
      content: '',
      thinking: '',
      thinkingDuration: 0,
      isThinking: false
    };

    const finalHistory = [...historyToSend, assistantMsg];
    updateActiveChatMessages(finalHistory);

    const startTime = Date.now();
    let hasThinkStarted = false;
    let thinkEndTime = 0;
    let fullContent = '';
    let hasError = false;

    const applyAssistantUpdate = (msg: Message) => {
      assistantMsg = msg;
      setConversations(prev => prev.map(c => {
        if (c.id === currentChatId) {
          const msgs = [...c.messages];
          msgs[msgs.length - 1] = assistantMsg;
          return { ...c, messages: msgs };
        }
        return c;
      }));
    };

    try {
      await api.streamChat(
        requestHistory,
        selectedModel || modelAnalysis?.model_id || modelAnalysis?.model_name || 'default',
        lmStudioHost || '127.0.0.1',
        lmStudioPort || 1234,
        (data) => {
          // Unified error handling — backend may send {error} or {status:'error',detail}
          const errMsg = data?.error || (data?.status === 'error' ? (data?.detail || data?.message) : null);
          if (errMsg) {
            hasError = true;
            addNotification({ type: 'error', title: 'Model Error', message: String(errMsg).slice(0, 300) });
            applyAssistantUpdate({
              role: 'assistant',
              content: `⚠️ ${errMsg}\n\nTip: Check LM Studio is running (http://${lmStudioHost || '127.0.0.1'}:${lmStudioPort || 1234}), a model is loaded, and you've selected a valid model in the dropdown.`,
              thinking: '',
              isThinking: false
            });
            return;
          }
          if (data?.status === 'done') return;
          // Handle reasoning separately (wrapped as <think> by backend, but keep fallback)
          if (data.reasoning) {
            fullContent += `<think>${data.reasoning}`;
            // leave thinking open until content closes it; update immediately
          }
          if (data.content) {
            fullContent += data.content;

            const parsed = parseThinkingTags(fullContent, hasThinkStarted, thinkEndTime);
            hasThinkStarted = parsed.hasThinkStarted;
            thinkEndTime = parsed.thinkEndTime;

            const duration = thinkEndTime
              ? parseFloat(((thinkEndTime - startTime) / 1000).toFixed(1))
              : parseFloat(((Date.now() - startTime) / 1000).toFixed(1));

            applyAssistantUpdate({
              role: 'assistant',
              content: parsed.parsedContent,
              thinking: parsed.parsedThinking,
              isThinking: parsed.isStillThinking,
              thinkingDuration: hasThinkStarted ? duration : undefined
            });
          } else if (data.error) {
            hasError = true;
            addNotification({ type: 'error', title: 'Model Error', message: data.error });
            applyAssistantUpdate({
              role: 'assistant',
              content: `⚠️ ${data.error}`,
              thinking: '',
              isThinking: false
            });
          }
        },
        controller.signal
      );
      // If stream ended with no content and no error, surface a helpful empty-response error
      if (!hasError && !fullContent.trim()) {
        const emptyErr = `No response from LM Studio at ${lmStudioHost || '127.0.0.1'}:${lmStudioPort || 1234}. Is a model loaded and the Local Server ON?`;
        addNotification({ type: 'error', title: 'No Response', message: emptyErr });
        // Only overwrite if the placeholder is still empty
        setConversations(prev => {
          const active = prev.find(c => c.id === currentChatId);
          const last = active?.messages[active.messages.length - 1];
          if (last && last.role === 'assistant' && !String(last.content).trim() && !hasError) {
            return prev.map(c => {
              if (c.id === currentChatId) {
                const msgs = [...c.messages];
                msgs[msgs.length - 1] = { role: 'assistant', content: `⚠️ ${emptyErr}`, thinking: '', isThinking: false };
                return { ...c, messages: msgs };
              }
              return c;
            });
          }
          return prev;
        });
      } else if (hasThinkStarted && fullContent.includes('<think>') && !fullContent.includes('</think>')) {
        // Stream closed while still thinking — auto-close for clean render
        const parsed = parseThinkingTags(fullContent + '</think>', hasThinkStarted, thinkEndTime || Date.now());
        applyAssistantUpdate({
          role: 'assistant',
          content: parsed.parsedContent,
          thinking: parsed.parsedThinking,
          isThinking: false,
          thinkingDuration: parsed.thinkEndTime ? parseFloat(((parsed.thinkEndTime - startTime) / 1000).toFixed(1)) : undefined
        });
      }
    } catch (e: any) {
      if (e.name === 'AbortError') {
        console.log('Stream aborted');
      } else {
        const rawMsg = e?.message || String(e);
        const isFetchFail = /failed to fetch/i.test(rawMsg);
        const friendlyMsg = isFetchFail
          ? 'Backend not reachable (Failed to fetch)'
          : rawMsg;
        addNotification({ type: 'error', title: 'Connection Failed', message: friendlyMsg });
        // Show error in chat if no content received
        if (!fullContent) {
          const backendUrl = `${window.location.protocol}//${window.location.hostname}:8000`;
          const hint = isFetchFail
            ? `Backend isn't running. Start it in a terminal:\n  PYTHONPATH=backend python backend/sysaware/server.py\nThen verify ${backendUrl}/api/health is reachable.`
            : `Verify backend is running on ${backendUrl} and LM Studio is running with Local Server ON at ${lmStudioHost || '127.0.0.1'}:${lmStudioPort || 1234}.`;
          const errMsg: Message = { role: 'assistant', content: `⚠️ Connection failed: ${friendlyMsg}\n\n${hint}`, thinking: '', isThinking: false };
          setConversations(prev => prev.map(c => {
            if (c.id === currentChatId) {
              const msgs = [...c.messages];
              msgs[msgs.length - 1] = errMsg;
              return { ...c, messages: msgs };
            }
            return c;
          }));
        }
      }
    } finally {
      setIsTyping(false);
      abortControllerRef.current = null;
    }
  }, [currentChatId, selectedModel, modelAnalysis, lmStudioHost, lmStudioPort, updateActiveChatMessages, setConversations, addNotification]);

  const handleSendMessage = useCallback(async (chatInput: string, clearInput: () => void, customMsg?: string) => {
    const text = customMsg || chatInput;
    if (!text.trim() || !currentChatId) return;

    const userMsg: Message = { role: 'user', content: text };
    const updatedHistory = [...chatHistory, userMsg];
    if (!customMsg) {
      clearInput();
    }

    updateActiveChatMessages(updatedHistory);
    await triggerChatStream(updatedHistory);
  }, [currentChatId, chatHistory, updateActiveChatMessages, triggerChatStream]);

  const stopGeneration = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsTyping(false);
      addNotification({ type: 'info', message: 'Generation stopped.' });
    }
  }, [addNotification]);

  const handleEditMessageSubmit = useCallback((index: number, newText: string) => {
    if (!newText.trim() || !currentChatId) return;
    const truncatedHistory = chatHistory.slice(0, index);
    const updatedUserMsg: Message = { role: 'user', content: newText };
    const finalHistory = [...truncatedHistory, updatedUserMsg];
    updateActiveChatMessages(finalHistory);
    triggerChatStream(finalHistory);
  }, [currentChatId, chatHistory, updateActiveChatMessages, triggerChatStream]);

  const handleRegenerate = useCallback((index: number) => {
    if (!currentChatId) return;
    const prevUserMsgIndex = index - 1;
    if (prevUserMsgIndex < 0 || chatHistory[prevUserMsgIndex].role !== 'user') return;
    const finalHistory = chatHistory.slice(0, prevUserMsgIndex + 1);
    updateActiveChatMessages(finalHistory);
    triggerChatStream(finalHistory);
  }, [currentChatId, chatHistory, updateActiveChatMessages, triggerChatStream]);

  return {
    isTyping,
    triggerChatStream,
    handleSendMessage,
    stopGeneration,
    handleEditMessageSubmit,
    handleRegenerate
  };
}
