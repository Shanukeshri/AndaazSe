import type { CookbookEntry, RecipeDocument } from "../types";

const COOKBOOK_KEY = "andaaz_se_cookbook_v1";
const JWT_TOKEN_KEY = "andaaz_se_jwt";
const USERNAME_KEY = "andaaz_se_username";

export function getAuthToken(): string | null {
  return localStorage.getItem(JWT_TOKEN_KEY);
}

export function setAuthToken(token: string, username: string): void {
  localStorage.setItem(JWT_TOKEN_KEY, token.trim());
  localStorage.setItem(USERNAME_KEY, username.trim());
}

export function clearAuthToken(): void {
  localStorage.removeItem(JWT_TOKEN_KEY);
  localStorage.removeItem(USERNAME_KEY);
}

export function getAuthUsername(): string | null {
  return localStorage.getItem(USERNAME_KEY);
}

export function listCookbookEntries(): CookbookEntry[] {
  try {
    const raw = localStorage.getItem(COOKBOOK_KEY);
    if (!raw) return [];
    return JSON.parse(raw) as CookbookEntry[];
  } catch {
    return [];
  }
}

export function upsertCookbookEntry(recipe: RecipeDocument): void {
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
  localStorage.setItem(COOKBOOK_KEY, JSON.stringify([entry, ...existing]));
}
