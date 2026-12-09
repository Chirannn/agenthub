import { apiClient } from "./apiClient";
import { getStoredAccessToken } from "@/services/modelService";
import { env } from "@/utils/env";

function authHeaders(): Record<string, string> | undefined {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export interface UploadedImageRecord {
  image_id: string;
  filename: string;
  mime_type: string;
  format: string;
  width: number;
  height: number;
  size_bytes: number;
  frame_count: number;
  conversation_id?: string | null;
  is_processed_output?: boolean;
  download_url: string;
  created_at: string;
}

export interface ChatResponse {
  conversation_id: string;
  content: string;
  reasoning_mode?: "fast" | "balanced" | "deep";
  strategy?: string;
  execution_mode: "direct" | "multimodal" | "multi_agent";
  provider?: string | null;
  model?: string | null;
  latency_ms: number;
  fallback_used: boolean;
  verification?: {
    passed: boolean;
    quality_score: number;
    math_verified?: boolean | null;
  };
  image_ids: string[];
  processed_outputs: Array<{
    operation: string;
    source_image_id: string;
    output_image: UploadedImageRecord;
    details: Record<string, unknown>;
  }>;
  ocr_results: Array<{
    image_id: string;
    engine: string;
    extracted_text: string;
    region_count: number;
    uncertain_regions: number;
    average_confidence: number;
    notes: string[];
  }>;
  notes: string[];
  usage: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
}

export const multimodalService = {
  async uploadImage(file: File, conversationId?: string | null): Promise<UploadedImageRecord> {
    const formData = new FormData();
    formData.append("file", file);
    if (conversationId) {
      formData.append("conversation_id", conversationId);
    }
    const headers: Record<string, string> = authHeaders() ?? {};
    const response = await fetch(`${env.apiBaseUrl}/images/upload`, {
      method: "POST",
      headers,
      body: formData,
    });
    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(
        errData.error?.message ||
          errData.detail ||
          errData.message ||
          `Image upload failed (${response.status})`
      );
    }
    return response.json() as Promise<UploadedImageRecord>;
  },

  async extractDocument(file: File): Promise<{
    filename: string;
    format: string;
    page_count: number | null;
    char_count: number;
    extracted_text: string;
  }> {
    const formData = new FormData();
    formData.append("file", file);
    const headers: Record<string, string> = authHeaders() ?? {};
    const response = await fetch(`${env.apiBaseUrl}/chat/extract-document`, {
      method: "POST",
      headers,
      body: formData,
    });
    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(
        errData.error?.message ||
          errData.detail ||
          errData.message ||
          `Document extraction failed (${response.status})`
      );
    }
    return response.json();
  },

  async sendChat(payload: {
    prompt: string;
    conversation_id?: string | null;
    image_ids?: string[];
    document_text?: string;
    project_key?: string | null;
    reasoning_mode?: "fast" | "balanced" | "deep";
    allow_memory_read?: boolean;
    allow_web_search?: boolean;
    allow_code_exec?: boolean;
  }): Promise<ChatResponse> {
    const res = await apiClient.post<ChatResponse>("/chat", payload, {
      headers: authHeaders(),
      timeout: 60000,
    });
    return res.data;
  },

  async runOcr(imageId: string): Promise<{
    image_id: string;
    engine: string;
    extracted_text: string;
    uncertain_regions: number;
    average_confidence: number;
    notes: string[];
  }> {
    const res = await apiClient.post(`/images/${imageId}/ocr`, {}, {
      headers: authHeaders(),
    });
    return res.data;
  },

  async processImage(
    imageId: string,
    operation: string,
    params: Record<string, unknown> = {}
  ): Promise<{
    operation: string;
    output_image: UploadedImageRecord;
    details: Record<string, unknown>;
  }> {
    const res = await apiClient.post(
      `/images/${imageId}/process`,
      { operation, params },
      { headers: authHeaders() }
    );
    return res.data;
  },

  getDownloadUrl(imageId: string): string {
    return `${env.apiBaseUrl}/images/${imageId}/download`;
  },
};
