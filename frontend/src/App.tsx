import { useCallback, useEffect, useState } from "react";
import type { CookbookEntry, PreRecordingContext, RecordedClip, RecipeDocument } from "./types";
import { listCookbookEntries, upsertCookbookEntry } from "./lib/cookbookStore";
import { listPendingClips, requestPersistentStorage, savePendingClip } from "./lib/indexedDb";
import { getDemoFallbackRecipe, getRecipe, saveFinalRecipe } from "./lib/api";
import { HomeCookbook } from "./components/HomeCookbook";
import { PreRecordingSetup } from "./components/PreRecordingSetup";
import { CameraRecorder } from "./components/CameraRecorder";
import { RecordingReview } from "./components/RecordingReview";
import { ProcessingStatus } from "./components/ProcessingStatus";
import { ClarificationFlow } from "./components/ClarificationFlow";
import { RecipeViewerEditor } from "./components/RecipeViewerEditor";

type Screen =
  | { name: "home" }
  | { name: "setup" }
  | { name: "camera"; context: PreRecordingContext; consentAccepted: boolean }
  | { name: "review"; clip: RecordedClip }
  | { name: "processing"; sessionId: string; recipeId: string }
  | { name: "clarify"; recipe: RecipeDocument }
  | { name: "recipe"; recipe: RecipeDocument };

export function App() {
  const [screen, setScreen] = useState<Screen>({ name: "home" });
  const [entries, setEntries] = useState<CookbookEntry[]>(() => listCookbookEntries());
  const [pendingClips, setPendingClips] = useState<RecordedClip[]>([]);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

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

  const handleRecorded = async (clip: RecordedClip) => {
    await savePendingClip(clip).catch(() => {});
    await refreshLocalState();
    setScreen({ name: "review", clip });
  };

  const handleOpenRecipe = async (recipeId: string) => {
    setErrorBanner(null);
    try {
      const recipe = await getRecipe(recipeId);
      setScreen({ name: "recipe", recipe });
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
      setScreen({ name: "recipe", recipe: demo });
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not load demo fallback");
    }
  };

  const handleProcessingReady = useCallback(async (recipeId: string) => {
    try {
      const recipe = await getRecipe(recipeId);
      upsertCookbookEntry(recipe);
      await refreshLocalState();
      if (recipe.clarifications && recipe.clarifications.length > 0) {
        setScreen({ name: "clarify", recipe });
      } else {
        setScreen({ name: "recipe", recipe });
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to load generated recipe");
    }
  }, [refreshLocalState]);

  const handleClarificationComplete = async (updated: RecipeDocument) => {
    try {
      const saved = await saveFinalRecipe(updated);
      upsertCookbookEntry(saved);
      await refreshLocalState();
      setScreen({ name: "recipe", recipe: saved });
    } catch {
      setScreen({ name: "recipe", recipe: updated });
    }
  };

  return (
    <div className="app-shell">
      {errorBanner && (
        <div className="error-banner" onClick={() => setErrorBanner(null)}>
          {errorBanner} (tap to dismiss)
        </div>
      )}

      {screen.name === "home" && (
        <HomeCookbook
          entries={entries}
          pendingClips={pendingClips}
          onStartNew={() => setScreen({ name: "setup" })}
          onOpenRecipe={handleOpenRecipe}
          onResumePendingClip={(clip) => setScreen({ name: "review", clip })}
          onOpenDemoFallback={handleOpenDemoFallback}
        />
      )}

      {screen.name === "setup" && (
        <PreRecordingSetup
          onBack={() => setScreen({ name: "home" })}
          onContinue={(context, consentAccepted) =>
            setScreen({ name: "camera", context, consentAccepted })
          }
        />
      )}

      {screen.name === "camera" && (
        <CameraRecorder
          context={screen.context}
          consentAccepted={screen.consentAccepted}
          onCancel={() => setScreen({ name: "setup" })}
          onRecorded={handleRecorded}
        />
      )}

      {screen.name === "review" && (
        <RecordingReview
          clip={screen.clip}
          onRetake={() =>
            setScreen({
              name: "camera",
              context: screen.clip.context,
              consentAccepted: screen.clip.consentAccepted,
            })
          }
          onUploadComplete={(sessionId, recipeId) =>
            setScreen({ name: "processing", sessionId, recipeId })
          }
        />
      )}

      {screen.name === "processing" && (
        <ProcessingStatus
          sessionId={screen.sessionId}
          recipeId={screen.recipeId}
          onReady={handleProcessingReady}
          onUseDemoFallback={handleOpenDemoFallback}
          onBackHome={() => {
            refreshLocalState();
            setScreen({ name: "home" });
          }}
        />
      )}

      {screen.name === "clarify" && (
        <ClarificationFlow
          recipe={screen.recipe}
          onComplete={handleClarificationComplete}
          onSkip={() => setScreen({ name: "recipe", recipe: screen.recipe })}
        />
      )}

      {screen.name === "recipe" && (
        <RecipeViewerEditor
          initialRecipe={screen.recipe}
          onBackHome={() => {
            refreshLocalState();
            setScreen({ name: "home" });
          }}
        />
      )}
    </div>
  );
}

export default App;
