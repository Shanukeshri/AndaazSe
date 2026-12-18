import React, { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Loader2, RefreshCw, Sparkles } from "lucide-react";
import type { JobStage, JobStatus } from "../types";
import { getJobStatus, retryJob } from "../lib/api";

interface Props {
  sessionId: string;
  recipeId: string;
  onReady: (recipeId: string) => void;
  onUseDemoFallback: () => void;
  onBackHome: () => void;
}

const ORDERED_STAGES: Array<{ key: JobStage; label: string }> = [
  { key: "upload_completed", label: "Upload completed" },
  { key: "extracting_media", label: "Extracting audio and video frames" },
  { key: "transcribing", label: "Transcribing Dadi’s speech" },
  { key: "analysing_visuals", label: "Analysing cooking visuals" },
  { key: "aligning_events", label: "Matching speech with actions" },
  { key: "building_recipe", label: "Building the recipe" },
  { key: "ready_for_review", label: "Ready for review" },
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
        if (active) setPollError(err instanceof Error ? err.message : "Status check failed");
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

  const currentIdx = status ? ORDERED_STAGES.findIndex((s) => s.key === status.stage) : 0;
  const canRetry = status?.stage === "failed" || status?.stage === "interrupted" || status?.stale;

  return (
    <div className="page-container narrow">
      <div className="panel">
        <h2>Processing Your Recording</h2>
        <p className="muted">
          {status?.message || "Waiting for S3 trigger & backend worker…"}
        </p>

        <ul className="stage-list">
          {ORDERED_STAGES.map((st, idx) => {
            const done = currentIdx > idx || status?.stage === "ready_for_review";
            const active = currentIdx === idx && !canRetry && status?.stage !== "ready_for_review";
            return (
              <li key={st.key} className={`stage-item ${done ? "done" : active ? "active" : ""}`}>
                {done ? (
                  <CheckCircle2 size={18} />
                ) : active ? (
                  <Loader2 size={18} className="spin" />
                ) : (
                  <span className="stage-dot" />
                )}
                <span>{st.label}</span>
              </li>
            );
          })}
        </ul>

        {status?.updated_at_iso && (
          <p className="muted small-note">
            Last heartbeat: {new Date(status.updated_at_iso).toLocaleTimeString()}
          </p>
        )}

        {(status?.error || pollError) && (
          <div className="error-box">
            <AlertCircle size={16} />
            <span>{status?.error || pollError}</span>
          </div>
        )}

        <div className="action-row">
          <button className="btn-ghost" onClick={onBackHome}>
            Back to Cookbook
          </button>
          {canRetry && (
            <button className="btn-primary" onClick={handleRetry} disabled={retrying}>
              <RefreshCw size={16} />
              {retrying ? "Re-dispatching…" : "Retry Processing"}
            </button>
          )}
          <button className="btn-secondary" onClick={onUseDemoFallback}>
            <Sparkles size={16} />
            Open Saved Demo Fallback
          </button>
        </div>
      </div>
    </div>
  );
};
