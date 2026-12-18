import React, { useState } from "react";
import { Eye, EyeOff, Lock, User } from "lucide-react";
import { getDemoAccessCode, setDemoAccessCode } from "../lib/cookbookStore";
import { getDemoFallbackRecipe } from "../lib/api";
import type { RecipeDocument } from "../types";

interface Props {
  onSignedIn: (demoRecipe: RecipeDocument | null) => void;
}

export const SignInScreen: React.FC<Props> = ({ onSignedIn }) => {
  const [username, setUsername] = useState("");
  const [accessCode, setAccessCode] = useState(() => getDemoAccessCode());
  const [showCode, setShowCode] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    setDemoAccessCode(accessCode);
    if (username.trim()) {
      localStorage.setItem("andaaz_se_cook_profile", username.trim());
    }
    try {
      const demo = await getDemoFallbackRecipe();
      onSignedIn(demo);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not verify access code.";
      if (msg.includes("401")) {
        setError("Invalid Demo Access Code. Please check your code and try again.");
      } else {
        // Backend may still be waking up on Render Free; allow entering the app
        onSignedIn(null);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="village-stage signin-stage">
      <div className="village-backdrop" />

      <div className="floating-foods" aria-hidden="true">
        <img src="/assets/food-samosa.png" alt="" className="float-item f-samosa" />
        <img src="/assets/food-jalebi.png" alt="" className="float-item f-jalebi" />
        <img src="/assets/food-chai.png" alt="" className="float-item f-chai" />
        <img src="/assets/food-roti.png" alt="" className="float-item f-roti" />
        <img src="/assets/food-jamun.png" alt="" className="float-item f-jamun" />
        <img src="/assets/food-halwa.png" alt="" className="float-item f-halwa" />
      </div>

      <form className="ornate-parchment signin-card" onSubmit={handleSubmit}>
        <div className="signin-ornament-top" />
        <img src="/assets/logo-andaaz-se.png" alt="Andaaz Se" className="signin-logo" />
        <p className="signin-subtitle">Sign in to unlock cozy winter recipes! ❄️ 🍲</p>

        <label className="signin-field">
          <span>Cook or Family Name (optional)</span>
          <div className="input-with-icon">
            <User size={18} />
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g. Dadi or Shanu"
              autoComplete="username"
            />
          </div>
        </label>

        <label className="signin-field">
          <span>Demo Access Code</span>
          <div className="input-with-icon">
            <Lock size={18} />
            <input
              type={showCode ? "text" : "password"}
              value={accessCode}
              onChange={(e) => setAccessCode(e.target.value)}
              placeholder="Enter access code"
              autoComplete="current-password"
              required
            />
            <button
              type="button"
              className="eye-btn"
              onClick={() => setShowCode((s) => !s)}
              aria-label={showCode ? "Hide access code" : "Show access code"}
            >
              {showCode ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>
        </label>

        {error && <div className="error-box">{error}</div>}

        <button type="submit" className="sprite-btn signin-sprite-btn" disabled={loading || !accessCode.trim()}>
          <img src="/assets/btn-sign-in.png" alt={loading ? "Signing in..." : "Sign In"} />
        </button>
      </form>
    </div>
  );
};
