// IncidentLens v2 API client.
// Base URL: VITE_API_URL if set (production), else '/api' — Vite dev/preview
// proxies /api to the local backend (127.0.0.1:8000), so the app also works
// through a dev tunnel with only the frontend port exposed.
// Auth: JWT bearer token in localStorage; 401 clears it and forces login.

export interface TimelineEvent {
  t: number
  type: string
  source: string
  message: string
  value?: number
}

export interface Citation {
  doc_id: string
  kind: string
  title: string
  text: string
}

export interface Hypothesis {
  id: string
  title: string
  confidence: number
  explanation: string
  evidence: TimelineEvent[]
  counter_evidence: string[]
  checks_passed: string[]
  checks_failed: string[]
  citations: Citation[]
  action: { type: string; title: string; detail: string; risk: string }
}

export interface Recommendation {
  type: string
  title: string
  detail: string
  risk: string
  status: string
  approved_by: string | null
}

export interface Investigation {
  timeline: TimelineEvent[]
  hypotheses: Hypothesis[]
  rca: {
    hypothesis_id: string | null
    title: string
    confidence: number
    needs_human_review: boolean
    summary: string
    citations: Citation[]
    evidence: TimelineEvent[]
  }
  citations: Citation[]
  llm_mode: string
  simulated_data: boolean
}

export interface AuditEvent {
  actor: string
  action: string
  detail: string
  created_at: string
}

export interface Incident {
  id: string
  title: string
  service: string
  severity: string
  status: string
  alert: string
  scenario_key: string | null
  org_id?: string
  user_id?: string
  monitor_id?: string | null
  investigation: Investigation | null
  recommendation: Recommendation | null
  created_at: string
  audit?: AuditEvent[]
}

export interface User {
  id: string
  email: string
  name: string
  created_at: string
}

export interface Org {
  id: string
  name: string
  created_at: string
  role: string
}

export interface Member {
  id: string
  email: string
  name: string
  role: string
}

export interface InviteResult {
  token: string
  status: string
  email_sent: boolean
  message: string
  email?: string
  role?: string
}

export interface MonitorCheck {
  id: number
  monitor_id: string
  status_code: number | null
  latency_ms: number | null
  ok: boolean
  error: string | null
  checked_at: string | null
}

export interface Monitor {
  id: string
  org_id: string
  name: string
  url: string
  interval_seconds: number
  failure_threshold: number
  consecutive_failures: number
  last_status: 'up' | 'down' | 'error' | null
  last_latency_ms: number | null
  last_checked_at: string | null
  is_active: boolean
  created_at: string
  checks?: MonitorCheck[]
}

export interface CheckNowResult {
  check: MonitorCheck
  monitor: Monitor
  incident: Incident | null
}

export interface BillingStatus {
  org_id: string
  plan: 'free' | 'pro'
  month: string
  usage: {
    investigations_used: number
    investigations_limit: number
    monitors_used: number
    monitors_limit: number | null
  }
  limits: { monitors: number | null; investigations_per_month: number }
  stripe_configured: boolean
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: User
  org: Org
}

export interface MeResponse {
  user: User
  orgs: Org[]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const API = import.meta.env.VITE_API_URL ?? '/api'
const TOKEN_KEY = 'incidentlens_token'
const ORG_KEY = 'incidentlens_org'

export const tokenStore = {
  get(): string | null {
    return localStorage.getItem(TOKEN_KEY)
  },
  set(token: string) {
    localStorage.setItem(TOKEN_KEY, token)
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(ORG_KEY)
  },
}

export const orgStore = {
  get(): Org | null {
    try {
      const raw = localStorage.getItem(ORG_KEY)
      return raw ? (JSON.parse(raw) as Org) : null
    } catch {
      return null
    }
  },
  set(org: Org) {
    localStorage.setItem(ORG_KEY, JSON.stringify(org))
  },
}

/** Called when the API returns 401 — the app clears the session and goes to login. */
let onUnauthorized: (() => void) | null = null
export function setOnUnauthorized(fn: (() => void) | null) {
  onUnauthorized = fn
}

function parseErrorDetail(text: string): string {
  try {
    const parsed = JSON.parse(text) as { detail?: unknown }
    if (typeof parsed.detail === 'string') return parsed.detail
    if (parsed.detail) return JSON.stringify(parsed.detail)
  } catch {
    // not JSON — fall through
  }
  return text || 'Request failed'
}

async function call<T>(
  path: string,
  method = 'GET',
  body?: unknown,
  opts: { auth?: boolean } = {},
): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (opts.auth !== false) {
    const token = tokenStore.get()
    if (token) headers['Authorization'] = `Bearer ${token}`
  }
  let res: Response
  try {
    res = await fetch(`${API}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    // fetch threw: backend down, or the response was blocked (e.g. a
    // server error returned without CORS headers). Either way the API
    // did not answer this request.
    throw new ApiError(
      0,
      'API did not respond — is the backend running? (A server error can also surface this way.)',
    )
  }
  if (res.status === 401) {
    tokenStore.clear()
    onUnauthorized?.()
    throw new ApiError(401, 'Session expired — please sign in again.')
  }
  if (res.status === 204) return undefined as T
  if (!res.ok) {
    const text = await res.text()
    throw new ApiError(res.status, parseErrorDetail(text))
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () =>
    call<{ status: string; version: string; llm_mode: string; simulated_data: boolean }>(
      '/health',
      'GET',
      undefined,
      { auth: false },
    ),
  ready: () =>
    call<{ status: string }>('/ready', 'GET', undefined, { auth: false }),

  // --- Auth ---
  register: (email: string, password: string, name: string) =>
    call<AuthResponse>('/auth/register', 'POST', { email, password, name }, { auth: false }),
  login: (email: string, password: string) =>
    call<AuthResponse>('/auth/login', 'POST', { email, password }, { auth: false }),
  changePassword: (current_password: string, new_password: string) =>
    call<{ status: string; message: string }>('/auth/change-password', 'POST', {
      current_password,
      new_password,
    }),
  me: () => call<MeResponse>('/auth/me'),

  // --- Orgs ---
  listOrgs: () => call<Org[]>('/orgs'),
  createOrg: (name: string) => call<Org>('/orgs', 'POST', { name }),
  switchOrg: (orgId: string) => call<AuthResponse>(`/orgs/${orgId}/switch`, 'POST'),
  listMembers: (orgId: string) => call<Member[]>(`/orgs/${orgId}/members`),
  invite: (orgId: string, email: string, role: string) =>
    call<InviteResult>(`/orgs/${orgId}/invite`, 'POST', { email, role }),

  // --- Billing ---
  billing: () => call<BillingStatus>('/billing'),
  checkout: (success_url: string, cancel_url: string) =>
    call<{ checkout_url: string; session_id: string }>('/billing/checkout', 'POST', {
      success_url,
      cancel_url,
    }),

  // --- Monitors ---
  listMonitors: () => call<Monitor[]>('/monitors'),
  createMonitor: (payload: {
    name: string
    url: string
    interval_seconds: number
    failure_threshold: number
  }) => call<Monitor>('/monitors', 'POST', payload),
  getMonitor: (id: string) => call<Monitor>(`/monitors/${id}`),
  updateMonitor: (
    id: string,
    payload: Partial<{
      name: string
      url: string
      interval_seconds: number
      failure_threshold: number
      is_active: boolean
    }>,
  ) => call<Monitor>(`/monitors/${id}`, 'PATCH', payload),
  deleteMonitor: (id: string) => call<void>(`/monitors/${id}`, 'DELETE'),
  checkMonitorNow: (id: string) =>
    call<CheckNowResult>(`/monitors/${id}/check`, 'POST'),

  // --- Incidents ---
  listIncidents: () => call<Incident[]>('/incidents'),
  createIncident: (payload: {
    title: string
    service: string
    severity: string
    alert: string
  }) => call<Incident>('/incidents', 'POST', payload),
  getIncident: (id: string) => call<Incident>(`/incidents/${id}`),
  investigate: (id: string) => call<Incident>(`/incidents/${id}/investigate`, 'POST'),
  approve: (id: string, reason: string, decided_by?: string) =>
    call<Incident>(`/incidents/${id}/approve`, 'POST', { decided_by, reason }),
  reject: (id: string, reason: string, decided_by?: string) =>
    call<Incident>(`/incidents/${id}/reject`, 'POST', { decided_by, reason }),
}

export function formatApiError(e: unknown): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.message
  return String(e)
}
