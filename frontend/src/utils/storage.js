export const STORAGE_KEY = "briefready_workspace_v1";
export const LEGACY_STORAGE_KEYS = ["briefready_workspace", "briefready_history"];
export const STORAGE_VERSION = 1;
const MAX_STORED_ANALYSES = 20;
const MAX_STORED_DECISIONS = 100;

export function generateAnalysisId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `br-${crypto.randomUUID()}`;
  }
  return `br-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

export function createDecisionEntry(type, summary, detail = "", extra = {}) {
  return {
    id: `dec-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    timestamp: new Date().toISOString(),
    type: String(type || "update"),
    summary: String(summary || "Workspace updated"),
    detail: String(detail || ""),
    ...(extra && typeof extra === "object" ? extra : {}),
  };
}

export function appendDecisionUnique(existingDecisions = [], newEntry) {
  if (!newEntry || typeof newEntry !== "object" || !newEntry.summary) {
    return Array.isArray(existingDecisions) ? existingDecisions : [];
  }
  const list = Array.isArray(existingDecisions) ? existingDecisions : [];
  const latest = list[0];
  if (latest) {
    if (latest.id === newEntry.id) return list;
    const sameContent =
      latest.type === newEntry.type &&
      latest.summary === newEntry.summary &&
      (latest.detail || "") === (newEntry.detail || "") &&
      (latest.relatedId || "") === (newEntry.relatedId || "");
    if (sameContent) {
      const prevTs = Date.parse(latest.timestamp || "");
      const nextTs = Date.parse(newEntry.timestamp || "");
      if (
        Number.isFinite(prevTs) &&
        Number.isFinite(nextTs) &&
        Math.abs(nextTs - prevTs) < 2000
      ) {
        return list;
      }
      // Also prevent exact consecutive duplicates for one-time or identical toggle states
      if (newEntry.type !== "brief_updated") {
        return list;
      }
    }
  }
  return [newEntry, ...list].slice(0, MAX_STORED_DECISIONS);
}

export function getResolvedRequirementMap(questions = [], questionAnswers = {}) {
  const map = {};
  if (Array.isArray(questions)) {
    for (const q of questions) {
      if (!q || !q.related_to) continue;
      const ansObj =
        questionAnswers && typeof questionAnswers === "object"
          ? questionAnswers[q.id]
          : null;
      const ansText =
        (typeof q.answer === "string" && q.answer.trim()) ||
        (ansObj && typeof ansObj.answer === "string" && ansObj.answer.trim()) ||
        "";
      if (!ansText) continue;
      const key = q.related_to.trim().toLowerCase();
      map[key] = {
        questionId: q.id,
        question: q.question,
        relatedTo: q.related_to,
        answer: ansText,
        recordedAt: q.answeredAt || ansObj?.recordedAt || ansObj?.updatedAt || null,
      };
    }
  }
  return map;
}

function asNonEmptyString(value, fallback = "") {
  return typeof value === "string" && value.trim() ? value : fallback;
}

function normalizeStringArray(value, fallback = ["To be confirmed."]) {
  if (!Array.isArray(value)) return [...fallback];
  const cleaned = value
    .filter((item) => typeof item === "string" && item.trim().length > 0)
    .map((item) => item.trim());
  return cleaned.length > 0 ? cleaned : [...fallback];
}

function normalizeRequirementList(value, defaultStatus) {
  if (!Array.isArray(value)) return [];
  return value
    .filter((item) => item && typeof item === "object")
    .map((item, idx) => ({
      id: asNonEmptyString(item.id, `${defaultStatus.toLowerCase()}-${idx + 1}`),
      name: asNonEmptyString(item.name, `${defaultStatus} Requirement`),
      status:
        item.status === "Confirmed" ||
        item.status === "Unclear" ||
        item.status === "Missing"
          ? item.status
          : defaultStatus,
      explanation: asNonEmptyString(
        item.explanation,
        "Requirement classification details."
      ),
      evidence:
        defaultStatus === "Missing"
          ? null
          : typeof item.evidence === "string" && item.evidence.trim()
          ? item.evidence
          : null,
      category:
        typeof item.category === "string" && item.category.trim()
          ? item.category.trim()
          : "Scope",
      severity:
        item.severity === "High" ||
        item.severity === "Medium" ||
        item.severity === "Low"
          ? item.severity
          : null,
      suggested_action:
        typeof item.suggested_action === "string" && item.suggested_action.trim()
          ? item.suggested_action.trim()
          : null,
      source_type:
        item.source_type === "document" ||
        item.source_type === "both" ||
        item.source_type === "clarification"
          ? item.source_type
          : "manual",
      source_document:
        typeof item.source_document === "string" && item.source_document.trim()
          ? item.source_document.trim()
          : null,
    }))
    .filter((item) => defaultStatus === "Missing" || item.evidence !== null);
}

export function normalizeProjectBrief(rawBrief) {
  const src = rawBrief && typeof rawBrief === "object" ? rawBrief : {};
  const features = normalizeStringArray(src.confirmed_features);
  const funcReqs = src.functional_requirements
    ? normalizeStringArray(src.functional_requirements)
    : [...features];
  return {
    project_overview: asNonEmptyString(src.project_overview, "To be confirmed."),
    project_objectives: normalizeStringArray(src.project_objectives),
    functional_requirements: funcReqs,
    confirmed_features: features,
    deliverables: normalizeStringArray(src.deliverables),
    technical_requirements: normalizeStringArray(src.technical_requirements),
    constraints: normalizeStringArray(src.constraints),
    priorities: normalizeStringArray(src.priorities),
    timeline: asNonEmptyString(src.timeline, "To be confirmed."),
    responsibilities: normalizeStringArray(src.responsibilities),
  };
}

function normalizeDeliverables(rawDeliverables) {
  if (!Array.isArray(rawDeliverables)) return [];
  return rawDeliverables
    .filter((item) => item && typeof item === "object" && asNonEmptyString(item.title))
    .map((item, idx) => ({
      id: asNonEmptyString(item.id, `del-${idx + 1}`),
      title: item.title.trim(),
      completed: Boolean(item.completed),
      evidence:
        typeof item.evidence === "string" && item.evidence.trim()
          ? item.evidence
          : null,
      source_type:
        item.source_type === "document" ||
        item.source_type === "both" ||
        item.source_type === "clarification"
          ? item.source_type
          : "manual",
      source_document:
        typeof item.source_document === "string" && item.source_document.trim()
          ? item.source_document.trim()
          : null,
      ...(item.isCustom ? { isCustom: true } : {}),
      ...(item.isEdited ? { isEdited: true } : {}),
    }));
}

function normalizeUploadedDocuments(rawDocs) {
  if (!Array.isArray(rawDocs)) return [];
  const validTypes = new Set(["pdf", "docx", "txt"]);
  return rawDocs
    .filter(
      (doc) =>
        doc &&
        typeof doc === "object" &&
        asNonEmptyString(doc.filename) &&
        asNonEmptyString(doc.extracted_text)
    )
    .slice(0, 5)
    .map((doc, idx) => ({
      id: asNonEmptyString(doc.id, `doc-${idx + 1}`),
      filename: doc.filename.trim(),
      file_type: validTypes.has(doc.file_type) ? doc.file_type : "txt",
      size_bytes: Math.max(1, Number(doc.size_bytes) || doc.extracted_text.length),
      char_count: Math.max(1, Number(doc.char_count) || doc.extracted_text.length),
      page_count:
        Number.isFinite(Number(doc.page_count)) && Number(doc.page_count) > 0
          ? Number(doc.page_count)
          : null,
      extracted_text: doc.extracted_text,
    }));
}

function normalizeQuestions(rawQuestions, questionAnswers = {}, analysisId = "") {
  if (!Array.isArray(rawQuestions)) return [];
  return rawQuestions
    .filter((item) => item && typeof item === "object" && asNonEmptyString(item.question))
    .map((item, idx) => {
      const id = asNonEmptyString(item.id, `q-${idx + 1}`);
      const storedAnswerObj =
        questionAnswers && typeof questionAnswers === "object"
          ? questionAnswers[id]
          : null;
      const hasExplicitEmptyAnswer =
        (Object.prototype.hasOwnProperty.call(item, "answer") &&
          (!item.answer || !String(item.answer).trim())) ||
        item.status === "Pending";
      const rawAns = hasExplicitEmptyAnswer
        ? ""
        : typeof item.answer === "string" && item.answer.trim()
        ? item.answer.trim()
        : storedAnswerObj && typeof storedAnswerObj.answer === "string"
        ? storedAnswerObj.answer.trim()
        : "";
      const answeredAt = rawAns
        ? typeof item.answeredAt === "string" && item.answeredAt
          ? item.answeredAt
          : storedAnswerObj && typeof storedAnswerObj.recordedAt === "string"
          ? storedAnswerObj.recordedAt
          : storedAnswerObj && typeof storedAnswerObj.updatedAt === "string"
          ? storedAnswerObj.updatedAt
          : null
        : null;

      return {
        id,
        question: item.question.trim(),
        priority:
          item.priority === "High" ||
          item.priority === "Medium" ||
          item.priority === "Low"
            ? item.priority
            : "Medium",
        related_to: asNonEmptyString(item.related_to, "Project Scope"),
        reason: asNonEmptyString(
          item.reason,
          "Clarifies scope before implementation begins."
        ),
        status: rawAns ? "Answered" : "Pending",
        ...(item.isCustom ? { isCustom: true } : {}),
        ...(item.isEdited ? { isEdited: true } : {}),
        ...(analysisId ? { analysisId } : {}),
        ...(rawAns ? { answer: rawAns, answeredAt } : {}),
      };
    });
}

function normalizeQuestionAnswers(rawAnswers, normalizedQuestions, analysisId = "") {
  const result = {};
  if (rawAnswers && typeof rawAnswers === "object" && !Array.isArray(rawAnswers)) {
    for (const [qId, val] of Object.entries(rawAnswers)) {
      if (val && typeof val === "object" && typeof val.answer === "string" && val.answer.trim()) {
        const ts = asNonEmptyString(
          val.recordedAt || val.updatedAt,
          new Date().toISOString()
        );
        result[qId] = {
          questionId: qId,
          question: typeof val.question === "string" ? val.question.trim() : "",
          answer: val.answer.trim(),
          recordedAt: ts,
          updatedAt: asNonEmptyString(val.updatedAt, ts),
          analysisId: asNonEmptyString(val.analysisId, analysisId),
          relatedTo: typeof val.relatedTo === "string" ? val.relatedTo : "",
          status: "Answered",
        };
      }
    }
  }
  for (const q of normalizedQuestions) {
    if (q.answer && q.answer.trim()) {
      const existing = result[q.id];
      const ts = q.answeredAt || existing?.recordedAt || new Date().toISOString();
      result[q.id] = {
        questionId: q.id,
        question: q.question,
        answer: q.answer.trim(),
        recordedAt: ts,
        updatedAt: existing?.updatedAt || ts,
        analysisId: analysisId || existing?.analysisId || "",
        relatedTo: q.related_to,
        status: "Answered",
      };
    } else if (result[q.id]) {
      // Ensure consistency if answer was explicitly deleted from the question
      delete result[q.id];
    }
  }
  return result;
}

function normalizeDecisions(rawDecisions) {
  if (!Array.isArray(rawDecisions)) return [];
  const seenIds = new Set();
  const cleaned = [];
  for (let idx = 0; idx < rawDecisions.length; idx += 1) {
    const item = rawDecisions[idx];
    if (!item || typeof item !== "object" || !asNonEmptyString(item.summary)) {
      continue;
    }
    const id = asNonEmptyString(item.id, `dec-${idx + 1}`);
    if (seenIds.has(id)) continue;
    seenIds.add(id);
    cleaned.push({
      id,
      timestamp: asNonEmptyString(item.timestamp, new Date().toISOString()),
      type: asNonEmptyString(item.type, "update"),
      summary: item.summary.trim(),
      detail: typeof item.detail === "string" ? item.detail : "",
      ...(typeof item.relatedId === "string" && item.relatedId
        ? { relatedId: item.relatedId }
        : {}),
    });
    if (cleaned.length >= MAX_STORED_DECISIONS) break;
  }
  return cleaned;
}

function normalizeClarityScore(rawScore) {
  if (!rawScore || typeof rawScore !== "object") return null;
  const overall = Number(rawScore.overall_score);
  if (!Number.isFinite(overall)) return null;
  return {
    overall_score: Math.max(0, Math.min(100, Math.round(overall))),
    grade:
      rawScore.grade === "Ready" ||
      rawScore.grade === "Moderate" ||
      rawScore.grade === "Needs Clarification" ||
      rawScore.grade === "Critical Gaps"
        ? rawScore.grade
        : "Needs Clarification",
    clear_items_count: Math.max(0, Number(rawScore.clear_items_count) || 0),
    missing_items_count: Math.max(0, Number(rawScore.missing_items_count) || 0),
    factors: Array.isArray(rawScore.factors)
      ? rawScore.factors.filter((f) => f && typeof f === "object" && asNonEmptyString(f.dimension))
      : [],
    recommendations: Array.isArray(rawScore.recommendations)
      ? rawScore.recommendations.filter((r) => typeof r === "string" && r.trim())
      : [],
  };
}

function normalizeConflicts(rawConflicts) {
  if (!Array.isArray(rawConflicts)) return [];
  return rawConflicts
    .filter((c) => c && typeof c === "object" && asNonEmptyString(c.title))
    .map((c, idx) => ({
      id: asNonEmptyString(c.id, `conf-alert-${idx + 1}`),
      title: c.title.trim(),
      severity:
        c.severity === "Low" || c.severity === "Medium" || c.severity === "High"
          ? c.severity
          : "Medium",
      supporting_evidence: Array.isArray(c.supporting_evidence)
        ? c.supporting_evidence.filter((e) => typeof e === "string" && e.trim())
        : [],
      explanation: asNonEmptyString(c.explanation, "Requirement contradiction detected."),
      suggested_question: asNonEmptyString(
        c.suggested_question,
        "Please clarify how these requirements should be prioritized."
      ),
      suggested_action:
        typeof c.suggested_action === "string" && c.suggested_action.trim()
          ? c.suggested_action.trim()
          : null,
    }));
}

function normalizeMissingDependencies(rawDeps) {
  if (!Array.isArray(rawDeps)) return [];
  return rawDeps
    .filter(
      (d) =>
        d && typeof d === "object" && asNonEmptyString(d.potential_dependency)
    )
    .map((d, idx) => ({
      id: asNonEmptyString(d.id, `dep-${idx + 1}`),
      source_requirement: asNonEmptyString(
        d.source_requirement,
        "Requested capability"
      ),
      potential_dependency: d.potential_dependency.trim(),
      category: asNonEmptyString(d.category, "Technical"),
      rationale: asNonEmptyString(
        d.rationale,
        "Potential dependency that should be confirmed with the client."
      ),
      is_confirmed: false,
      evidence:
        typeof d.evidence === "string" && d.evidence.trim()
          ? d.evidence
          : null,
    }));
}

function normalizeFeasibility(rawFeasibility) {
  if (!rawFeasibility || typeof rawFeasibility !== "object") return null;
  const validLevel = (lvl) =>
    lvl === "Low" || lvl === "Medium" || lvl === "High" ? lvl : "Medium";
  const normalizeDim = (dimObj, fallbackLabel) => ({
    dimension: asNonEmptyString(dimObj?.dimension, fallbackLabel),
    level: validLevel(dimObj?.level),
    summary: asNonEmptyString(dimObj?.summary, "Advisory assessment."),
  });
  const ind =
    rawFeasibility.complexity_indicators &&
    typeof rawFeasibility.complexity_indicators === "object"
      ? rawFeasibility.complexity_indicators
      : {};
  return {
    overall_risk: validLevel(rawFeasibility.overall_risk),
    advisory_note: asNonEmptyString(
      rawFeasibility.advisory_note,
      "Advisory feasibility & risk assessment—not a guaranteed delivery commitment."
    ),
    timeline_risk: normalizeDim(rawFeasibility.timeline_risk, "Timeline Risk"),
    budget_risk: normalizeDim(rawFeasibility.budget_risk, "Budget Risk"),
    technical_complexity_risk: normalizeDim(
      rawFeasibility.technical_complexity_risk,
      "Technical Complexity Risk"
    ),
    dependency_risk: normalizeDim(
      rawFeasibility.dependency_risk,
      "Dependency Risk"
    ),
    complexity_indicators: {
      scope_tier:
        ind.scope_tier === "Small" ||
        ind.scope_tier === "Moderate" ||
        ind.scope_tier === "Large"
          ? ind.scope_tier
          : "Moderate",
      platform_count: Math.max(0, Number(ind.platform_count) || 0),
      integration_count: Math.max(0, Number(ind.integration_count) || 0),
      missing_critical_count: Math.max(0, Number(ind.missing_critical_count) || 0),
      potential_dependency_count: Math.max(
        0,
        Number(ind.potential_dependency_count) || 0
      ),
    },
    risks: Array.isArray(rawFeasibility.risks)
      ? rawFeasibility.risks
          .filter((r) => r && typeof r === "object" && asNonEmptyString(r.title))
          .map((r, idx) => ({
            id: asNonEmptyString(r.id, `risk-${idx + 1}`),
            title: r.title.trim(),
            severity: validLevel(r.severity),
            supporting_evidence: Array.isArray(r.supporting_evidence)
              ? r.supporting_evidence.filter((e) => typeof e === "string" && e.trim())
              : [],
            explanation: asNonEmptyString(r.explanation, "Advisory risk driver."),
            recommended_action: asNonEmptyString(
              r.recommended_action,
              "Confirm details with client before starting development."
            ),
          }))
      : [],
    recommended_next_steps: Array.isArray(rawFeasibility.recommended_next_steps)
      ? rawFeasibility.recommended_next_steps.filter(
          (s) => typeof s === "string" && s.trim()
        )
      : [],
  };
}

function normalizeScopeChecks(rawChecks) {
  if (!Array.isArray(rawChecks)) return [];
  return rawChecks
    .filter((item) => item && typeof item === "object" && asNonEmptyString(item.follow_up_message))
    .slice(0, 20)
    .map((item, idx) => ({
      id: asNonEmptyString(item.id, `sc-run-${idx + 1}`),
      checkedAt: asNonEmptyString(item.checkedAt, new Date().toISOString()),
      original_request: asNonEmptyString(item.original_request, ""),
      follow_up_message: item.follow_up_message.trim(),
      analysis_mode:
        item.analysis_mode === "llm" ? "llm" : "rule_based_fallback",
      provider_info: asNonEmptyString(
        item.provider_info,
        "Demo Rule-Based Scope Analyzer"
      ),
      notice: typeof item.notice === "string" ? item.notice : null,
      scope_creep_detected: Boolean(item.scope_creep_detected),
      overall_creep_risk:
        item.overall_creep_risk === "None" ||
        item.overall_creep_risk === "Low" ||
        item.overall_creep_risk === "Medium" ||
        item.overall_creep_risk === "High"
          ? item.overall_creep_risk
          : "None",
      summary: asNonEmptyString(item.summary, "Scope check completed."),
      original_scope_items: Array.isArray(item.original_scope_items)
        ? item.original_scope_items.filter((s) => typeof s === "string" && s.trim())
        : [],
      new_scope_items: Array.isArray(item.new_scope_items)
        ? item.new_scope_items.filter((s) => typeof s === "string" && s.trim())
        : [],
      changes: Array.isArray(item.changes)
        ? item.changes
            .filter(
              (c) =>
                c &&
                typeof c === "object" &&
                asNonEmptyString(c.description) &&
                asNonEmptyString(c.evidence)
            )
            .map((c, cIdx) => ({
              id: asNonEmptyString(c.id, `sc-${cIdx + 1}`),
              description: c.description.trim(),
              category: asNonEmptyString(c.category, "New Feature"),
              severity:
                c.severity === "Low" ||
                c.severity === "Medium" ||
                c.severity === "High"
                  ? c.severity
                  : "Medium",
              evidence: c.evidence,
              included_in_original_scope: Boolean(c.included_in_original_scope),
              explanation: asNonEmptyString(c.explanation, "Scope change detected."),
              timeline_impact: asNonEmptyString(
                c.timeline_impact,
                "May affect delivery schedule."
              ),
              budget_impact: asNonEmptyString(
                c.budget_impact,
                "Requires scope and budget alignment."
              ),
              recommended_action: asNonEmptyString(
                c.recommended_action,
                "Confirm scope change with client."
              ),
            }))
        : [],
    }));
}

function normalizeAcceptanceRecommendation(rawRec) {
  if (!rawRec || typeof rawRec !== "object") return null;
  const decision =
    rawRec.decision === "Ready to Accept" ||
    rawRec.decision === "Clarify First" ||
    rawRec.decision === "High Risk"
      ? rawRec.decision
      : "Clarify First";
  const validLevel = (lvl) =>
    lvl === "Low" || lvl === "Medium" || lvl === "High" ? lvl : "Medium";
  return {
    decision,
    headline: asNonEmptyString(rawRec.headline, decision),
    rationale: asNonEmptyString(
      rawRec.rationale,
      "Recommendation derived from clarity score, conflicts, and missing gaps."
    ),
    advisory_note: asNonEmptyString(
      rawRec.advisory_note,
      "Advisory acceptance recommendation—not an automatic commitment."
    ),
    clarity_score_value: Math.max(
      0,
      Math.min(100, Number(rawRec.clarity_score_value) || 0)
    ),
    overall_feasibility_risk: validLevel(rawRec.overall_feasibility_risk),
    conflict_count: Math.max(0, Number(rawRec.conflict_count) || 0),
    top_risks: Array.isArray(rawRec.top_risks)
      ? rawRec.top_risks
          .filter((r) => r && typeof r === "object" && asNonEmptyString(r.title))
          .slice(0, 3)
          .map((r, idx) => ({
            id: asNonEmptyString(r.id, `acc-risk-${idx + 1}`),
            title: r.title.trim(),
            severity: validLevel(r.severity),
            source: asNonEmptyString(r.source, "Feasibility Risk"),
            supporting_evidence: Array.isArray(r.supporting_evidence)
              ? r.supporting_evidence.filter((e) => typeof e === "string" && e.trim())
              : [],
            why_it_matters: asNonEmptyString(r.why_it_matters, ""),
            actionable_solution: asNonEmptyString(r.actionable_solution, ""),
          }))
      : [],
    actionable_solutions: Array.isArray(rawRec.actionable_solutions)
      ? rawRec.actionable_solutions.filter(
          (s) => typeof s === "string" && s.trim()
        )
      : [],
  };
}

function normalizeNegotiationDrafts(rawList) {
  if (!Array.isArray(rawList)) return [];
  const validScenarios = new Set([
    "unclear_requirements",
    "added_scope",
    "reduced_deadline",
    "additional_work",
  ]);
  const validTones = new Set(["collaborative", "firm", "executive"]);
  return rawList
    .filter((d) => d && typeof d === "object" && asNonEmptyString(d.message))
    .slice(0, 20)
    .map((d, idx) => ({
      id: asNonEmptyString(d.id, `neg-draft-${idx + 1}`),
      scenario: validScenarios.has(d.scenario)
        ? d.scenario
        : "unclear_requirements",
      scenario_label: asNonEmptyString(d.scenario_label, "Client Negotiation"),
      tone: validTones.has(d.tone) ? d.tone : "collaborative",
      subject: asNonEmptyString(d.subject, "Project Scope & Next Steps"),
      message: asNonEmptyString(d.message, ""),
      generatedMessage: asNonEmptyString(
        d.generatedMessage,
        asNonEmptyString(d.message, "")
      ),
      generatedSubject: asNonEmptyString(
        d.generatedSubject,
        asNonEmptyString(d.subject, "Project Scope & Next Steps")
      ),
      key_points: Array.isArray(d.key_points)
        ? d.key_points.filter((p) => typeof p === "string" && p.trim())
        : [],
      evidence_used: Array.isArray(d.evidence_used)
        ? d.evidence_used.filter((e) => typeof e === "string" && e.trim())
        : [],
      questions_included: Array.isArray(d.questions_included)
        ? d.questions_included.filter((q) => typeof q === "string" && q.trim())
        : [],
      advisory_note: asNonEmptyString(
        d.advisory_note,
        "Draft generated strictly from confirmed project evidence and flagged gaps."
      ),
      analysis_mode:
        d.analysis_mode === "llm" ? "llm" : "rule_based_fallback",
      provider_info: asNonEmptyString(
        d.provider_info,
        "Demo Rule-Based Negotiation Assistant"
      ),
      notice: typeof d.notice === "string" ? d.notice : null,
      createdAt: asNonEmptyString(d.createdAt, new Date().toISOString()),
      updatedAt: asNonEmptyString(d.updatedAt, new Date().toISOString()),
      isEdited: Boolean(d.isEdited),
    }));
}

function normalizeAnalysisResultPayload(
  rawResult,
  fallbackRequestText,
  questionAnswers,
  analysisId
) {
  if (!rawResult || typeof rawResult !== "object") return null;
  const normalizedQuestions = normalizeQuestions(
    rawResult.clarification_questions,
    questionAnswers,
    analysisId
  );
  const normalizedDocs = normalizeUploadedDocuments(rawResult.uploaded_documents);
  return {
    original_request: asNonEmptyString(
      rawResult.original_request,
      fallbackRequestText
    ),
    manual_request:
      typeof rawResult.manual_request === "string"
        ? rawResult.manual_request
        : normalizedDocs.length > 0
        ? ""
        : null,
    uploaded_documents: normalizedDocs,
    analysis_mode:
      rawResult.analysis_mode === "llm" ? "llm" : "rule_based_fallback",
    provider_info: asNonEmptyString(
      rawResult.provider_info,
      "Demo Rule-Based Analyzer"
    ),
    notice: typeof rawResult.notice === "string" ? rawResult.notice : null,
    confirmed: normalizeRequirementList(rawResult.confirmed, "Confirmed"),
    unclear: normalizeRequirementList(rawResult.unclear, "Unclear"),
    missing: normalizeRequirementList(rawResult.missing, "Missing"),
    project_brief: normalizeProjectBrief(rawResult.project_brief),
    deliverables: normalizeDeliverables(rawResult.deliverables),
    clarification_questions: normalizedQuestions,
    clarity_score: normalizeClarityScore(rawResult.clarity_score),
    conflicts: normalizeConflicts(rawResult.conflicts),
    missing_dependencies: normalizeMissingDependencies(
      rawResult.missing_dependencies
    ),
    feasibility_analysis: normalizeFeasibility(rawResult.feasibility_analysis),
    acceptance_recommendation: normalizeAcceptanceRecommendation(
      rawResult.acceptance_recommendation
    ),
  };
}

export function normalizeAnalysisEntry(rawEntry) {
  if (!rawEntry || typeof rawEntry !== "object") return null;

  const rawResult =
    rawEntry.result && typeof rawEntry.result === "object" ? rawEntry.result : null;
  if (!rawResult) return null;

  const requestText = asNonEmptyString(
    rawEntry.request,
    asNonEmptyString(rawResult.original_request, "")
  );
  if (!requestText) return null;

  const analysisId = asNonEmptyString(
    rawEntry.analysisId,
    asNonEmptyString(rawEntry.id, generateAnalysisId())
  );

  const normalizedResult = normalizeAnalysisResultPayload(
    rawResult,
    requestText,
    rawEntry.questionAnswers,
    analysisId
  );
  const normalizedBaseline = rawEntry.baselineResult
    ? normalizeAnalysisResultPayload(
        rawEntry.baselineResult,
        requestText,
        {},
        analysisId
      )
    : null;

  const normalizeIdList = (arr) =>
    Array.isArray(arr)
      ? Array.from(
          new Set(arr.filter((v) => typeof v === "string" && v.trim()).map((v) => v.trim()))
        ).slice(0, 50)
      : [];

  return {
    analysisId,
    id: analysisId,
    projectCode: asNonEmptyString(rawEntry.projectCode, "") || null,
    clientName: asNonEmptyString(rawEntry.clientName, "") || null,
    connectedStatus: asNonEmptyString(rawEntry.connectedStatus, "") || null,
    briefEditedManually: Boolean(rawEntry.briefEditedManually),
    deletedQuestionIds: normalizeIdList(rawEntry.deletedQuestionIds),
    deletedDeliverableIds: normalizeIdList(rawEntry.deletedDeliverableIds),
    timestamp: asNonEmptyString(rawEntry.timestamp, "Saved"),
    createdAt: asNonEmptyString(rawEntry.createdAt, new Date().toISOString()),
    updatedAt: asNonEmptyString(rawEntry.updatedAt, new Date().toISOString()),
    request: requestText,
    result: normalizedResult,
    baselineResult: normalizedBaseline,
    questionAnswers: normalizeQuestionAnswers(
      rawEntry.questionAnswers,
      normalizedResult.clarification_questions,
      analysisId
    ),
    decisions: normalizeDecisions(rawEntry.decisions),
    scopeChecks: normalizeScopeChecks(rawEntry.scopeChecks),
    negotiationDrafts: normalizeNegotiationDrafts(rawEntry.negotiationDrafts),
  };
}

function normKey(value) {
  return typeof value === "string"
    ? value.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim()
    : "";
}

/**
 * Merge newly reconciled deliverables with existing user edits, additions,
 * deletions, and completion checkboxes so nothing is lost on save or sync.
 */
export function mergeDeliverablesPreservingEdits(
  serverDeliverables = [],
  existingDeliverables = [],
  deletedDeliverableIds = []
) {
  const deletedSet = new Set(deletedDeliverableIds || []);
  const prevList = Array.isArray(existingDeliverables) ? existingDeliverables : [];
  const prevById = new Map(prevList.map((d) => [d.id, d]));
  const prevByTitle = new Map(
    prevList.map((d) => [String(d.title || "").trim().toLowerCase(), d])
  );

  const merged = [];
  const seenIds = new Set();
  const seenTitles = new Set();

  for (const d of Array.isArray(serverDeliverables) ? serverDeliverables : []) {
    if (!d || !d.title || deletedSet.has(d.id)) continue;
    const prev =
      prevById.get(d.id) ||
      prevByTitle.get(String(d.title || "").trim().toLowerCase());
    const finalTitle = prev?.isEdited ? prev.title : d.title;
    const titleKey = String(finalTitle || "").trim().toLowerCase();
    if (seenIds.has(d.id) || seenTitles.has(titleKey)) continue;
    seenIds.add(d.id);
    seenTitles.add(titleKey);
    merged.push({
      ...d,
      title: finalTitle,
      completed: prev ? Boolean(prev.completed) : Boolean(d.completed),
      ...(prev?.isEdited ? { isEdited: true } : {}),
      ...(prev?.isCustom ? { isCustom: true } : {}),
    });
  }

  for (const prevItem of prevList) {
    if (!prevItem || deletedSet.has(prevItem.id)) continue;
    const isCustomOrAdded =
      Boolean(prevItem.isCustom) ||
      String(prevItem.id || "").startsWith("del-custom-");
    if (!isCustomOrAdded) continue;
    const titleKey = String(prevItem.title || "").trim().toLowerCase();
    if (seenIds.has(prevItem.id) || seenTitles.has(titleKey)) continue;
    seenIds.add(prevItem.id);
    seenTitles.add(titleKey);
    merged.push(prevItem);
  }

  return merged;
}

/**
 * Merge server clarification questions with local additions, edits, deletions,
 * and remote/local recorded answers without introducing duplicate questions.
 */
export function mergeQuestionsPreservingEdits(
  serverQuestions = [],
  existingQuestions = [],
  remoteAnswers = {},
  deletedQuestionIds = [],
  analysisId = "",
  nowIso = new Date().toISOString()
) {
  const deletedSet = new Set(deletedQuestionIds || []);
  const prevList = Array.isArray(existingQuestions) ? existingQuestions : [];
  const prevById = new Map(prevList.map((q) => [q.id, q]));
  const merged = [];
  const seenIds = new Set();
  const seenQKeys = new Set();

  const applyAnswerState = (qObj, prevObj) => {
    const remote = remoteAnswers && typeof remoteAnswers === "object" ? remoteAnswers[qObj.id] : null;
    if (remote && typeof remote.answer === "string" && remote.answer.trim()) {
      return {
        ...qObj,
        answer: remote.answer.trim(),
        answeredAt: remote.answered_at || prevObj?.answeredAt || nowIso,
        status: "Answered",
        ...(analysisId ? { analysisId } : {}),
      };
    }
    if (prevObj && typeof prevObj.answer === "string" && prevObj.answer.trim()) {
      return {
        ...qObj,
        answer: prevObj.answer.trim(),
        answeredAt: prevObj.answeredAt || nowIso,
        status: "Answered",
        ...(analysisId ? { analysisId } : {}),
      };
    }
    return {
      ...qObj,
      status: "Pending",
      ...(analysisId ? { analysisId } : {}),
    };
  };

  for (const sq of Array.isArray(serverQuestions) ? serverQuestions : []) {
    if (!sq || !sq.question || deletedSet.has(sq.id)) continue;
    const prev = prevById.get(sq.id);
    const questionText = prev?.isEdited ? prev.question : prev?.question || sq.question;
    const qKey = normKey(questionText);
    const candidate = applyAnswerState(
      {
        ...sq,
        question: questionText,
        priority: prev?.isEdited ? prev.priority : sq.priority,
        related_to: prev?.isEdited ? prev.related_to : sq.related_to,
        ...(prev?.isEdited ? { isEdited: true } : {}),
      },
      prev
    );
    const isAnswered = candidate.status === "Answered";
    if (seenIds.has(candidate.id) || (seenQKeys.has(qKey) && !isAnswered)) continue;
    seenIds.add(candidate.id);
    seenQKeys.add(qKey);
    merged.push(candidate);
  }

  for (const prev of prevList) {
    if (!prev || !prev.question || deletedSet.has(prev.id)) continue;
    const isCustomOrKept =
      Boolean(prev.isCustom) ||
      String(prev.id || "").startsWith("q-custom-");
    if (!isCustomOrKept && seenIds.has(prev.id)) continue;
    if (!isCustomOrKept) continue;
    const qKey = normKey(prev.question);
    const candidate = applyAnswerState({ ...prev, isCustom: true }, prev);
    if (seenIds.has(candidate.id) || (seenQKeys.has(qKey) && candidate.status !== "Answered")) {
      continue;
    }
    seenIds.add(candidate.id);
    seenQKeys.add(qKey);
    merged.push(candidate);
  }

  return merged;
}

export function normalizeWorkspaceState(rawPayload) {
  const emptyState = {
    version: STORAGE_VERSION,
    activeAnalysisId: null,
    analyses: [],
  };

  if (!rawPayload || typeof rawPayload !== "object") {
    return emptyState;
  }

  // Support older/legacy shapes where rawPayload might be an array of analyses
  const candidateList = Array.isArray(rawPayload)
    ? rawPayload
    : Array.isArray(rawPayload.analyses)
    ? rawPayload.analyses
    : Array.isArray(rawPayload.sessionHistory)
    ? rawPayload.sessionHistory
    : [];

  const seenIds = new Set();
  const analyses = [];
  for (const rawItem of candidateList) {
    const normalized = normalizeAnalysisEntry(rawItem);
    if (!normalized || seenIds.has(normalized.analysisId)) continue;
    seenIds.add(normalized.analysisId);
    analyses.push(normalized);
    if (analyses.length >= MAX_STORED_ANALYSES) break;
  }

  const candidateActiveId =
    !Array.isArray(rawPayload) && typeof rawPayload.activeAnalysisId === "string"
      ? rawPayload.activeAnalysisId
      : null;
  const activeAnalysisId = analyses.some(
    (entry) => entry.analysisId === candidateActiveId
  )
    ? candidateActiveId
    : null;

  return {
    version: STORAGE_VERSION,
    activeAnalysisId,
    analyses,
  };
}

export function loadWorkspaceState(storageObj = typeof window !== "undefined" ? window.localStorage : null) {
  if (!storageObj) {
    return {
      version: STORAGE_VERSION,
      activeAnalysisId: null,
      analyses: [],
    };
  }

  try {
    const raw = storageObj.getItem(STORAGE_KEY);
    if (raw) {
      return normalizeWorkspaceState(JSON.parse(raw));
    }

    // Attempt safe migration from legacy unversioned keys if present
    for (const legacyKey of LEGACY_STORAGE_KEYS) {
      const legacyRaw = storageObj.getItem(legacyKey);
      if (legacyRaw) {
        const migrated = normalizeWorkspaceState(JSON.parse(legacyRaw));
        if (migrated.analyses.length > 0) {
          saveWorkspaceState(migrated, storageObj);
        }
        return migrated;
      }
    }
  } catch {
    // Corrupted JSON or inaccessible storage: never crash the app
  }

  return {
    version: STORAGE_VERSION,
    activeAnalysisId: null,
    analyses: [],
  };
}

export function saveWorkspaceState(
  state,
  storageObj = typeof window !== "undefined" ? window.localStorage : null
) {
  if (!storageObj) return false;
  const normalized = normalizeWorkspaceState(state);
  const payload = JSON.stringify(normalized);

  try {
    storageObj.setItem(STORAGE_KEY, payload);
    return true;
  } catch {
    // Handle QuotaExceededError by trimming older history entries
    try {
      const trimmed = {
        ...normalized,
        analyses: normalized.analyses.slice(0, 5),
      };
      storageObj.setItem(STORAGE_KEY, JSON.stringify(trimmed));
      return true;
    } catch {
      return false;
    }
  }
}
