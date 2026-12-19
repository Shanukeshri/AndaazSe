import type {
  CookbookEntry,
  JobStatus,
  MediaExtension,
  PreRecordingContext,
  RecipeDocument,
  UploadSessionResponse,
} from "../types";
import { clearAuthToken, getAuthToken } from "./cookbookStore";

export interface AuthResponse {
  access_token: string;
  token_type: "bearer";
  username: string;
  expires_in: number;
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "http://localhost:8000";

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getAuthToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    if (resp.status === 401) {
      if (token && !path.startsWith("/api/auth/")) {
        clearAuthToken();
      }
      const errData = await resp.json().catch(() => null);
      throw new Error(errData?.detail || "Invalid credentials or expired session (401). Please sign in again.");
    }
    const text = await resp.text();
    let detail = text;
    try {
      const parsed = JSON.parse(text);
      if (parsed?.detail) detail = typeof parsed.detail === "string" ? parsed.detail : JSON.stringify(parsed.detail);
    } catch {
      // keep raw text
    }
    throw new Error(detail || `API ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export function loginUser(username: string, password: string): Promise<AuthResponse> {
  return apiFetch<AuthResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function registerUser(username: string, password: string): Promise<AuthResponse> {
  return apiFetch<AuthResponse>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export async function warmBackendHealth(): Promise<boolean> {
  try {
    const resp = await fetch(`${API_BASE}/health`);
    return resp.ok;
  } catch {
    return false;
  }
}

export function createUploadSession(params: {
  extension: MediaExtension;
  content_type: string;
  context: PreRecordingContext;
  consent_accepted: boolean;
}): Promise<UploadSessionResponse> {
  return apiFetch<UploadSessionResponse>("/api/upload-session", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function uploadToS3WithProgress(
  uploadUrl: string,
  fields: Record<string, string>,
  blob: Blob,
  onProgress: (pct: number) => void
): Promise<void> {
  return new Promise((resolve, reject) => {
    const formData = new FormData();
    Object.entries(fields).forEach(([k, v]) => formData.append(k, v));
    formData.append("file", blob);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", uploadUrl, true);
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable) {
        onProgress(Math.round((evt.loaded / evt.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(100);
        resolve();
      } else {
        reject(new Error(`S3 upload failed with HTTP ${xhr.status}`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error while uploading directly to S3"));
    xhr.send(formData);
  });
}

export function getJobStatus(sessionId: string): Promise<JobStatus> {
  return apiFetch<JobStatus>(`/api/jobs/${sessionId}/status`);
}

export function retryJob(sessionId: string): Promise<{ status: string }> {
  return apiFetch<{ status: string }>(`/api/jobs/${sessionId}/retry`, { method: "POST" });
}

export function getRecipe(recipeId: string): Promise<RecipeDocument> {
  return apiFetch<RecipeDocument>(`/api/recipes/${recipeId}`);
}

export function saveFinalRecipe(recipe: RecipeDocument): Promise<RecipeDocument> {
  return apiFetch<RecipeDocument>(`/api/recipes/${recipe.recipe_id}/final`, {
    method: "PUT",
    body: JSON.stringify(recipe),
  });
}

export function getPresignedMediaUrl(key: string): Promise<{ key: string; url: string }> {
  return apiFetch<{ key: string; url: string }>(`/api/media/presign?key=${encodeURIComponent(key)}`);
}

export function getDemoFallbackRecipe(): Promise<RecipeDocument> {
  return apiFetch<RecipeDocument>("/api/demo-fallback");
}

export function getUserCookbook(): Promise<CookbookEntry[]> {
  return apiFetch<CookbookEntry[]>("/api/cookbook");
}

export function saveUserCookbookEntry(entry: CookbookEntry): Promise<CookbookEntry[]> {
  return apiFetch<CookbookEntry[]>("/api/cookbook", {
    method: "POST",
    body: JSON.stringify(entry),
  });
}
