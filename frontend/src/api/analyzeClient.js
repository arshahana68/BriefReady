const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

function buildUrl(path) {
  return API_BASE_URL ? `${API_BASE_URL}${path}` : path;
}

async function postJson(path, body, fallbackErrorPrefix, timeoutErrorMsg) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 45000);

  let response;
  try {
    response = await fetch(buildUrl(path), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw new Error(timeoutErrorMsg);
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }

  if (!response.ok) {
    let message = `${fallbackErrorPrefix} (${response.status}).`;
    try {
      const errorData = await response.json();
      if (typeof errorData.detail === "string") {
        message = errorData.detail;
      } else if (Array.isArray(errorData.detail) && errorData.detail[0]?.msg) {
        message = errorData.detail[0].msg;
      }
    } catch {
      // Ignore JSON parsing failure on non-JSON error payloads
    }
    throw new Error(message);
  }

  return response.json();
}

export async function checkApiHealth() {
  const response = await fetch(buildUrl("/api/health"), {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Health check failed (${response.status})`);
  }
  return response.json();
}

export async function extractDocuments(fileList) {
  const files = Array.from(fileList || []);
  if (files.length === 0) {
    throw new Error("Please choose at least one PDF, DOCX, or TXT file.");
  }

  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 45000);

  let response;
  try {
    response = await fetch(buildUrl("/api/documents/extract"), {
      method: "POST",
      headers: { Accept: "application/json" },
      body: formData,
      signal: controller.signal,
    });
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw new Error("Document upload timed out. Please try a smaller file.");
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }

  if (!response.ok) {
    let message = `Document extraction failed (${response.status}).`;
    try {
      const errorData = await response.json();
      if (typeof errorData.detail === "string") {
        message = errorData.detail;
      } else if (Array.isArray(errorData.detail) && errorData.detail[0]?.msg) {
        message = errorData.detail[0].msg;
      }
    } catch {
      // Ignore parse failure
    }
    throw new Error(message);
  }

  return response.json();
}

export async function analyzeProjectRequest(projectRequest, documents = []) {
  return postJson(
    "/api/analyze",
    {
      project_request: projectRequest || "",
      documents: Array.isArray(documents) ? documents : [],
    },
    "Analysis failed with status",
    "The analysis request timed out. Please try again."
  );
}

export async function reconcileAnalysis(baselineAnalysis, answers = []) {
  return postJson(
    "/api/analyze/reconcile",
    {
      baseline_analysis: baselineAnalysis,
      answers,
    },
    "Failed to synchronize clarification answers with status",
    "Synchronizing clarification answers timed out."
  );
}

export async function checkScopeCreep({
  original_request,
  confirmed_scope = [],
  original_timeline = "To be confirmed.",
  original_budget = "To be confirmed.",
  follow_up_message,
}) {
  return postJson(
    "/api/scope-check",
    {
      original_request,
      confirmed_scope,
      original_timeline,
      original_budget,
      follow_up_message,
    },
    "Scope check failed with status",
    "The scope check request timed out. Please try again."
  );
}

export async function generateNegotiationDraft(payload) {
  return postJson(
    "/api/negotiate",
    payload,
    "Negotiation draft generation failed with status",
    "The negotiation draft request timed out. Please try again."
  );
}

export async function submitClientProject({
  project_request,
  documents = [],
  client_name = "",
  project_title = "",
}) {
  return postJson(
    "/api/projects",
    {
      project_request: project_request || "",
      documents: Array.isArray(documents) ? documents : [],
      client_name: client_name.trim() || null,
      project_title: project_title.trim() || null,
    },
    "Client project submission failed with status",
    "The project submission request timed out. Please try again."
  );
}

export async function syncCreatorProject(payload) {
  return postJson(
    "/api/projects/sync",
    payload,
    "Failed to publish connected project with status",
    "Publishing the project timed out. Please try again."
  );
}

export async function listConnectedProjects() {
  const response = await fetch(buildUrl("/api/projects"), {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Unable to fetch connected projects (${response.status})`);
  }
  return response.json();
}

export async function fetchConnectedProject(projectCode) {
  const cleanCode = encodeURIComponent(String(projectCode || "").trim().toUpperCase());
  const response = await fetch(buildUrl(`/api/projects/${cleanCode}`), {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let message = `Unable to load project (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err.detail === "string") message = err.detail;
    } catch {
      // ignore
    }
    throw new Error(message);
  }
  return response.json();
}

export async function submitConnectedAnswers(
  projectCode,
  answers,
  responder = "Client"
) {
  const cleanCode = encodeURIComponent(String(projectCode || "").trim().toUpperCase());
  return postJson(
    `/api/projects/${cleanCode}/answers`,
    { responder, answers },
    "Failed to save clarification answers with status",
    "Saving answers timed out. Please try again."
  );
}
