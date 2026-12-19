import { useCallback, useEffect, useRef, useState } from "react";
import { Check, LogOut } from "lucide-react";

const STAGE_STARS = [
  { left: "14%", top: "14%", size: 12, delay: "0s", duration: "4.2s" },
  { left: "21%", top: "7%", size: 15, delay: "0.9s", duration: "5.1s" },
  { left: "28%", top: "18%", size: 11, delay: "1.6s", duration: "4.6s" },
  { left: "36%", top: "15%", size: 14, delay: "0.4s", duration: "4.9s" },
  { left: "43%", top: "21%", size: 10, delay: "2.1s", duration: "4.3s" },
  { left: "58%", top: "19%", size: 12, delay: "1.2s", duration: "5.3s" },
  { left: "65%", top: "14%", size: 15, delay: "0.6s", duration: "4.4s" },
  { left: "73%", top: "8%", size: 13, delay: "1.8s", duration: "5.0s" },
  { left: "80%", top: "17%", size: 11, delay: "0.2s", duration: "4.7s" },
  { left: "88%", top: "11%", size: 14, delay: "1.4s", duration: "4.5s" },
  { left: "11%", top: "33%", size: 10, delay: "2.4s", duration: "5.2s" },
  { left: "91%", top: "31%", size: 11, delay: "0.7s", duration: "4.8s" },
];

const STAGE_SNOWFLAKES = [
  { left: "18%", top: "11%", size: 16, delay: "0s", duration: "6.4s" },
  { left: "32%", top: "22%", size: 14, delay: "1.1s", duration: "7.0s" },
  { left: "48%", top: "17%", size: 15, delay: "2.2s", duration: "6.0s" },
  { left: "62%", top: "22%", size: 13, delay: "0.6s", duration: "6.8s" },
  { left: "76%", top: "13%", size: 17, delay: "1.7s", duration: "7.2s" },
  { left: "85%", top: "25%", size: 14, delay: "2.8s", duration: "6.2s" },
  { left: "15%", top: "68%", size: 15, delay: "1.4s", duration: "6.6s" },
  { left: "84%", top: "70%", size: 15, delay: "0.9s", duration: "7.1s" },
  { left: "46%", top: "78%", size: 13, delay: "2.0s", duration: "6.3s" },
  { left: "8%", top: "84%", size: 16, delay: "0.3s", duration: "6.9s" },
];
import type { CookbookEntry, MediaExtension, PreRecordingContext, RecordedClip, RecipeDocument } from "./types";
import {
  clearAuthToken,
  getAuthToken,
  listCookbookEntries,
  replaceCookbookEntries,
  upsertCookbookEntry,
} from "./lib/cookbookStore";
import { listPendingClips, requestPersistentStorage, savePendingClip } from "./lib/indexedDb";
import {
  getDemoFallbackRecipe,
  getRecipe,
  getUserCookbook,
  saveFinalRecipe,
  saveUserCookbookEntry,
} from "./lib/api";
import { SignInScreen } from "./components/SignInScreen";
import { HomeCookbook } from "./components/HomeCookbook";
import { CameraRecorder } from "./components/CameraRecorder";
import { RecordingReview } from "./components/RecordingReview";
import { ProcessingStatus } from "./components/ProcessingStatus";
import { ClarificationFlow } from "./components/ClarificationFlow";
import { RecipeViewerEditor } from "./components/RecipeViewerEditor";

type ParchmentView =
  | { name: "recipe"; recipe: RecipeDocument }
  | { name: "cookbook" }
  | { name: "review"; clip: RecordedClip }
  | { name: "processing"; sessionId: string; recipeId: string }
  | { name: "clarify"; recipe: RecipeDocument };

const AUDIO_EXTS = new Set<MediaExtension>(["mp3", "wav", "m4a", "aac", "ogg", "flac"]);
const VIDEO_EXTS = new Set<MediaExtension>(["mp4", "webm", "mov", "m4v", "mkv"]);

function inferExtension(file: File): MediaExtension {
  const ext = file.name.split(".").pop()?.toLowerCase() as MediaExtension | undefined;
  if (ext && (VIDEO_EXTS.has(ext) || AUDIO_EXTS.has(ext))) {
    return ext;
  }
  if (file.type.includes("mpeg") || file.type.includes("mp3")) return "mp3";
  if (file.type.includes("wav")) return "wav";
  if (file.type.includes("m4a") || file.type.includes("mp4a")) return "m4a";
  if (file.type.includes("aac")) return "aac";
  if (file.type.includes("ogg")) return "ogg";
  if (file.type.includes("flac")) return "flac";
  if (file.type.includes("webm")) return "webm";
  if (file.type.includes("quicktime")) return "mov";
  return file.type.startsWith("audio/") ? "mp3" : "mp4";
}

export function App() {
  const [signedIn, setSignedIn] = useState(() => Boolean(getAuthToken()));
  const [activeCamera, setActiveCamera] = useState<{
    context: PreRecordingContext;
    consentAccepted: boolean;
  } | null>(null);
  const [view, setView] = useState<ParchmentView | null>(null);
  const [entries, setEntries] = useState<CookbookEntry[]>(() => listCookbookEntries());
  const [pendingClips, setPendingClips] = useState<RecordedClip[]>([]);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [copiedNotice, setCopiedNotice] = useState(false);
  const [draggingOnPot, setDraggingOnPot] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement | null>(null);

  const syncCookbook = useCallback(async (): Promise<CookbookEntry[]> => {
    let merged = listCookbookEntries();
    if (getAuthToken()) {
      try {
        const remote = await getUserCookbook();
        if (remote.length > 0) {
          const combined = [...remote];
          for (const item of merged) {
            if (!combined.some((r) => r.recipe_id === item.recipe_id)) {
              combined.push(item);
            }
          }
          replaceCookbookEntries(combined);
          merged = combined;
        }
      } catch {
        // offline or token expired
      }
    }
    setEntries(merged);
    return merged;
  }, []);

  const refreshLocalState = useCallback(async () => {
    await syncCookbook();
    try {
      setPendingClips(await listPendingClips());
    } catch {
      setPendingClips([]);
    }
  }, [syncCookbook]);

  const loadDefaultRecipe = useCallback(async () => {
    const requestedRecipeId = new URLSearchParams(window.location.search).get("recipe");
    if (requestedRecipeId) {
      try {
        const requested = await getRecipe(requestedRecipeId);
        upsertCookbookEntry(requested);
        await refreshLocalState();
        setView({ name: "recipe", recipe: requested });
        return;
      } catch {
        // fall through to latest saved recipe
      }
    }

    const latestEntries = await syncCookbook();
    for (const entry of latestEntries) {
      try {
        const latest = await getRecipe(entry.recipe_id);
        setView({ name: "recipe", recipe: latest });
        return;
      } catch {
        // try next saved entry or demo fallback
      }
    }

    try {
      const fallback = await getDemoFallbackRecipe();
      setView({ name: "recipe", recipe: fallback });
    } catch {
      setView({ name: "cookbook" });
    }
  }, [refreshLocalState, syncCookbook]);

  const saveRecipeToUserCookbook = useCallback(
    async (recipe: RecipeDocument) => {
      const entry = upsertCookbookEntry(recipe);
      if (getAuthToken()) {
        await saveUserCookbookEntry(entry).catch(() => {});
      }
      await refreshLocalState();
    },
    [refreshLocalState]
  );

  useEffect(() => {
    requestPersistentStorage();
    refreshLocalState();
    if (getAuthToken() && !view) {
      loadDefaultRecipe();
    }
  }, [refreshLocalState, loadDefaultRecipe]);

  const handleSignedIn = async (_demoRecipe: RecipeDocument | null) => {
    setSignedIn(true);
    await loadDefaultRecipe();
  };

  const handleRecorded = async (clip: RecordedClip) => {
    setActiveCamera(null);
    await savePendingClip(clip).catch(() => {});
    await refreshLocalState();
    setView({ name: "review", clip });
  };

  const handleSelectedMediaFile = async (file: File) => {
    const ext = inferExtension(file);
    const fallbackMime = AUDIO_EXTS.has(ext) ? `audio/${ext}` : `video/${ext}`;
    const clip: RecordedClip = {
      id: crypto.randomUUID(),
      blob: file,
      mimeType: file.type || fallbackMime,
      extension: ext,
      durationSec: 0,
      context: { quantity_source: "unknown" },
      consentAccepted: true,
      createdAtIso: new Date().toISOString(),
      fileName: file.name,
    };
    await savePendingClip(clip).catch(() => {});
    await refreshLocalState();
    setView({ name: "review", clip });
  };

  const handleUploadFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    await handleSelectedMediaFile(file);
  };

  const handlePotDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (!draggingOnPot) setDraggingOnPot(true);
  };

  const handlePotDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.currentTarget.contains(e.relatedTarget as Node)) return;
    setDraggingOnPot(false);
  };

  const handlePotDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDraggingOnPot(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await handleSelectedMediaFile(file);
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
      await saveRecipeToUserCookbook(demo);
      setView({ name: "recipe", recipe: demo });
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not load sample recipe");
    }
  };

  const handleProcessingReady = useCallback(
    async (recipeId: string) => {
      try {
        const recipe = await getRecipe(recipeId);
        await saveRecipeToUserCookbook(recipe);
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
      await saveRecipeToUserCookbook(saved);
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
    <div className="viewport-center">
      <div className="stage-16-9">
        <img src="/assets/bg-village.webp" alt="" className="stage-bg" />

        {/* Gently floating & twinkling stars */}
        <div className="stage-stars" aria-hidden="true">
          {STAGE_STARS.map((star, idx) => (
            <svg
              key={idx}
              viewBox="0 0 24 24"
              className="stage-star"
              style={{
                left: star.left,
                top: star.top,
                width: star.size,
                height: star.size,
                animationDelay: star.delay,
                animationDuration: star.duration,
              }}
              fill="currentColor"
            >
              <path d="M12 1.5L14.4 9.6L22.5 12L14.4 14.4L12 22.5L9.6 14.4L1.5 12L9.6 9.6L12 1.5Z" />
            </svg>
          ))}
        </div>

        {/* Gently floating snowflakes */}
        <div className="stage-snowflakes" aria-hidden="true">
          {STAGE_SNOWFLAKES.map((flake, idx) => (
            <svg
              key={idx}
              viewBox="0 0 24 24"
              className="stage-snowflake"
              style={{
                left: flake.left,
                top: flake.top,
                width: flake.size,
                height: flake.size,
                animationDelay: flake.delay,
                animationDuration: flake.duration,
              }}
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
            >
              <path d="M12 2v20M4.93 6.5l14.14 11M19.07 6.5L4.93 17.5" />
              <path d="M9.5 4.2L12 6.5l2.5-2.3M9.5 19.8L12 17.5l2.5 2.3M4.2 9.5L7 9.8l-1-2.6M19.8 14.5L17 14.2l1 2.6M19.8 9.5L17 9.8l1-2.6M4.2 14.5L7 14.2l-1 2.6" />
            </svg>
          ))}
        </div>

        {/* Floating food items matching reference positions */}
        <img src="/assets/food-samosa.png" alt="" className="stage-food f-samosa" />
        <img src="/assets/food-jalebi.png" alt="" className="stage-food f-jalebi" />
        <img src="/assets/food-chai.png" alt="" className="stage-food f-chai" />
        <img src="/assets/food-roti.png" alt="" className="stage-food f-roti" />
        <img src="/assets/food-jamun.png" alt="" className="stage-food f-jamun" />
        <img src="/assets/food-halwa.png" alt="" className="stage-food f-halwa" />

        {/* Centered Top Logo */}
        <img src="/assets/logo-andaaz-se.png" alt="Andaaz Se" className="stage-logo" />

        <button
          className="pill-btn stage-lock-btn"
          onClick={() => {
            clearAuthToken();
            setView(null);
            setSignedIn(false);
          }}
          title="Sign Out"
        >
          <LogOut size={13} /> Sign Out
        </button>

        <input
          ref={uploadInputRef}
          type="file"
          accept="video/*,audio/*,.mp4,.webm,.mov,.m4v,.mkv,.mp3,.wav,.m4a,.aac,.ogg,.flac"
          style={{ display: "none" }}
          onChange={handleUploadFileSelected}
        />

        {/* Drag-and-drop zone over the copper handi pot */}
        <div
          className={`pot-dropzone ${draggingOnPot ? "active" : ""}`}
          onDragEnter={handlePotDragOver}
          onDragOver={handlePotDragOver}
          onDragLeave={handlePotDragLeave}
          onDrop={handlePotDrop}
        >
          {draggingOnPot && <span className="pot-drop-badge">Drop video or audio here</span>}
        </div>

        {/* Record & Upload buttons positioned directly on the copper handi pot belly */}
        <button
          className="sprite-btn pot-btn-record"
          onDragOver={handlePotDragOver}
          onDrop={handlePotDrop}
          onClick={() =>
            setActiveCamera({
              context: { quantity_source: "unknown" },
              consentAccepted: true,
            })
          }
          title="Record a family recipe"
        >
          <img src="/assets/btn-record.png" alt="Record" />
        </button>

        <button
          className="sprite-btn pot-btn-upload"
          onDragOver={handlePotDragOver}
          onDrop={handlePotDrop}
          onClick={() => uploadInputRef.current?.click()}
          title="Upload or drop a cooking video or audio"
        >
          <img src="/assets/btn-upload.png" alt="Upload" />
        </button>

        {/* Transparent content container locked inside the illustrated parchment card */}
        <div className="parchment-slot">
          <div className="parchment-scroll">
            {errorBanner && (
              <div className="error-box" onClick={() => setErrorBanner(null)}>
                {errorBanner} (tap to dismiss)
              </div>
            )}

            {copiedNotice && (
              <div className="notice-box">
                <Check size={14} /> Recipe copied to clipboard!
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

            {view?.name === "review" && (
              <RecordingReview
                clip={view.clip}
                onRetake={() => {
                  if (view.clip.fileName) {
                    setView({ name: "cookbook" });
                  } else {
                    setActiveCamera({
                      context: { quantity_source: "unknown" },
                      consentAccepted: true,
                    });
                  }
                }}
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
      </div>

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
