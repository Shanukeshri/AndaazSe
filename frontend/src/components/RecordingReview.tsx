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
  const isAudio =
    clip.mimeType.startsWith("audio/") ||
    ["mp3", "wav", "m4a", "aac", "ogg", "flac"].includes(clip.extension);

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
          ? `${err.message}. Your ${isAudio ? "audio" : "video"} is saved locally in IndexedDB so you can retry.`
          : `Upload failed. Your ${isAudio ? "audio" : "video"} is saved locally.`
      );
      setUploading(false);
    }
  };

  return (
    <div className="form-stack">
      <h2 className="recipe-heading">{isAudio ? "Review Audio" : "Review Video"}</h2>
      <p className="recipe-subheading">
        {clip.fileName ? `${clip.fileName} • ` : ""}
        {sizeMb} MB • {clip.extension.toUpperCase()} • Auto-detects dish &amp; details
      </p>

      {isAudio ? (
        <audio src={previewUrl} controls style={{ width: "100%", margin: "0.4rem 0" }} />
      ) : (
        <video src={previewUrl} controls playsInline className="review-video" />
      )}

      {uploading && (
        <div className="progress-wrap">
          <div className="progress-bar">
            <div className="progress-fill" style={{ width: `${progress}%` }} />
          </div>
          <span className="muted small-note">Uploading directly to private S3… {progress}%</span>
        </div>
      )}

      {error && <div className="error-box">{error}</div>}

      <div className="action-row">
        <button className="btn-secondary" onClick={onRetake} disabled={uploading}>
          <RotateCcw size={15} /> Back
        </button>
        <button className="btn-primary" onClick={handleUpload} disabled={uploading}>
          {uploading ? <UploadCloud size={15} /> : <CheckCircle2 size={15} />}
          {uploading ? "Uploading…" : error ? "Retry Upload" : isAudio ? "Generate from Audio" : "Generate Recipe"}
        </button>
      </div>
    </div>
  );
};
