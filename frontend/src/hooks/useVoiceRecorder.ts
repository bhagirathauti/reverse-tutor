import { useCallback, useEffect, useRef, useState } from "react";

interface VoiceRecorderResult {
  isRecording: boolean;
  elapsedSec: number;
  micError: string | null;
  startRecording: () => Promise<void>;
  stopRecording: () => Promise<{ blob: Blob; filename: string } | null>;
  cancelRecording: () => void;
}

function pickMimeType(): { mimeType: string; ext: string } {
  const candidates = [
    { mimeType: "audio/webm;codecs=opus", ext: "webm" },
    { mimeType: "audio/webm", ext: "webm" },
    { mimeType: "audio/ogg;codecs=opus", ext: "ogg" },
    { mimeType: "audio/mp4", ext: "m4a" },
  ];
  if (typeof MediaRecorder === "undefined") {
    return { mimeType: "", ext: "webm" };
  }
  for (const c of candidates) {
    if (MediaRecorder.isTypeSupported(c.mimeType)) return c;
  }
  return { mimeType: "", ext: "webm" };
}

export function useVoiceRecorder(): VoiceRecorderResult {
  const [isRecording, setIsRecording] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [micError, setMicError] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const extRef = useRef<string>("webm");
  const timerRef = useRef<number | null>(null);

  const cleanupStream = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    recorderRef.current = null;
    setIsRecording(false);
    setElapsedSec(0);
  }, []);

  useEffect(() => cleanupStream, [cleanupStream]);

  const startRecording = useCallback(async () => {
    setMicError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setMicError("Microphone capture is not supported in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const { mimeType, ext } = pickMimeType();
      extRef.current = ext;
      chunksRef.current = [];

      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };

      streamRef.current = stream;
      recorderRef.current = recorder;
      recorder.start(200);
      setIsRecording(true);
      setElapsedSec(0);

      timerRef.current = window.setInterval(() => {
        setElapsedSec((s) => s + 1);
      }, 1000);
    } catch (err) {
      cleanupStream();
      setMicError(
        err instanceof Error
          ? `Mic access denied: ${err.message}`
          : "Could not access microphone."
      );
    }
  }, [cleanupStream]);

  const stopRecording = useCallback(async () => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === "inactive") {
      cleanupStream();
      return null;
    }

    return new Promise<{ blob: Blob; filename: string } | null>((resolve) => {
      recorder.onstop = () => {
        const type = recorder.mimeType || `audio/${extRef.current}`;
        const blob = new Blob(chunksRef.current, { type });
        const filename = `recording.${extRef.current}`;
        cleanupStream();
        if (blob.size === 0) {
          resolve(null);
          return;
        }
        resolve({ blob, filename });
      };
      recorder.stop();
    });
  }, [cleanupStream]);

  const cancelRecording = useCallback(() => {
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = () => cleanupStream();
      recorder.stop();
    } else {
      cleanupStream();
    }
  }, [cleanupStream]);

  return {
    isRecording,
    elapsedSec,
    micError,
    startRecording,
    stopRecording,
    cancelRecording,
  };
}
