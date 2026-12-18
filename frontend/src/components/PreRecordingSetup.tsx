import React, { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, ShieldCheck } from "lucide-react";
import type { PreRecordingContext, QuantitySource } from "../types";
import { warmBackendHealth } from "../lib/api";

interface Props {
  onBack: () => void;
  onContinue: (ctx: PreRecordingContext, consentAccepted: boolean) => void;
}

export const PreRecordingSetup: React.FC<Props> = ({ onBack, onContinue }) => {
  const [dishName, setDishName] = useState("");
  const [cookName, setCookName] = useState("");
  const [servings, setServings] = useState("");
  const [primaryIngredient, setPrimaryIngredient] = useState("");
  const [primaryQuantity, setPrimaryQuantity] = useState("");
  const [quantitySource, setQuantitySource] = useState<QuantitySource>("unknown");
  const [note, setNote] = useState("");
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [backendAwake, setBackendAwake] = useState<boolean | null>(null);

  useEffect(() => {
    warmBackendHealth().then(setBackendAwake);
  }, []);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!dishName.trim() || !consentAccepted) return;
    onContinue(
      {
        dish_name: dishName.trim(),
        cook_name: cookName.trim() || undefined,
        servings: servings ? Number(servings) : undefined,
        primary_ingredient: primaryIngredient.trim() || undefined,
        primary_quantity: primaryQuantity.trim() || undefined,
        quantity_source: quantitySource,
        note: note.trim() || undefined,
      },
      true
    );
  };

  return (
    <div className="page-container narrow">
      <button className="btn-ghost" onClick={onBack}>
        <ArrowLeft size={16} /> Back to Cookbook
      </button>

      <div className="panel">
        <div className="panel-header">
          <h2>Before You Record</h2>
          <span className={`pill ${backendAwake ? "pill-ok" : "pill-subtle"}`}>
            {backendAwake === null ? "Waking server..." : backendAwake ? "Server ready" : "Server warming up"}
          </span>
        </div>
        <p className="muted">
          Add just enough context so the recipe stays grounded—no need to make Dadi fill out a long form.
        </p>

        <form onSubmit={handleSubmit} className="form-stack">
          <label className="field">
            <span>Dish Name *</span>
            <input
              required
              value={dishName}
              onChange={(e) => setDishName(e.target.value)}
              placeholder="e.g. Gajar ka Halwa"
            />
          </label>

          <div className="field-row">
            <label className="field">
              <span>Cook’s Name / Relationship</span>
              <input
                value={cookName}
                onChange={(e) => setCookName(e.target.value)}
                placeholder="e.g. Dadi"
              />
            </label>
            <label className="field">
              <span>Approx. Servings</span>
              <input
                type="number"
                min={1}
                max={50}
                value={servings}
                onChange={(e) => setServings(e.target.value)}
                placeholder="e.g. 4"
              />
            </label>
          </div>

          <div className="field-row">
            <label className="field">
              <span>Main Ingredient (optional)</span>
              <input
                value={primaryIngredient}
                onChange={(e) => setPrimaryIngredient(e.target.value)}
                placeholder="e.g. Grated carrots"
              />
            </label>
            <label className="field">
              <span>Starting Quantity (optional)</span>
              <input
                value={primaryQuantity}
                onChange={(e) => setPrimaryQuantity(e.target.value)}
                placeholder="e.g. 500 g"
              />
            </label>
          </div>

          <label className="field">
            <span>How was that quantity determined?</span>
            <select value={quantitySource} onChange={(e) => setQuantitySource(e.target.value as QuantitySource)}>
              <option value="unknown">Unknown / not measured</option>
              <option value="weighed">Weighed on a scale</option>
              <option value="cup_spoon">Measured with cup / spoon</option>
              <option value="estimated">Estimated by eye</option>
            </select>
          </label>

          <label className="field">
            <span>Short Note (optional)</span>
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. Winter red carrots, slow-cooked"
            />
          </label>

          <div className="consent-box">
            <ShieldCheck size={20} className="consent-icon" />
            <label className="consent-label">
              <input
                type="checkbox"
                checked={consentAccepted}
                onChange={(e) => setConsentAccepted(e.target.checked)}
                required
              />
              <span>
                <strong>Recording & AI Processing Consent (Required):</strong> The cook agrees to be recorded
                and for the video/audio to be processed by external AI services (Google Gemini API). Under
                free-tier API terms, submitted content may be used by the provider to improve its products. Do
                not record private or sensitive content unless everyone agrees.
              </span>
            </label>
          </div>

          <button type="submit" className="btn-primary btn-lg" disabled={!dishName.trim() || !consentAccepted}>
            Open Camera
            <ArrowRight size={18} />
          </button>
        </form>
      </div>
    </div>
  );
};
