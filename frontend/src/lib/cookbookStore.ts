import type { CookbookEntry, RecipeDocument } from "../types";

const COOKBOOK_PREFIX = "andaaz_se_cookbook_v1_";
const JWT_TOKEN_KEY = "andaaz_se_jwt";
const USERNAME_KEY = "andaaz_se_username";

export function getAuthToken(): string | null {
  return localStorage.getItem(JWT_TOKEN_KEY);
}

export function setAuthToken(token: string, username: string): void {
  localStorage.setItem(JWT_TOKEN_KEY, token.trim());
  localStorage.setItem(USERNAME_KEY, username.trim().toLowerCase());
}

export function clearAuthToken(): void {
  localStorage.removeItem(JWT_TOKEN_KEY);
  localStorage.removeItem(USERNAME_KEY);
}

export function getAuthUsername(): string | null {
  return localStorage.getItem(USERNAME_KEY);
}

function cookbookStorageKey(): string {
  return `${COOKBOOK_PREFIX}${getAuthUsername() || "guest"}`;
}

export function listCookbookEntries(): CookbookEntry[] {
  try {
    const raw = localStorage.getItem(cookbookStorageKey());
    if (!raw) return [];
    return (JSON.parse(raw) as CookbookEntry[]).filter((e) => !e.is_demo_fallback);
  } catch {
    return [];
  }
}

export function replaceCookbookEntries(entries: CookbookEntry[]): void {
  localStorage.setItem(cookbookStorageKey(), JSON.stringify(entries));
}

export function upsertCookbookEntry(recipe: RecipeDocument): CookbookEntry {
  const existing = listCookbookEntries().filter((e) => e.recipe_id !== recipe.recipe_id);
  const firstFrameKey = recipe.steps.find((s) => s.evidence_frame_keys.length > 0)?.evidence_frame_keys[0];
  const entry: CookbookEntry = {
    recipe_id: recipe.recipe_id,
    session_id: recipe.session_id,
    dish_name: recipe.dish_name,
    cook_name: recipe.cook_name,
    created_at_iso: recipe.created_at_iso,
    thumbnail_key: firstFrameKey,
    is_demo_fallback: recipe.is_demo_fallback,
  };
  localStorage.setItem(cookbookStorageKey(), JSON.stringify([entry, ...existing]));
  return entry;
}
