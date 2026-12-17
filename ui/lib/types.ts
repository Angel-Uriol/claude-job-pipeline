// TypeScript interfaces mirroring the FastAPI backend's pydantic models.
//
// Backend source of truth: job_pipeline/ui/server.py + job_pipeline/models.py.
// When you add a field to a Job in Python, add it here too.

// ===== filter values =====

export type Verdict = "apply" | "consider" | "skip";

export type Status =
  | "new"
  | "pending"
  | "applied"
  | "resume_only"
  | "assessment_passed"
  | "rejected"
  | "auto_rejected"
  | "dead"
  | "mismatch"
  | "skipped"
  | "excluded"
  | "dismissed";

export type Source =
  | "greenhouse"
  | "lever"
  | "ashby"
  | "remoteok"
  | "jsearch"
  | "chrome_claude"
  | "chrome_openai"
  | "manual";

export type LocationFilter = "preferred" | "remote" | "preferred_or_remote" | "all";

export type PostedWithin = 8 | 15 | 23 | 30 | 60 | "all";

// ===== tracker (Track tab — backed by the built-in SQLite tracker) =====

/** The 12 application states the tracker recognizes. */
export type TrackStatus =
  | "new"
  | "to_apply"
  | "applied"
  | "recruiter_screen"
  | "phone_screen"
  | "take_home"
  | "onsite"
  | "offer"
  | "rejected"
  | "auto_rejected"
  | "withdrawn"
  | "skip";

export const TRACK_STATUSES: TrackStatus[] = [
  "new",
  "to_apply",
  "applied",
  "recruiter_screen",
  "phone_screen",
  "take_home",
  "onsite",
  "offer",
  "rejected",
  "auto_rejected",
  "withdrawn",
  "skip",
];

/** A row from the tracker DB (mirrors tracker_db.serialize_job). */
export interface TrackedJob {
  id: string;
  company: string;
  role: string;
  role_tier: string | null;
  role_category: string | null;
  job_id: string | null;
  location: string | null;
  location_pass: string | null;
  posted: string | null;
  level: string | null;
  salary: string | null;
  h1b: string | null;
  url: string | null;
  fit_score: number | null;
  fit_breakdown: {
    stack: number | null;
    level: number | null;
    function: number | null;
    bridgeability: number | null;
    desirability: number | null;
  };
  verdict: string | null;
  bridge_notes: string | null;
  key_requirements: string[];
  key_nice_to_haves: string[];
  full_jd_text: string | null;
  resume_number: number | null;
  resume_variant: string | null;
  starred: number; // 0 | 1
  status: TrackStatus;
  notes: string | null;
  applied_at: string | null;
  added_at: string | null;
  hidden: number; // 0 | 1
  resume_file_path: string | null;
  follow_up_at?: string | null;   // when to nudge the recruiter; null = done
  cover_letter_path?: string | null;
}

export interface TrackerJobsResponse {
  jobs: TrackedJob[];
  tracker_ready: boolean;
}

export interface TrackerStats {
  total: number;
  by_status: Record<string, number>;
  by_verdict: Record<string, number>;
  by_company: Record<string, number>;
  applied_count: number;
  hidden_count: number;
  tracker_ready: boolean;
}

// ===== job =====

/** Per-axis sub-scores from deep-fit. Each is on the 1.0–10.0 scale. */
export interface ScoreResult {
  stack: number;
  level: number;
  function: number;
  bridgeability: number;
  desirability: number;
}

/** One Job as returned by /api/jobs. The backend adds `key` and
 *  `fit_score_pct` (0-100 view of fit_score) to its `_job_to_ui`. */
export interface Job {
  // identity
  key: string;                    // stable lookup key for URLs
  company: string;
  job_id: string | null;
  title: string;
  team: string | null;
  source: Source;

  // posting metadata
  url: string;
  location: string;
  location_kind?: "preferred" | "remote" | "other" | "unknown";
  posted_date: string | null;     // ISO 8601
  discovered_at: string;          // ISO 8601
  days_since_posted: number | null;

  // raw / extracted
  description: string;
  extracted: Record<string, unknown> | null;

  // scoring
  pre_filter_verdict: "pass" | "skip" | null;
  pre_filter_reason: string | null;
  fit_score: number | null;       // 1.0–10.0 (backend-native scale)
  fit_score_pct: number | null;   // 0–100 (UI-friendly)
  fit_verdict: Verdict | null;
  fit_justification: string | null;
  fit_subscores: ScoreResult | null;
  fit_reasons?: string[];         // plain-language "why it fits" (≤3)
  fit_gaps?: string[];            // plain-language "what's missing" (≤2)
  cover_letter_path?: string | null;
  apply_opened_at?: string | null;
  follow_up_at?: string | null;
  checklist?: ChecklistStep[];
  honest_bridge_notes: string | null;

  // target-company overlay (your target_companies.yaml)
  is_target_company: boolean;
  target_tier: number | null;   // 1 (strongest) .. 5

  // lifecycle
  status: Status;
  resume_path: string | null;
  applied_at: string | null;
  notes: string | null;
  starred: boolean;
}

// ===== responses =====

export interface StateResponse {
  counts: {
    total: number;
    apply: number;
    consider: number;
    skipped: number;
    applied: number;
    starred: number;
  };
  last_refreshed: string | null;
  pipeline_running: string | null;     // phase name when running
  last_run_phase: string | null;
  last_run_error: string | null;
}

export interface JobListResponse {
  jobs: Job[];
  total: number;
}

export interface RunResponse {
  started: string;
  task_id: string;
}

export interface TaskStatusResponse {
  task_id: string;
  running: string | null;
  last_run_phase: string | null;
  last_run_at: string | null;
  last_run_error: string | null;
  last_run_result: Record<string, unknown>;
}

export interface ResumeResponse {
  path: string;
}

// ===== SSE event =====

/** Progress event from the pipeline runner. Matches runner.ProgressEvent
 *  exactly — `phase`+`message` are always present, `i/total/item` are
 *  optional and only set inside per-job loops. */
export interface ProgressEvent {
  phase: string;
  message: string;
  i: number | null;
  total: number | null;
  item: string | null;
  extra: Record<string, unknown>;
}

// ===== companies =====

export interface CompanyEntry {
  name: string;
  slug?: string;
  careers_url?: string;
  platform?: string;
}

export interface CompaniesResponse {
  greenhouse: CompanyEntry[];
  lever: CompanyEntry[];
  no_api: CompanyEntry[];
  excluded: string[];
  dead: string[];
}

// ===== chrome-claude (browser search) =====

export type ChromeClaudeScope = "selected" | "new" | "mix";

export interface ChromeClaudeTarget {
  name: string;
  careers_url: string;
  platform: string;
}

export interface ChromeClaudePostedOption {
  label: string;
  value: number | null;
}

/** GET /api/chrome-claude/preview — what the modal offers. */
export interface ChromeClaudePreview {
  selected: ChromeClaudeTarget[]; // real companies with a careers page
  new: ChromeClaudeTarget[]; // linkedin_search_* discovery entries
  posted_within_options: ChromeClaudePostedOption[];
  batch_size: number; // companies per batch
  max_parallel_batches: number; // batches (tabs) in flight at once
}

/** POST /api/chrome-claude/parse — a proposed run parsed from free text. */
export interface ChromeClaudeParseResult {
  scope: ChromeClaudeScope;
  companies: string[]; // matched to tracked no_api companies
  ad_hoc_companies: string[]; // named but not tracked — watcher finds careers page
  posted_within: number | null;
  score_after: boolean;
  extra_notes: string;
}

/** One queued run. Mirrors a record in data/chrome_runs/. */
export interface ChromeClaudeRequest {
  id: string;
  scope: ChromeClaudeScope;
  companies: string[];
  ad_hoc_companies: string[];
  extra_notes: string;
  posted_within: number | null;
  score_after: boolean;
  status: "pending" | "running" | "done" | "error";
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  summary: Record<string, unknown> | string | null;
  error: string | null;
}

export interface ChromeClaudeStatusResponse {
  requests: ChromeClaudeRequest[];
}

// ===== UI-local filter state =====

/** What the filter bar holds. Persisted to URL search params. */
export interface FilterState {
  posted_within: PostedWithin;
  location: LocationFilter;
  min_score: number;             // 0..100
  verdict: Set<Verdict>;
  status: Set<Status>;
  source: Set<Source>;
  company: string | null;
  starred_only: boolean;
  show_dismissed: boolean;       // when false (default), hide status=dismissed rows
  q: string;
  sort: string;                  // "fit_score:desc" etc.
}

// ===== setup (first-run questionnaire) =====

export type AuthMode = "api_key" | "claude_code" | "openai_api" | "chatgpt";

export interface MarketJob {
  company: string;
  title: string;
  url: string;
  location: string;
  score?: number;
  reason?: string;
}

export interface SetupMessage {
  role: "assistant" | "user";
  text: string;
  options: string[];
  multi: boolean;
  kind: "text" | "upload" | "market" | "note";
  jobs: MarketJob[];
}

export type SetupPhase =
  | "start" | "upload" | "round1" | "market1" | "round2" | "market2" | "round3" | "done";

export interface SetupCompany {
  name: string;
  tier: number;
  why?: string;
  careers_url?: string;
  aliases?: string[];
  selected?: boolean;
  platform?: "greenhouse" | "lever" | "ashby" | null;
  slug?: string | null;
  jobs?: number;
}

export interface SetupInterview {
  messages: SetupMessage[];
  draft: Record<string, unknown>;
  missing: { field: string; label: string }[];
  required_total: number;
  optional: Record<string, string>;
  done: boolean;
  phase: SetupPhase;
  round: number;
  round_names: Record<string, string>;
  resume_mode: "unknown" | "upload" | "build";
  resume: { parsed: boolean; name: string | null; roles: number; bullets: number };
  companies: SetupCompany[];
}

export interface SetupStatus {
  configured: boolean;
  profile_dir: string;
  auth: {
    mode: AuthMode;
    connected: boolean;
    api_key_preview: string;
    openai_model: string;
    openai_fast_model: string;
    cli: { cli_found: boolean; cli_path: string | null; oauth_token_env: boolean };
  };
  interview: SetupInterview;
}

export interface SystemCheck {
  id: "node" | "renderer" | "claude_cli" | "chrome" | "chrome_extension";
  label: string;
  ok: boolean;
  detail: string;
  installable: boolean;
  optional: boolean;
  /** One plain sentence: what it's for. */
  why: string;
  /** "required" for the app, "chrome" for premium searches only. */
  group: "required" | "chrome";
  /** Where to get it when it can't be installed with one click. */
  url: string;
  /** Can't continue without it. */
  blocks: boolean;
}

export interface LoginStatus {
  state: "idle" | "running" | "done" | "error";
  message: string;
  auth_url: string | null;
  prompt: string | null;
  output: string;
}

export interface AuthCheck {
  auth_mode: AuthMode;
  model: string;
  ok: boolean;
  detail: string;
}

// ===== profiles (one complete memory per person) =====

export interface ProfileSummary {
  slug: string;
  name: string;
  active: boolean;
  configured: boolean;
  chat_started: boolean;
  tracked_jobs: number;
  applied: number;
  created_at: string | null;
  demo?: boolean;
}

export interface ProfilesResponse {
  profiles: ProfileSummary[];
  active: string | null;
  switching_enabled: boolean;
}

export interface ProfileImportResult extends ProfileSummary {
  mode: "restore" | "smart";
  restored?: { jobs: number; contacts: number };
}

// ===== premium advisor =====

export interface PremiumRec {
  kind: "company" | "job";
  company: string;
  signal: "no_board" | "dry_board" | "thin_jd" | "visa_unknown";
  priority: "high" | "medium" | "low";
  reason: string;
  job_key?: string;
  title?: string;
  url?: string;
  careers_url?: string;
}

export interface PremiumUsage {
  mode: "api_key" | "claude_code";
  warn: boolean;
  text: string;
}

export interface PremiumRecommendations {
  recommendations: PremiumRec[];
  estimate: { usd_low: number; usd_high: number; companies: number; jobs: number };
  usage: PremiumUsage;
  pending: { id: string; ad_hoc_companies: string[]; job_urls?: string[] }[];
}

// ===== Today screen (GET /api/today) =====

export interface ChecklistStep {
  id: "resume" | "cover_letter" | "open" | "applied" | "follow_up" | "interview";
  label: string;
  done: boolean;
  optional?: boolean;
  due_at?: string | null;
  due_now?: boolean;
}

export interface TodayMatch {
  key: string;
  company: string;
  title: string;
  location: string;
  url: string;
  score: number | null;
  label: string;
  reasons: string[];
  gaps: string[];
  steps: ChecklistStep[];
  next_step: ChecklistStep | null;
  is_new: boolean;
  has_resume: boolean;
}

export interface TodayWaiting {
  kind: "follow_up" | "resume_not_sent" | "interview";
  company: string;
  title: string;
  detail: string;
  job_key?: string;
  tracker_id?: string;
  due_at?: string;
}

export interface BudgetStatus {
  provider: "claude" | "openai";
  cost_complete: boolean;
  usage_url: string;
  spent_usd: number;
  budget_usd: number;
  mode: "warn" | "stop";
  month: string;
  subscription: boolean;
  over?: boolean;
  remaining_usd?: number | null;
  by_feature?: Record<string, number>;
}

export interface PrivacyInventory {
  profiles: { name: string; slug: string }[];
  folders: { path: string; exists: boolean; bytes: number }[];
  keys: string[];
  pinned: boolean;
}

export interface SearchReport {
  status: "running" | "complete" | "partial";
  started_at: string;
  finished_at: string | null;
  new_jobs: number;
  reviewed_sources?: number;
  source_count?: number;
  sources: { name: string; url?: string; status: string; detail?: string }[];
  stages: Record<string, { status: string; detail?: string }>;
}

export interface TodayResponse {
  last_search?: SearchReport | null;
  matches: TodayMatch[];
  waiting: TodayWaiting[];
  total_open: number;
  applied_count: number;
  budget: BudgetStatus | null;
}

// ===== cover letters + review changes + print =====

export interface CoverLetterResult {
  path: string;
  warnings: string[];
}

export interface BulletChange {
  id: string;
  where: string;
  before: string;
  after: string;
  changed: boolean;
  numbers_kept: boolean;
}

export interface ResumeChanges {
  tailored: boolean;
  changes: {
    summary: { before: string; after: string; changed: boolean };
    bullets: BulletChange[];
    skills: { before: string[]; after: string[] };
  } | null;
}

export interface PrintSpec {
  company: string;
  title: string;
  resume: Record<string, unknown>;
  cover_letter: {
    header: { name: string; email: string; phone?: string; linkedin?: string; location?: string };
    date: string;
    title: string;
    greeting: string;
    paragraphs: string[];
    closing: string;
  } | null;
}

// ===== Jobi (helper chat) =====

export type JobiCardKind =
  | "update_profile"
  | "update_resume"
  | "set_companies"
  | "update_search_settings"
  | "start_search"
  | "start_premium_search"
  | "clear_chrome_queue"
  | "run_command";

export interface JobiCard {
  id: string;
  kind: JobiCardKind;
  title: string;
  summary: string;
  before: unknown;
  after: unknown;
  payload: Record<string, unknown>;
  warnings: string[];
  status: "pending" | "applied" | "dismissed" | "failed";
  result: string;
  created_at: string;
}

export interface JobiMessage {
  role: "user" | "assistant" | "note";
  text: string;
  ts?: string;
  cards?: string[];
  handoff?: string;
  cost_usd?: number;
}

export interface JobiState {
  history: JobiMessage[];
  cards: JobiCard[];
  model: string;
  demo: boolean;
  auth_mode: string;
  busy: boolean;
}

export type JobiEvent =
  | { type: "status"; text: string }
  | { type: "text"; text: string }
  | { type: "proposal"; card: JobiCard }
  | { type: "handoff"; text: string }
  | { type: "done"; cost_usd: number; text: string }
  | { type: "error"; text: string };

export interface JobiApplyResult {
  message: string;
  card: JobiCard;
  client_action?: { run: string };
  ok?: boolean;
  log?: string;
  changed?: string;
}

// ===== Chrome searches (Claude in Chrome) =====

export interface ChromeReadiness {
  cli_found: boolean;
  /** Full Claude sign-in (`claude auth login`), needed for Chrome. */
  signed_in: boolean;
  account: string;
  plan: string;
  /** null = Chrome's folder wasn't found (unknown). */
  extension_installed: boolean | null;
  extension_url: string;
}

export interface ChromeCheck {
  connected: boolean;
  detail: string;
  code?: "" | "chrome_not_connected" | "chrome_needs_login" | "claude_cli_missing";
  account?: string;
}
