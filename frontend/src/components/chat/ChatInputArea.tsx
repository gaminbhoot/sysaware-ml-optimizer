import { useRef, useEffect, memo, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Plus, RefreshCcw, ChevronDown, Mic, MicOff, ArrowUp, StopCircle } from 'lucide-react';
import { cn } from '../../lib/utils';
import { fetchApi } from '../../lib/api';

interface ChatInputAreaProps {
  chatInput: string;
  setChatInput: (input: string) => void;
  handleInlineOptimize: () => Promise<void>;
  isInlineOptimizing: boolean;
  handleSendMessage: () => Promise<void>;
  isTyping: boolean;
  stopGeneration: () => void;
  selectedModel: string;
  availableModels: any[];
  isLoadingModel: boolean;
  isModelsLoading: boolean;
  handleModelChange: (modelId: string) => Promise<void>;
  isModelDropdownOpen: boolean;
  setIsModelDropdownOpen: (open: boolean) => void;
  addNotification?: (n: { type: 'success' | 'error' | 'info'; title?: string; message: string }) => void;
}

export const ChatInputArea = memo(({
  chatInput,
  setChatInput,
  handleInlineOptimize,
  isInlineOptimizing,
  handleSendMessage,
  isTyping,
  stopGeneration,
  selectedModel,
  availableModels,
  isLoadingModel,
  isModelsLoading,
  handleModelChange,
  isModelDropdownOpen,
  setIsModelDropdownOpen,
  addNotification
}: ChatInputAreaProps) => {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [isListening, setIsListening] = useState(false);
  const [isRecordingFallback, setIsRecordingFallback] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const recognitionRef = useRef<any>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const fallbackStreamRef = useRef<MediaStream | null>(null);
  const mountedRef = useRef(false);
  const lastVoiceErrorAtRef = useRef<number>(0);
  const isMicActive = isListening || isRecordingFallback;

  // Auto-resize input textarea
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 200)}px`;
    }
  }, [chatInput]);

  // Cleanup recognition on unmount
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      try { recognitionRef.current?.stop(); } catch {}
      const recorder = mediaRecorderRef.current;
      if (recorder && recorder.state !== 'inactive') {
        recorder.onstop = null;
        recorder.stop();
      }
      try { fallbackStreamRef.current?.getTracks().forEach(t => t.stop()); } catch {}
    };
  }, []);

  // --- Offline fallback helpers ---
  function encodeWAV(samples: Float32Array, sampleRate: number): Blob {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);
    const writeString = (offset: number, str: string) => {
      for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
    };
    writeString(0, 'RIFF');
    view.setUint32(4, 36 + samples.length * 2, true);
    writeString(8, 'WAVE');
    writeString(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, 'data');
    view.setUint32(40, samples.length * 2, true);
    let offset = 44;
    for (let i = 0; i < samples.length; i++, offset += 2) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
    }
    return new Blob([view], { type: 'audio/wav' });
  }

  async function blobToWav16k(inputBlob: Blob): Promise<Blob> {
    const arrayBuffer = await inputBlob.arrayBuffer();
    const audioCtx = new (window.AudioContext || (window as any).webkitAudioContext)();
    const audioBuffer = await audioCtx.decodeAudioData(arrayBuffer).finally(() => audioCtx.close());
    // Mix to mono
    let mono: Float32Array;
    if (audioBuffer.numberOfChannels === 1) {
      mono = audioBuffer.getChannelData(0);
    } else {
      const len = audioBuffer.length;
      mono = new Float32Array(len);
      for (let ch = 0; ch < audioBuffer.numberOfChannels; ch++) {
        const data = audioBuffer.getChannelData(ch);
        for (let i = 0; i < len; i++) mono[i] += data[i] / audioBuffer.numberOfChannels;
      }
    }
    let samples = mono;
    let sampleRate = audioBuffer.sampleRate;
    // Resample to 16k via OfflineAudioContext if needed
    if (sampleRate !== 16000) {
      const offlineCtx = new OfflineAudioContext(1, Math.ceil(mono.length * 16000 / sampleRate), 16000);
      const buffer = offlineCtx.createBuffer(1, mono.length, sampleRate);
      buffer.copyToChannel(mono as any, 0);
      const source = offlineCtx.createBufferSource();
      source.buffer = buffer;
      source.connect(offlineCtx.destination);
      source.start(0);
      const rendered = await offlineCtx.startRendering();
      samples = rendered.getChannelData(0);
      sampleRate = 16000;
    }
    return encodeWAV(samples, 16000);
  }

  const startFallbackRecording = async () => {
    if (isRecordingFallback || isTranscribing) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      fallbackStreamRef.current = stream;
      audioChunksRef.current = [];
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
        .find(type => MediaRecorder.isTypeSupported(type));
      const mr = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      mediaRecorderRef.current = mr;
      mr.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) audioChunksRef.current.push(e.data);
      };
      mr.onstart = () => {
        setIsRecordingFallback(true);
        try { (navigator as any).vibrate?.(30); } catch {}
      };
      mr.onstop = async () => {
        setIsRecordingFallback(false);
        try { stream.getTracks().forEach(t => t.stop()); } catch {}
        fallbackStreamRef.current = null;
        const recording = new Blob(audioChunksRef.current, { type: mr.mimeType });
        if (recording.size < 800) {
          addNotification?.({ type: 'info', message: 'No audio captured. Try again.' });
          return;
        }
        setIsTranscribing(true);
        try {
          const wavBlob = await blobToWav16k(recording);
          if (!mountedRef.current) return;
          const form = new FormData();
          form.append('file', wavBlob, 'audio.wav');
          const res = await fetchApi('/api/transcribe', { method: 'POST', body: form });
          if (!res.ok) {
            let detail = 'Transcribe failed';
            try { const j = await res.json(); detail = j.detail || j.message || detail; } catch {}
            throw new Error(detail);
          }
          const data = await res.json();
          if (!mountedRef.current) return;
          const raw = (data.text || '').trim();
          // Whisper on silence hallucinates dots — treat as empty
          const isOnlyDots = raw.replace(/[\.\s\,\-\_]/g, '').length === 0;
          if (raw && !isOnlyDots) {
            setChatInput(raw);
            addNotification?.({ type: 'success', message: 'Voice captured.' });
          } else {
            addNotification?.({ type: 'info', message: 'Could not capture — try speaking louder and closer to the mic.' });
          }
        } catch (e: any) {
          const msg = String(e?.message || e);
          if (/model|whisper|pipeline/i.test(msg)) {
            addNotification?.({ type: 'error', title: 'Transcribe model not ready', message: 'First run downloads Whisper tiny (~150MB). Wait a minute and try again.' });
          } else {
            addNotification?.({ type: 'error', title: 'Transcribe failed', message: msg.slice(0, 200) });
          }
        } finally {
          setIsTranscribing(false);
        }
      };
      mr.start();
    } catch (e: any) {
      fallbackStreamRef.current?.getTracks().forEach(track => track.stop());
      fallbackStreamRef.current = null;
      const name = e?.name || '';
      if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
        addNotification?.({ type: 'error', title: 'Mic permission denied', message: 'Allow microphone access in your browser settings, then try again.' });
      } else {
        addNotification?.({ type: 'error', message: `Mic error: ${String(e?.message || e).slice(0, 200)}` });
      }
    }
  };

  const stopFallbackRecording = () => {
    try { mediaRecorderRef.current?.stop(); } catch {}
  };

  const toggleMic = () => {
    // If offline recording is active, stop it (transcribe)
    if (isRecordingFallback) {
      stopFallbackRecording();
      return;
    }
    if (isTranscribing) return;
    // If web speech is active, stop it
    if (isListening) {
      try { recognitionRef.current?.stop(); } catch {}
      return;
    }
    const SR: any = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      startFallbackRecording();
      return;
    }
    const rec = new SR();
    rec.continuous = false;
    rec.interimResults = true;
    rec.lang = navigator.language || 'en-US';
    rec.onstart = () => setIsListening(true);
    rec.onend = () => setIsListening(false);
    rec.onerror = (e: any) => {
      setIsListening(false);
      const err = e?.error || 'mic error';
      const now = Date.now();
      // throttle duplicate toasts within 3s (your screenshot showed double)
      if (now - lastVoiceErrorAtRef.current < 3000) return;
      if (err === 'not-allowed' || err === 'permission-denied') {
        lastVoiceErrorAtRef.current = now;
        addNotification?.({ type: 'error', title: 'Mic permission denied', message: 'Allow microphone access in your browser settings and try again.' });
      } else if (err === 'network') {
        lastVoiceErrorAtRef.current = now;
        setTimeout(() => startFallbackRecording(), 400);
      } else if (err !== 'aborted' && err !== 'no-speech') {
        lastVoiceErrorAtRef.current = now;
        // For other errors, try offline fallback once
        if (err === 'audio-capture' || err === 'service-not-allowed') {
          startFallbackRecording();
        } else {
          addNotification?.({ type: 'error', message: `Voice error: ${err}` });
        }
      }
    };
    rec.onresult = (event: any) => {
      let interim = '';
      let finalText = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0].transcript;
        if (event.results[i].isFinal) finalText += transcript;
        else interim += transcript;
      }
      const text = (finalText || interim).trim();
      if (text) setChatInput(text);
    };
    rec.onnomatch = () => {
      addNotification?.({ type: 'info', message: 'Could not understand audio. Try speaking clearly.' });
    };
    recognitionRef.current = rec;
    try {
      rec.start();
      // haptic feedback on supported devices
      try { (navigator as any).vibrate?.(30); } catch {}
    } catch (err: any) {
      setIsListening(false);
      addNotification?.({ type: 'error', message: String(err?.message || err) });
    }
  };

  const hasText = chatInput.trim().length > 0;

  return (
    <div className="p-4 pb-5 relative z-20 flex-shrink-0 bg-transparent">
      <div className="max-w-[740px] mx-auto relative">
        {/* Gemini-style Pill Input Bar */}
        <div className={cn(
          "rounded-full border transition-all shadow-[0_4px_24px_rgba(0,0,0,0.5)] flex items-center gap-2 pl-3 pr-2 py-2",
          isMicActive ? "bg-[#2a1f1f] border-red-500/40 shadow-[0_0_20px_rgba(239,68,68,0.15)]" : "bg-[#1e1f20] border-white/[0.06] focus-within:border-white/10"
        )}>
          {/* Left + button — reuse optimize action */}
          <button
            onClick={handleInlineOptimize}
            disabled={!hasText || isInlineOptimizing}
            className={cn(
              "w-8 h-8 rounded-full flex items-center justify-center transition-all shrink-0",
              isInlineOptimizing
                ? "bg-white/10 text-white animate-pulse"
                : hasText
                  ? "bg-white/10 text-white hover:bg-white/15"
                  : "bg-white/[0.06] text-white/40 hover:bg-white/10 hover:text-white/60"
            )}
            title="Optimize prompt"
          >
            {isInlineOptimizing ? (
              <RefreshCcw size={14} className="animate-spin" />
            ) : (
              <Plus size={16} strokeWidth={2.2} />
            )}
          </button>

          {/* Auto-growing Textarea — Gemini placeholder style */}
          <textarea
            ref={textareaRef}
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                if (!isTyping) void handleSendMessage();
              }
            }}
            placeholder={isTranscribing ? "Transcribing..." : isRecordingFallback ? "Recording — speak now..." : isListening ? "Listening..." : "Ask SysAware"}
            disabled={isTranscribing}
            className="flex-1 bg-transparent border-0 outline-none focus:outline-none focus:ring-0 text-white text-[15px] placeholder:text-white/40 placeholder:font-normal resize-none py-2 px-1 min-h-[24px] max-h-[200px] leading-[24px] self-center scrollbar-thin disabled:opacity-60"
            rows={1}
          />

          {/* Right side controls — Flash-style model selector + send/mic */}
          <div className="flex items-center gap-1.5 shrink-0 self-center">
            {/* Model selector as Gemini Flash pill */}
            <div className="relative">
              <button
                onClick={() => setIsModelDropdownOpen(!isModelDropdownOpen)}
                className="inline-flex items-center gap-1.5 pl-2 pr-1.5 py-1 rounded-full bg-transparent hover:bg-white/[0.06] text-white/50 hover:text-white/80 text-xs transition-all focus:outline-none"
                disabled={isLoadingModel}
                title="Switch Model"
              >
                <span className="text-[12px] font-normal tracking-tight">
                  {isLoadingModel ? 'Loading...' : selectedModel ? (selectedModel.length > 14 ? selectedModel.substring(0, 12) + '..' : selectedModel) : 'Flash'}
                </span>
                <ChevronDown size={12} className="opacity-40" />
              </button>

              <AnimatePresence>
                {isModelDropdownOpen && (
                  <motion.div
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: 10 }}
                    className="absolute right-0 bottom-full mb-3.5 w-64 border border-white/10 rounded-2xl p-2.5 shadow-2xl z-30"
                    style={{
                      backgroundColor: 'rgba(30, 31, 32, 0.98)',
                      backdropFilter: 'blur(24px)',
                      WebkitBackdropFilter: 'blur(24px)'
                    }}
                  >
                    <div className="text-[10px] font-medium uppercase tracking-widest text-white/30 px-3 py-1.5 mb-1.5">Available Models</div>
                    <div className="max-h-48 overflow-y-auto space-y-1 scrollbar-hide">
                      {isModelsLoading ? (
                        <div className="text-xs text-white/40 px-3 py-2 flex items-center gap-2">
                          <RefreshCcw className="w-3 h-3 animate-spin" />
                          Loading models...
                        </div>
                      ) : availableModels.length === 0 ? (
                        <div className="text-xs text-white/30 px-3 py-2">No models loaded. Start LM Studio first.</div>
                      ) : (
                        availableModels.map((m) => (
                          <button
                            key={m.model_id}
                            onClick={() => {
                              handleModelChange(m.model_id);
                              setIsModelDropdownOpen(false);
                            }}
                            className={cn(
                              "w-full text-left px-3 py-2.5 rounded-xl text-xs transition-all flex flex-col gap-0.5",
                              selectedModel === m.model_id ? "text-white bg-white/[0.08]" : "text-white/60 hover:bg-white/[0.04] hover:text-white"
                            )}
                          >
                            <span className="font-medium">{m.model_name}</span>
                            <span className="text-[10px] opacity-40">
                              {m.num_params ? `${(m.num_params / 1e9).toFixed(1)}B` : ''}
                              {m.size_mb ? ` · ${m.size_mb.toFixed(0)} MB` : ''}
                            </span>
                          </button>
                        ))
                      )}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            {/* Send / Mic — Gemini style */}
            {isTyping ? (
              <button
                onClick={stopGeneration}
                aria-label="Stop Generating"
                className="w-8 h-8 bg-white text-black rounded-full hover:bg-white/90 active:scale-95 transition-all flex items-center justify-center"
              >
                <StopCircle size={16} />
              </button>
            ) : isRecordingFallback ? (
              <button
                onClick={stopFallbackRecording}
                aria-label="Stop recording"
                className="w-8 h-8 bg-red-500 text-white rounded-full hover:bg-red-600 active:scale-95 transition-all flex items-center justify-center animate-pulse shadow-[0_0_12px_rgba(239,68,68,0.6)]"
                title="Stop recording — tap to transcribe"
              >
                <MicOff size={16} />
              </button>
            ) : isTranscribing ? (
              <button
                aria-label="Transcribing"
                disabled
                className="w-8 h-8 bg-white/10 text-white rounded-full flex items-center justify-center"
              >
                <RefreshCcw size={14} className="animate-spin" />
              </button>
            ) : isListening ? (
              <button
                onClick={toggleMic}
                aria-label="Stop listening"
                className="w-8 h-8 bg-red-500 text-white rounded-full hover:bg-red-600 active:scale-95 transition-all flex items-center justify-center animate-pulse shadow-[0_0_12px_rgba(239,68,68,0.6)]"
                title="Stop listening — tap to cancel"
              >
                <MicOff size={16} />
              </button>
            ) : hasText ? (
              <button
                onClick={() => handleSendMessage()}
                aria-label="Send Message"
                className="w-8 h-8 bg-white text-black rounded-full hover:bg-white/90 active:scale-95 transition-all flex items-center justify-center"
              >
                <ArrowUp size={16} strokeWidth={2.5} />
              </button>
            ) : (
              <button
                aria-label="Voice input"
                className="w-8 h-8 rounded-full bg-transparent hover:bg-white/[0.06] text-white/50 hover:text-white flex items-center justify-center transition-all"
                onClick={toggleMic}
                title="Voice input — click and speak"
              >
                <Mic size={16} />
              </button>
            )}
          </div>
        </div>

        {/* Listening indicator — Gemini-style subtle hint */}
        {(isListening || isRecordingFallback) && (
          <div className="flex items-center justify-center gap-2 mt-3">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-red-500"></span>
            </span>
            <span className="text-xs text-red-400/90 tracking-wide">
              {isRecordingFallback ? "Recording — tap " : "Listening — speak now, tap "}
              <MicOff size={10} className="inline mb-[2px]" /> to {isRecordingFallback ? "transcribe" : "stop"}
            </span>
          </div>
        )}
        {isTranscribing && (
          <div className="flex items-center justify-center gap-2 mt-3">
            <RefreshCcw size={12} className="animate-spin text-white/50" />
            <span className="text-xs text-white/50 tracking-wide">Transcribing...</span>
          </div>
        )}

        {/* Gemini has no bottom hint — keep minimal */}
      </div>
    </div>
  );
});
