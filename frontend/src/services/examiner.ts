/**
 * ForensicLens Examiner Identity Utility.
 *
 * Provides centralized management of the human examiner principal identifier
 * for case-specific legal mapping and audit logging.
 *
 * SECURITY & AUTHENTICATION ARCHITECTURE:
 * - In local development and automated testing environments, the backend accepts
 *   a caller-supplied `X-Examiner-Id` header (via get_current_examiner in deps.py).
 * - THIS IS NOT PRODUCTION AUTHENTICATION. The browser localStorage mechanism is
 *   strictly scoped to local testing and development workflows.
 * - In production mode (ENVIRONMENT=production), the backend dependency is strictly
 *   fail-closed and rejects all caller-supplied identity headers with HTTP 403 Forbidden.
 *   Production deployments require an enterprise authenticated identity provider
 *   (e.g., OIDC/OAuth2 proxy, mutual TLS, or verified gateway session).
 */

export const EXAMINER_ID_STORAGE_KEY = "forensiclens_examiner_id";
export const DEFAULT_EXAMINER_ID = "EXAMINER-1";
export const EXAMINER_HEADER_NAME = "X-Examiner-Id";

export const PRODUCTION_AUTH_NOTICE =
  "Examiner mutation blocked: Header-based authentication is disabled in production environments. An authenticated identity provider (e.g., OIDC or mTLS) is required.";

interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function getStorage(): StorageLike | null {
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage;
    }
    const g = globalThis as unknown as { localStorage?: StorageLike };
    if (g && g.localStorage && typeof g.localStorage.getItem === "function") {
      return g.localStorage;
    }
  } catch {
    // LocalStorage access may fail in restricted sandboxes
  }
  return null;
}

/**
 * Retrieve the active examiner ID.
 * Defaults to "EXAMINER-1" if not explicitly configured in storage.
 */
export function getExaminerId(): string {
  const storage = getStorage();
  if (storage) {
    try {
      const stored = storage.getItem(EXAMINER_ID_STORAGE_KEY);
      if (stored && stored.trim()) {
        return stored.trim();
      }
    } catch {
      // LocalStorage access may fail in restricted browser environments
    }
  }
  return DEFAULT_EXAMINER_ID;
}

/**
 * Persist an examiner ID to storage for the current browser session.
 */
export function setExaminerId(examinerId: string): void {
  const storage = getStorage();
  if (storage) {
    try {
      const trimmed = examinerId.trim();
      if (trimmed) {
        storage.setItem(EXAMINER_ID_STORAGE_KEY, trimmed);
      } else {
        storage.removeItem(EXAMINER_ID_STORAGE_KEY);
      }
    } catch {
      // LocalStorage access may fail
    }
  }
}

/**
 * Clear the persisted examiner ID from storage, resetting to default.
 */
export function clearExaminerId(): void {
  const storage = getStorage();
  if (storage) {
    try {
      storage.removeItem(EXAMINER_ID_STORAGE_KEY);
    } catch {
      // LocalStorage access may fail
    }
  }
}

/**
 * Produce the header object required for authenticated case mutation endpoints.
 */
export function getExaminerHeaders(overrideId?: string): Record<string, string> {
  const id = (overrideId && overrideId.trim()) || getExaminerId();
  return {
    [EXAMINER_HEADER_NAME]: id,
  };
}

/**
 * Attach the examiner header to an existing headers dictionary.
 */
export function withExaminerHeaders(
  headers?: Record<string, string>,
  overrideId?: string
): Record<string, string> {
  return {
    ...getExaminerHeaders(overrideId),
    ...(headers || {}),
  };
}

/**
 * Determine whether an error is a production fail-closed examiner authentication rejection.
 */
export function isProductionAuthError(error: unknown): boolean {
  if (error && typeof error === "object" && "status" in error) {
    const apiErr = error as { status: number; message?: string };
    if (apiErr.status === 403) {
      const msg = typeof apiErr.message === "string" ? apiErr.message.toLowerCase() : "";
      return (
        msg.includes("header-based examiner authentication is disabled") ||
        msg.includes("identity provider is required")
      );
    }
  }
  return false;
}

/**
 * Format examiner authentication and mutation errors for UI display.
 */
export function formatExaminerError(error: unknown): string {
  if (isProductionAuthError(error)) {
    return PRODUCTION_AUTH_NOTICE;
  }
  if (error && typeof error === "object" && "message" in error) {
    const msg = String((error as { message: unknown }).message);
    if (
      "status" in error &&
      (error as { status: unknown }).status === 401
    ) {
      return "Authentication required: Please specify an examiner identifier.";
    }
    return msg;
  }
  return "An unexpected error occurred during examiner mutation.";
}
