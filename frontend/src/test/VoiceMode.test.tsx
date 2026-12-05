import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { VoiceMode } from "../components/voice/VoiceMode";
import { toSpeakable } from "../hooks/useVoiceConversation";

interface FakeAlternative {
  transcript: string;
  confidence: number;
}

interface FakeResult {
  isFinal: boolean;
  length: number;
  [index: number]: FakeAlternative;
}

interface FakeRecognitionEvent {
  resultIndex: number;
  results: FakeResult[];
}

class FakeRecognition {
  static instances: FakeRecognition[] = [];

  lang = "";
  continuous = false;
  interimResults = false;
  maxAlternatives = 1;
  onstart: (() => void) | null = null;
  onresult: ((event: FakeRecognitionEvent) => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  startCount = 0;

  constructor() {
    FakeRecognition.instances.push(this);
  }

  start() {
    this.startCount += 1;
    this.onstart?.();
  }

  stop() {
    this.onend?.();
  }

  abort() {
    this.onend?.();
  }

  final(text: string) {
    this.onresult?.({
      resultIndex: 0,
      results: [{ isFinal: true, length: 1, 0: { transcript: text, confidence: 0.9 } }],
    });
  }
}

class FakeUtterance {
  text: string;
  lang = "";
  rate = 1;
  pitch = 1;
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(text: string) {
    this.text = text;
  }
}

const spoken: string[] = [];
const cancelSpeech = vi.fn();
function defaultSpeak(utterance: FakeUtterance) {
  spoken.push(utterance.text);
  setTimeout(() => utterance.onend?.(), 0);
}
const speakSpeech = vi.fn(defaultSpeak);

function installSpeechMocks() {
  Object.defineProperty(window, "SpeechRecognition", {
    configurable: true,
    writable: true,
    value: FakeRecognition,
  });
  Object.defineProperty(window, "webkitSpeechRecognition", {
    configurable: true,
    writable: true,
    value: FakeRecognition,
  });
  Object.defineProperty(window, "SpeechSynthesisUtterance", {
    configurable: true,
    writable: true,
    value: FakeUtterance,
  });
  Object.defineProperty(window, "speechSynthesis", {
    configurable: true,
    writable: true,
    value: { speak: speakSpeech, cancel: cancelSpeech },
  });
}

describe("Voice mode", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    FakeRecognition.instances = [];
    spoken.length = 0;
    speakSpeech.mockReset();
    speakSpeech.mockImplementation(defaultSpeak);
    cancelSpeech.mockClear();
    installSpeechMocks();
  });

  afterEach(() => {
    Reflect.deleteProperty(window, "SpeechRecognition");
    Reflect.deleteProperty(window, "webkitSpeechRecognition");
    Reflect.deleteProperty(window, "SpeechSynthesisUtterance");
    Reflect.deleteProperty(window, "speechSynthesis");
  });

  it("sends a spoken utterance, speaks the reply, and reopens the mic", async () => {
    const onUtterance = vi.fn().mockResolvedValue("Refunds take five business days.");
    render(<VoiceMode onUtterance={onUtterance} />);

    fireEvent.click(screen.getByRole("button", { name: /start voice conversation/i }));

    const recognition = FakeRecognition.instances[0];
    expect(recognition).toBeDefined();
    expect(recognition.startCount).toBe(1);
    expect(screen.getByText(/Listening…/)).toBeInTheDocument();

    await act(async () => {
      recognition.final("How long do refunds take?");
      recognition.onend?.();
    });

    await waitFor(() => {
      expect(onUtterance).toHaveBeenCalledWith("How long do refunds take?");
    });
    await waitFor(() => {
      expect(spoken).toContain("Refunds take five business days.");
    });
    // Hands-free: the loop restarts listening after the reply is spoken.
    await waitFor(() => expect(recognition.startCount).toBeGreaterThanOrEqual(2), {
      timeout: 2000,
    });
  });

  it("mutes speech output but still sends the utterance", async () => {
    const onUtterance = vi.fn().mockResolvedValue("You have 30 days.");
    render(<VoiceMode onUtterance={onUtterance} />);

    fireEvent.click(screen.getByRole("button", { name: /start voice conversation/i }));
    fireEvent.click(screen.getByRole("button", { name: /mute replies/i }));

    const recognition = FakeRecognition.instances[0];
    await act(async () => {
      recognition.final("What is the refund window?");
      recognition.onend?.();
    });

    await waitFor(() => expect(onUtterance).toHaveBeenCalled());
    expect(spoken).toHaveLength(0);
    expect(screen.getByRole("button", { name: /unmute replies/i })).toBeInTheDocument();
  });

  it("interrupts speech and resumes listening", async () => {
    speakSpeech.mockImplementationOnce((utterance) => {
      spoken.push(utterance.text);
    });
    const onUtterance = vi.fn().mockResolvedValue("A long spoken answer.");
    render(<VoiceMode onUtterance={onUtterance} />);

    fireEvent.click(screen.getByRole("button", { name: /start voice conversation/i }));
    const recognition = FakeRecognition.instances[0];
    await act(async () => {
      recognition.final("Tell me everything");
      recognition.onend?.();
    });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /interrupt/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /interrupt/i }));

    await waitFor(() => expect(cancelSpeech).toHaveBeenCalled());
    await waitFor(() => expect(recognition.startCount).toBeGreaterThanOrEqual(2), {
      timeout: 2000,
    });
  });

  it("shows a fallback when the browser has no speech recognition", () => {
    Reflect.deleteProperty(window, "SpeechRecognition");
    Reflect.deleteProperty(window, "webkitSpeechRecognition");

    render(<VoiceMode onUtterance={vi.fn()} />);

    expect(screen.getByText(/voice mode needs chrome or edge/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /start voice conversation/i })
    ).not.toBeInTheDocument();
  });

  it("strips markdown before speaking", () => {
    expect(toSpeakable("**Refunds** take `5` days.\n\nSee [policy](https://x.test).")).toBe(
      "Refunds take 5 days. See policy."
    );
  });
});
