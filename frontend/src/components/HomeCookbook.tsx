import React from "react";
import { ArrowLeft, BookOpen, Clock, Sparkles, UploadCloud } from "lucide-react";
import type { CookbookEntry, RecordedClip } from "../types";

interface Props {
  entries: CookbookEntry[];
  pendingClips: RecordedClip[];
  onBack: () => void;
  onOpenRecipe: (recipeId: string) => void;
  onResumePendingClip: (clip: RecordedClip) => void;
  onOpenDemoFallback: () => void;
}

export const HomeCookbook: React.FC<Props> = ({
  entries,
  pendingClips,
  onBack,
  onOpenRecipe,
  onResumePendingClip,
  onOpenDemoFallback,
}) => {
  return (
    <div className="form-stack">
      <div className="panel-header">
        <button className="btn-ghost" onClick={onBack}>
          <ArrowLeft size={15} /> Back to Recipe
        </button>
        <button className="btn-secondary" onClick={onOpenDemoFallback}>
          <Sparkles size={14} /> Sample Recipe
        </button>
      </div>

      <h2 className="recipe-heading">
        <BookOpen size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />
        Previous Recipes
      </h2>
      <p className="recipe-subheading">Saved on this device & private S3</p>

      {pendingClips.length > 0 && (
        <div>
          <h3 className="section-title">Pending Local Uploads</h3>
          <ul className="cookbook-list">
            {pendingClips.map((clip) => (
              <li key={clip.id} className="cookbook-item">
                <div>
                  <strong>{clip.context.dish_name || clip.fileName || "Pending Recording"}</strong>
                  <div className="muted small-note">
                    {Math.round(clip.durationSec)}s • {(clip.blob.size / (1024 * 1024)).toFixed(1)} MB
                  </div>
                </div>
                <button className="btn-primary" onClick={() => onResumePendingClip(clip)}>
                  <UploadCloud size={14} /> Retry
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {entries.length === 0 ? (
        <div className="step-card" style={{ textAlign: "center" }}>
          <p style={{ margin: "0 0 0.5rem" }}>No saved family recipes yet.</p>
          <p className="muted small-note" style={{ margin: 0 }}>
            Tap <strong>Record</strong> or <strong>Upload</strong> on the handi pot to create your first recipe, or open the <strong>Sample Recipe</strong>.
          </p>
        </div>
      ) : (
        <ul className="cookbook-list">
          {entries.map((entry) => (
            <li key={entry.recipe_id}>
              <button className="cookbook-item" onClick={() => onOpenRecipe(entry.recipe_id)}>
                <div>
                  <strong>{entry.dish_name}</strong>
                  <div className="muted small-note">
                    {entry.cook_name ? `By ${entry.cook_name}` : "Family cook"} •{" "}
                    <Clock size={11} style={{ verticalAlign: "middle" }} />{" "}
                    {new Date(entry.created_at_iso).toLocaleDateString()}
                  </div>
                </div>
                {entry.is_demo_fallback && <span className="pill pill-warn">Demo</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};
