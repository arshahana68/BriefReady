import assert from "node:assert/strict";
import { buildBriefPdfDocument, deriveProjectName } from "../src/utils/pdfExport.js";

function extractPdfAsciiText(doc) {
  const arrBuf = doc.output("arraybuffer");
  return Buffer.from(arrBuf).toString("latin1");
}

// 1. Complete project PDF (missing budget/timeline preserved as "To be confirmed.", client answers, scope creep, decisions)
{
  const longOriginalRequest =
    "Build a modern e-commerce website with payment functionality and inventory alerts for artisan ceramicists across North America. Complete it ASAP. " +
    "The storefront must showcase high-resolution product photos, category filtering, and clear shipping estimates without inventing unconfirmed policies.";

  const entryA = {
    analysisId: "br-test-pdf-a",
    request: longOriginalRequest,
    result: {
      original_request: longOriginalRequest,
      analysis_mode: "rule_based_fallback",
      provider_info: "Demo Rule-Based Analyzer",
      confirmed: [
        {
          id: "conf-1",
          name: "E-commerce website",
          status: "Confirmed",
          explanation: "Explicitly requested by client.",
          evidence: "e-commerce website",
          category: "Deliverable",
        },
        {
          id: "conf-2",
          name: "Payment functionality",
          status: "Confirmed",
          explanation: "Explicitly requested.",
          evidence: "payment functionality",
          category: "Feature",
        },
      ],
      unclear: [
        {
          id: "unc-1",
          name: "Vague visual style ('modern')",
          status: "Unclear",
          explanation: "Needs design references.",
          evidence: "modern",
          category: "Design",
        },
      ],
      missing: [
        {
          id: "miss-1",
          name: "Exact Delivery Date & Milestones",
          status: "Missing",
          explanation: "No concrete launch date supplied.",
          evidence: null,
          category: "Timeline",
        },
        {
          id: "miss-2",
          name: "Payment Gateway & Supported Methods",
          status: "Missing",
          explanation: "No payment provider supplied.",
          evidence: null,
          category: "Integrations",
        },
      ],
      project_brief: {
        project_overview: "Build an e-commerce website including payment functionality.",
        project_objectives: ["Deliver e-commerce website."],
        confirmed_features: ["Payment functionality"],
        deliverables: ["E-commerce website", "Payment functionality"],
        technical_requirements: ["To be confirmed."],
        constraints: ["To be confirmed."],
        timeline: "To be confirmed.",
        responsibilities: ["To be confirmed."],
      },
      deliverables: [
        { id: "del-1", title: "E-commerce website", completed: true, evidence: "e-commerce website" },
        { id: "del-2", title: "Payment functionality", completed: false, evidence: "payment functionality" },
      ],
      clarification_questions: [
        {
          id: "q-1",
          question: "Which payment gateway should be integrated?",
          priority: "High",
          related_to: "Payment Gateway & Supported Methods",
          reason: "Affects webhooks.",
          answer: "Stripe with USD checkout",
          answeredAt: "2026-12-21T16:00:00.000Z",
          status: "Answered",
        },
        {
          id: "q-2",
          question: "What is your exact launch date?",
          priority: "High",
          related_to: "Exact Delivery Date & Milestones",
          reason: "Defines schedule.",
          status: "Pending",
        },
      ],
      clarity_score: {
        overall_score: 57,
        grade: "Needs Clarification",
        clear_items_count: 2,
        missing_items_count: 2,
        factors: [
          {
            dimension: "Timeline Clarity",
            status: "Unclear",
            score: 2,
            max_score: 10,
            detail: "Urgency expressed without dates.",
          },
        ],
        recommendations: ["Confirm exact launch date."],
      },
      conflicts: [
        {
          id: "conf-alert-1",
          title: "Large Scope vs Short Timeline",
          severity: "High",
          supporting_evidence: ["e-commerce website", "ASAP"],
          explanation: "Timeline needs clarification.",
          suggested_question: "What is your target launch date?",
        },
      ],
      missing_dependencies: [
        {
          id: "dep-1",
          source_requirement: "Online payments",
          potential_dependency: "Order confirmation & refund workflow",
          category: "Operations",
          rationale: "Requires refund policy confirmation.",
          is_confirmed: false,
          evidence: "payment functionality",
        },
      ],
      feasibility_analysis: {
        overall_risk: "High",
        advisory_note: "Advisory feasibility & risk assessment -- not a guaranteed delivery commitment.",
        timeline_risk: { dimension: "Timeline Risk", level: "High", summary: "No concrete launch date." },
        budget_risk: { dimension: "Budget Risk", level: "High", summary: "No budget supplied." },
        technical_complexity_risk: { dimension: "Technical Complexity Risk", level: "Medium", summary: "Stack TBC." },
        dependency_risk: { dimension: "Dependency Risk", level: "Medium", summary: "1 advisory dependency." },
        complexity_indicators: {
          scope_tier: "Large",
          platform_count: 1,
          integration_count: 1,
          missing_critical_count: 2,
          potential_dependency_count: 1,
        },
        risks: [],
        recommended_next_steps: ["Confirm gateway and target launch date."],
      },
    },
    scopeChecks: [
      {
        id: "sc-run-1",
        checkedAt: "2026-12-21T16:05:00.000Z",
        original_request: longOriginalRequest,
        follow_up_message: "Can we also build an Android app?",
        scope_creep_detected: true,
        overall_creep_risk: "High",
        summary: "Detected 1 scope change.",
        changes: [
          {
            id: "sc-1",
            description: "Android mobile app",
            category: "New Platform",
            severity: "High",
            evidence: "Android app",
            included_in_original_scope: false,
            explanation: "Adds mobile platform outside original scope.",
            timeline_impact: "Extends delivery schedule.",
            budget_impact: "Increases engineering effort.",
            recommended_action: "Issue change addendum.",
          },
        ],
      },
    ],
    decisions: [
      {
        id: "dec-1",
        timestamp: "2026-12-21T16:05:00.000Z",
        type: "scope_check",
        summary: "Scope creep check flagged Android app",
        detail: "High risk platform addition.",
      },
    ],
  };

  const entryB = {
    analysisId: "br-test-pdf-b",
    request: "Develop a portfolio website for a photographer with an image gallery and contact form.",
    result: {
      original_request: "Develop a portfolio website for a photographer with an image gallery and contact form.",
      analysis_mode: "rule_based_fallback",
      provider_info: "Demo Rule-Based Analyzer",
      confirmed: [
        {
          id: "conf-b1",
          name: "Photographer Portfolio Secret Marker",
          status: "Confirmed",
          explanation: "Explicitly requested.",
          evidence: "portfolio website for a photographer",
          category: "Deliverable",
        },
      ],
      unclear: [],
      missing: [],
      project_brief: {
        project_overview: "Build a portfolio website for a photographer.",
        project_objectives: ["Showcase photography."],
        confirmed_features: ["Image gallery", "Contact form"],
        deliverables: ["Portfolio website for a photographer"],
        technical_requirements: ["To be confirmed."],
        constraints: ["To be confirmed."],
        timeline: "To be confirmed.",
        responsibilities: ["To be confirmed."],
      },
      deliverables: [
        { id: "del-b1", title: "Portfolio website for a photographer", completed: false, evidence: "portfolio website for a photographer" },
      ],
      clarification_questions: [],
      conflicts: [],
      missing_dependencies: [],
    },
    scopeChecks: [],
    decisions: [],
  };

  assert.equal(deriveProjectName(entryA), "E-commerce website");
  assert.equal(deriveProjectName(entryB), "Portfolio website for a photographer");

  // Build PDF A (compressed=false or inspectable via raw output)
  const pdfA = buildBriefPdfDocument(entryA);
  assert.ok(pdfA.filename.endsWith(".pdf"));
  assert.ok(pdfA.totalPages >= 2);
  const rawA = pdfA.doc.output("arraybuffer");
  assert.ok(rawA.byteLength > 3000, "Generated PDF A must be a non-empty valid PDF binary");
  const headerA = Buffer.from(rawA.slice(0, 8)).toString("latin1");
  assert.ok(headerA.startsWith("%PDF-"), `Expected %PDF- header, got ${headerA}`);

  const pdfB = buildBriefPdfDocument(entryB);
  const rawB = pdfB.doc.output("arraybuffer");
  const headerB = Buffer.from(rawB.slice(0, 8)).toString("latin1");
  assert.ok(headerB.startsWith("%PDF-"));

  // Check uncompressed content isolation using jsPDF internal pages array (strip PDF stream operators/newlines)
  const normalizeStream = (doc) =>
    doc.internal.pages
      .flat()
      .join(" ")
      .replace(/\\\(/g, "(")
      .replace(/\\\)/g, ")")
      .replace(/\s+/g, " ");

  const pagesTextA = normalizeStream(pdfA.doc);
  const pagesTextB = normalizeStream(pdfB.doc);

  assert.ok(pagesTextA.includes("br-test-pdf-a"));
  assert.ok(pagesTextA.includes("To be confirmed."));
  assert.ok(pagesTextA.includes("Stripe with USD checkout"));
  assert.ok(pagesTextA.includes("Android mobile app"));
  assert.ok(pagesTextA.includes("Confirmed") && pagesTextA.includes("Client"));
  assert.ok(pagesTextA.includes("Pending") && pagesTextA.includes("Pending client reply."));
  assert.ok(!pagesTextA.includes("Photographer Portfolio Secret Marker"), "PDF A must not contain data from Analysis B");

  assert.ok(pagesTextB.includes("br-test-pdf-b"));
  assert.ok(!pagesTextB.includes("Stripe with USD checkout"), "PDF B must not contain answers from Analysis A");
  assert.ok(!pagesTextB.includes("Android mobile app"), "PDF B must not contain scope creep from Analysis A");

  console.log(
    `[PASS] Step 6 PDF generation verified: PDF_A=${pdfA.totalPages} pages (${rawA.byteLength} bytes), PDF_B=${pdfB.totalPages} pages (${rawB.byteLength} bytes), strict analysis isolation confirmed`
  );
}
