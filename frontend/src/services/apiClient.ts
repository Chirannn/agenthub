import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";
import { env } from "@/utils/env";

export const apiClient = axios.create({
  baseURL: env.apiBaseUrl,
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

let refreshPromise: Promise<string | null> | null = null;

async function tryRefreshToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  const refreshToken = window.sessionStorage.getItem("agenthub_refresh_token");
  if (!refreshToken) return null;
  if (!refreshPromise) {
    refreshPromise = axios
      .post<{ access_token: string; refresh_token?: string }>(
        `${env.apiBaseUrl}/auth/refresh`,
        { refresh_token: refreshToken }
      )
      .then((res) => {
        const nextAccess = res.data.access_token;
        window.sessionStorage.setItem("agenthub_access_token", nextAccess);
        if (res.data.refresh_token) {
          window.sessionStorage.setItem("agenthub_refresh_token", res.data.refresh_token);
        }
        return nextAccess;
      })
      .catch(() => {
        window.sessionStorage.removeItem("agenthub_access_token");
        window.sessionStorage.removeItem("agenthub_refresh_token");
        return null;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<{ error?: { message?: string } }>) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
    if (
      error.response?.status === 401 &&
      original &&
      !original._retried &&
      !original.url?.includes("/auth/login") &&
      !original.url?.includes("/auth/refresh")
    ) {
      original._retried = true;
      const newToken = await tryRefreshToken();
      if (newToken) {
        original.headers = original.headers || {};
        original.headers.Authorization = `Bearer ${newToken}`;
        return apiClient(original);
      }
    }
    const serverMessage = error.response?.data?.error?.message;
    const message =
      serverMessage ||
      error.message ||
      "Unable to reach the AgentHub backend API.";
    return Promise.reject(new Error(message));
  }
);
