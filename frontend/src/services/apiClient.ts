/**
 * ForensicLens Typed API Client.
 *
 * Provides centralized HTTP handling, query serialization, timeout enforcement,
 * request header propagation, and structured ApiError exceptions without external networking libraries.
 */

import {
  DEFAULT_EXAMINER_ID,
  EXAMINER_HEADER_NAME,
  EXAMINER_ID_STORAGE_KEY,
  PRODUCTION_AUTH_NOTICE,
  clearExaminerId,
  formatExaminerError,
  getExaminerHeaders,
  getExaminerId,
  isProductionAuthError,
  setExaminerId,
  withExaminerHeaders,
} from "./examiner.ts";

export {
  DEFAULT_EXAMINER_ID,
  EXAMINER_HEADER_NAME,
  EXAMINER_ID_STORAGE_KEY,
  PRODUCTION_AUTH_NOTICE,
  clearExaminerId,
  formatExaminerError,
  getExaminerHeaders,
  getExaminerId,
  isProductionAuthError,
  setExaminerId,
  withExaminerHeaders,
};

const env =
  typeof import.meta !== "undefined" && import.meta.env
    ? import.meta.env
    : typeof process !== "undefined" && process.env
    ? (process.env as unknown as Record<string, string | undefined>)
    : {};

export const API_BASE_URL = (env.VITE_API_BASE_URL || "").replace(/\/+$/, "");
export const DATA_MODE = env.VITE_DATA_MODE || "api";
export const isApiMode = DATA_MODE === "api";

/**
 * Resolves whether API mode is active, respecting an optional caller-level override.
 * Preserves the immutability of production `isApiMode` while enabling leak-free test isolation.
 */
export function resolveApiMode(override?: boolean): boolean {
  return typeof override === "boolean" ? override : isApiMode;
}

export class ApiError extends Error {
  status: number;
  details?: unknown;

  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

export interface RequestOptions {
  params?: Record<string, unknown>;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export function buildUrl(path: string, params?: Record<string, unknown>): string {
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const base = API_BASE_URL ? `${API_BASE_URL}${cleanPath}` : cleanPath;

  if (!params || Object.keys(params).length === 0) return base;

  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      searchParams.append(key, String(value));
    }
  }

  const queryString = searchParams.toString();
  if (!queryString) return base;

  const separator = base.includes("?") ? "&" : "?";
  return `${base}${separator}${queryString}`;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (res.status === 204) {
    return {} as T;
  }

  const contentType = res.headers.get("content-type") || "";
  let data: unknown = null;

  if (contentType.includes("application/json")) {
    try {
      data = await res.json();
    } catch {
      data = null;
    }
  } else {
    try {
      data = await res.text();
    } catch {
      data = "";
    }
  }

  if (!res.ok) {
    let message = `Request failed with status ${res.status}`;
    if (typeof data === "object" && data !== null && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      message = typeof detail === "string" ? detail : JSON.stringify(detail);
    } else if (typeof data === "string" && data.trim()) {
      message = data.trim();
    }
    throw new ApiError(res.status, message, data);
  }

  if (data === null || data === "") {
    return {} as T;
  }

  return data as T;
}

function isAbortSignal(val: unknown): val is AbortSignal {
  return (
    typeof val === "object" &&
    val !== null &&
    (val instanceof AbortSignal || typeof (val as { aborted?: unknown }).aborted === "boolean")
  );
}

function parseGetDeleteArgs(
  arg2?: Record<string, unknown> | RequestOptions,
  arg3?: AbortSignal,
  arg4?: number,
  arg5?: Record<string, string>
): {
  params?: Record<string, unknown>;
  signal?: AbortSignal;
  timeoutMs: number;
  headers?: Record<string, string>;
} {
  if (
    arg2 &&
    typeof arg2 === "object" &&
    ("params" in arg2 || "headers" in arg2 || "signal" in arg2 || "timeoutMs" in arg2) &&
    !("page" in arg2 || "page_size" in arg2 || "status" in arg2 || "search" in arg2 || "archive_only" in arg2)
  ) {
    const opts = arg2 as RequestOptions;
    return {
      params: opts.params,
      signal: opts.signal ?? arg3,
      timeoutMs:
        typeof opts.timeoutMs === "number"
          ? opts.timeoutMs
          : typeof arg4 === "number"
          ? arg4
          : 15000,
      headers: opts.headers ?? arg5,
    };
  }

  return {
    params: arg2 as Record<string, unknown> | undefined,
    signal: arg3,
    timeoutMs: typeof arg4 === "number" ? arg4 : 15000,
    headers: arg5,
  };
}

function parsePostPutArgs(
  arg3?: unknown,
  arg4?: unknown,
  arg5?: unknown,
  arg6?: unknown
): {
  params?: Record<string, unknown>;
  signal?: AbortSignal;
  timeoutMs: number;
  headers?: Record<string, string>;
} {
  // Case 1: arg3 is an AbortSignal
  if (isAbortSignal(arg3)) {
    return {
      params: undefined,
      signal: arg3,
      timeoutMs: typeof arg4 === "number" ? arg4 : 15000,
      headers:
        typeof arg5 === "object" && arg5 !== null && !isAbortSignal(arg5)
          ? (arg5 as Record<string, string>)
          : undefined,
    };
  }

  // Case 2: arg3 is undefined and arg4 is number (e.g. post(url, body, undefined, timeoutMs))
  if (arg3 === undefined && typeof arg4 === "number") {
    return {
      params: undefined,
      signal: undefined,
      timeoutMs: arg4,
      headers:
        typeof arg5 === "object" && arg5 !== null
          ? (arg5 as Record<string, string>)
          : undefined,
    };
  }

  // Case 3: arg3 is a RequestOptions object
  if (
    arg3 &&
    typeof arg3 === "object" &&
    ("params" in arg3 || "headers" in arg3 || "signal" in arg3 || "timeoutMs" in arg3) &&
    !("limit" in arg3 || "page" in arg3 || "status" in arg3 || "archive_only" in arg3)
  ) {
    const opts = arg3 as RequestOptions;
    return {
      params: opts.params,
      signal: opts.signal,
      timeoutMs: typeof opts.timeoutMs === "number" ? opts.timeoutMs : 15000,
      headers: opts.headers,
    };
  }

  // Case 4: arg3 is params dictionary (e.g. post(url, body, { limit: 10 }, signal, timeoutMs, headers))
  return {
    params: typeof arg3 === "object" && arg3 !== null ? (arg3 as Record<string, unknown>) : undefined,
    signal: isAbortSignal(arg4) ? arg4 : undefined,
    timeoutMs: typeof arg5 === "number" ? arg5 : typeof arg4 === "number" ? arg4 : 15000,
    headers: typeof arg6 === "object" && arg6 !== null ? (arg6 as Record<string, string>) : undefined,
  };
}

async function executeRequest<T>(
  method: "GET" | "POST" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
  params?: Record<string, unknown>,
  headers?: Record<string, string>,
  signal?: AbortSignal,
  timeoutMs = 15000
): Promise<T> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const onAbort = () => controller.abort();
  if (signal?.aborted) {
    controller.abort();
  } else if (signal) {
    signal.addEventListener("abort", onAbort);
  }

  try {
    const url = buildUrl(path, params);

    const requestHeaders: Record<string, string> = {
      Accept: "application/json",
      ...(headers || {}),
    };

    let requestBody: string | undefined = undefined;
    if (body !== undefined) {
      requestHeaders["Content-Type"] = "application/json";
      requestBody = JSON.stringify(body);
    }

    const res = await fetch(url, {
      method,
      headers: requestHeaders,
      body: requestBody,
      signal: controller.signal,
    });

    return await handleResponse<T>(res);
  } finally {
    clearTimeout(timeoutId);
    if (signal) {
      signal.removeEventListener("abort", onAbort);
    }
  }
}

export const apiClient = {
  async get<T>(
    path: string,
    params?: Record<string, unknown> | RequestOptions,
    signal?: AbortSignal,
    timeoutMs = 15000,
    headers?: Record<string, string>
  ): Promise<T> {
    const parsed = parseGetDeleteArgs(params, signal, timeoutMs, headers);
    return executeRequest<T>(
      "GET",
      path,
      undefined,
      parsed.params,
      parsed.headers,
      parsed.signal,
      parsed.timeoutMs
    );
  },

  async post<T>(
    path: string,
    body?: unknown,
    paramsOrOptions?: Record<string, unknown> | RequestOptions | AbortSignal,
    signalOrTimeout?: AbortSignal | number,
    timeoutOrHeaders?: number | Record<string, string>,
    headers?: Record<string, string>
  ): Promise<T> {
    const parsed = parsePostPutArgs(paramsOrOptions, signalOrTimeout, timeoutOrHeaders, headers);
    return executeRequest<T>(
      "POST",
      path,
      body,
      parsed.params,
      parsed.headers,
      parsed.signal,
      parsed.timeoutMs
    );
  },

  async put<T>(
    path: string,
    body?: unknown,
    paramsOrOptions?: Record<string, unknown> | RequestOptions | AbortSignal,
    signalOrTimeout?: AbortSignal | number,
    timeoutOrHeaders?: number | Record<string, string>,
    headers?: Record<string, string>
  ): Promise<T> {
    const parsed = parsePostPutArgs(paramsOrOptions, signalOrTimeout, timeoutOrHeaders, headers);
    return executeRequest<T>(
      "PUT",
      path,
      body,
      parsed.params,
      parsed.headers,
      parsed.signal,
      parsed.timeoutMs
    );
  },

  async delete<T>(
    path: string,
    params?: Record<string, unknown> | RequestOptions,
    signal?: AbortSignal,
    timeoutMs = 15000,
    headers?: Record<string, string>
  ): Promise<T> {
    const parsed = parseGetDeleteArgs(params, signal, timeoutMs, headers);
    return executeRequest<T>(
      "DELETE",
      path,
      undefined,
      parsed.params,
      parsed.headers,
      parsed.signal,
      parsed.timeoutMs
    );
  },

  async postFormData<T>(
    path: string,
    formData: FormData,
    signal?: AbortSignal,
    timeoutMs = 30000,
    headers?: Record<string, string>
  ): Promise<T> {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

    const onAbort = () => controller.abort();
    if (signal?.aborted) {
      controller.abort();
    } else if (signal) {
      signal.addEventListener("abort", onAbort);
    }

    try {
      const url = buildUrl(path);
      const requestHeaders: Record<string, string> = {
        Accept: "application/json",
        ...(headers || {}),
      };

      const res = await fetch(url, {
        method: "POST",
        headers: requestHeaders,
        body: formData,
        signal: controller.signal,
      });
      return await handleResponse<T>(res);
    } finally {
      clearTimeout(timeoutId);
      if (signal) {
        signal.removeEventListener("abort", onAbort);
      }
    }
  },
};
