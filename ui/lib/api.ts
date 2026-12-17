// Typed API client for the FastAPI backend.
//
// Convention: every function does ONE network call, returns the parsed
// JSON (or throws on non-2xx). Callers do error handling at the call
// site so the UI can show meaningful messages.
//
// Backend base URL — defaults to localhost:8765 (per the spec) but
// `NEXT_PUBLIC_API_BASE` overrides for deployment environments.

import type {
  AuthCheck,
  PremiumRecommendations,
  PremiumUsage,
  ProfileImportResult,
  ProfileSummary,
  ProfilesResponse,
  AuthMode,
  ChromeClaudeParseResult,
  ChromeClaudePreview,
  ChromeClaudeRequest,
  ChromeClaudeScope,
  ChromeClaudeStatusResponse,
  CompaniesResponse,
  FilterState,
  Job,
  JobListResponse,
  ProgressEvent,
  ResumeResponse,
  RunResponse,
  SetupCompany,
  SetupInterview,
  SetupStatus,
  StateResponse,
  SystemCheck,
  LoginStatus,
  TaskStatusResponse,
  TrackerJobsResponse,
  TrackerStats,
  TodayResponse,
  BudgetStatus,
  PrivacyInventory,
  CoverLetterResult,
  ResumeChanges,
  PrintSpec,
  JobiApplyResult,
  ChromeCheck,
  ChromeReadiness,
  JobiEvent,
  JobiState,
} from "./types";

/**
 * Backend base URL.
 *
 * Default behavior:
 * - In the browser, use the same hostname the page was loaded from (so
 *   `localhost:8766` → `localhost:8765` and `127.0.0.1:8766` → `127.0.0.1:8765`).
 *   This sidesteps the localhost-vs-127.0.0.1 origin mismatch that
 *   breaks CORS preflight in some browsers.
 * - On the server (SSR/build), fall back to 127.0.0.1.
 * - Override either with `NEXT_PUBLIC_API_BASE` for deployments.
 */
export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ??
  (typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:8765`
    : "http://127.0.0.1:8765");

// ===== fetch helper =====

class ApiError extends Error {
  constructor(public status: number, public detail: string) {
    super(`${status}: ${detail}`);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    // FastAPI returns {detail: "..."} on errors. Fall back to status text.
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      /* ignore parse errors */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export { ApiError };

// ===== endpoints =====

export const api = {
  getState: () => request<StateResponse>("/api/state"),

  // ===== Profiles =====
  profiles: () => request<ProfilesResponse>("/api/profiles"),
  createDemo: () => request<ProfileSummary>("/api/profiles/demo", { method: "POST" }),
  createProfile: (name: string) =>
    request<ProfileSummary>("/api/profiles", { method: "POST", body: JSON.stringify({ name }) }),
  activateProfile: (slug: string) =>
    request<ProfileSummary>(`/api/profiles/${encodeURIComponent(slug)}/activate`, {
      method: "POST",
    }),
  renameProfile: (slug: string, name: string) =>
    request<ProfileSummary>(`/api/profiles/${encodeURIComponent(slug)}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),
  deleteProfile: (slug: string) =>
    request<{ deleted: string }>(`/api/profiles/${encodeURIComponent(slug)}`, {
      method: "DELETE",
    }),
  exportProfileUrl: (slug: string, history = true) =>
    `${API_BASE}/api/profiles/${encodeURIComponent(slug)}/export?history=${history}`,
  openaiAccounts: () => request<{ active: string; accounts: { id: string; label: string; connected: boolean }[] }>("/api/setup/openai/accounts"),
  openaiLogin: (accountId: string) => request<ChatGPTLogin>("/api/setup/openai/login", {
    method: "POST", body: JSON.stringify({ account_id: accountId }),
  }),
  openaiLoginStatus: () => request<ChatGPTLogin>("/api/setup/openai/login"),
  openaiCancel: () => request<ChatGPTLogin>("/api/setup/openai/cancel", { method: "POST" }),
  openaiLogout: () => request<{ ok: boolean; detail: string }>("/api/setup/openai/logout", { method: "POST" }),
  openaiModels: (mode: AuthMode, apiKey: string, accountId: string) =>
    request<{ models: { id: string; name: string }[] }>("/api/setup/openai/models", {
      method: "POST", body: JSON.stringify({ mode, api_key: apiKey, account_id: accountId }),
    }),
  openaiBrowser: () => request<{ connected: boolean; detail: string }>("/api/setup/openai/browser"),
  /** Multipart upload — no JSON content-type, so not via `request`. */
  importProfile: async (file: File, name = ""): Promise<ProfileImportResult> => {
    const form = new FormData();
    form.append("file", file);
    form.append("name", name);
    const res = await fetch(`${API_BASE}/api/profiles/import`, { method: "POST", body: form });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        detail = String((await res.json())?.detail ?? detail);
      } catch {
        /* ignore */
      }
      throw new ApiError(res.status, detail);
    }
    return res.json() as Promise<ProfileImportResult>;
  },

  // ===== Setup page (first run) =====
  setupStatus: () => request<SetupStatus>("/api/setup/status"),
  setupSystem: () => request<{ checks: SystemCheck[] }>("/api/setup/system"),
  setupInstall: (component: SystemCheck["id"]) =>
    request<{ ok: boolean; log: string; checks: SystemCheck[] }>("/api/setup/install", {
      method: "POST",
      body: JSON.stringify({ component }),
    }),
  /** kind "full" = `claude auth login` (works with Chrome); "token" = setup-token. */
  setupLoginStart: (kind: "full" | "token" = "full") =>
    request<LoginStatus>("/api/setup/login/start", { method: "POST", body: JSON.stringify({ kind }) }),
  setupChrome: () => request<ChromeReadiness>("/api/setup/chrome"),
  setupLoginStatus: () => request<LoginStatus>("/api/setup/login/status"),
  setupLoginInput: (text: string) =>
    request<LoginStatus>("/api/setup/login/input", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  setupLoginCancel: () => request<LoginStatus>("/api/setup/login/cancel", { method: "POST" }),
  setupAuth: (mode: AuthMode, apiKey = "", oauthToken = "",
    options: { model?: string; fast_model?: string; account_id?: string } = {}) =>
    request<AuthCheck>("/api/setup/auth", {
      method: "POST",
      body: JSON.stringify({ mode, api_key: apiKey, oauth_token: oauthToken, ...options }),
    }),
  /** Multipart upload — no JSON content-type, so not via `request`. */
  setupResume: async (file: File): Promise<SetupInterview> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${API_BASE}/api/setup/resume`, { method: "POST", body: form });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        detail = String((await res.json())?.detail ?? detail);
      } catch {
        /* ignore */
      }
      throw new ApiError(res.status, detail);
    }
    return res.json() as Promise<SetupInterview>;
  },
  setupInterview: (message = "") =>
    request<SetupInterview>("/api/setup/interview", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  setupMarket: () => request<SetupInterview>("/api/setup/market", { method: "POST" }),
  setupSuggestCompanies: () =>
    request<SetupInterview>("/api/setup/companies/suggest", { method: "POST" }),
  setupVerifyCompanies: (companies: SetupCompany[]) =>
    request<SetupInterview>("/api/setup/companies/verify", {
      method: "POST",
      body: JSON.stringify({ companies }),
    }),
  premiumRecommendations: () =>
    request<PremiumRecommendations>("/api/premium/recommendations"),
  premiumQueue: (companies: string[], jobKeys: string[]) =>
    request<{ queued: { id: string }; usage: PremiumUsage }>("/api/premium/queue", {
      method: "POST",
      body: JSON.stringify({ companies, job_keys: jobKeys }),
    }),
  chromeCheck: () => request<ChromeCheck>("/api/chrome-claude/check"),
  premiumPending: () =>
    request<{ pending: { id: string; ad_hoc_companies: string[] }[] }>(
      "/api/chrome-claude/premium",
    ),
  setupPremium: (companies: string[]) =>
    request<{ queued: { id: string }; watcher_command: string; usage: PremiumUsage }>(
      "/api/setup/premium",
      { method: "POST", body: JSON.stringify({ companies }) },
    ),
  setupPreview: () => request<{ files: Record<string, string> }>("/api/setup/preview"),
  setupCommit: () =>
    request<{ written: string[]; configured: boolean }>("/api/setup/commit", { method: "POST" }),
  setupReset: () => request<SetupInterview>("/api/setup/reset", { method: "POST" }),
  /** Change a finished profile by chatting again (rebuilt from the saved files). */
  setupReopen: () => request<SetupInterview>("/api/setup/interview/reopen", { method: "POST" }),

  /** List jobs with filter params. Maps our `FilterState` to URL query params. */
  getJobs: (filters: Partial<FilterState> = {}) => {
    const params = new URLSearchParams();
    if (filters.min_score !== undefined) {
      params.set("min_score", String(filters.min_score));
    }
    if (filters.posted_within && filters.posted_within !== "all") {
      params.set("posted_within", String(filters.posted_within));
    }
    if (filters.location && filters.location !== "all") {
      params.set("location", filters.location);
    }
    if (filters.verdict && filters.verdict.size === 1) {
      // Single-select: pass as URL param so the server filters. Multi-
      // select happens client-side (less efficient, but works).
      params.set("verdict", Array.from(filters.verdict)[0]);
    }
    if (filters.status && filters.status.size === 1) {
      params.set("status", Array.from(filters.status)[0]);
    }
    if (filters.source && filters.source.size === 1) {
      params.set("source", Array.from(filters.source)[0]);
    }
    if (filters.company) {
      params.set("company", filters.company);
    }
    if (filters.starred_only) {
      params.set("starred_only", "true");
    }
    if (filters.q) {
      params.set("q", filters.q);
    }
    if (filters.sort) {
      params.set("sort", filters.sort);
    }
    return request<JobListResponse>(`/api/jobs?${params.toString()}`);
  },

  getJob: (key: string) => request<Job>(`/api/jobs/${encodeURIComponent(key)}`),

  patchJob: (key: string, patch: Partial<Job>) =>
    request<Job>(`/api/jobs/${encodeURIComponent(key)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  /** Stamp status=applied + applied_at=now. */
  markApplied: (key: string) =>
    request<Job>(`/api/jobs/${encodeURIComponent(key)}/apply`, {
      method: "POST",
    }),

  /** Toggle star. The backend doesn't have a dedicated endpoint — uses PATCH. */
  toggleStar: (key: string, starred: boolean) =>
    request<Job>(`/api/jobs/${encodeURIComponent(key)}`, {
      method: "PATCH",
      body: JSON.stringify({ starred }),
    }),

  /** Soft-discard: mark a job dismissed (not interested). Survives re-scrapes. */
  dismissJob: (key: string) =>
    request<Job>(`/api/jobs/${encodeURIComponent(key)}/dismiss`, {
      method: "POST",
    }),

  /** Hard-delete a job from the store. May reappear on next scrape if still live. */
  deleteJob: (key: string) =>
    request<{ deleted: number }>(`/api/jobs/${encodeURIComponent(key)}`, {
      method: "DELETE",
    }),

  generateResume: (key: string, family?: string) => {
    const qs = family ? `?family=${encodeURIComponent(family)}` : "";
    return request<ResumeResponse>(
      `/api/jobs/${encodeURIComponent(key)}/resume${qs}`,
      { method: "POST" },
    );
  },

  downloadResumeUrl: (key: string) =>
    `${API_BASE}/api/jobs/${encodeURIComponent(key)}/resume/download`,

  runPhase: (phase: string) =>
    request<RunResponse>(`/api/run/${encodeURIComponent(phase)}`, {
      method: "POST",
    }),

  getTaskStatus: () => request<TaskStatusResponse>("/api/tasks/current"),

  // --- spending + privacy ---
  budget: () => request<BudgetStatus>("/api/budget"),
  setBudget: (monthly_usd: number, mode: "warn" | "stop") =>
    request<BudgetStatus>("/api/budget", { method: "PUT", body: JSON.stringify({ monthly_usd, mode }) }),
  privacy: () => request<PrivacyInventory>("/api/privacy"),
  deleteAll: (confirm: string) =>
    request<{ removed: string[]; keys_cleared: string[] }>("/api/privacy/delete-all", {
      method: "POST",
      body: JSON.stringify({ confirm }),
    }),

  // --- in-app editors (no YAML) ---
  getProfileInfo: () => request<{ profile: Record<string, unknown> }>("/api/profile"),
  saveProfileInfo: (profile: Record<string, unknown>) =>
    request<{ saved: boolean }>("/api/profile", { method: "PUT", body: JSON.stringify({ profile }) }),
  getResume: () => request<{ resume: Record<string, unknown> }>("/api/resume"),
  saveResume: (resume: Record<string, unknown>, confirm = false) =>
    request<{ saved: boolean; warnings: string[] }>("/api/resume", {
      method: "PUT",
      body: JSON.stringify({ resume, confirm }),
    }),

  // --- cover letters, review changes, print view ---
  coverLetter: (key: string) =>
    request<CoverLetterResult>(`/api/jobs/${encodeURIComponent(key)}/cover-letter`, { method: "POST" }),
  coverLetterUrl: (key: string) =>
    `${API_BASE}/api/jobs/${encodeURIComponent(key)}/cover-letter/download`,
  resumeChanges: (key: string) =>
    request<ResumeChanges>(`/api/jobs/${encodeURIComponent(key)}/resume/changes`),
  resumeOriginal: (key: string) =>
    request<{ path: string }>(`/api/jobs/${encodeURIComponent(key)}/resume/original`, { method: "POST" }),
  resumeSpec: (key: string) => request<PrintSpec>(`/api/jobs/${encodeURIComponent(key)}/resume/spec`),

  // --- Jobi, the helper chat ---
  jobi: () => request<JobiState>("/api/jobi"),
  jobiReset: () => request<{ ok: boolean }>("/api/jobi/reset", { method: "POST" }),
  jobiApply: (id: string) =>
    request<JobiApplyResult>(`/api/jobi/proposals/${encodeURIComponent(id)}/apply`, { method: "POST" }),
  jobiDismiss: (id: string) =>
    request<{ ok: boolean }>(`/api/jobi/proposals/${encodeURIComponent(id)}/dismiss`, { method: "POST" }),
  /** Send a message; `onEvent` gets each streamed event (NDJSON lines). */
  jobiChat: async (message: string, page: string, onEvent: (e: JobiEvent) => void): Promise<void> => {
    const res = await fetch(`${API_BASE}/api/jobi/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, page }),
    });
    if (!res.ok || !res.body) {
      let detail = res.statusText;
      try {
        detail = String((await res.json())?.detail ?? detail);
      } catch {
        /* ignore */
      }
      throw new ApiError(res.status, detail);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let nl: number;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (line) onEvent(JSON.parse(line) as JobiEvent);
      }
    }
    if (buf.trim()) onEvent(JSON.parse(buf) as JobiEvent);
  },

  // --- Today screen + apply checklist ---
  today: () => request<TodayResponse>("/api/today"),
  /** Record that the apply page was opened (checklist step 3). */
  markOpened: (key: string) =>
    request<{ apply_opened_at: string; url: string }>(
      `/api/jobs/${encodeURIComponent(key)}/opened`,
      { method: "POST" },
    ),
  /** Follow-up nudge: "done" clears it, "snooze" pushes it out N days. */
  followUp: (body: { action: "done" | "snooze"; days?: number; job_key?: string; tracker_id?: string }) =>
    request<{ follow_up_at: string | null }>("/api/follow-ups", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getCompanies: () => request<CompaniesResponse>("/api/companies"),

  getConfig: () => request<Record<string, unknown>>("/api/config"),

  /** Preview the bulk-resume action — returns the FULL list (up to 100)
   *  of eligible jobs, each with a stable `key`, company, title, and
   *  score. The dialog renders this list with per-job checkboxes so the
   *  user can pick exactly which ones to render.
   *
   *  By default the server filters to apply-verdict jobs (backward-compat).
   *  Pass `verdicts: ["apply", "consider"]` and/or `minScore: 70` (0-100)
   *  to broaden the eligible list to match the on-screen verdict filter. */
  previewResumes: (opts?: { verdicts?: string[]; minScore?: number }) =>
    request<{
      count: number;
      jobs: { key: string; company: string; title: string; score: number }[];
      max_per_run: number;
      verdicts: string[];
      min_score: number | null;
    }>(`/api/resumes/preview${_resumeQuery(opts)}`),

  /** Kick off the `resumes` phase.
   *
   *  Two selection modes (mirroring the backend):
   *    - `jobs` non-empty → render exactly those keys (bypasses
   *      verdict + min_score + max-per-run cap).
   *    - Otherwise → filter-based with `verdicts` + `minScore`. */
  runResumesBatch: (opts?: {
    verdicts?: string[];
    minScore?: number;
    jobs?: string[];
  }) =>
    request<RunResponse>(`/api/run/resumes${_resumeQuery(opts)}`, {
      method: "POST",
    }),

  // ===== chrome-claude (browser search) =====

  /** Targets + posting-date options for the Run Chrome Claude modal. */
  chromeClaudePreview: () =>
    request<ChromeClaudePreview>("/api/chrome-claude/preview"),

  /** Queue a browser-search run; returns the queued request record.
   *
   *  This only ENQUEUES — a Claude Code watcher loop drives the browser
   *  and imports the results. `companies` only applies to the selected
   *  portion of the scope. */
  runChromeClaude: (opts: {
    scope: ChromeClaudeScope;
    companies?: string[];
    postedWithin?: number | null;
    scoreAfter?: boolean;
    adHocCompanies?: string[];
    extraNotes?: string;
  }) => {
    const params = new URLSearchParams();
    params.set("scope", opts.scope);
    for (const c of opts.companies ?? []) params.append("company", c);
    for (const c of opts.adHocCompanies ?? [])
      params.append("ad_hoc_company", c);
    if (opts.postedWithin != null) {
      params.set("posted_within", String(opts.postedWithin));
    }
    if (opts.scoreAfter) params.set("score_after", "true");
    if (opts.extraNotes) params.set("extra_notes", opts.extraNotes);
    return request<ChromeClaudeRequest>(
      `/api/chrome-claude/run?${params.toString()}`,
      { method: "POST" },
    );
  },

  /** Poll the queue state (newest first) for the status chip. */
  chromeClaudeStatus: () =>
    request<ChromeClaudeStatusResponse>("/api/chrome-claude/status"),

  /** Parse a free-text request into a proposed run via gpt-4o-mini. */
  chromeClaudeParse: (text: string) =>
    request<ChromeClaudeParseResult>("/api/chrome-claude/parse", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),

  // ===== Track tab (built-in data/tracker.db) =====

  /** List tracked applications with filters. */
  trackerJobs: (params: TrackerFilters = {}) => {
    const qs = _trackerQuery(params);
    return request<TrackerJobsResponse>(
      `/api/tracker/jobs${qs ? `?${qs}` : ""}`,
    );
  },

  /** URL for the filtered CSV export (open in a new tab to download). */
  trackerCsvUrl: (params: TrackerFilters = {}) => {
    const qs = _trackerQuery(params);
    return `${API_BASE}/api/tracker/jobs.csv${qs ? `?${qs}` : ""}`;
  },

  trackerStats: () => request<TrackerStats>("/api/tracker/stats"),

  trackerSetStatus: (id: string, status: string) =>
    request<{ ok: boolean; status: string }>(
      `/api/tracker/jobs/${encodeURIComponent(id)}/status`,
      { method: "POST", body: JSON.stringify({ status }) },
    ),

  trackerToggleStar: (id: string) =>
    request<{ ok: boolean; starred: number }>(
      `/api/tracker/jobs/${encodeURIComponent(id)}/star`,
      { method: "POST" },
    ),

  trackerToggleHide: (id: string) =>
    request<{ ok: boolean; hidden: number }>(
      `/api/tracker/jobs/${encodeURIComponent(id)}/hide`,
      { method: "POST" },
    ),

  trackerSetNotes: (id: string, notes: string) =>
    request<{ ok: boolean }>(
      `/api/tracker/jobs/${encodeURIComponent(id)}/notes`,
      { method: "POST", body: JSON.stringify({ notes }) },
    ),

  trackerDelete: (id: string) =>
    request<{ ok: boolean }>(`/api/tracker/jobs/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),

  trackerBulkStatus: (ids: string[], status: string) =>
    request<{ updated: number }>("/api/tracker/bulk/status", {
      method: "POST",
      body: JSON.stringify({ ids, status }),
    }),

  trackerResumeDownloadUrl: (id: string) =>
    `${API_BASE}/api/tracker/jobs/${encodeURIComponent(id)}/resume/download`,
};

/** Tracker-tab filter params (mirror /api/tracker/jobs query args). */
export interface TrackerFilters {
  search?: string;
  location?: string;
  verdict?: string;
  status?: string;
  company?: string;
  sort?: string;
  hidden?: string;
}

/** Build the query string for the tracker endpoints; drops "all"/empty. */
function _trackerQuery(params: TrackerFilters): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v && v !== "all") q.set(k, v);
  }
  return q.toString();
}

/** Build the query string shared by /api/resumes/preview and /api/run/resumes.
 *
 *  Both endpoints accept `verdict`, `min_score`, and (for run) `jobs`.
 *  `min_score` is on the 0-100 UI scale; the server divides by 10. */
function _resumeQuery(opts?: {
  verdicts?: string[];
  minScore?: number;
  jobs?: string[];
}): string {
  if (!opts) return "";
  const params = new URLSearchParams();
  for (const v of opts.verdicts ?? []) {
    params.append("verdict", v);
  }
  if (opts.minScore !== undefined) {
    params.set("min_score", String(opts.minScore));
  }
  for (const j of opts.jobs ?? []) {
    params.append("jobs", j);
  }
  const s = params.toString();
  return s ? `?${s}` : "";
}

// ===== SSE stream =====

/** Open a server-sent events stream of pipeline progress.
 *
 * Returns the underlying EventSource so the caller can `.close()` on
 * unmount. Callers attach `onmessage` / event-named handlers themselves.
 */
export function openEventStream(
  onProgress: (e: ProgressEvent) => void,
  onError?: (e: Event) => void,
): EventSource {
  const es = new EventSource(`${API_BASE}/api/stream`);
  es.addEventListener("progress", (raw) => {
    try {
      const data = JSON.parse((raw as MessageEvent).data) as ProgressEvent;
      onProgress(data);
    } catch {
      /* malformed — drop */
    }
  });
  if (onError) es.onerror = onError;
  return es;
}

export interface ChatGPTLogin {
  state: "idle" | "running" | "done" | "error";
  message: string;
  auth_url: string;
  account_id: string;
}
