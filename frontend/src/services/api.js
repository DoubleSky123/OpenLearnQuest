const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

function getToken() {
  return localStorage.getItem("olq_token");
}

export async function request(method, path, body, signal) {
  const headers = { "Content-Type": "application/json" };
  const token = getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    signal,
    body: body ? JSON.stringify(body) : undefined,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Request failed" }));
    // a 422 carries a list of field errors: show their messages, not "[object Object]"
    const detail = Array.isArray(err.detail)
      ? err.detail.map((d) => d?.msg).filter(Boolean).join("; ")
      : err.detail;
    // code and data: a refusal the page can offer a choice for (the learning map's 409)
    throw Object.assign(new Error(detail || "Request failed"), { status: res.status, code: err.code, data: err });
  }
  return res.json();
}

// Auth
export const authApi = {
  register: (email, username, password) =>
    request("POST", "/api/auth/register", { email, username, password }),
  login: (email, password) =>
    request("POST", "/api/auth/login", { email, password }),
  me: () => request("GET", "/api/auth/me"),
  completeOnboarding: (moduleId) =>
    request("PATCH", "/api/auth/me/onboarding", { module_id: moduleId }),
};

// Progress
export const progressApi = {
  getXP: () => request("GET", "/api/progress/xp"),
  addXP: (amount) => request("POST", "/api/progress/xp", { amount }),
  getStats: () => request("GET", "/api/progress/stats"),

  createSession: (module_id, mode) =>
    request("POST", "/api/progress/sessions", { module_id, mode }),
  completeSession: (session_id, body) =>
    request("PATCH", `/api/progress/sessions/${session_id}/complete`, body ?? undefined),
  recordAttempt: (session_id, data) =>
    request("POST", `/api/progress/sessions/${session_id}/attempts`, data),

  getMistakes: (source) =>
    request("GET", `/api/progress/mistakes${source ? `?source=${source}` : ""}`),
  addMistake: (data) => request("POST", "/api/progress/mistakes", data),
  clearMistakes: () => request("DELETE", "/api/progress/mistakes"),

  getLeaderboard: () => request("GET", "/api/progress/leaderboard"),
};


// Emotion inference
export const emotionApi = {
  inferBehavior: (signals) => request("POST", "/api/emotion/infer-behavior", signals),
  // questionTitle lets the backend read the persisted conversation (label stays traceable)
  inferChat: (sessionId, messages, questionTitle = null) =>
    request("POST", "/api/emotion/infer-chat", { session_id: sessionId, messages, question_title: questionTitle }),
  logSelfReport: (emotion, sessionId) =>
    request("POST", "/api/emotion/log-self-report", { emotion, session_id: sessionId }),
};

// Game Master (multi-agent learning system)
export const gameMasterApi = {
  startSession: (moduleId, mode, emotion = "engaged", operation = null) =>
    request("POST", "/api/gm/session/start", { module_id: moduleId, mode, emotion, operation }),

  recordResult: (sessionId, operation, questionId, questionNumber, passed, errorCount, timeMs, telemetry = {}) =>
    request("POST", "/api/gm/session/record", {
      session_id: sessionId, operation, question_id: questionId,
      question_number: questionNumber, passed, error_count: errorCount,
      time_ms: timeMs,
      intra_difficulty: telemetry.intraDifficulty ?? null,
      scaffold_level: telemetry.scaffoldLevel ?? null,
      emotion: telemetry.emotion ?? null,
      variant: telemetry.variant ?? null,
      // the server clamps this to the type it served (mastery = a perfect ordering pass)
      question_type: telemetry.questionType ?? null,
      purpose: telemetry.purpose ?? null,      // a review never changes mastery
    }),

  nextQuestion: (sessionId, operation, questionId, questionNumber, passed, errorCount, timeMs, emotion, skipRecord = false, plannedQuestions = 3, pinnedOperation = null, telemetry = {}) =>
    request("POST", "/api/gm/session/next", {
      session_id: sessionId, operation, question_id: questionId,
      question_number: questionNumber, passed, error_count: errorCount,
      time_ms: timeMs, emotion, skip_record: skipRecord, planned_questions: plannedQuestions,
      pinned_operation: pinnedOperation,
      intra_difficulty: telemetry.intraDifficulty ?? null,
      scaffold_level: telemetry.scaffoldLevel ?? null,
      question_type: telemetry.questionType ?? null,
      variant: telemetry.variant ?? null,
      purpose: telemetry.purpose ?? null,
      // the client already shows a prefetched question: the server records, no new question
      prefetched: telemetry.prefetched ?? false,
    }),

  prefetchNext: (sessionId, lastOperation, emotion, pinnedOperation = null, currentQuestionId = null) =>
    request("POST", "/api/gm/session/prefetch", { session_id: sessionId, last_operation: lastOperation, emotion, pinned_operation: pinnedOperation, current_question_id: currentQuestionId }),

  levelUp: (sessionId, operation, emotion = "engaged") =>
    request("POST", "/api/gm/session/level-up", { session_id: sessionId, operation, emotion }),

  getMastery: (moduleId = "singly") =>
    request("GET", `/api/gm/mastery?module_id=${moduleId}`),

  testGeneration: (operation, n = 5, emotion = "engaged") =>
    request("POST", "/api/gm/test-generation", { operation, n, emotion }),
};

// Home city — buildings are earned from mastery; the student places them on lots
export const cityApi = {
  get: () => request("GET", "/api/city"),
  place: (building_key, lot) => request("POST", "/api/city/place", { building_key, lot }),
};

// Teach Quinn — the elective where the student teaches an AI classmate (/api/npc)
export const npcApi = {
  status: () => request("GET", "/api/npc/status"),
  current: () => request("GET", "/api/npc/case"),
  start: (fresh = false) => request("POST", "/api/npc/case", { fresh }),
  test: (caseId, board) => request("POST", `/api/npc/case/${caseId}/test`, board),
  explain: (caseId, body) => request("POST", `/api/npc/case/${caseId}/explain`, body),
  coach: (caseId) => request("POST", `/api/npc/case/${caseId}/coach`),
};

// The starting-point lab (/api/adaptive): a few diagram tasks, one suggested first
// exercise, one trial. The server judges every answer and owns every step; each
// move carries the revision it was made on and its own id (a resend changes nothing).
export const moveId = () => (globalThis.crypto?.randomUUID?.()
  ?? 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'.replace(/x/g, () => Math.floor(Math.random() * 16).toString(16)));
export const adaptiveApi = {
  status: () => request("GET", "/api/adaptive/status"),
  current: () => request("GET", "/api/adaptive/current"),
  // viewMs: how long the page the move was made on was open (research only, never trusted)
  act: (revision, action, choice = null, viewMs = null) =>
    request("POST", "/api/adaptive/act", { revision, event_id: moveId(), action, choice, view_ms: viewMs }),
  consent: (agree) => request("POST", "/api/adaptive/consent", { agree }),   // a pilot's own consent form
};

// The classroom study (/api/study): consent, then the pre / post / delayed tests.
// The server judges every answer; the client never learns which option is right.
export const studyApi = {
  status: () => request("GET", "/api/study/status"),
  consent: (agreed, background = {}) => request("POST", "/api/study/consent", { agreed, background }),
  startTest: (kind) => request("POST", `/api/study/test/${kind}/start`),
  answer: (kind, itemId, optionId, timeMs) =>
    request("POST", `/api/study/test/${kind}/answer`, { item_id: itemId, option_id: optionId, time_ms: timeMs }),
  submit: (kind) => request("POST", `/api/study/test/${kind}/submit`),
  summary: () => request("GET", "/api/study/admin/summary"),   // admins: counts only
};

// Admin
export const adminApi = {
  previewLab: moves => request('POST', '/api/adaptive/admin/preview', { moves }),
  labDecisions: id => request('GET', '/api/adaptive/admin/decisions/' + encodeURIComponent(id)),
  getOverview: () => request("GET", "/api/admin/overview"),
  getStudents: () => request("GET", "/api/admin/users"),
  getEmotionTimeline: (userId) => request("GET", `/api/admin/users/${userId}/emotion-timeline`),
  registerAdmin: (email, username, password, adminKey) =>
    request("POST", "/api/auth/register-admin", { email, username, password, admin_key: adminKey }),
};

// Tutor agent — persisted memory
export const tutorApi = {
  getHistory: (sessionId, questionTitle) =>
    request(
      "GET",
      `/api/ai/tutor/history?session_id=${encodeURIComponent(sessionId)}&question_title=${encodeURIComponent(questionTitle)}`
    ),
};

// Tutor agent (streaming)
// onNotice: a system message from the server (e.g. rate limited) — not a tutor
// reply, nothing was stored; the stream still ends with onDone.
export function streamTutorChat(data, onToken, onDone, onError, onNotice = null) {
  const token = getToken();
  const ctrl = new AbortController();

  fetch(`${BASE}/api/ai/tutor/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(data),
    signal: ctrl.signal,
  })
    .then(async (res) => {
      if (!res.ok) { onError("Tutor unavailable"); return; }
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop();
        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const payload = line.slice(6);
          if (payload === "[DONE]") { onDone(); return; }
          try {
            const obj = JSON.parse(payload);
            if (obj.token) onToken(obj.token);
            if (obj.error) onError(obj.error);
            if (obj.notice) onNotice?.(obj.notice);
          } catch { /* ignore malformed SSE line */ }
        }
      }
      onDone();
    })
    .catch((e) => { if (e.name !== "AbortError") onError(e.message); });

  return () => ctrl.abort(); // returns cancel fn
}
