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
        onSignedIn(null);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="viewport-center">
      <div className="stage-16-9">
        <img src="/assets/bg-signin.webp" alt="" className="stage-bg" />

        <form className="signin-parchment" onSubmit={handleSubmit}>
          <img src="/assets/logo-andaaz-se.png" alt="Andaaz Se" className="signin-logo" />
          <p className="signin-subtitle">Sign in to unlock cozy winter recipes! ❄️ 🍲</p>

          <label className="signin-field">
            <span>Cook or Family Name (optional)</span>
            <div className="input-with-icon">
              <User size={16} />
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
              <Lock size={16} />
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
                {showCode ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>

          {error && <div className="error-box">{error}</div>}

          <button
            type="submit"
            className="sprite-btn signin-sprite-btn"
            disabled={loading || !accessCode.trim()}
          >
            <img src="/assets/btn-sign-in.png" alt={loading ? "Signing in..." : "Sign In"} />
          </button>
        </form>
      </div>
    </div>
  );
};
