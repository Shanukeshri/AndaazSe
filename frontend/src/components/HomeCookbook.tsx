import React, { useEffect, useState } from "react";
import { BookOpen, Camera, Clock, KeyRound, Sparkles, UploadCloud } from "lucide-react";
import type { CookbookEntry, RecordedClip } from "../types";
import { getDemoAccessCode, setDemoAccessCode } from "../lib/cookbookStore";
import { getPresignedMediaUrl } from "../lib/api";

interface Props {
  entries: CookbookEntry[];
  pendingClips: RecordedClip[];
  onStartNew: () => void;
  onOpenRecipe: (recipeId: string) => void;
  onResumePendingClip: (clip: RecordedClip) => void;
  onOpenDemoFallback: () => void;
}

export const HomeCookbook: React.FC<Props> = ({
  entries,
  pendingClips,
  onStartNew,
  onOpenRecipe,
  onResumePendingClip,
  onOpenDemoFallback,
}) => {
  const [accessCode, setAccessCode] = useState(getDemoAccessCode());
  const [thumbUrls, setThumbUrls] = useState<Record<string, string>>({});

  useEffect(() => {
    let active = true;
    entries.forEach((entry) => {
      if (entry.thumbnail_key && !thumbUrls[entry.recipe_id]) {
        getPresignedMediaUrl(entry.thumbnail_key)
          .then((res) => {
            if (active) setThumbUrls((prev) => ({ ...prev, [entry.recipe_id]: res.url }));
          })
          .catch(() => {});
      }
    });
    return () => {
      active = false;
    };
  }, [entries]);

  const handleCodeChange = (val: string) => {
    setAccessCode(val);
    setDemoAccessCode(val);
  };

  return (
    <div className="page-container">
      <header className="hero-card">
        <div className="badge-row">
          <span className="pill pill-warm">Family Cooking Memory</span>
          <span className="pill pill-subtle">Speech + Visual Cues</span>
        </div>
        <h1>Andaaz Se</h1>
        <p className="subtitle">
          Record Dadi or any family member cooking naturally. We connect what they say—like{" "}
          <em>“thoda sa ghee”</em>—with what they visibly do, preserving cues, tips, and honest uncertainty.
        </p>

        <div className="hero-actions">
          <button className="btn-primary btn-lg" onClick={onStartNew}>
            <Camera size={20} />
            Record a family recipe
          </button>
          <button className="btn-secondary" onClick={onOpenDemoFallback}>
            <Sparkles size={18} />
            View Saved Demo Fallback
          </button>
        </div>

        <div className="access-bar">
          <KeyRound size={15} />
          <label htmlFor="demo-code">Demo Access Code:</label>
          <input
            id="demo-code"
            type="password"
            value={accessCode}
            onChange={(e) => handleCodeChange(e.target.value)}
            placeholder="Enter demo code"
          />
        </div>
      </header>

      {pendingClips.length > 0 && (
        <section className="section-block">
          <h2>Interrupted Uploads (Saved Locally)</h2>
          <div className="card-grid">
            {pendingClips.map((clip) => (
              <div key={clip.id} className="recipe-card">
                <div className="recipe-card-body">
                  <span className="pill pill-warn">Pending Upload</span>
                  <h3>{clip.context.dish_name}</h3>
                  <p className="muted">
                    {Math.round(clip.durationSec)}s • {(clip.blob.size / (1024 * 1024)).toFixed(1)} MB
                  </p>
                  <button className="btn-primary" onClick={() => onResumePendingClip(clip)}>
                    <UploadCloud size={16} />
                    Review & Retry Upload
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="section-block">
        <div className="section-header">
          <h2>
            <BookOpen size={20} /> Family Cookbook
          </h2>
          <span className="muted small-note">Stored on this device & S3</span>
        </div>

        {entries.length === 0 ? (
          <div className="empty-state">
            <p>No family recipes saved on this device yet.</p>
            <p className="muted">
              Tap <strong>Record a family recipe</strong> above to capture your first dish, or explore the{" "}
              <strong>Saved Demo Fallback</strong>.
            </p>
          </div>
        ) : (
          <div className="card-grid">
            {entries.map((entry) => (
              <button
                key={entry.recipe_id}
                className="recipe-card clickable"
                onClick={() => onOpenRecipe(entry.recipe_id)}
              >
                <div className="recipe-thumb">
                  {thumbUrls[entry.recipe_id] ? (
                    <img src={thumbUrls[entry.recipe_id]} alt={entry.dish_name} />
                  ) : (
                    <div className="thumb-placeholder">🍲</div>
                  )}
                </div>
                <div className="recipe-card-body">
                  {entry.is_demo_fallback && <span className="pill pill-warn">Demo Fallback</span>}
                  <h3>{entry.dish_name}</h3>
                  <p className="muted">
                    {entry.cook_name ? `By ${entry.cook_name}` : "Family cook"} •{" "}
                    <Clock size={12} style={{ verticalAlign: "middle" }} />{" "}
                    {new Date(entry.created_at_iso).toLocaleDateString()}
                  </p>
                </div>
              </button>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
