import { config } from "./config";
import { getSupabase } from "./supabase";
import type { Device, PairApproveResult } from "./types";

/** Error raised for any failed backend call. `status` 0 means the network failed. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type ApiOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
  /** Attach the Supabase access token. Defaults to true. */
  auth?: boolean;
};

/**
 * Calls the FastAPI backend with the current Supabase access token and
 * normalises error handling. `path` must start with "/".
 */
export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { body, auth = true, headers, ...rest } = options;
  const finalHeaders = new Headers(headers);
  if (new URL(config.apiUrl).hostname.endsWith(".ngrok-free.dev")) {
    finalHeaders.set("ngrok-skip-browser-warning", "1");
  }

  if (body !== undefined) {
    finalHeaders.set("Content-Type", "application/json");
  }

  if (auth) {
    const { data, error } = await getSupabase().auth.getSession();
    if (error) {
      throw new ApiError(401, "Could not read your session. Please sign in again.");
    }
    const token = data.session?.access_token;
    if (!token) {
      throw new ApiError(401, "Please sign in again.");
    }
    finalHeaders.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(`${config.apiUrl}${path}`, {
      ...rest,
      headers: finalHeaders,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(
      0,
      "Cannot reach the AnyHelp server. Is the backend running?",
    );
  }

  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === "string") {
        message = data.detail;
      }
    } catch {
      // Non-JSON error body; keep the generic message.
    }
    throw new ApiError(response.status, message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export function listDevices(): Promise<Device[]> {
  return api("/api/devices");
}

export function approvePairing(code: string) {
  return api<PairApproveResult>("/api/pair/approve", {
    method: "POST",
    body: { code },
  });
}

export function deleteDevice(deviceId: string): Promise<{ deleted: boolean }> {
  return api(`/api/devices/${encodeURIComponent(deviceId)}`, {
    method: "DELETE",
  });
}
