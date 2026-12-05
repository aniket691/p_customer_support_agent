import { useCallback, useEffect, useRef, useState } from "react";

export type VoiceState = "idle" | "listening" | "thinking" | "speaking" | "unsupported";

interface SpeechAlternativeLike {
  transcript: string;
  confidence: number;
}

interface SpeechResultLike {
  readonly isFinal: boolean;
  readonly length: number;
  readonly [index: number]: SpeechAlternativeLike;
}

interface SpeechResultListLike {
  readonly length: number;
  readonly [index: number]: SpeechResultLike;
}

interface SpeechRecognitionEventLike {
  readonly resultIndex: number;
  readonly results: SpeechResultListLike;
}

interface SpeechRecognitionErrorEventLike {
  readonly error: string;
  readonly message?: string;
}

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;

type WindowWithSpeech = Window & {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
};

const ERROR_MESSAGES: Record<string, string> = {
  "not-allowed": "Microphone access was blocked. Allow it in your browser settings and try again.",
  "service-not-allowed": "Voice input is blocked by this browser.",
  "audio-capture": "No microphone was found. Check that one is connected.",
  "no-speech": "I didn't catch that. Try speaking again.",
  network: "Voice input needs a network connection.",
};

function getRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const speechWindow = window as WindowWithSpeech;
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition ?? null;
}

/** Strip markdown so the answer sounds natural when spoken. */
export function toSpeakable(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " code block ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_#>]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export interface UseVoiceConversationOptions {
  /** Send the transcript to the agent and return the reply to speak, if any. */
  onUtterance: (text: string) => Promise<string | null>;
  lang?: string;
}

export interface UseVoiceConversationResult {
  supported: boolean;
  state: VoiceState;
  transcript: string;
  error: string | null;
  isActive: boolean;
  isMuted: boolean;
  start: () => void;
  stop: () => void;
  toggleMute: () => void;
  interrupt: () => void;
}

/**
 * Hands-free voice turn-taking over the existing text agent.
 *
 * Browser speech recognition captures one utterance at a time. After the
 * agent's reply is spoken, listening restarts automatically, so the exchange
 * feels continuous. All values read inside recognition callbacks come from
 * refs so the handlers never close over stale state.
 */
export function useVoiceConversation({
  onUtterance,
  lang,
}: UseVoiceConversationOptions): UseVoiceConversationResult {
  const [supported] = useState(() => getRecognitionConstructor() !== null);
  const [state, setState] = useState<VoiceState>(supported ? "idle" : "unsupported");
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isActive, setIsActive] = useState(false);
  const [isMuted, setIsMuted] = useState(false);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const resolveSpeakRef = useRef<(() => void) | null>(null);
  const onUtteranceRef = useRef(onUtterance);
  const langRef = useRef(lang ?? "en-US");
  const stateRef = useRef<VoiceState>(state);
  const activeRef = useRef(false);
  const mutedRef = useRef(false);
  const processingRef = useRef(false);
  const restartTimerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    onUtteranceRef.current = onUtterance;
  }, [onUtterance]);

  useEffect(() => {
    langRef.current =
      lang ?? (typeof navigator !== "undefined" && navigator.language ? navigator.language : "en-US");
  }, [lang]);

  const updateState = useCallback((next: VoiceState) => {
    stateRef.current = next;
    setState(next);
  }, []);

  const cancelSpeech = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    const resolve = resolveSpeakRef.current;
    resolveSpeakRef.current = null;
    resolve?.();
  }, []);

  const speak = useCallback(
    (text: string) => {
      return new Promise<void>((resolve) => {
        const speakable = toSpeakable(text);
        if (
          !speakable ||
          mutedRef.current ||
          typeof window === "undefined" ||
          !("speechSynthesis" in window) ||
          !("SpeechSynthesisUtterance" in window)
        ) {
          resolve();
          return;
        }

        window.speechSynthesis.cancel();
        const utterance = new window.SpeechSynthesisUtterance(speakable);
        utterance.lang = langRef.current;
        utterance.rate = 1;
        utterance.pitch = 1;

        let settled = false;
        const finish = () => {
          if (settled) return;
          settled = true;
          if (resolveSpeakRef.current === finish) {
            resolveSpeakRef.current = null;
          }
          resolve();
        };

        resolveSpeakRef.current = finish;
        utterance.onend = finish;
        utterance.onerror = finish;
        updateState("speaking");
        window.speechSynthesis.speak(utterance);
      });
    },
    [updateState]
  );

  const startListening = useCallback(() => {
    const recognition = recognitionRef.current;
    if (!recognition || !activeRef.current || processingRef.current) {
      return;
    }
    cancelSpeech();
    setError(null);
    setTranscript("");
    try {
      recognition.start();
    } catch {
      // start() throws when recognition is already running; onstart/onend sync state.
    }
  }, [cancelSpeech]);

  const scheduleRestart = useCallback(() => {
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
    }
    updateState("idle");
    restartTimerRef.current = window.setTimeout(() => {
      restartTimerRef.current = null;
      if (mountedRef.current && activeRef.current && !processingRef.current) {
        startListening();
      }
    }, 350);
  }, [startListening, updateState]);

  const handleFinal = useCallback(
    async (text: string) => {
      const cleaned = text.trim();
      if (!cleaned) {
        if (activeRef.current) {
          scheduleRestart();
        }
        return;
      }

      processingRef.current = true;
      updateState("thinking");
      setTranscript(cleaned);
      try {
        const reply = await onUtteranceRef.current(cleaned);
        if (reply) {
          await speak(reply);
        }
      } catch (err) {
        if (mountedRef.current) {
          setError(
            err instanceof Error ? err.message : "The agent could not reply. Please try again."
          );
        }
      } finally {
        processingRef.current = false;
        if (mountedRef.current) {
          if (activeRef.current) {
            scheduleRestart();
          } else {
            updateState("idle");
          }
        }
      }
    },
    [scheduleRestart, speak, updateState]
  );

  useEffect(() => {
    if (!supported) return;
    const Recognition = getRecognitionConstructor();
    if (!Recognition) return;

    const recognition = new Recognition();
    recognition.lang = langRef.current;
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      updateState("listening");
    };

    recognition.onresult = (event) => {
      let interim = "";
      let finalText = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const alternative = result?.[0];
        if (!alternative) continue;
        if (result.isFinal) {
          finalText += alternative.transcript;
        } else {
          interim += alternative.transcript;
        }
      }
      if (interim) {
        setTranscript(interim);
      }
      if (finalText.trim()) {
        setTranscript(finalText);
        void handleFinal(finalText);
      }
    };

    recognition.onerror = (event) => {
      if (event.error === "aborted") return;
      setError(ERROR_MESSAGES[event.error] ?? `Voice input stopped: ${event.error}.`);
      if (["not-allowed", "service-not-allowed", "audio-capture"].includes(event.error)) {
        activeRef.current = false;
        setIsActive(false);
        updateState("idle");
      }
    };

    recognition.onend = () => {
      if (activeRef.current && !processingRef.current) {
        // Chrome stops after a pause; reopen the mic to keep the call flowing.
        scheduleRestart();
      } else if (!processingRef.current && stateRef.current === "listening") {
        updateState("idle");
      }
    };

    recognitionRef.current = recognition;

    return () => {
      recognition.onstart = null;
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      try {
        recognition.abort();
      } catch {
        // Ignore teardown errors from an already-stopped recognizer.
      }
      recognitionRef.current = null;
    };
  }, [handleFinal, scheduleRestart, supported, updateState]);

  const start = useCallback(() => {
    if (!supported) return;
    setError(null);
    activeRef.current = true;
    setIsActive(true);
    startListening();
  }, [startListening, supported]);

  const stop = useCallback(() => {
    activeRef.current = false;
    setIsActive(false);
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
    cancelSpeech();
    const recognition = recognitionRef.current;
    if (recognition) {
      try {
        recognition.stop();
      } catch {
        // Ignore errors from an already-stopped recognizer.
      }
    }
    updateState("idle");
    setTranscript("");
  }, [cancelSpeech, updateState]);

  const toggleMute = useCallback(() => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setIsMuted(next);
    if (next) {
      cancelSpeech();
    }
  }, [cancelSpeech]);

  const interrupt = useCallback(() => {
    if (!activeRef.current) return;
    // Cancelling resolves the speak promise, so the loop reopens the mic.
    cancelSpeech();
  }, [cancelSpeech]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      activeRef.current = false;
      if (restartTimerRef.current !== null) {
        window.clearTimeout(restartTimerRef.current);
        restartTimerRef.current = null;
      }
      cancelSpeech();
      try {
        recognitionRef.current?.abort();
      } catch {
        // Ignore teardown errors.
      }
    };
  }, [cancelSpeech]);

  return {
    supported,
    state,
    transcript,
    error,
    isActive,
    isMuted,
    start,
    stop,
    toggleMute,
    interrupt,
  };
}
