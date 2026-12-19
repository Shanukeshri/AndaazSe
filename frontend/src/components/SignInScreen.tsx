import React, { useState } from "react";
import { Eye, EyeOff, Lock, User } from "lucide-react";
import { setAuthToken } from "../lib/cookbookStore";
import { getDemoFallbackRecipe, loginUser, registerUser } from "../lib/api";
import type { RecipeDocument } from "../types";

interface Props {
  onSignedIn: (demoRecipe: RecipeDocument | null) => void;
}

export const SignInScreen: React.FC<Props> = ({ onSignedIn }) => {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const auth =
        mode === "register"
          ? await registerUser(username.trim(), password)
          : await loginUser(username.trim(), password);
      setAuthToken(auth.access_token, auth.username);
      localStorage.setItem("andaaz_se_cook_profile", auth.username);
      try {
        const demo = await getDemoFallbackRecipe();
        onSignedIn(demo);
      } catch {
        onSignedIn(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed. Please try again.");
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
          <p className="signin-subtitle">
            {mode === "login"
              ? "Sign in to unlock cozy winter recipes! ❄️ 🍲"
              : "Create your family cookbook account! ❄️ 🍲"}
          </p>

          <label className="signin-field">
            <span>Username</span>
            <div className="input-with-icon">
              <User size={16} />
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g. dadi_kitchen"
                autoComplete="username"
                minLength={3}
                maxLength={32}
                required
              />
            </div>
          </label>

          <label className="signin-field">
            <span>Password</span>
            <div className="input-with-icon">
              <Lock size={16} />
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password (min 6 chars)"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                minLength={6}
                required
              />
              <button
                type="button"
                className="eye-btn"
                onClick={() => setShowPassword((s) => !s)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>

          {error && <div className="error-box">{error}</div>}

          <button
            type="submit"
            className="sprite-btn signin-sprite-btn"
            disabled={loading || username.trim().length < 3 || password.length < 6}
          >
            <img
              src="/assets/btn-sign-in.png"
              alt={loading ? "Signing in..." : mode === "login" ? "Sign In" : "Create Account"}
            />
          </button>

          <button
            type="button"
            className="btn-link"
            style={{ margin: "0 auto" }}
            onClick={() => {
              setError(null);
              setMode((m) => (m === "login" ? "register" : "login"));
            }}
          >
            {mode === "login" ? "New here? Create an account" : "Already have an account? Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
};
