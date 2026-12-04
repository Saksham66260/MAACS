import type {
  AuditEntry,
  DashboardSummary,
  Job,
  ModelInfo,
  Patient,
  Report,
  ResultsPayload,
  Scan,
  Study,
  User,
} from "@/types";

const TOKEN_KEY = "maacs.token";
const USER_KEY = "maacs.user";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Listener = () => void;
const unauthorizedListeners = new Set<Listener>();

export function onUnauthorized(listener: Listener) {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

export const session = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  get user(): User | null {
    const raw = localStorage.getItem(USER_KEY);
    try {
      return raw ? (JSON.parse(raw) as User) : null;
    } catch {
      return null;
    }
  },
  save(token: string, user: User) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  updateUser(user: User) {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },
};

function describe(detail: unknown): string {
  if (!detail) return "Request failed";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const loc = Array.isArray(item?.loc) ? item.loc.filter((p: unknown) => p !== "body").join(".") : "";
        return loc ? `${loc}: ${item?.msg}` : item?.msg;
      })
      .join("; ");
  }
  return JSON.stringify(detail);
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const token = session.token;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the MAACS server. Check that the backend is running.");
  }
  if (response.status === 401 && token) {
    session.clear();
    unauthorizedListeners.forEach((listener) => listener());
  }
  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      message = describe(body.detail ?? body);
    } catch {
      message = response.statusText || `HTTP ${response.status}`;
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  const type = response.headers.get("content-type") || "";
  if (type.includes("application/json")) return (await response.json()) as T;
  return (await response.blob()) as unknown as T;
}

const json = (body: unknown) => JSON.stringify(body);

export async function fetchBlob(path: string): Promise<Blob> {
  const headers = new Headers();
  if (session.token) headers.set("Authorization", `Bearer ${session.token}`);
  const response = await fetch(path, { headers });
  if (!response.ok) throw new ApiError(response.status, `Could not load ${path}`);
  return response.blob();
}

export async function download(path: string, fallbackName: string) {
  const headers = new Headers();
  if (session.token) headers.set("Authorization", `Bearer ${session.token}`);
  const response = await fetch(path, { headers });
  if (!response.ok) {
    let message = "Download failed";
    try {
      message = describe((await response.json()).detail);
    } catch {
      message = response.statusText;
    }
    throw new ApiError(response.status, message);
  }
  const disposition = response.headers.get("content-disposition") || "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  const name = match ? decodeURIComponent(match[1]) : fallbackName;
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; expires_in: number; user: User }>("/api/auth/login", { method: "POST", body: json({ email, password }) }),
  register: (body: { email: string; full_name: string; password: string }) =>
    request<{ access_token: string; user: User }>("/api/auth/register", { method: "POST", body: json(body) }),
  authConfig: () => request<{ allow_registration: boolean }>("/api/auth/config"),
  me: () => request<User>("/api/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("/api/auth/change-password", { method: "POST", body: json({ current_password, new_password }) }),

  users: () => request<User[]>("/api/users/"),
  createUser: (body: { email: string; full_name: string; password: string; role: string }) =>
    request<User>("/api/users/", { method: "POST", body: json(body) }),
  updateUser: (id: number, body: Partial<{ full_name: string; role: string; is_active: boolean; password: string }>) =>
    request<User>(`/api/users/${id}`, { method: "PATCH", body: json(body) }),

  patients: (q?: string) => request<Patient[]>(`/api/patients/${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  patient: (id: number) => request<Patient>(`/api/patients/${id}`),
  createPatient: (body: Partial<Patient>) => request<Patient>("/api/patients/", { method: "POST", body: json(body) }),
  updatePatient: (id: number, body: Partial<Patient>) => request<Patient>(`/api/patients/${id}`, { method: "PATCH", body: json(body) }),
  deletePatient: (id: number) => request<void>(`/api/patients/${id}`, { method: "DELETE" }),

  studies: (params: { patient_id?: number; status?: string } = {}) => {
    const search = new URLSearchParams();
    if (params.patient_id) search.set("patient_id", String(params.patient_id));
    if (params.status) search.set("status", params.status);
    const suffix = search.toString();
    return request<Study[]>(`/api/studies/${suffix ? `?${suffix}` : ""}`);
  },
  study: (id: number) => request<Study>(`/api/studies/${id}`),
  createStudy: (body: Record<string, unknown>) => request<Study>("/api/studies/", { method: "POST", body: json(body) }),
  updateStudy: (id: number, body: Record<string, unknown>) => request<Study>(`/api/studies/${id}`, { method: "PATCH", body: json(body) }),

  scans: (studyId: number) => request<Scan[]>(`/api/studies/${studyId}/scans/`),
  upload: (studyId: number, files: File[], spacing: number | null, autoAnalyze: boolean) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    if (spacing) form.append("pixel_spacing_mm", String(spacing));
    form.append("auto_analyze", String(autoAnalyze));
    return request<{ results: { filename: string; scan?: Scan; job_id?: string | null; error?: string }[]; uploaded: number; failed: number }>(
      `/api/studies/${studyId}/scans/`,
      { method: "POST", body: form },
    );
  },
  scan: (id: number) => request<Scan>(`/api/scans/${id}`),
  deleteScan: (id: number) => request<void>(`/api/scans/${id}`, { method: "DELETE" }),
  analyze: (id: number, body: { override_plane?: string | null; override_subplane?: string | null } = {}) =>
    request<Job>(`/api/scans/${id}/analyze/`, { method: "POST", body: json(body) }),
  calibrate: (id: number, pixel_spacing_mm: number | null) =>
    request<Scan>(`/api/scans/${id}/calibration`, { method: "PATCH", body: json({ pixel_spacing_mm }) }),
  results: (id: number, resultId?: number) => request<ResultsPayload>(`/api/scans/${id}/results/${resultId ? `?result_id=${resultId}` : ""}`),
  job: (id: string) => request<Job>(`/api/jobs/${id}/`),

  studyReport: (studyId: number) => request<Report>(`/api/studies/${studyId}/report`),
  regenerateReport: (studyId: number) => request<Report>(`/api/studies/${studyId}/report/generate`, { method: "POST" }),
  report: (id: number) => request<Report>(`/api/reports/${id}/`),
  saveDraft: (id: number, body: Record<string, unknown>) => request<Report>(`/api/reports/${id}/draft`, { method: "PATCH", body: json(body) }),
  review: (id: number, body: Record<string, unknown>) => request<Report>(`/api/reports/${id}/review/`, { method: "POST", body: json(body) }),

  dashboard: () => request<DashboardSummary>("/api/dashboard/summary"),
  models: () => request<{ pipeline_version: string; preprocessing_version: string; task_backend: string; models: ModelInfo[] }>("/api/models/"),
  uploadWeights: (slot: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ slot: string; weights: string; detected: { arch: string; version: string } }>(`/api/models/${slot}/weights`, { method: "POST", body: form });
  },
  removeWeights: (slot: string) => request<{ slot: string }>(`/api/models/${slot}/weights`, { method: "DELETE" }),
  health: () => request<{ status: string; database: string; task_backend: string }>("/api/health"),
  audit: (action?: string) => request<AuditEntry[]>(`/api/audit/${action ? `?action=${encodeURIComponent(action)}` : ""}`),
};
