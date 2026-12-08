import { getChatInput } from "./helpers/chat";
import { useRef, useState } from "react";
import { act, fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ChatScreen } from "../src/app/components/ChatScreen";
import { VoiceInputButton } from "../src/app/components/VoiceInputButton";
import { voiceDecision } from "../src/app/lib/voice";
import { setCurrentLang } from "../src/app/lib/i18n";

const trackStop = vi.fn();
class Recorder {
  static isTypeSupported = vi.fn((type: string) => type === "audio/webm;codecs=opus");
  mimeType = "audio/webm;codecs=opus";
  state = "inactive";
  ondataavailable?: (event: { data: Blob }) => void;
  onstop?: () => void;
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["audio"], { type: this.mimeType }) });
    this.onstop?.();
  }
}
const close = vi.fn().mockResolvedValue(undefined);
const audioResume = vi.fn().mockResolvedValue(undefined);
let audioState = "running";
class AudioMock {
  state = audioState;
  close = close;
  resume = audioResume;
  createAnalyser() {
    return {
      fftSize: 1024,
      getFloatTimeDomainData: (data: Float32Array) => data.fill(0),
    };
  }
  createMediaStreamSource() {
    return { connect: vi.fn() };
  }
}
function Composer({ disabled = false }: { disabled?: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [input, setInput] = useState("");
  return (
    <>
      <textarea
        ref={ref}
        value={input}
        onChange={(e) => setInput(e.target.value)}
        data-testid="input"
      />
      <VoiceInputButton disabled={disabled} inputRef={ref} setInput={setInput} />
    </>
  );
}
const button = () => screen.getByTestId("voice-button");
async function start() {
  fireEvent.click(button());
  await waitFor(() => expect(button()).toHaveAttribute("aria-pressed", "true"));
}
beforeEach(() => {
  vi.clearAllMocks();
  audioState = "running";
  setCurrentLang("ja");
  vi.stubGlobal("MediaRecorder", Recorder);
  vi.stubGlobal("AudioContext", AudioMock);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: trackStop }] }),
    },
  });
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockImplementation(() =>
        Promise.resolve(new Response(JSON.stringify({ text: "こんにちは" }))),
      ),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it.each(["recorder", "media"])("hides without %s support", (kind) => {
  if (kind === "recorder") vi.stubGlobal("MediaRecorder", undefined);
  else
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: undefined,
    });
  render(<Composer />);
  expect(screen.queryByTestId("voice-button")).toBeNull();
});
it("records, posts raw audio, inserts and focuses without sending a chat", async () => {
  render(<Composer />);
  await start();
  expect(screen.getByTestId("voice-status")).toHaveTextContent("聴いています… 0:00");
  fireEvent.click(button());
  await waitFor(() => expect(screen.getByTestId("input")).toHaveValue("こんにちは"));
  await waitFor(() => expect(screen.getByTestId("input")).toHaveFocus());
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(
    "/stt?lang=ja",
    expect.objectContaining({
      method: "POST",
      credentials: "same-origin",
      body: expect.any(Blob),
      headers: { "Content-Type": "audio/webm;codecs=opus" },
    }),
  );
  expect(trackStop).toHaveBeenCalled();
  expect(close).toHaveBeenCalled();
});
it("replaces the selection at the cursor with a leading space", async () => {
  render(<Composer />);
  const input = screen.getByTestId<HTMLTextAreaElement>("input");
  fireEvent.change(input, { target: { value: "前置換後" } });
  input.setSelectionRange(1, 3);
  await start();
  fireEvent.click(button());
  await waitFor(() => expect(input).toHaveValue("前 こんにちは後"));
  await waitFor(() => expect(input.selectionStart).toBe(7));
});
it("reports permission denial and clears on next tap", async () => {
  vi.mocked(navigator.mediaDevices.getUserMedia).mockRejectedValueOnce({
    name: "NotAllowedError",
  });
  render(<Composer />);
  fireEvent.click(button());
  expect(await screen.findByText("マイクの使用を許可してください")).toBeInTheDocument();
  vi.useFakeTimers();
  void act(() => vi.advanceTimersByTime(6100));
  expect(screen.getByText("マイクの使用を許可してください")).toBeInTheDocument();
  await act(async () => { fireEvent.click(button()); });
  expect(screen.queryByText("マイクの使用を許可してください")).toBeNull();
});
it.each([503, 500, 429, 422])("reports server %s", async (status) => {
  vi.mocked(fetch).mockResolvedValue(new Response("{}", { status }));
  render(<Composer />);
  await start();
  fireEvent.click(button());
  const message =
    status === 503
      ? "音声入力は今使えません"
      : status === 429
        ? "音声入力の回数が多すぎます。少し待ってからお試しください"
        : "うまく聞き取れませんでした。もう一度お試しください";
  await waitFor(() =>
    expect(screen.getByTestId("voice-status")).toHaveTextContent(message),
  );
});
it("shows the dictionary text for a backend code (413 stt_too_long)", async () => {
  vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail: "x", code: "stt_too_long" }), { status: 413 }));
  render(<Composer />);
  await start();
  fireEvent.click(button());
  await waitFor(() => expect(screen.getByTestId("voice-status")).toHaveTextContent("x"));
});
it("stops at 30 seconds without Web Audio", async () => {
  vi.stubGlobal("AudioContext", undefined);
  vi.useFakeTimers();
  render(<Composer />);
  await act(async () => {
    fireEvent.click(button());
  });
  await act(async () => {
    vi.advanceTimersByTime(30000);
  });
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(trackStop).toHaveBeenCalled();
});
it("discards eight seconds with no speech", async () => {
  vi.useFakeTimers();
  render(<Composer />);
  await act(async () => {
    fireEvent.click(button());
  });
  await act(async () => {
    vi.advanceTimersByTime(8000);
  });
  expect(fetch).not.toHaveBeenCalled();
  expect(trackStop).toHaveBeenCalled();
  expect(screen.getByTestId("voice-status")).toHaveTextContent("声が聞こえませんでした");
});
it("decides silence only after speech and enforces limits", () => {
  const initial = { smoothed: 0, heard: false, lastSpeech: 0 };
  expect(voiceDecision(initial, 0, 7900).action).toBe("continue");
  expect(voiceDecision(initial, 0, 8000).action).toBe("discard");
  const speech = voiceDecision(initial, 0.1, 1000);
  expect(speech.heard).toBe(true);
  const quiet = { smoothed: 0, heard: true, lastSpeech: 1000 };
  expect(voiceDecision(quiet, 0, 3999).action).toBe("continue");
  expect(voiceDecision(quiet, 0, 4000).action).toBe("send");
  expect(voiceDecision(initial, 0, 30000).action).toBe("send");
});
it("discards when locked or unmounted", async () => {
  const view = render(<Composer />);
  await start();
  view.rerender(<Composer disabled />);
  expect(trackStop).toHaveBeenCalled();
  expect(fetch).not.toHaveBeenCalled();
  view.rerender(<Composer />);
  await start();
  view.unmount();
  expect(trackStop).toHaveBeenCalledTimes(2);
});
it("cleans up a permission request resolved after unmount", async () => {
  let resolve!: (stream: MediaStream) => void;
  vi.mocked(navigator.mediaDevices.getUserMedia).mockReturnValue(
    new Promise((r) => {
      resolve = r;
    }),
  );
  const view = render(<Composer />);
  fireEvent.click(button());
  view.unmount();
  await act(async () =>
    resolve({ getTracks: () => [{ stop: trackStop }] } as unknown as MediaStream),
  );
  expect(trackStop).toHaveBeenCalled();
  expect(fetch).not.toHaveBeenCalled();
});
it("uses English labels and request language", async () => {
  setCurrentLang("en");
  render(<Composer />);
  expect(button()).toHaveAccessibleName("Voice input");
  await start();
  expect(button()).toHaveAccessibleName("Stop recording");
  expect(screen.getByTestId("voice-status")).toHaveTextContent("Listening…");
  fireEvent.click(button());
  await waitFor(() =>
    expect(fetch).toHaveBeenCalledWith("/stt?lang=en", expect.anything()),
  );
});

it("integrates with ChatScreen without automatically sending", async () => {
  const onSend = vi.fn();
  render(<ChatScreen loadLatest={() => Promise.resolve(null)} onSend={onSend} />);
  await waitFor(() => expect(getChatInput()).not.toBeDisabled());
  await start();
  fireEvent.click(button());
  await waitFor(() => expect(getChatInput()).toHaveValue("こんにちは"));
  await waitFor(() => expect(getChatInput()).toHaveFocus());
  expect(onSend).not.toHaveBeenCalled();
  expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes("/chat"))).toBe(
    false,
  );
});

it("resumes Web Audio synchronously before requesting microphone permission", async () => {
  let resolve!: (stream: MediaStream) => void;
  vi.mocked(navigator.mediaDevices.getUserMedia).mockImplementation(() => {
    expect(audioResume).toHaveBeenCalledTimes(1);
    return new Promise((done) => { resolve = done; });
  });
  render(<Composer />);
  fireEvent.click(button());
  expect(audioResume).toHaveBeenCalledTimes(1);
  expect(screen.getByTestId("voice-status")).toHaveTextContent("マイク");
  await act(async () => resolve({ getTracks: () => [{ stop: trackStop }] } as unknown as MediaStream));
  expect(button()).toHaveAttribute("aria-pressed", "true");
});
it.each(["suspended", "interrupted"])("keeps %s audio until manual stop or the 30 second limit", async (state) => {
  audioState = state;
  vi.useFakeTimers();
  render(<Composer />);
  await act(async () => { fireEvent.click(button()); });
  await act(async () => { vi.advanceTimersByTime(8000); });
  expect(button()).toHaveAttribute("aria-pressed", "true");
  expect(trackStop).not.toHaveBeenCalled();
  expect(screen.queryByText("声が聞こえませんでした")).toBeNull();
  await act(async () => { fireEvent.click(button()); });
  expect(fetch).toHaveBeenCalledTimes(1);
  await act(async () => { fireEvent.click(button()); });
  await act(async () => { vi.advanceTimersByTime(30000); });
  expect(fetch).toHaveBeenCalledTimes(2);
});
