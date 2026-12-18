import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Flashlight, Pause, Play, RefreshCw, Square, Video, X } from "lucide-react";
import type { PreRecordingContext, RecordedClip } from "../types";

interface Props {
  context: PreRecordingContext;
  consentAccepted: boolean;
  onCancel: () => void;
  onRecorded: (clip: RecordedClip) => void;
}

const MAX_RECORDING_SECONDS = 180;

function pickSupportedMimeType(): { mimeType: string; extension: "mp4" | "webm" } {
  const candidates: Array<{ mime: string; ext: "mp4" | "webm" }> = [
    { mime: "video/mp4;codecs=avc1.42E01E,mp4a.40.2", ext: "mp4" },
    { mime: "video/mp4", ext: "mp4" },
    { mime: "video/webm;codecs=vp9,opus", ext: "webm" },
    { mime: "video/webm;codecs=vp8,opus", ext: "webm" },
    { mime: "video/webm", ext: "webm" },
  ];
  for (const c of candidates) {
    if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(c.mime)) {
      return { mimeType: c.mime, extension: c.ext };
    }
  }
  return { mimeType: "video/webm", extension: "webm" };
}

export const CameraRecorder: React.FC<Props> = ({ context, consentAccepted, onCancel, onRecorded }) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const wakeLockRef = useRef<WakeLockSentinel | null>(null);

  const [facingMode, setFacingMode] = useState<"environment" | "user">("environment");
  const [status, setStatus] = useState<"idle" | "recording" | "paused">("idle");
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);

  const releaseWakeLock = async () => {
    try {
      await wakeLockRef.current?.release();
    } catch {
      // ignore
    }
    wakeLockRef.current = null;
  };

  const acquireWakeLock = async () => {
    if ("wakeLock" in navigator) {
      try {
        wakeLockRef.current = await navigator.wakeLock.request("screen");
      } catch {
        // unsupported or denied
      }
    }
  };

  const startCamera = async (mode: "environment" | "user") => {
    setError(null);
    streamRef.current?.getTracks().forEach((t) => t.stop());
    setTorchOn(false);
    setTorchSupported(false);

    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera recording is not supported in this browser. Try Safari on iOS or Chrome on Android/Desktop.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: mode }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      const videoTrack = stream.getVideoTracks()[0];
      const caps = videoTrack?.getCapabilities?.() as MediaTrackCapabilities & { torch?: boolean };
      if (caps && caps.torch) {
        setTorchSupported(true);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? `Camera/microphone permission denied or unavailable: ${err.message}`
          : "Camera/microphone permission denied."
      );
    }
  };

  useEffect(() => {
    startCamera(facingMode);
    const onVisibility = () => {
      if (document.hidden) {
        releaseWakeLock();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      releaseWakeLock();
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, [facingMode]);

  useEffect(() => {
    if (status !== "recording") return;
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => {
        if (prev + 1 >= MAX_RECORDING_SECONDS) {
          stopRecording();
          return MAX_RECORDING_SECONDS;
        }
        return prev + 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [status]);

  const toggleTorch = async () => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track || !torchSupported) return;
    const next = !torchOn;
    try {
      await track.applyConstraints({ advanced: [{ torch: next } as MediaTrackConstraintSet] });
      setTorchOn(next);
    } catch {
      setTorchSupported(false);
    }
  };

  const startRecording = async () => {
    if (!streamRef.current) return;
    chunksRef.current = [];
    setElapsedSec(0);
    const { mimeType, extension } = pickSupportedMimeType();
    const recorder = new MediaRecorder(streamRef.current, { mimeType });
    recorderRef.current = recorder;

    recorder.ondataavailable = (evt) => {
      if (evt.data && evt.data.size > 0) chunksRef.current.push(evt.data);
    };

    recorder.onstop = () => {
      releaseWakeLock();
      const blob = new Blob(chunksRef.current, { type: mimeType.split(";")[0] });
      onRecorded({
        id: crypto.randomUUID(),
        blob,
        mimeType: mimeType.split(";")[0],
        extension,
        durationSec: elapsedSec,
        context,
        consentAccepted,
        createdAtIso: new Date().toISOString(),
      });
    };

    recorder.start(1000);
    setStatus("recording");
    await acquireWakeLock();
  };

  const pauseOrResume = () => {
    const rec = recorderRef.current;
    if (!rec) return;
    if (status === "recording") {
      rec.pause();
      setStatus("paused");
    } else if (status === "paused") {
      rec.resume();
      setStatus("recording");
    }
  };

  const stopRecording = () => {
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    }
    setStatus("idle");
  };

  const formatTime = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

  return (
    <div className="camera-fullscreen">
      <video ref={videoRef} autoPlay playsInline muted className="camera-video" />

      <div className="camera-top-bar">
        <button className="icon-btn" onClick={onCancel} aria-label="Close camera">
          <X size={20} />
        </button>
        <div className="camera-timer">
          {status === "recording" && <span className="rec-dot" />}
          <span>{formatTime(elapsedSec)} / 03:00</span>
        </div>
        <div className="camera-top-actions">
          {torchSupported && (
            <button className="icon-btn" onClick={toggleTorch} aria-label="Toggle torch">
              <Flashlight size={20} color={torchOn ? "#fbbf24" : "#fff"} />
            </button>
          )}
          <button
            className="icon-btn"
            disabled={status !== "idle"}
            onClick={() => setFacingMode((m) => (m === "environment" ? "user" : "environment"))}
            aria-label="Switch camera"
          >
            <RefreshCw size={20} />
          </button>
        </div>
      </div>

      <div className="camera-banner">
        <AlertTriangle size={14} />
        <span>Keep Andaaz Se open and screen unlocked while recording {context.dish_name}.</span>
      </div>

      {error && <div className="camera-error">{error}</div>}

      <div className="camera-controls">
        {status === "idle" ? (
          <button className="record-btn" onClick={startRecording} disabled={Boolean(error)}>
            <Video size={24} />
            <span>Start Recording</span>
          </button>
        ) : (
          <div className="recording-active-controls">
            <button className="btn-secondary" onClick={pauseOrResume}>
              {status === "recording" ? <Pause size={18} /> : <Play size={18} />}
              {status === "recording" ? "Pause" : "Resume"}
            </button>
            <button className="btn-danger" onClick={stopRecording}>
              <Square size={18} />
              Stop & Review
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
