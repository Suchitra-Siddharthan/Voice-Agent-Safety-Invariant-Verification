import axios from "axios";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "/api/v1",
  timeout: 15000,
});

export type Page<T> = { items: T[]; total: number; page: number; page_size: number };
export type ConversationRow = {
  conversation_id: string;
  job_id: string;
  agent_id: string | null;
  customer_id: string | null;
  duration_seconds: number | null;
  received_at: string | null;
  status: string;
  violation_count: number;
  safety_outcome: string;
};
export type Violation = {
  id: string;
  conversation_id: string;
  agent_id: string | null;
  job_id: string;
  policy_name: string;
  policy_version: number;
  rule_code: string;
  severity: string;
  category: string;
  details: Record<string, unknown>;
  excerpt: string | null;
  detected_at: string | null;
  review: { action: string; reviewer: string; comment: string | null; created_at: string | null } | null;
};
export type Policy = {
  id: string;
  name: string;
  version: number;
  rules: Array<{ code: string; category: string; severity: string; contains: string }>;
  active: boolean;
  created_at: string | null;
};

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    return error.response?.data?.detail || error.message || "The API request failed.";
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}
