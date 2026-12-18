import React, { useEffect, useMemo, useState } from "react";
import { CheckCircle2, RotateCcw, UploadCloud } from "lucide-react";
import type { RecordedClip } from "../types";
import { createUploadSession, uploadToS3WithProgress } from "../lib/api";
import { deletePendingClip } from "../lib/indexedDb";

interface Props {
  clip: RecordedClip;
  onRetake: () => void;
  onUploadComplete: (sessionId: string, recipeId: string) => void;
}

export const RecordingReview: React.FC<Props> = ({ clip, onRetake, onUploadComplete }) => {
  const previewUrl = useMemo(() => URL.createObjectURL(clip.blob), [clip.blob]);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    return () => URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  const sizeMb = (clip.blob.size / (1024 * 1024)).toFixed(2);

  const handleUpload = async () => {
    setError(null);
    setUploading(true);
    setProgress(0);
    try {
      const session = await createUploadSession({
        extension: clip.extension,
        content_type: clip.mimeType,
        context: clip.context,
        consent_accepted: clip.consentAccepted,
      });

      await uploadToS3WithProgress(session.upload_url, session.upload_fields, clip.blob, setProgress);
      await deletePendingClip(clip.id);
      onUploadComplete(session.session_id, session.recipe_id);
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message}. Your recording is safely saved locally in IndexedDB so you can retry.`
          : "Upload failed. Your recording is safely saved locally."
      );
      setUploading(false);
    }
  };

  return (
    <div className="page-container narrow">
      <div className="panel">
        <h2>Review Recording</h2>
        <p className="muted">
          Check the video & audio before using AI quota. Dish: <strong>{clip.context.dish_name}</strong>
        </p>

        <video src={previewUrl} controls playsInline className="review-video" />

        <div className="meta-strip">
          <span>Duration: {clip.durationSec}s</span>
          <span>Size: {sizeMb} MB</span>
          <span>Format: {clip.extension.toUpperCase()}</span>
        </div>

        {uploading && (
          <div className="progress-wrap">
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${progress}%` }} />
            </div>
            <span className="muted">Uploading directly to private S3… {progress}%</span>
          </div>
        )}

        {error && <div className="error-box">{error}</div>}

        <div className="action-row">
          <button className="btn-secondary" onClick={onRetake} disabled={uploading}>
            <RotateCcw size={16} />
            Retake
          </button>
          <button className="btn-primary" onClick={handleUpload} disabled={uploading}>
            {uploading ? <UploadCloud size={16} /> : <CheckCircle2 size={16} />}
            {uploading ? "Uploading…" : error ? "Retry Upload" : "Use this recording"}
          </button>
        </div>
      </div>
    </div>
  );
};
