import { useCallback, useEffect, useRef, useState } from "react";

export type VoiceState = "idle" | "listening" | "thinking" | "speaking" | "unsupported";
export type VoiceEngine = "browser" | "server";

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

type WindowWithAudio = Window & {
  webkitAudioContext?: typeof AudioContext;
};

const ERROR_MESSAGES: Record<string, string> = {
  "not-allowed": "Microphone access was blocked. Allow it in your browser settings and try again.",
  "service-not-allowed": "Voice input is blocked by this browser.",
  "audio-capture": "No microphone was found. Check that one is connected.",
  "no-speech": "I didn't catch that. Try speaking again.",
  network: "Voice input needs a network connection.",
};

/** Browser errors that mean the vendor speech service is unusable. */
const FALLBACK_ERRORS = new Set(["network", "service-not-allowed"]);

const SILENCE_RMS = 0.02;
const SILENCE_AFTER_SPEECH_MS = 1200;
const MAX_RECORDING_MS = 15000;

function getRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const speechWindow = window as WindowWithSpeech;
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition ?? null;
}

function canRecordAudio(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.MediaRecorder !== "undefined" &&
    typeof navigator !== "undefined" &&
    typeof navigator.mediaDevices?.getUserMedia === "function"
  );
}

function pickMimeType(): string | undefined {
  if (typeof window === "undefined" || typeof window.MediaRecorder === "undefined") {
    return undefined;
  }
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4",
  ];
  return candidates.find((type) => window.MediaRecorder.isTypeSupported?.(type));
}

function describeMediaError(error: unknown): string {
  const name = (error as { name?: string } | null)?.name;
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return ERROR_MESSAGES["not-allowed"];
    case "NotFoundError":
    case "DevicesNotFoundError":
      return ERROR_MESSAGES["audio-capture"];
    case "NotReadableError":
      return "The microphone is busy in another app. Close it and try again.";
    default:
      return error instanceof Error ? error.message : "Could not start the microphone.";
  }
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
  /**
   * Server-side transcription used when the browser recognizer cannot reach
   * its speech service. Without it, a browser network error is shown as-is.
   */
  transcribe?: (audio: Blob) => Promise<string>;
  lang?: string;
}

export interface UseVoiceConversationResult {
  supported: boolean;
  state: VoiceState;
  engine: VoiceEngine;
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
 * The browser recognizer is the fast path: it captures one utterance at a
 * time and listening restarts after each spoken reply. If it reports a
 * network/service error, the hook switches to recording a clip and sending it
 * to the authenticated server transcription endpoint, so voice mode still
 * works when the vendor speech service is unreachable.
 *
 * All values read inside recognition, recorder, and timer callbacks come from
 * refs so the handlers never close over stale state.
 */
export function useVoiceConversation({
  onUtterance,
  transcribe,
  lang,
}: UseVoiceConversationOptions): UseVoiceConversationResult {
  const hasBrowserRecognition = getRecognitionConstructor() !== null;
  const hasServerTranscription = typeof transcribe === "function" && canRecordAudio();
  const [supported] = useState(() => hasBrowserRecognition || hasServerTranscription);
  const [state, setState] = useState<VoiceState>(supported ? "idle" : "unsupported");
  const [engine, setEngine] = useState<VoiceEngine>(
    hasBrowserRecognition ? "browser" : "server"
  );
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isActive, setIsActive] = useState(false);
  const [isMuted, setIsMuted] = useState(false);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const resolveSpeakRef = useRef<(() => void) | null>(null);
  const onUtteranceRef = useRef(onUtterance);
  const transcribeRef = useRef(transcribe);
  const serverAvailableRef = useRef(hasServerTranscription);
  const langRef = useRef(lang ?? "en-US");
  const stateRef = useRef<VoiceState>(state);
  const engineRef = useRef<VoiceEngine>(engine);
  const activeRef = useRef(false);
  const mutedRef = useRef(false);
  const processingRef = useRef(false);
  const restartTimerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  // Server recording state.
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const vadTimerRef = useRef<number | null>(null);
  const maxTimerRef = useRef<number | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const discardRecordingRef = useRef(false);
  const recordingRef = useRef(false);

  const startListeningRef = useRef<() => void>(() => {});
  const scheduleRestartRef = useRef<() => void>(() => {});
  const handleFinalRef = useRef<(text: string) => Promise<void>>(async () => {});

  useEffect(() => {
    onUtteranceRef.current = onUtterance;
  }, [onUtterance]);

  useEffect(() => {
    transcribeRef.current = transcribe;
    serverAvailableRef.current = typeof transcribe === "function" && canRecordAudio();
  }, [transcribe]);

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

  const clearRecordingTimers = useCallback(() => {
    if (vadTimerRef.current !== null) {
      window.clearInterval(vadTimerRef.current);
      vadTimerRef.current = null;
    }
    if (maxTimerRef.current !== null) {
      window.clearTimeout(maxTimerRef.current);
      maxTimerRef.current = null;
    }
  }, []);

  const releaseServerAudio = useCallback(() => {
    clearRecordingTimers();
    const stream = mediaStreamRef.current;
    mediaStreamRef.current = null;
    stream?.getTracks().forEach((track) => track.stop());
    const context = audioContextRef.current;
    audioContextRef.current = null;
    analyserRef.current = null;
    if (context && context.state !== "closed") {
      void context.close().catch(() => {
        // Closing an already-closed context is harmless.
      });
    }
  }, [clearRecordingTimers]);

  const stopServerRecorder = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (!recorder || recorder.state === "inactive") return;
    try {
      recorder.stop();
    } catch {
      // Ignore errors from an already-stopped recorder.
    }
  }, []);

  const scheduleRestart = useCallback(() => {
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
    }
    updateState("idle");
    restartTimerRef.current = window.setTimeout(() => {
      restartTimerRef.current = null;
      if (mountedRef.current && activeRef.current && !processingRef.current) {
        startListeningRef.current();
      }
    }, 350);
  }, [updateState]);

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

  const startServerRecording = useCallback(async () => {
    if (!activeRef.current || processingRef.current || recordingRef.current) return;
    if (!transcribeRef.current || !canRecordAudio()) {
      setError("Server transcription is not available in this browser.");
      activeRef.current = false;
      setIsActive(false);
      updateState("idle");
      return;
    }

    setError(null);
    setTranscript("");

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      if (!mountedRef.current) return;
      setError(describeMediaError(err));
      activeRef.current = false;
      setIsActive(false);
      updateState("idle");
      return;
    }

    if (!activeRef.current || !mountedRef.current) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }

    mediaStreamRef.current = stream;
    try {
      const AudioCtor =
        window.AudioContext ?? (window as WindowWithAudio).webkitAudioContext;
      if (AudioCtor) {
        try {
          const context = new AudioCtor();
          void context.resume().catch(() => {
            // VAD is optional; the max recording timer still stops the clip.
          });
          const source = context.createMediaStreamSource(stream);
          const analyser = context.createAnalyser();
          analyser.fftSize = 1024;
          source.connect(analyser);
          audioContextRef.current = context;
          analyserRef.current = analyser;
        } catch {
          // Some browsers refuse an AudioContext without a user gesture. The
          // recorder still works and stops at the maximum clip length.
        }
      }

      const mimeType = pickMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      chunksRef.current = [];
      discardRecordingRef.current = false;
      recordingRef.current = true;

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        const discarded = discardRecordingRef.current;
        discardRecordingRef.current = false;
        const chunks = chunksRef.current;
        chunksRef.current = [];
        recordingRef.current = false;
        mediaRecorderRef.current = null;
        releaseServerAudio();

        if (discarded || !mountedRef.current || !activeRef.current) return;

        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        if (blob.size === 0) {
          scheduleRestart();
          return;
        }

        updateState("thinking");
        const transcribeClip = transcribeRef.current;
        if (!transcribeClip) {
          setError("Server transcription is not available in this browser.");
          scheduleRestart();
          return;
        }
        void transcribeClip(blob)
          .then((text) => handleFinalRef.current(text))
          .catch((err) => {
            if (!mountedRef.current) return;
            setError(
              err instanceof Error
                ? err.message
                : "Could not transcribe your recording. Please try again."
            );
            if (activeRef.current) {
              scheduleRestart();
            } else {
              updateState("idle");
            }
          });
      };

      recorder.start();
      updateState("listening");

      const analyser = analyserRef.current;
      if (analyser) {
        const samples = new Uint8Array(analyser.fftSize);
        let heardSpeech = false;
        let silenceSince = 0;
        vadTimerRef.current = window.setInterval(() => {
          analyser.getByteTimeDomainData(samples);
          let sum = 0;
          for (let index = 0; index < samples.length; index += 1) {
            const value = (samples[index] - 128) / 128;
            sum += value * value;
          }
          const rms = Math.sqrt(sum / samples.length);
          const now = performance.now();
          if (rms > SILENCE_RMS) {
            heardSpeech = true;
            silenceSince = 0;
          } else if (heardSpeech) {
            if (silenceSince === 0) {
              silenceSince = now;
            } else if (now - silenceSince >= SILENCE_AFTER_SPEECH_MS) {
              stopServerRecorder();
            }
          }
        }, 100);
      }

      maxTimerRef.current = window.setTimeout(() => stopServerRecorder(), MAX_RECORDING_MS);
    } catch (err) {
      releaseServerAudio();
      recordingRef.current = false;
      mediaRecorderRef.current = null;
      if (mountedRef.current) {
        setError(describeMediaError(err));
        activeRef.current = false;
        setIsActive(false);
        updateState("idle");
      }
    }
  }, [releaseServerAudio, scheduleRestart, stopServerRecorder, updateState]);

  const startListening = useCallback(() => {
    if (!activeRef.current || processingRef.current || recordingRef.current) {
      return;
    }
    cancelSpeech();
    setError(null);
    setTranscript("");

    if (engineRef.current === "server") {
      void startServerRecording();
      return;
    }

    const recognition = recognitionRef.current;
    if (!recognition) {
      if (serverAvailableRef.current) {
        engineRef.current = "server";
        setEngine("server");
        void startServerRecording();
      }
      return;
    }
    try {
      recognition.start();
    } catch {
      // start() throws when recognition is already running; onstart/onend sync state.
    }
  }, [cancelSpeech, startServerRecording]);

  useEffect(() => {
    startListeningRef.current = startListening;
  }, [startListening]);

  useEffect(() => {
    scheduleRestartRef.current = scheduleRestart;
  }, [scheduleRestart]);

  useEffect(() => {
    handleFinalRef.current = handleFinal;
  }, [handleFinal]);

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
      // The browser's speech service is unreachable. Switch to uploading a
      // short clip to our authenticated Whisper endpoint.
      if (FALLBACK_ERRORS.has(event.error) && serverAvailableRef.current) {
        engineRef.current = "server";
        setEngine("server");
        setError(null);
        if (activeRef.current && !processingRef.current) {
          scheduleRestart();
        }
        return;
      }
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
        recognition.abort();
      } catch {
        // Ignore errors from an already-stopped recognizer.
      }
    }

    discardRecordingRef.current = true;
    stopServerRecorder();
    mediaRecorderRef.current = null;
    recordingRef.current = false;
    releaseServerAudio();

    updateState("idle");
    setTranscript("");
  }, [cancelSpeech, releaseServerAudio, stopServerRecorder, updateState]);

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
      discardRecordingRef.current = true;
      const recorder = mediaRecorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        try {
          recorder.stop();
        } catch {
          // Ignore teardown errors.
        }
      }
      mediaRecorderRef.current = null;
      recordingRef.current = false;
      releaseServerAudio();
    };
  }, [cancelSpeech, releaseServerAudio]);

  return {
    supported,
    state,
    engine,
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
