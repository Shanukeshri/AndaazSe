import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Edit3, Film, Play, Save } from "lucide-react";
import type { RecipeDocument, ValueSource } from "../types";
import { getPresignedMediaUrl, saveFinalRecipe } from "../lib/api";
import { upsertCookbookEntry } from "../lib/cookbookStore";

interface Props {
  initialRecipe: RecipeDocument;
  onRecipeUpdated?: (recipe: RecipeDocument) => void;
}

const SOURCE_LABELS: Record<ValueSource, string> = {
  explicitly_spoken: "Spoken",
  user_entered: "User-entered",
  measured: "Measured",
  visually_estimated: "Visually estimated",
  inferred: "Inferred",
  unknown: "Uncertain",
};

export const RecipeViewerEditor: React.FC<Props> = ({ initialRecipe, onRecipeUpdated }) => {
  const [recipe, setRecipe] = useState<RecipeDocument>(initialRecipe);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [frameUrls, setFrameUrls] = useState<Record<string, string>>({});
  const [videoModalUrl, setVideoModalUrl] = useState<string | null>(null);
  const [seekTarget, setSeekTarget] = useState<number>(0);
  const videoModalRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    setRecipe(initialRecipe);
    setEditing(false);
    setSavedNotice(null);
  }, [initialRecipe]);

  useEffect(() => {
    let active = true;
    const keys = new Set<string>();
    recipe.steps.forEach((s) => s.evidence_frame_keys.forEach((k) => keys.add(k)));
    keys.forEach((key) => {
      if (!frameUrls[key]) {
        getPresignedMediaUrl(key)
          .then((res) => {
            if (active) setFrameUrls((prev) => ({ ...prev, [key]: res.url }));
          })
          .catch(() => {});
      }
    });
    return () => {
      active = false;
    };
  }, [recipe.steps]);

  const handleSave = async () => {
    setSaving(true);
    setSavedNotice(null);
    try {
      if (recipe.is_demo_fallback) {
        upsertCookbookEntry(recipe);
        onRecipeUpdated?.(recipe);
        setSavedNotice("Saved locally (Demo Fallback is read-only on S3).");
      } else {
        const saved = await saveFinalRecipe(recipe);
        setRecipe(saved);
        upsertCookbookEntry(saved);
        onRecipeUpdated?.(saved);
        setSavedNotice("Saved to recipe.final.json (original AI output preserved).");
      }
      setEditing(false);
    } catch (err) {
      setSavedNotice(err instanceof Error ? err.message : "Failed to save recipe");
    } finally {
      setSaving(false);
    }
  };

  const openVideoAt = async (timestampSec: number) => {
    if (!recipe.recording_object_key) return;
    try {
      const res = await getPresignedMediaUrl(recipe.recording_object_key);
      setSeekTarget(timestampSec);
      setVideoModalUrl(res.url);
    } catch {
      // ignore
    }
  };

  return (
    <div>
      {recipe.is_demo_fallback && (
        <div className="demo-banner">
          <AlertTriangle size={15} style={{ flexShrink: 0 }} />
          <span>
            <strong>SAMPLE RECIPE:</strong> Showing the saved demo recipe. Tap <strong>Record</strong> or{" "}
            <strong>Upload</strong> on the handi pot to cook up a live one!
          </span>
        </div>
      )}

      {savedNotice && (
        <div className="notice-box">
          <Check size={15} /> {savedNotice}
        </div>
      )}

      <div className="ornate-divider">─── ❄️ ❦ ❄️ ───</div>

      {editing ? (
        <div className="field-row" style={{ marginBottom: "0.75rem" }}>
          <label className="field">
            <span>Dish Name</span>
            <input
              value={recipe.dish_name}
              onChange={(e) => setRecipe({ ...recipe, dish_name: e.target.value })}
            />
          </label>
          <label className="field">
            <span>Servings</span>
            <input
              type="number"
              value={recipe.servings ?? ""}
              onChange={(e) =>
                setRecipe({ ...recipe, servings: e.target.value ? Number(e.target.value) : undefined })
              }
            />
          </label>
        </div>
      ) : (
        <>
          <h2 className="recipe-heading">Your Hot Recipe: {recipe.dish_name}</h2>
          <div className="badge-row">
            <span className="pill pill-warm">v.{recipe.version.toUpperCase()}</span>
            {recipe.cook_name && <span className="pill pill-subtle">Cook: {recipe.cook_name}</span>}
            {recipe.servings && <span className="pill pill-subtle">Servings: {recipe.servings}</span>}
            {editing ? (
              <button className="btn-primary" onClick={handleSave} disabled={saving}>
                <Save size={13} /> {saving ? "Saving…" : "Save"}
              </button>
            ) : (
              <button className="btn-link" onClick={() => setEditing(true)}>
                <Edit3 size={13} /> Edit
              </button>
            )}
          </div>
        </>
      )}

      {editing && (
        <div style={{ textAlign: "right", marginBottom: "0.6rem" }}>
          <button className="btn-primary" onClick={handleSave} disabled={saving}>
            <Save size={14} /> {saving ? "Saving…" : "Save Final Recipe"}
          </button>
        </div>
      )}

      <h3 className="section-title">Ingredients:</h3>
      <ul className="ingredient-list">
        {recipe.ingredients.map((ing, idx) => (
          <li key={idx} className="ingredient-item">
            {editing ? (
              <div className="field-row">
                <input
                  value={ing.name}
                  onChange={(e) => {
                    const next = [...recipe.ingredients];
                    next[idx] = { ...ing, name: e.target.value };
                    setRecipe({ ...recipe, ingredients: next });
                  }}
                />
                <input
                  value={ing.amount}
                  onChange={(e) => {
                    const next = [...recipe.ingredients];
                    next[idx] = { ...ing, amount: e.target.value };
                    setRecipe({ ...recipe, ingredients: next });
                  }}
                />
              </div>
            ) : (
              <>
                <div className="ing-main">
                  <strong>❄️ {ing.name}</strong>
                  <span>
                    {ing.amount} {ing.unit || ""}
                  </span>
                </div>
                <div className="ing-meta">
                  <span className="pill pill-subtle">{SOURCE_LABELS[ing.source]}</span>
                  {ing.original_phrase && <span className="muted">“{ing.original_phrase}”</span>}
                  {ing.uncertainty_note && <span className="warn-text">{ing.uncertainty_note}</span>}
                </div>
              </>
            )}
          </li>
        ))}
      </ul>

      <h3 className="section-title">Instructions:</h3>
      <ol className="steps-list">
        {recipe.steps.map((step, idx) => (
          <li key={step.step_number} className="step-card">
            <div className="step-header">
              <strong style={{ color: "#8c2f14" }}>Step {step.step_number}</strong>
              {step.timestamp_sec !== undefined && recipe.recording_object_key && (
                <button className="btn-link" onClick={() => openVideoAt(step.timestamp_sec || 0)}>
                  <Play size={12} /> {Math.round(step.timestamp_sec)}s
                </button>
              )}
            </div>

            {editing ? (
              <textarea
                rows={2}
                value={step.instruction}
                onChange={(e) => {
                  const next = [...recipe.steps];
                  next[idx] = { ...step, instruction: e.target.value };
                  setRecipe({ ...recipe, steps: next });
                }}
              />
            ) : (
              <p style={{ margin: "0.25rem 0" }}>{step.instruction}</p>
            )}

            {step.visual_cue && (
              <p className="visual-cue">
                <strong>Perfect Moment (When to Stop):</strong> {step.visual_cue}
              </p>
            )}
            {step.dadi_tip && <p className="muted small-note" style={{ margin: "0.2rem 0" }}>💡 “{step.dadi_tip}”</p>}
            {step.uncertainty_note && <p className="warn-text" style={{ margin: "0.2rem 0" }}>⚠ {step.uncertainty_note}</p>}

            {step.evidence_frame_keys.length > 0 && (
              <div className="evidence-thumbs">
                {step.evidence_frame_keys.map((k) =>
                  frameUrls[k] ? (
                    <img key={k} src={frameUrls[k]} alt={`Evidence ${k}`} className="evidence-img" />
                  ) : (
                    <span key={k} className="pill pill-subtle">
                      <Film size={11} /> {k.split("/").pop()}
                    </span>
                  )
                )}
              </div>
            )}
          </li>
        ))}
      </ol>

      {recipe.dadi_quotes_and_tips.length > 0 && (
        <div>
          <h3 className="section-title">Dadi’s Tips:</h3>
          {recipe.dadi_quotes_and_tips.map((tip, i) => (
            <blockquote key={i} className="dadi-quote">
              “{tip}”
            </blockquote>
          ))}
        </div>
      )}

      <p className="muted small-note" style={{ marginTop: "0.6rem" }}>
        {recipe.limitations_note}
      </p>

      {videoModalUrl && (
        <div className="modal-backdrop" onClick={() => setVideoModalUrl(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="panel-header">
              <strong>Original Recording (near {Math.round(seekTarget)}s)</strong>
              <button className="btn-ghost" onClick={() => setVideoModalUrl(null)}>
                Close
              </button>
            </div>
            <video
              ref={videoModalRef}
              src={videoModalUrl}
              controls
              autoPlay
              onLoadedMetadata={() => {
                if (videoModalRef.current) {
                  videoModalRef.current.currentTime = seekTarget;
                }
              }}
              className="review-video"
            />
          </div>
        </div>
      )}
    </div>
  );
};
