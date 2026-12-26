import assert from "node:assert/strict";
import {
  appendDecisionUnique,
  createDecisionEntry,
  getResolvedRequirementMap,
  loadWorkspaceState,
  mergeDeliverablesPreservingEdits,
  mergeQuestionsPreservingEdits,
  normalizeAnalysisEntry,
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

// 1. Decision deduplication prevents exact consecutive duplicate entries
{
  let decisions = [createDecisionEntry("analysis_created", "Initial analysis")];
  const d1 = createDecisionEntry("client_answer", "Recorded client answer", "A: Stripe", {
    relatedId: "q-1",
  });
  decisions = appendDecisionUnique(decisions, d1);
  // Rapid duplicate or identical event should not duplicate
  decisions = appendDecisionUnique(decisions, {
    ...d1,
    id: "dec-duplicate-id",
  });
  assert.equal(decisions.length, 2, "Duplicate decision entry should be prevented");

  // Same ID should also be ignored
  decisions = appendDecisionUnique(decisions, d1);
  assert.equal(decisions.length, 2);
  console.log("[PASS] Decision deduplication prevents duplicate entries");
}

// 2. Q&A answer status, resolution mapping, editing, deletion, and isolation across analysisId
{
  const memStorage = createMemoryStorage();
  const entryA = normalizeAnalysisEntry({
    analysisId: "br-proj-a",
    request: "Build an e-commerce website.",
    result: {
      original_request: "Build an e-commerce website.",
      confirmed: [],
      unclear: [],
      missing: [
        {
          id: "miss-1",
          name: "Payment Gateway & Supported Methods",
          status: "Missing",
          explanation: "Not supplied.",
          evidence: null,
        },
      ],
      project_brief: { project_overview: "Build an e-commerce website." },
      deliverables: [],
      clarification_questions: [
        {
          id: "q-1",
          question: "Which payment gateway?",
          priority: "High",
          related_to: "Payment Gateway & Supported Methods",
          reason: "Affects webhooks.",
          answer: "Stripe and Apple Pay",
          answeredAt: "2026-12-21T15:00:00.000Z",
        },
      ],
    },
    decisions: [
      createDecisionEntry("client_answer", "Recorded answer for Payment Gateway"),
    ],
  });

  const entryB = normalizeAnalysisEntry({
    analysisId: "br-proj-b",
    request: "Build a photographer portfolio.",
    result: {
      original_request: "Build a photographer portfolio.",
      confirmed: [],
      unclear: [],
      missing: [],
      project_brief: { project_overview: "Build a photographer portfolio." },
      deliverables: [],
      clarification_questions: [
        {
          id: "q-1",
          question: "How many galleries?",
          priority: "High",
          related_to: "Media Volume",
          reason: "Affects storage.",
        },
      ],
    },
    decisions: [
      createDecisionEntry("analysis_created", "Created portfolio analysis"),
    ],
  });

  saveWorkspaceState(
    { activeAnalysisId: "br-proj-a", analyses: [entryA, entryB] },
    memStorage
  );
  const reloaded = loadWorkspaceState(memStorage);
  const reloadedA = reloaded.analyses.find((a) => a.analysisId === "br-proj-a");
  const reloadedB = reloaded.analyses.find((a) => a.analysisId === "br-proj-b");

  assert.equal(reloadedA.result.clarification_questions[0].status, "Answered");
  assert.equal(reloadedA.questionAnswers["q-1"].analysisId, "br-proj-a");
  assert.equal(reloadedA.questionAnswers["q-1"].status, "Answered");

  const resolvedMapA = getResolvedRequirementMap(
    reloadedA.result.clarification_questions,
    reloadedA.questionAnswers
  );
  assert.equal(
    resolvedMapA["payment gateway & supported methods"].answer,
    "Stripe and Apple Pay"
  );

  // Project B remains completely isolated (q-1 in B is Pending, no answers/decisions leaked)
  assert.equal(reloadedB.result.clarification_questions[0].status, "Pending");
  assert.deepEqual(reloadedB.questionAnswers, {});
  assert.equal(reloadedB.decisions.length, 1);

  // Deleting answer from A reverts status to Pending and cleans questionAnswers
  const updatedA = normalizeAnalysisEntry({
    ...reloadedA,
    result: {
      ...reloadedA.result,
      clarification_questions: [
        {
          ...reloadedA.result.clarification_questions[0],
          answer: "",
          answeredAt: null,
        },
      ],
    },
  });
  assert.equal(updatedA.result.clarification_questions[0].status, "Pending");
  assert.equal(updatedA.questionAnswers["q-1"], undefined);
  console.log("[PASS] Q&A answer status, deletion, resolution map, and project isolation verified");
}

// 3. Checklist CRUD (add, edit, delete, complete) and custom/edited question preservation across save/update/reload
{
  const memStorage = createMemoryStorage();
  const baseEntry = normalizeAnalysisEntry({
    analysisId: "br-crud-persist",
    request: "Build a booking portal with payment functionality.",
    deletedDeliverableIds: ["del-2"],
    deletedQuestionIds: ["q-2"],
    result: {
      original_request: "Build a booking portal with payment functionality.",
      confirmed: [],
      unclear: [],
      missing: [],
      project_brief: { project_overview: "Build a booking portal." },
      deliverables: [
        {
          id: "del-1",
          title: "Custom Booking Web Portal (Updated)",
          completed: true,
          isEdited: true,
        },
        {
          id: "del-custom-99",
          title: "Deployment Guide PDF",
          completed: false,
          isCustom: true,
          evidence: "Added manually by user during session",
        },
      ],
      clarification_questions: [
        {
          id: "q-1",
          question: "Which gateway (Stripe or Razorpay) should be integrated?",
          priority: "High",
          related_to: "Payment Gateway",
          reason: "Affects webhooks.",
          isEdited: true,
          answer: "Stripe",
          answeredAt: "2026-12-26T09:00:00.000Z",
        },
        {
          id: "q-custom-77",
          question: "Do invoices need GST breakdown?",
          priority: "Medium",
          related_to: "Invoicing",
          reason: "Added manually during project review.",
          isCustom: true,
        },
      ],
    },
    decisions: [createDecisionEntry("deliverable_updated", "Checklist edited")],
  });

  // Simulate backend reconciliation returning untouched server deliverables & questions (including del-2 & q-2)
  const serverDeliverables = [
    { id: "del-1", title: "Booking portal", completed: false },
    { id: "del-2", title: "Payment functionality", completed: false },
    { id: "del-clar-q-1", title: "Payment integration (Stripe)", completed: false, source_type: "clarification" },
  ];
  const mergedDeliverables = mergeDeliverablesPreservingEdits(
    serverDeliverables,
    baseEntry.result.deliverables,
    baseEntry.deletedDeliverableIds
  );
  assert.equal(mergedDeliverables.some((d) => d.id === "del-2"), false, "Deleted deliverable must stay deleted");
  const d1 = mergedDeliverables.find((d) => d.id === "del-1");
  assert.equal(d1.title, "Custom Booking Web Portal (Updated)");
  assert.equal(d1.completed, true);
  assert.ok(mergedDeliverables.some((d) => d.id === "del-custom-99" && d.title === "Deployment Guide PDF"));
  assert.ok(mergedDeliverables.some((d) => d.id === "del-clar-q-1"));

  const serverQuestions = [
    { id: "q-1", question: "Original gateway question?", priority: "Medium", related_to: "Payments" },
    { id: "q-2", question: "Deleted timeline question?", priority: "High", related_to: "Timeline" },
  ];
  const mergedQuestions = mergeQuestionsPreservingEdits(
    serverQuestions,
    baseEntry.result.clarification_questions,
    {},
    baseEntry.deletedQuestionIds,
    "br-crud-persist"
  );
  assert.equal(mergedQuestions.some((q) => q.id === "q-2"), false, "Deleted question must stay deleted");
  const q1 = mergedQuestions.find((q) => q.id === "q-1");
  assert.equal(q1.question, "Which gateway (Stripe or Razorpay) should be integrated?");
  assert.equal(q1.answer, "Stripe");
  assert.equal(q1.status, "Answered");
  assert.ok(mergedQuestions.some((q) => q.id === "q-custom-77"));

  // Persist merged state & verify reload
  const finalEntry = normalizeAnalysisEntry({
    ...baseEntry,
    result: {
      ...baseEntry.result,
      deliverables: mergedDeliverables,
      clarification_questions: mergedQuestions,
    },
  });
  saveWorkspaceState({ activeAnalysisId: finalEntry.analysisId, analyses: [finalEntry] }, memStorage);
  const reloaded = loadWorkspaceState(memStorage);
  const restored = reloaded.analyses[0];
  assert.deepEqual(restored.deletedDeliverableIds, ["del-2"]);
  assert.deepEqual(restored.deletedQuestionIds, ["q-2"]);
  assert.equal(restored.result.deliverables.find((d) => d.id === "del-1").completed, true);
  assert.equal(restored.result.clarification_questions.find((q) => q.id === "q-custom-77").isCustom, true);
  assert.equal(restored.questionAnswers["q-1"].answer, "Stripe");
  console.log("[PASS] Checklist CRUD and custom/edited question preservation verified across save/reconcile/reload");
}
