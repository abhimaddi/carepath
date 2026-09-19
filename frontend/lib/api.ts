import type { components } from "./api-types";
export type Snapshot = components["schemas"]["Snapshot"];
export const API =
  process.env.NEXT_PUBLIC_API_ORIGIN || "https://api.trycarepath.us";
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API}/api/v1${path}`, {
    ...options,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const data = await response.json();
  if (!response.ok)
    throw new ApiError(
      data.message || "CarePath is temporarily unavailable",
      response.status,
    );
  return data;
}
