import React, { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, ShieldCheck, Upload } from "lucide-react";
import type { PreRecordingContext, QuantitySource } from "../types";
import { warmBackendHealth } from "../lib/api";

interface Props {
  mode: "record" | "upload";
  selectedFileName?: string;
  onBack: () => void;
  onContinue: (ctx: PreRecordingContext, consentAccepted: boolean) => void;
}

export const PreRecordingSetup: React.FC<Props> = ({ mode, selectedFileName, onBack, onContinue }) => {
  const [dishName, setDishName] = useState("");
  const [cookName, setCookName] = useState(() => localStorage.getItem("andaaz_se_cook_profile") || "");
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
    <div className="form-stack">
      <div className="panel-header">
        <button className="btn-ghost" type="button" onClick={onBack}>
          <ArrowLeft size={15} /> Back
        </button>
        <span className={`pill ${backendAwake ? "pill-ok" : "pill-subtle"}`}>
          {backendAwake === null ? "Waking server..." : backendAwake ? "Server ready" : "Server warming up"}
        </span>
      </div>

      <h2 className="recipe-heading">
        {mode === "upload" ? "Upload a Cooking Video" : "Before You Record"}
      </h2>
      {selectedFileName && (
        <p className="recipe-subheading">
          Selected file: <strong>{selectedFileName}</strong>
        </p>
      )}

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
            <span>Cook’s Name</span>
            <input
              value={cookName}
              onChange={(e) => setCookName(e.target.value)}
              placeholder="e.g. Dadi"
            />
          </label>
          <label className="field">
            <span>Servings (optional)</span>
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
            <span>Quantity (optional)</span>
            <input
              value={primaryQuantity}
              onChange={(e) => setPrimaryQuantity(e.target.value)}
              placeholder="e.g. 500 g"
            />
          </label>
        </div>

        <label className="field">
          <span>Quantity Source</span>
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
          <ShieldCheck size={18} style={{ flexShrink: 0, color: "#8c2f14" }} />
          <label className="consent-label">
            <input
              type="checkbox"
              checked={consentAccepted}
              onChange={(e) => setConsentAccepted(e.target.checked)}
              required
            />
            <span>
              <strong>Consent (Required):</strong> The cook agrees to recording and AI processing via Google
              Gemini API (free-tier content may be used by the provider to improve products).
            </span>
          </label>
        </div>

        <button type="submit" className="btn-primary" disabled={!dishName.trim() || !consentAccepted}>
          {mode === "upload" ? <Upload size={16} /> : <ArrowRight size={16} />}
          {mode === "upload" ? "Review & Upload Video" : "Open Camera"}
        </button>
      </form>
    </div>
  );
};
