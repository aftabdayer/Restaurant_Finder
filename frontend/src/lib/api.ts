export type Budget = "low" | "medium" | "high";

export interface FiltersResponse {
  cities: string[];
  locations: string[];
  cuisines: string[];
  budgets: Budget[];
}

export interface RecommendationRequest {
  location: string;
  budget: Budget | null;
  cuisine: string[];
  min_rating: number | null;
  additional_preferences: string | null;
  top_n: number;
}

export interface RecommendationItem {
  rank: number;
  restaurant_id: string;
  name: string;
  cuisines: string[];
  rating: number | null;
  estimated_cost: number | null;
  explanation: string;
}

export interface RecommendationResponse {
  summary: string | null;
  relaxed_filters: string[];
  recommendations: RecommendationItem[];
  suggested_locations: string[];
  fallback_used: boolean;
}

function getApiBaseUrl(): string {
  const baseUrl = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, "");
  if (!baseUrl) {
    throw new Error("Set VITE_API_BASE_URL to the FastAPI service URL.");
  }
  return baseUrl;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      cache: "no-store",
    });
  } catch {
    throw new Error("The recommendation service could not be reached. Try again shortly.");
  }

  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      typeof body === "object" &&
      body !== null &&
      "detail" in body &&
      typeof body.detail === "string"
        ? body.detail
        : `The recommendation service returned an error (${response.status}).`;
    throw new Error(detail);
  }
  return body as T;
}

export function getFilters(signal?: AbortSignal): Promise<FiltersResponse> {
  return request<FiltersResponse>("/filters", { signal });
}

export function getRecommendations(
  payload: RecommendationRequest,
): Promise<RecommendationResponse> {
  return request<RecommendationResponse>("/recommendations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
