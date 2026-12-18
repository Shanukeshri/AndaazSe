import { useCallback, useEffect, useRef, useState } from "react";
import { Check, LogOut } from "lucide-react";
import type { CookbookEntry, PreRecordingContext, RecordedClip, RecipeDocument } from "./types";
import { listCookbookEntries, upsertCookbookEntry } from "./lib/cookbookStore";
import { listPendingClips, requestPersistentStorage, savePendingClip } from "./lib/indexedDb";
import { getDemoFallbackRecipe, getRecipe, saveFinalRecipe } from "./lib/api";
import { SignInScreen } from "./components/SignInScreen";
import { HomeCookbook } from "./components/HomeCookbook";
import { PreRecordingSetup } from "./components/PreRecordingSetup";
import { CameraRecorder } from "./components/CameraRecorder";
import { RecordingReview } from "./components/RecordingReview";
import { ProcessingStatus } from "./components/ProcessingStatus";
import { ClarificationFlow } from "./components/ClarificationFlow";
import { RecipeViewerEditor } from "./components/RecipeViewerEditor";

type ParchmentView =
  | { name: "recipe"; recipe: RecipeDocument }
  | { name: "cookbook" }
  | { name: "setup"; mode: "record" | "upload"; file?: File }
  | { name: "review"; clip: RecordedClip }
  | { name: "processing"; sessionId: string; recipeId: string }
  | { name: "clarify"; recipe: RecipeDocument };

function inferExtension(file: File): "mp4" | "webm" | "mov" | "m4v" | "mkv" {
  const ext = file.name.split(".").pop()?.toLowerCase();
  if (ext === "mp4" || ext === "webm" || ext === "mov" || ext === "m4v" || ext === "mkv") {
    return ext;
  }
  if (file.type.includes("webm")) return "webm";
  if (file.type.includes("quicktime")) return "mov";
  return "mp4";
}

export function App() {
  const [signedIn, setSignedIn] = useState(false);
  const [activeCamera, setActiveCamera] = useState<{
    context: PreRecordingContext;
    consentAccepted: boolean;
  } | null>(null);
  const [view, setView] = useState<ParchmentView | null>(null);
  const [entries, setEntries] = useState<CookbookEntry[]>(() => listCookbookEntries());
  const [pendingClips, setPendingClips] = useState<RecordedClip[]>([]);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [copiedNotice, setCopiedNotice] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement | null>(null);

  const refreshLocalState = useCallback(async () => {
    setEntries(listCookbookEntries());
    try {
      setPendingClips(await listPendingClips());
    } catch {
      setPendingClips([]);
    }
  }, []);

  useEffect(() => {
    requestPersistentStorage();
    refreshLocalState();
  }, [refreshLocalState]);

  const handleSignedIn = async (demoRecipe: RecipeDocument | null) => {
    setSignedIn(true);
    if (demoRecipe) {
      upsertCookbookEntry(demoRecipe);
      await refreshLocalState();
      setView({ name: "recipe", recipe: demoRecipe });
      return;
    }
    try {
      const fallback = await getDemoFallbackRecipe();
      upsertCookbookEntry(fallback);
      await refreshLocalState();
      setView({ name: "recipe", recipe: fallback });
    } catch {
      setView({ name: "cookbook" });
    }
  };

  const handleRecorded = async (clip: RecordedClip) => {
    setActiveCamera(null);
    await savePendingClip(clip).catch(() => {});
    await refreshLocalState();
    setView({ name: "review", clip });
  };

  const handleUploadFileSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setView({ name: "setup", mode: "upload", file });
  };

  const handleSetupContinue = async (context: PreRecordingContext, consentAccepted: boolean) => {
    if (view?.name === "setup" && view.mode === "upload" && view.file) {
      const file = view.file;
      const clip: RecordedClip = {
        id: crypto.randomUUID(),
        blob: file,
        mimeType: file.type || "video/mp4",
        extension: inferExtension(file),
        durationSec: 0,
        context,
        consentAccepted,
        createdAtIso: new Date().toISOString(),
      };
      await savePendingClip(clip).catch(() => {});
      await refreshLocalState();
      setView({ name: "review", clip });
    } else {
      setActiveCamera({ context, consentAccepted });
    }
  };

  const handleOpenRecipe = async (recipeId: string) => {
    setErrorBanner(null);
    try {
      const recipe = await getRecipe(recipeId);
      setView({ name: "recipe", recipe });
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not load recipe");
    }
  };

  const handleOpenDemoFallback = async () => {
    setErrorBanner(null);
    try {
      const demo = await getDemoFallbackRecipe();
      upsertCookbookEntry(demo);
      await refreshLocalState();
      setView({ name: "recipe", recipe: demo });
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not load sample recipe");
    }
  };

  const handleProcessingReady = useCallback(
    async (recipeId: string) => {
      try {
        const recipe = await getRecipe(recipeId);
        upsertCookbookEntry(recipe);
        await refreshLocalState();
        if (recipe.clarifications && recipe.clarifications.length > 0) {
          setView({ name: "clarify", recipe });
        } else {
          setView({ name: "recipe", recipe });
        }
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : "Failed to load generated recipe");
      }
    },
    [refreshLocalState]
  );

  const handleClarificationComplete = async (updated: RecipeDocument) => {
    try {
      const saved = await saveFinalRecipe(updated);
      upsertCookbookEntry(saved);
      await refreshLocalState();
      setView({ name: "recipe", recipe: saved });
    } catch {
      setView({ name: "recipe", recipe: updated });
    }
  };

  const handleCopyCurrentRecipe = async () => {
    const currentRecipe = view?.name === "recipe" ? view.recipe : null;
    if (!currentRecipe) {
      setErrorBanner("Open a recipe first to copy it.");
      return;
    }
    const text = [
      `${currentRecipe.dish_name}${currentRecipe.cook_name ? ` (by ${currentRecipe.cook_name})` : ""}`,
      "",
      "Ingredients:",
      ...currentRecipe.ingredients.map((i) => `- ${i.name}: ${i.amount}${i.unit ? ` ${i.unit}` : ""}`),
      "",
      "Instructions:",
      ...currentRecipe.steps.map(
        (s) =>
          `${s.step_number}. ${s.instruction}${s.visual_cue ? ` [Perfect Moment: ${s.visual_cue}]` : ""}`
      ),
    ].join("\n");

    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text).catch(() => {});
      setCopiedNotice(true);
      setTimeout(() => setCopiedNotice(false), 2500);
    }
  };

  if (!signedIn) {
    return <SignInScreen onSignedIn={handleSignedIn} />;
  }

  return (
    <div className="village-stage">
      <div className="village-backdrop" />

      <div className="floating-foods" aria-hidden="true">
        <img src="/assets/food-samosa.png" alt="" className="float-item f-samosa" />
        <img src="/assets/food-jalebi.png" alt="" className="float-item f-jalebi" />
        <img src="/assets/food-chai.png" alt="" className="float-item f-chai" />
        <img src="/assets/food-roti.png" alt="" className="float-item f-roti" />
        <img src="/assets/food-jamun.png" alt="" className="float-item f-jamun" />
        <img src="/assets/food-halwa.png" alt="" className="float-item f-halwa" />
      </div>

      <header className="main-header">
        <img src="/assets/logo-andaaz-se.png" alt="Andaaz Se" className="main-logo" />
        <div className="header-utility">
          <button className="pill-btn" onClick={() => setSignedIn(false)} title="Switch Access Code">
            <LogOut size={14} /> Lock
          </button>
        </div>
      </header>

      <input
        ref={uploadInputRef}
        type="file"
        accept="video/mp4,video/webm,video/quicktime,video/x-m4v,video/x-matroska,video/*"
        style={{ display: "none" }}
        onChange={handleUploadFileSelected}
      />

      <main className="scene-grid">
        <section className="handi-column" aria-label="Record or Upload Cooking Video">
          <div className="handi-buttons-row">
            <button
              className="sprite-btn handi-sprite-btn"
              onClick={() => setView({ name: "setup", mode: "record" })}
              title="Record a family recipe"
            >
              <img src="/assets/btn-record.png" alt="Record" />
            </button>
            <button
              className="sprite-btn handi-sprite-btn"
              onClick={() => uploadInputRef.current?.click()}
              title="Upload a cooking video"
            >
              <img src="/assets/btn-upload.png" alt="Upload" />
            </button>
          </div>
        </section>

        <section className="parchment-column">
          <div className="ornate-parchment main-parchment">
            <div className="parchment-scroll">
              {errorBanner && (
                <div className="error-box" onClick={() => setErrorBanner(null)}>
                  {errorBanner} (tap to dismiss)
                </div>
              )}

              {copiedNotice && (
                <div className="notice-box">
                  <Check size={15} /> Recipe copied to clipboard!
                </div>
              )}

              {view?.name === "recipe" && (
                <RecipeViewerEditor
                  initialRecipe={view.recipe}
                  onRecipeUpdated={(updated) => setView({ name: "recipe", recipe: updated })}
                />
              )}

              {view?.name === "cookbook" && (
                <HomeCookbook
                  entries={entries}
                  pendingClips={pendingClips}
                  onBack={() => handleOpenDemoFallback()}
                  onOpenRecipe={handleOpenRecipe}
                  onResumePendingClip={(clip) => setView({ name: "review", clip })}
                  onOpenDemoFallback={handleOpenDemoFallback}
                />
              )}

              {view?.name === "setup" && (
                <PreRecordingSetup
                  mode={view.mode}
                  selectedFileName={view.file?.name}
                  onBack={() => handleOpenDemoFallback()}
                  onContinue={handleSetupContinue}
                />
              )}

              {view?.name === "review" && (
                <RecordingReview
                  clip={view.clip}
                  onRetake={() =>
                    setView({
                      name: "setup",
                      mode: "record",
                    })
                  }
                  onUploadComplete={(sessionId, recipeId) =>
                    setView({ name: "processing", sessionId, recipeId })
                  }
                />
              )}

              {view?.name === "processing" && (
                <ProcessingStatus
                  sessionId={view.sessionId}
                  recipeId={view.recipeId}
                  onReady={handleProcessingReady}
                  onUseDemoFallback={handleOpenDemoFallback}
                  onBackHome={() => {
                    refreshLocalState();
                    setView({ name: "cookbook" });
                  }}
                />
              )}

              {view?.name === "clarify" && (
                <ClarificationFlow
                  recipe={view.recipe}
                  onComplete={handleClarificationComplete}
                  onSkip={() => setView({ name: "recipe", recipe: view.recipe })}
                />
              )}
            </div>

            <footer className="parchment-footer">
              <button
                className="sprite-btn footer-sprite-btn"
                onClick={() => {
                  refreshLocalState();
                  setView({ name: "cookbook" });
                }}
                title="Previous Recipes"
              >
                <img src="/assets/btn-prev-recipes.png" alt="Previous Recipes" />
              </button>
              <button
                className="sprite-btn footer-sprite-btn"
                onClick={handleCopyCurrentRecipe}
                title="Copy Recipe"
              >
                <img src="/assets/btn-copy-recipe.png" alt="Copy Recipe" />
              </button>
            </footer>
          </div>
        </section>
      </main>

      {activeCamera && (
        <CameraRecorder
          context={activeCamera.context}
          consentAccepted={activeCamera.consentAccepted}
          onCancel={() => setActiveCamera(null)}
          onRecorded={handleRecorded}
        />
      )}
    </div>
  );
}

export default App;
