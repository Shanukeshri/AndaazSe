import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Edit3,
  Film,
  Play,
  Save,
  Share2,
} from "lucide-react";
import type { RecipeDocument, ValueSource } from "../types";
import { getPresignedMediaUrl, saveFinalRecipe } from "../lib/api";
import { upsertCookbookEntry } from "../lib/cookbookStore";

interface Props {
  initialRecipe: RecipeDocument;
  onBackHome: () => void;
}

const SOURCE_LABELS: Record<ValueSource, string> = {
  explicitly_spoken: "Spoken",
  user_entered: "User-entered",
  measured: "Measured",
  visually_estimated: "Visually estimated",
  inferred: "Inferred",
  unknown: "Uncertain",
};

export const RecipeViewerEditor: React.FC<Props> = ({ initialRecipe, onBackHome }) => {
  const [recipe, setRecipe] = useState<RecipeDocument>(initialRecipe);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [frameUrls, setFrameUrls] = useState<Record<string, string>>({});
  const [videoModalUrl, setVideoModalUrl] = useState<string | null>(null);
  const [seekTarget, setSeekTarget] = useState<number>(0);
  const videoModalRef = useRef<HTMLVideoElement | null>(null);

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
        setSavedNotice("Saved locally (Demo Fallback is read-only on S3).");
      } else {
        const saved = await saveFinalRecipe(recipe);
        setRecipe(saved);
        upsertCookbookEntry(saved);
        setSavedNotice("Saved to recipe.final.json (original AI output preserved in recipe.ai.json).");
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

  const handleShareText = async () => {
    const text = [
      `${recipe.dish_name}${recipe.cook_name ? ` (by ${recipe.cook_name})` : ""}`,
      "",
      "Ingredients:",
      ...recipe.ingredients.map((i) => `- ${i.name}: ${i.amount}${i.unit ? ` ${i.unit}` : ""}`),
      "",
      "Steps:",
      ...recipe.steps.map(
        (s) => `${s.step_number}. ${s.instruction}${s.visual_cue ? ` [Cue: ${s.visual_cue}]` : ""}`
      ),
    ].join("\n");

    if (navigator.share) {
      await navigator.share({ title: recipe.dish_name, text }).catch(() => {});
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      setSavedNotice("Recipe text copied to clipboard!");
    }
  };

  return (
    <div className="page-container">
      <div className="top-nav-row">
        <button className="btn-ghost" onClick={onBackHome}>
          <ArrowLeft size={16} /> Cookbook
        </button>
        <div className="action-row">
          <button className="btn-secondary" onClick={handleShareText}>
            <Share2 size={16} /> Export Text
          </button>
          {editing ? (
            <button className="btn-primary" onClick={handleSave} disabled={saving}>
              <Save size={16} /> {saving ? "Saving…" : "Save Final Recipe"}
            </button>
          ) : (
            <button className="btn-primary" onClick={() => setEditing(true)}>
              <Edit3 size={16} /> Edit Recipe
            </button>
          )}
        </div>
      </div>

      {recipe.is_demo_fallback && (
        <div className="demo-banner">
          <AlertTriangle size={18} />
          <span>
            <strong>SAVED DEMO FALLBACK:</strong> This pre-saved sample is shown because live processing was
            unavailable. It is not a live AI result.
          </span>
        </div>
      )}

      {savedNotice && (
        <div className="notice-box">
          <Check size={16} /> {savedNotice}
        </div>
      )}

      <div className="panel">
        {editing ? (
          <div className="field-row">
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
            <div className="badge-row">
              <span className="pill pill-warm">Version: {recipe.version.toUpperCase()}</span>
              {recipe.cook_name && <span className="pill pill-subtle">Cook: {recipe.cook_name}</span>}
              {recipe.servings && <span className="pill pill-subtle">Servings: {recipe.servings}</span>}
            </div>
            <h1>{recipe.dish_name}</h1>
          </>
        )}

        {recipe.primary_ingredient_note && (
          <p className="muted">Starting context: {recipe.primary_ingredient_note}</p>
        )}

        {recipe.cooking_state_progression.length > 0 && (
          <div className="progression-strip">
            {recipe.cooking_state_progression.map((stage, i) => (
              <span key={i} className="progression-chip">
                {i > 0 ? "→ " : ""}
                {stage}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="two-col-grid">
        <section className="panel">
          <h2>Ingredients & Honest Sources</h2>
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
                      <strong>{ing.name}</strong>
                      <span>
                        {ing.amount} {ing.unit || ""}
                      </span>
                    </div>
                    <div className="ing-meta">
                      <span className={`pill source-${ing.source}`}>{SOURCE_LABELS[ing.source]}</span>
                      {ing.original_phrase && <span className="muted">“{ing.original_phrase}”</span>}
                      {ing.uncertainty_note && <span className="warn-text">{ing.uncertainty_note}</span>}
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>

          {recipe.dadi_quotes_and_tips.length > 0 && (
            <div className="tips-block">
              <h3>Dadi’s Tips & Phrases</h3>
              {recipe.dadi_quotes_and_tips.map((tip, i) => (
                <blockquote key={i} className="dadi-quote">
                  “{tip}”
                </blockquote>
              ))}
            </div>
          )}
        </section>

        <section className="panel">
          <h2>Step-by-Step With Visual Cues</h2>
          <ol className="steps-list">
            {recipe.steps.map((step, idx) => (
              <li key={step.step_number} className="step-card">
                <div className="step-header">
                  <span className="step-num">Step {step.step_number}</span>
                  {step.timestamp_sec !== undefined && recipe.recording_object_key && (
                    <button
                      className="btn-link"
                      onClick={() => openVideoAt(step.timestamp_sec || 0)}
                    >
                      <Play size={14} /> Jump to {Math.round(step.timestamp_sec)}s
                    </button>
                  )}
                </div>

                {editing ? (
                  <textarea
                    rows={3}
                    value={step.instruction}
                    onChange={(e) => {
                      const next = [...recipe.steps];
                      next[idx] = { ...step, instruction: e.target.value };
                      setRecipe({ ...recipe, steps: next });
                    }}
                  />
                ) : (
                  <p className="step-instruction">{step.instruction}</p>
                )}

                {step.visual_cue && (
                  <p className="visual-cue">
                    <strong>Perfect Moment (When to Stop):</strong> {step.visual_cue}
                  </p>
                )}
                {step.dadi_tip && <p className="dadi-tip-inline">💡 “{step.dadi_tip}”</p>}
                {step.uncertainty_note && <p className="warn-text">⚠ {step.uncertainty_note}</p>}

                {step.evidence_frame_keys.length > 0 && (
                  <div className="evidence-thumbs">
                    {step.evidence_frame_keys.map((k) =>
                      frameUrls[k] ? (
                        <img key={k} src={frameUrls[k]} alt={`Evidence ${k}`} className="evidence-img" />
                      ) : (
                        <span key={k} className="thumb-chip">
                          <Film size={12} /> {k.split("/").pop()}
                        </span>
                      )
                    )}
                  </div>
                )}
              </li>
            ))}
          </ol>
          <p className="muted small-note">{recipe.limitations_note}</p>
        </section>
      </div>

      {videoModalUrl && (
        <div className="modal-backdrop" onClick={() => setVideoModalUrl(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="panel-header">
              <h3>Original Recording (near {Math.round(seekTarget)}s)</h3>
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
