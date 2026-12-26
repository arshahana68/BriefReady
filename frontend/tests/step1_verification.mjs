import assert from "node:assert/strict";
import { findEvidenceSpans } from "../src/utils/evidence.js";
import { formatBriefAsText } from "../src/utils/clipboard.js";
import {
  STORAGE_KEY,
  STORAGE_VERSION,
  createDecisionEntry,
  loadWorkspaceState,
  normalizeWorkspaceState,
  saveWorkspaceState,
} from "../src/utils/storage.js";

function createMemoryStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, val) => store.set(key, String(val)),
    removeItem: (key) => store.delete(key),
  };
}

// 1. Whitespace-resilient & multi-occurrence evidence highlighting
{
  const original =
    "Build a modern\n  e-commerce   website with payment functionality.\nAlso make the admin panel modern.";
  const spans = findEvidenceSpans(
    original,
    [{ name: "E-commerce website", evidence: "e-commerce website" }],
    [{ name: "Modern style", evidence: "modern" }]
  );

  const matchedTexts = spans.map((s) => original.slice(s.start, s.end));
  assert.equal(spans.length, 3, "Expected both occurrences of 'modern' and the multi-whitespace 'e-commerce website'");
  assert.equal(matchedTexts[0], "modern");
  assert.match(matchedTexts[1], /e-commerce\s+website/);
  assert.equal(matchedTexts[2], "modern");
  console.log("[PASS] Evidence spans handle newlines, extra spaces, and multiple occurrences");
}

// 2. Malformed & legacy localStorage resilience
{
  const corruptedStorage = createMemoryStorage({
    [STORAGE_KEY]: "{not-valid-json",
  });
  const loadedCorrupted = loadWorkspaceState(corruptedStorage);
  assert.equal(loadedCorrupted.version, STORAGE_VERSION);
  assert.deepEqual(loadedCorrupted.analyses, []);
  assert.equal(loadedCorrupted.activeAnalysisId, null);

  // Malformed partial object should normalize safely without crashing
  const partialNormalized = normalizeWorkspaceState({
    activeAnalysisId: "non-existent-id",
    analyses: [
      null,
      { request: "missing result" },
      {
        analysisId: "br-1",
        request: "Build a portal",
        result: {
          confirmed: [{ name: "Bad", evidence: "" }, { name: "Portal", evidence: "portal" }],
          project_brief: { timeline: null, deliverables: "not-an-array" },
          deliverables: [{ title: "Portal", completed: "yes" }, { broken: true }],
          clarification_questions: [{ question: "Deadline?", priority: "INVALID" }],
        },
        decisions: [{ summary: "Created" }, { invalid: true }],
      },
    ],
  });

  assert.equal(partialNormalized.analyses.length, 1);
  assert.equal(partialNormalized.activeAnalysisId, null);
  const item = partialNormalized.analyses[0];
  assert.equal(item.result.confirmed.length, 1);
  assert.equal(item.result.project_brief.timeline, "To be confirmed.");
  assert.deepEqual(item.result.project_brief.deliverables, ["To be confirmed."]);
  assert.equal(item.result.deliverables[0].completed, true);
  assert.equal(item.result.clarification_questions[0].priority, "Medium");
  assert.equal(item.decisions.length, 1);

  // Legacy array format migration
  const legacyStorage = createMemoryStorage({
    briefready_workspace: JSON.stringify([
      {
        id: "old-1",
        request: "Build a site",
        result: {
          original_request: "Build a site",
          confirmed: [],
          unclear: [],
          missing: [],
          project_brief: { project_overview: "Build a site." },
          deliverables: [{ id: "d1", title: "Site", completed: true }],
          clarification_questions: [],
        },
      },
    ]),
  });
  const migrated = loadWorkspaceState(legacyStorage);
  assert.equal(migrated.analyses.length, 1);
  assert.equal(migrated.analyses[0].analysisId, "old-1");
  assert.equal(migrated.analyses[0].result.deliverables[0].completed, true);
  console.log("[PASS] Malformed and legacy localStorage payloads handled safely");
}

// 3. Persistence round-trip + unique analysisId sync (including duplicate request prompts)
{
  const memStorage = createMemoryStorage();
  const entryA = {
    analysisId: "br-first",
    projectCode: "BR-TEST99",
    clientName: "Acme Studio",
    connectedStatus: "Client Clarifications Received",
    request: "Build a modern e-commerce website.",
    result: {
      original_request: "Build a modern e-commerce website.\n\nInclude Stripe checkout and login.",
      manual_request: "Build a modern e-commerce website.",
      uploaded_documents: [
        {
          id: "doc-1",
          filename: "scope.pdf",
          file_type: "pdf",
          size_bytes: 2048,
          char_count: 35,
          page_count: 1,
          extracted_text: "Include Stripe checkout and login.",
        },
      ],
      confirmed: [
        { id: "c1", name: "Website", status: "Confirmed", explanation: "x", evidence: "e-commerce website", source_type: "manual" },
        { id: "c2", name: "Technology: Stripe", status: "Confirmed", explanation: "y", evidence: "Stripe", source_type: "document", source_document: "scope.pdf" },
        { id: "c3", name: "Payment Gateway: Stripe", status: "Confirmed", explanation: "z", evidence: "Stripe", source_type: "clarification", source_document: "Client Q&A (Client)" },
      ],
      unclear: [
        {
          id: "u1",
          name: "Vague style",
          status: "Unclear",
          explanation: "Subjective term.",
          evidence: "modern",
          category: "Design",
          severity: "Medium",
          suggested_action: "Share 2-3 visual references.",
        },
      ],
      missing: [
        {
          id: "m1",
          name: "Budget Range",
          status: "Missing",
          explanation: "Not supplied.",
          evidence: null,
          category: "Budget",
          severity: "High",
          suggested_action: "Request approved budget range.",
        },
      ],
      conflicts: [
        {
          id: "conf-alert-1",
          title: "Static vs Dynamic",
          severity: "High",
          supporting_evidence: ["static html", "payments"],
          explanation: "Static HTML cannot process payments.",
          suggested_question: "Allow serverless API?",
          suggested_action: "Confirm backend/serverless API before coding.",
        },
      ],
      project_brief: {
        project_overview: "Initial overview A",
        confirmed_features: ["Product catalog", "Stripe checkout"],
        priorities: ["High Priority / Phase 1 (stated): Stripe checkout"],
      },
      deliverables: [{ id: "d1", title: "Storefront", completed: false }],
      clarification_questions: [
        { id: "q1", question: "Which gateway?", priority: "High", related_to: "Payments", reason: "Needed", answer: "Stripe" },
      ],
      acceptance_recommendation: {
        decision: "Clarify First",
        headline: "Clarify First — Confirm open gaps",
        rationale: "Missing timeline.",
        clarity_score_value: 57,
        overall_feasibility_risk: "High",
        conflict_count: 0,
        top_risks: [
          {
            id: "acc-risk-1",
            title: "Missing Timeline",
            severity: "High",
            source: "Missing Gap",
            supporting_evidence: [],
            why_it_matters: "No deadline provided.",
            actionable_solution: "Confirm target launch date.",
          },
        ],
        actionable_solutions: ["Confirm target launch date."],
      },
    },
    decisions: [createDecisionEntry("analysis_created", "Created A")],
    scopeChecks: [
      {
        id: "sc-run-1",
        original_request: "Build a modern e-commerce website.",
        follow_up_message: "Also add an Android app.",
        scope_creep_detected: true,
        overall_creep_risk: "High",
        summary: "Detected 1 scope change.",
        original_scope_items: ["E-commerce website"],
        new_scope_items: ["Android mobile app"],
        changes: [
          {
            id: "sc-1",
            description: "Android mobile app",
            category: "New Platform",
            severity: "High",
            evidence: "Android app",
            included_in_original_scope: false,
            explanation: "Adds a new platform.",
            timeline_impact: "Extends schedule.",
            budget_impact: "Increases scope.",
            recommended_action: "Issue change order.",
          },
        ],
      },
    ],
    negotiationDrafts: [
      {
        id: "neg-1",
        scenario: "added_scope",
        scenario_label: "Address Added Scope",
        tone: "collaborative",
        subject: "Scope Update: E-commerce website",
        message: "Hi [Client Name],\n\nThanks for sharing the Android app idea...",
        key_points: ["Separates confirmed baseline from Android app addition"],
        evidence_used: ["Android app"],
        questions_included: [],
        advisory_note: "Draft generated strictly from confirmed project evidence.",
        isEdited: true,
      },
    ],
  };

  const entryB = {
    analysisId: "br-second",
    request: "Build a modern e-commerce website.",
    result: {
      original_request: "Build a modern e-commerce website.",
      confirmed: [],
      unclear: [],
      missing: [],
      project_brief: { project_overview: "Overview B" },
      deliverables: [{ id: "d1", title: "Storefront", completed: false }],
      clarification_questions: [],
    },
    decisions: [],
  };

  const ok = saveWorkspaceState(
    { activeAnalysisId: "br-first", analyses: [entryB, entryA] },
    memStorage
  );
  assert.equal(ok, true);

  const reloaded = loadWorkspaceState(memStorage);
  assert.equal(reloaded.activeAnalysisId, "br-first");
  assert.equal(reloaded.analyses.length, 2);
  const restoredA = reloaded.analyses.find((a) => a.analysisId === "br-first");
  assert.equal(restoredA.result.project_brief.project_overview, "Initial overview A");
  assert.equal(restoredA.result.clarification_questions[0].answer, "Stripe");
  assert.equal(restoredA.questionAnswers.q1.answer, "Stripe");
  assert.equal(restoredA.decisions.length, 1);
  assert.equal(restoredA.scopeChecks.length, 1);
  assert.equal(restoredA.scopeChecks[0].changes[0].description, "Android mobile app");
  assert.equal(restoredA.result.acceptance_recommendation.decision, "Clarify First");
  assert.equal(restoredA.result.acceptance_recommendation.top_risks.length, 1);
  assert.equal(restoredA.negotiationDrafts.length, 1);
  assert.equal(restoredA.negotiationDrafts[0].scenario, "added_scope");
  assert.equal(restoredA.negotiationDrafts[0].isEdited, true);
  assert.equal(restoredA.projectCode, "BR-TEST99");
  assert.equal(restoredA.clientName, "Acme Studio");
  assert.equal(restoredA.connectedStatus, "Client Clarifications Received");
  assert.equal(restoredA.result.manual_request, "Build a modern e-commerce website.");
  assert.equal(restoredA.result.uploaded_documents.length, 1);
  assert.equal(restoredA.result.uploaded_documents[0].filename, "scope.pdf");
  assert.equal(restoredA.result.confirmed[1].source_type, "document");
  assert.equal(restoredA.result.confirmed[1].source_document, "scope.pdf");
  assert.equal(restoredA.result.confirmed[2].source_type, "clarification");
  assert.equal(restoredA.result.unclear[0].severity, "Medium");
  assert.equal(restoredA.result.unclear[0].suggested_action, "Share 2-3 visual references.");
  assert.equal(restoredA.result.missing[0].severity, "High");
  assert.equal(restoredA.result.missing[0].suggested_action, "Request approved budget range.");
  assert.equal(restoredA.result.conflicts[0].suggested_action, "Confirm backend/serverless API before coding.");
  assert.deepEqual(restoredA.result.project_brief.functional_requirements, [
    "Product catalog",
    "Stripe checkout",
  ]);
  assert.deepEqual(restoredA.result.project_brief.confirmed_features, [
    "Product catalog",
    "Stripe checkout",
  ]);
  assert.deepEqual(restoredA.result.project_brief.priorities, [
    "High Priority / Phase 1 (stated): Stripe checkout",
  ]);

  const briefText = formatBriefAsText(restoredA.result.project_brief);
  assert.ok(briefText.includes("3. FUNCTIONAL REQUIREMENTS"));
  assert.ok(briefText.includes("- Product catalog"));
  assert.ok(briefText.includes("7. PRIORITIES"));
  assert.ok(briefText.includes("- High Priority / Phase 1 (stated): Stripe checkout"));
  console.log("[PASS] Versioned localStorage round-trip and analysisId isolation verified");
}
