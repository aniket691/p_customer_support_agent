import { Button } from "../ui/Button";
import { useVoiceConversation, type VoiceState } from "../../hooks/useVoiceConversation";

const STATUS_LABEL: Record<VoiceState, string> = {
  idle: "Ready",
  listening: "Listening…",
  thinking: "Thinking…",
  speaking: "Speaking…",
  unsupported: "Unavailable",
};

const STATUS_DOT: Record<VoiceState, string> = {
  idle: "bg-slate-500",
  listening: "bg-emerald-400 animate-pulse",
  thinking: "bg-amber-400 animate-pulse",
  speaking: "bg-sky-400 animate-pulse",
  unsupported: "bg-slate-600",
};

function MicIcon({ className = "" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0" />
      <path d="M12 18v3" />
    </svg>
  );
}

export interface VoiceModeProps {
  /** Send the transcript to the agent and return the reply to speak, if any. */
  onUtterance: (text: string) => Promise<string | null>;
  /** Server transcription fallback used when browser speech is unreachable. */
  transcribe?: (audio: Blob) => Promise<string>;
  className?: string;
}

function placeholderFor(state: VoiceState): string {
  switch (state) {
    case "listening":
      return "Go ahead — I'm listening.";
    case "thinking":
      return "Working on your answer…";
    case "speaking":
      return "The agent is answering out loud.";
    default:
      return "Say something to continue.";
  }
}

/**
 * Hands-free voice conversation panel for the AI agent.
 *
 * The browser recognizer is the fast path. If it cannot reach its speech
 * service, the hook records a short clip and sends it to the authenticated
 * server transcription endpoint. Unsupported browsers get a clear fallback
 * and keep the normal text box.
 */
export function VoiceMode({ onUtterance, transcribe, className = "" }: VoiceModeProps) {
  const voice = useVoiceConversation({ onUtterance, transcribe });

  if (!voice.supported) {
    return (
      <div
        className={`rounded-xl border border-slate-700 bg-slate-900/60 px-3 py-2 text-xs text-slate-400 ${className}`}
      >
        Voice mode needs Chrome or Edge. Keep typing below — everything else works the same.
      </div>
    );
  }

  return (
    <div className={`rounded-xl border border-slate-700 bg-slate-950/60 p-3 ${className}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={`h-2 w-2 rounded-full ${STATUS_DOT[voice.state]}`}
            aria-hidden="true"
          />
          <p className="text-xs font-medium text-slate-200">
            Voice mode <span className="text-slate-500">· {STATUS_LABEL[voice.state]}</span>
          </p>
        </div>
        <span className="text-[11px] text-slate-500">Hands-free · like a phone call</span>
      </div>

      {voice.error ? (
        <div
          role="alert"
          className="mt-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-xs text-rose-300"
        >
          {voice.error}
        </div>
      ) : null}

      {voice.isActive ? (
        <div className="mt-3 space-y-3">
          <div
            aria-live="polite"
            className="min-h-[38px] rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-200"
          >
            {voice.transcript || placeholderFor(voice.state)}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {voice.state === "speaking" ? (
              <Button type="button" variant="secondary" onClick={voice.interrupt}>
                Interrupt
              </Button>
            ) : null}
            <Button type="button" variant="secondary" onClick={voice.toggleMute}>
              {voice.isMuted ? "Unmute replies" : "Mute replies"}
            </Button>
            <Button type="button" variant="secondary" onClick={voice.stop}>
              End voice mode
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <p className="max-w-md text-xs text-slate-400">
            Ask out loud and hear the answer. The microphone reopens after each reply.
          </p>
          <Button type="button" onClick={voice.start} className="gap-2">
            <MicIcon className="h-4 w-4" />
            Start voice conversation
          </Button>
        </div>
      )}

      <p className="mt-2 text-[10px] text-slate-600">
        {voice.engine === "server"
          ? "Your recording is sent to the server only for transcription. Voice mode talks to the AI assistant only."
          : "Your browser transcribes your speech. Voice mode talks to the AI assistant only."}
      </p>
    </div>
  );
}
