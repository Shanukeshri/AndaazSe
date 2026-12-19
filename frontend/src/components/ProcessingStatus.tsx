import React, { useEffect, useState } from "react";
import { AlertCircle, Check, RefreshCw, Sparkles } from "lucide-react";
import type { JobStage, JobStatus } from "../types";
import { getJobStatus, retryJob } from "../lib/api";

interface Props {
  sessionId: string;
  recipeId: string;
  onReady: (recipeId: string) => void;
  onUseDemoFallback: () => void;
  onBackHome: () => void;
}

const STAGE_PROGRESS: Record<JobStage, { pct: number; label: string }> = {
  upload_completed: { pct: 15, label: "Starting up…" },
  extracting_media: { pct: 30, label: "Preparing your recording…" },
  transcribing: { pct: 48, label: "Listening to instructions…" },
  analysing_visuals: { pct: 66, label: "Watching cooking steps…" },
  aligning_events: { pct: 82, label: "Matching steps & timing…" },
  building_recipe: { pct: 92, label: "Writing your recipe…" },
  ready_for_review: { pct: 100, label: "Recipe ready!" },
  interrupted: { pct: 50, label: "Paused — tap Retry to continue" },
  failed: { pct: 0, label: "Something went wrong" },
};

const AUDIO_EXT_RE = /\.(mp3|wav|m4a|aac|ogg|flac)$/i;

const VIDEO_CHECKPOINTS = [
  { pct: 15, title: "Uploaded" },
  { pct: 48, title: "Listening" },
  { pct: 66, title: "Watching" },
  { pct: 92, title: "Writing" },
  { pct: 100, title: "Ready" },
];

const AUDIO_CHECKPOINTS = [
  { pct: 15, title: "Uploaded" },
  { pct: 48, title: "Listening" },
  { pct: 92, title: "Writing" },
  { pct: 100, title: "Ready" },
];

export const ProcessingStatus: React.FC<Props> = ({
  sessionId,
  recipeId,
  onReady,
  onUseDemoFallback,
  onBackHome,
}) => {
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    let active = true;
    const poll = async () => {
      try {
        const s = await getJobStatus(sessionId);
        if (!active) return;
        setStatus(s);
        setPollError(null);
        if (s.stage === "ready_for_review") {
          onReady(s.recipe_id || recipeId);
        }
      } catch (err) {
        if (active) setPollError(err instanceof Error ? err.message : "Could not check progress");
      }
    };

    poll();
    const timer = window.setInterval(poll, 4000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [sessionId, recipeId, onReady]);

  const handleRetry = async () => {
    setRetrying(true);
    try {
      await retryJob(sessionId);
    } catch (err) {
      setPollError(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setRetrying(false);
    }
  };

  const stageInfo = status ? STAGE_PROGRESS[status.stage] : STAGE_PROGRESS.upload_completed;
  const isAudioOnly = Boolean(status?.object_key && AUDIO_EXT_RE.test(status.object_key));
  const checkpoints = isAudioOnly ? AUDIO_CHECKPOINTS : VIDEO_CHECKPOINTS;
  const canRetry = status?.stage === "failed" || status?.stage === "interrupted" || status?.stale;

  return (
    <div className="form-stack">
      <h2 className="recipe-heading">Cooking Up Your Recipe…</h2>
      <p className="recipe-subheading">{stageInfo.label}</p>

      <div className="checkpoint-progress">
        <div className="checkpoint-track">
          <div className="checkpoint-fill" style={{ width: `${stageInfo.pct}%` }} />
        </div>
        <div className="checkpoint-row">
          {checkpoints.map((cp) => {
            const done = stageInfo.pct >= cp.pct;
            return (
              <div key={cp.title} className={`checkpoint-node ${done ? "done" : ""}`}>
                <span className="checkpoint-dot">{done ? <Check size={10} /> : null}</span>
                <span className="checkpoint-title">{cp.title}</span>
              </div>
            );
          })}
        </div>
      </div>

      {(status?.error || pollError) && (
        <div className="error-box">
          <AlertCircle size={15} />
          <span>{status?.error || pollError}</span>
        </div>
      )}

      <div className="action-row">
        <button className="btn-ghost" onClick={onBackHome}>
          Back
        </button>
        {canRetry && (
          <button className="btn-primary" onClick={handleRetry} disabled={retrying}>
            <RefreshCw size={15} /> {retrying ? "Retrying…" : "Retry"}
          </button>
        )}
        <button className="btn-secondary" onClick={onUseDemoFallback}>
          <Sparkles size={15} /> Sample Recipe
        </button>
      </div>
    </div>
  );
};
