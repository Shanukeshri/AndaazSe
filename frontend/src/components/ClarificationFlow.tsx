import React, { useState } from "react";
import { ArrowRight, HelpCircle } from "lucide-react";
import type { ClarificationQuestion, RecipeDocument } from "../types";

interface Props {
  recipe: RecipeDocument;
  onComplete: (updated: RecipeDocument) => void;
  onSkip: () => void;
}

export const ClarificationFlow: React.FC<Props> = ({ recipe, onComplete, onSkip }) => {
  const questions = recipe.clarifications || [];
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState<ClarificationQuestion[]>(questions);
  const [customVal, setCustomVal] = useState("");
  const [note, setNote] = useState("");

  if (questions.length === 0) {
    onSkip();
    return null;
  }

  const current = answers[index];

  const advance = (resolvedValue: string | undefined, keptOriginal: boolean) => {
    const nextAnswers = answers.map((q, i) =>
      i === index
        ? {
            ...q,
            resolved_value: resolvedValue,
            kept_original_phrase: keptOriginal,
            resolution_note: note.trim() || undefined,
          }
        : q
    );
    setAnswers(nextAnswers);
    setCustomVal("");
    setNote("");

    if (index + 1 < questions.length) {
      setIndex(index + 1);
    } else {
      // Apply clarifications to ingredients without erasing original_phrase
      const updatedIngredients = recipe.ingredients.map((ing) => {
        const match = nextAnswers.find(
          (q) => q.ingredient_or_step.toLowerCase() === ing.name.toLowerCase()
        );
        if (!match) return ing;
        if (match.kept_original_phrase) {
          return {
            ...ing,
            amount: ing.original_phrase || ing.amount,
            uncertainty_note: match.resolution_note || ing.uncertainty_note,
          };
        }
        if (match.resolved_value) {
          return {
            ...ing,
            amount: match.resolved_value,
            source: "user_entered" as const,
            uncertainty_note: match.resolution_note || "Clarified by user after recording.",
          };
        }
        return ing;
      });

      onComplete({
        ...recipe,
        ingredients: updatedIngredients,
        clarifications: nextAnswers,
      });
    }
  };

  return (
    <div className="page-container narrow">
      <div className="panel">
        <div className="panel-header">
          <span className="pill pill-warm">
            <HelpCircle size={14} /> Question {index + 1} of {questions.length}
          </span>
          <button className="btn-ghost" onClick={onSkip}>
            Skip to Recipe
          </button>
        </div>

        <h2>{current.ingredient_or_step}</h2>
        <p className="clarify-prompt">{current.prompt}</p>
        {current.original_phrase && (
          <blockquote className="dadi-quote">“{current.original_phrase}”</blockquote>
        )}

        <div className="option-chips">
          {current.allow_keep_original && (
            <button
              className="btn-secondary"
              onClick={() => advance(current.original_phrase || "andaaze se", true)}
            >
              Keep original phrase ({current.original_phrase || "andaaze se"})
            </button>
          )}
          {current.suggested_options
            .filter((opt) => !opt.toLowerCase().startsWith("keep"))
            .map((opt) => (
              <button key={opt} className="btn-secondary" onClick={() => advance(opt, false)}>
                {opt}
              </button>
            ))}
        </div>

        <div className="form-stack" style={{ marginTop: "1rem" }}>
          <label className="field">
            <span>Or enter an approximate amount</span>
            <input
              value={customVal}
              onChange={(e) => setCustomVal(e.target.value)}
              placeholder="e.g. 2 tbsp"
            />
          </label>
          <label className="field">
            <span>Optional note</span>
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. Add more if carrots are dry"
            />
          </label>
          <button
            className="btn-primary"
            disabled={!customVal.trim()}
            onClick={() => advance(customVal.trim(), false)}
          >
            Save & Next <ArrowRight size={16} />
          </button>
        </div>
      </div>
    </div>
  );
};
