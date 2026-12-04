import { ApiClientError } from "./apiClient";
import { env } from "./env";
import type { ApiErrorEnvelope } from "../types/api";

/**
 * Fetch wrapper for the consumer support portal.
 *
 * Unlike the staff client this never refreshes a session and never reads the
 * staff access token. The caller passes the customer token explicitly, so a
 * staff login in the same browser can never leak into a customer portal
 * request (or vice versa).
 */
export async function supportApiRequest<T>(
  path: string,
  init: RequestInit = {},
  token?: string | null
): Promise<T> {
  const url = `${env.VITE_API_BASE_URL}${path}`;
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(url, { ...init, headers });

  if (!response.ok) {
    let payload: ApiErrorEnvelope | undefined;
    try {
      payload = (await response.json()) as ApiErrorEnvelope;
    } catch {
      payload = undefined;
    }
    throw new ApiClientError(
      response.status,
      payload?.error?.code ?? `HTTP_${response.status}`,
      payload?.error?.message ?? response.statusText,
      payload?.error?.request_id
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
