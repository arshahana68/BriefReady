import { jsPDF } from "jspdf";
import autoTable from "jspdf-autotable";

const BRAND_NAVY = [16, 23, 42];
const BRAND_MIDNIGHT = [23, 37, 84];
const BRAND_VIOLET = [124, 58, 237];
const BRAND_BLUE = [59, 130, 246];
const SLATE_TEXT = [51, 65, 85];
const SLATE_MUTED = [100, 116, 139];
const BORDER_GRAY = [226, 232, 240];
const LIGHT_BG = [248, 250, 252];

export function sanitizePdfText(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/[\u2013\u2014]/g, "--")
    .replace(/\u2022/g, "-")
    .replace(/\u2192/g, "->")
    .replace(/\u20B9/g, "INR ")
    .replace(/\u20AC/g, "EUR ")
    .replace(/\u00A3/g, "GBP ")
    .replace(/\u2026/g, "...")
    .replace(/\s+\n/g, "\n")
    .trim();
}

function formatDateTime(iso) {
  if (!iso) return "N/A";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return sanitizePdfText(iso);
    return d.toLocaleString("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return sanitizePdfText(iso);
  }
}

export function deriveProjectName(entry) {
  const deliverables = entry?.result?.deliverables || [];
  const confirmed = entry?.result?.confirmed || [];
  for (const item of confirmed) {
    if ((item?.category || "").toLowerCase() !== "metadata") continue;
    const match = (item?.name || "").trim().match(
      /^Project Metadata:\s*(?:Project\s+(?:Name|Title)|Title|Document\s+Title|System\s+Name|Application\s+Name|Product\s+Name|Solution\s+Name)\s*\((.+)\)$/i
    );
    if (match?.[1]?.trim()) {
      return sanitizePdfText(match[1].trim());
    }
  }
  if (deliverables.length > 0 && deliverables[0]?.title) {
    return sanitizePdfText(deliverables[0].title);
  }
  const nonMetaConfirmed = confirmed.filter(
    (c) => (c?.category || "").toLowerCase() !== "metadata" && !(c?.name || "").trim().startsWith("Project Metadata:")
  );
  if (nonMetaConfirmed.length > 0 && nonMetaConfirmed[0]?.name) {
    return sanitizePdfText(nonMetaConfirmed[0].name);
  }
  const req = sanitizePdfText(entry?.request || entry?.result?.original_request || "Project Brief");
  return req.length > 64 ? `${req.slice(0, 61)}...` : req;
}

function slugifyFilename(name) {
  const slug = sanitizePdfText(name)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 42);
  return slug || "project-brief";
}

export function buildBriefPdfDocument(entry, options = {}) {
  if (!entry || !entry.result) {
    throw new Error("No project analysis data available to export.");
  }

  const result = entry.result;
  const projectName = deriveProjectName(entry);
  const generatedAt = options.generatedAt || new Date().toISOString();
  const analysisId = sanitizePdfText(entry.analysisId || "session-analysis");

  const doc = new jsPDF({
    orientation: "portrait",
    unit: "pt",
    format: "a4",
  });

  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const marginX = 40;
  const contentWidth = pageWidth - marginX * 2;
  const bottomLimit = pageHeight - 48;

  let cursorY = 36;

  const ensureSpace = (neededHeight = 60) => {
    if (cursorY + neededHeight > bottomLimit) {
      doc.addPage();
      cursorY = 44;
    }
  };

  const drawSectionHeading = (numLabel, title, badgeText = "") => {
    ensureSpace(44);
    cursorY += 8;
    doc.setFillColor(...BRAND_VIOLET);
    doc.rect(marginX, cursorY - 10, 4, 15, "F");

    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.setTextColor(...BRAND_NAVY);
    doc.text(`${numLabel}. ${sanitizePdfText(title)}`, marginX + 10, cursorY);

    if (badgeText) {
      const textWidth = doc.getTextWidth(`${numLabel}. ${sanitizePdfText(title)}`);
      const badgeX = Math.min(marginX + 18 + textWidth, pageWidth - marginX - 110);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(8);
      doc.setTextColor(...BRAND_VIOLET);
      doc.text(`[${sanitizePdfText(badgeText)}]`, badgeX, cursorY - 0.5);
    }

    cursorY += 8;
    doc.setDrawColor(...BORDER_GRAY);
    doc.setLineWidth(0.7);
    doc.line(marginX, cursorY, pageWidth - marginX, cursorY);
    cursorY += 12;
  };

  const drawParagraph = (text, opts = {}) => {
    const fontSize = opts.fontSize || 9.5;
    const color = opts.color || SLATE_TEXT;
    const style = opts.style || "normal";
    const indent = opts.indent || 0;
    const maxW = contentWidth - indent;

    doc.setFont("helvetica", style);
    doc.setFontSize(fontSize);
    doc.setTextColor(...color);

    const lines = doc.splitTextToSize(sanitizePdfText(text), maxW);
    const lineHeight = fontSize * 1.42;

    for (const line of lines) {
      ensureSpace(lineHeight + 4);
      doc.text(line, marginX + indent, cursorY);
      cursorY += lineHeight;
    }
    cursorY += opts.afterSpace ?? 4;
  };

  const drawCalloutBox = (label, text, bgColor = LIGHT_BG, borderColor = BORDER_GRAY) => {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9.5);
    const lines = doc.splitTextToSize(sanitizePdfText(text), contentWidth - 20);
    const boxHeight = Math.max(36, 22 + lines.length * 13.5);
    ensureSpace(boxHeight + 8);

    doc.setFillColor(...bgColor);
    doc.setDrawColor(...borderColor);
    doc.setLineWidth(0.8);
    doc.roundedRect(marginX, cursorY, contentWidth, boxHeight, 5, 5, "FD");

    doc.setFont("helvetica", "bold");
    doc.setFontSize(8);
    doc.setTextColor(...SLATE_MUTED);
    doc.text(sanitizePdfText(label).toUpperCase(), marginX + 10, cursorY + 13);

    doc.setFont("helvetica", "normal");
    doc.setFontSize(9.5);
    doc.setTextColor(...BRAND_NAVY);
    let innerY = cursorY + 27;
    for (const line of lines) {
      doc.text(line, marginX + 10, innerY);
      innerY += 13.5;
    }
    cursorY += boxHeight + 10;
  };

  const runTable = (head, body, extraOpts = {}) => {
    ensureSpace(50);
    autoTable(doc, {
      startY: cursorY,
      margin: { left: marginX, right: marginX, top: 44, bottom: 50 },
      head: [head.map((h) => sanitizePdfText(h))],
      body: body.map((row) => row.map((cell) => sanitizePdfText(cell))),
      theme: "grid",
      styles: {
        font: "helvetica",
        fontSize: 8.5,
        cellPadding: 5,
        textColor: SLATE_TEXT,
        lineColor: BORDER_GRAY,
        lineWidth: 0.5,
        overflow: "linebreak",
        valign: "top",
      },
      headStyles: {
        fillColor: BRAND_NAVY,
        textColor: [255, 255, 255],
        fontStyle: "bold",
        fontSize: 8.5,
      },
      alternateRowStyles: {
        fillColor: LIGHT_BG,
      },
      ...extraOpts,
    });
    cursorY = (doc.lastAutoTable?.finalY || cursorY) + 12;
  };

  // =========================================================================
  // 1. COVER / BRANDED HEADER
  // =========================================================================
  doc.setFillColor(...BRAND_NAVY);
  doc.roundedRect(marginX, cursorY, contentWidth, 96, 8, 8, "F");

  // Accent stripe
  doc.setFillColor(...BRAND_VIOLET);
  doc.rect(marginX, cursorY, 6, 96, "F");

  // Brand Title
  doc.setFont("helvetica", "bold");
  doc.setFontSize(11);
  doc.setTextColor(167, 139, 250);
  doc.text("BRIEFREADY  |  CLARITY ENGINE", marginX + 18, cursorY + 22);

  doc.setFont("helvetica", "bold");
  doc.setFontSize(17);
  doc.setTextColor(255, 255, 255);
  doc.text("Client-Ready Project Requirement Report", marginX + 18, cursorY + 44);

  doc.setFont("helvetica", "normal");
  doc.setFontSize(9.5);
  doc.setTextColor(203, 213, 225);
  const projHeaderLines = doc.splitTextToSize(`Project: ${projectName}`, contentWidth - 36);
  doc.text(projHeaderLines[0] || `Project: ${projectName}`, marginX + 18, cursorY + 63);

  doc.setFontSize(8.2);
  doc.setTextColor(148, 163, 184);
  doc.text(
    `Generated: ${formatDateTime(generatedAt)}   |   Analysis ID: ${analysisId}   |   Mode: ${sanitizePdfText(
      result.provider_info || "BriefReady Analyzer"
    )}`,
    marginX + 18,
    cursorY + 81
  );

  cursorY += 110;

  // Core Accuracy Notice Banner
  drawCalloutBox(
    "Core Accuracy Standard",
    "Never convert assumptions into confirmed facts. Confirmed items below are backed by verbatim client wording or recorded client answers. Unresolved details remain marked 'To be confirmed.' and advisory insights are explicitly labeled.",
    [238, 242, 255],
    [199, 210, 254]
  );

  // =========================================================================
  // 2. ORIGINAL CLIENT REQUEST
  // =========================================================================
  drawSectionHeading("1", "Original Client Request", "Verbatim Input Preserved");
  drawCalloutBox(
    "Original Client Message",
    `"${result.original_request || entry.request || ""}"`,
    LIGHT_BG,
    BORDER_GRAY
  );

  // =========================================================================
  // 3. EXECUTIVE SUMMARY & STRUCTURED PROJECT BRIEF
  // =========================================================================
  drawSectionHeading("2", "Executive Summary & Structured Project Brief", "Confirmed Facts Only");
  const confirmedList = result.confirmed || [];
  const unclearList = result.unclear || [];
  const missingList = result.missing || [];
  const brief = result.project_brief || {};
  const questions = result.clarification_questions || [];
  const answeredCount = questions.filter((q) => q.answer && q.answer.trim()).length;

  drawParagraph(
    `Analysis identified ${confirmedList.length} confirmed requirement(s), ${unclearList.length} unclear expectation(s), and ${missingList.length} missing requirement(s). ${answeredCount} of ${questions.length} clarification question(s) have recorded client answers.`,
    { style: "bold", color: BRAND_NAVY }
  );

  const fmtList = (arr) =>
    Array.isArray(arr) && arr.length
      ? arr.map((x) => `- ${sanitizePdfText(x)}`).join("\n")
      : "- To be confirmed.";

  runTable(
    ["Brief Section", "Confirmed Content / Current Status"],
    [
      ["Project Overview", brief.project_overview || "To be confirmed."],
      ["Project Objectives", fmtList(brief.project_objectives)],
      ["Functional Requirements", fmtList(brief.functional_requirements || brief.confirmed_features)],
      ["Deliverables", fmtList(brief.deliverables)],
      ["Technical Requirements", fmtList(brief.technical_requirements)],
      ["Constraints (Budget / Limits)", fmtList(brief.constraints)],
      ["Priorities", fmtList(brief.priorities)],
      ["Timeline", brief.timeline || "To be confirmed."],
      ["Responsibilities", fmtList(brief.responsibilities)],
    ],
    {
      columnStyles: {
        0: { cellWidth: 145, fontStyle: "bold" },
        1: { cellWidth: contentWidth - 145 },
      },
    }
  );

  // =========================================================================
  // 4. CLARITY SCORE & EXPLANATION
  // =========================================================================
  drawSectionHeading("3", "Requirement Clarity Score", "Deterministic Assessment");
  if (result.clarity_score) {
    const cs = result.clarity_score;
    drawParagraph(
      `Overall Clarity Score: ${cs.overall_score}/100 (${cs.grade})  --  Clear items: ${cs.clear_items_count}, Missing items: ${cs.missing_items_count}.`,
      { style: "bold", color: BRAND_NAVY }
    );
    if (Array.isArray(cs.factors) && cs.factors.length > 0) {
      runTable(
        ["Dimension", "Status", "Score", "Assessment Detail"],
        cs.factors.map((f) => [
          f.dimension,
          f.status,
          `${f.score}/${f.max_score}`,
          f.detail,
        ]),
        {
          columnStyles: {
            0: { cellWidth: 115, fontStyle: "bold" },
            1: { cellWidth: 68 },
            2: { cellWidth: 48 },
            3: { cellWidth: contentWidth - 231 },
          },
        }
      );
    }
    if (Array.isArray(cs.recommendations) && cs.recommendations.length > 0) {
      drawParagraph("Recommendations to Improve Clarity:", {
        style: "bold",
        fontSize: 9,
        color: BRAND_VIOLET,
        afterSpace: 2,
      });
      for (const rec of cs.recommendations) {
        drawParagraph(`- ${rec}`, { indent: 8, fontSize: 9 });
      }
    }
  } else {
    drawParagraph("Clarity score data was not available for this saved analysis.", {
      color: SLATE_MUTED,
    });
  }

  // =========================================================================
  // 5. CONFIRMED PROJECT REQUIREMENTS
  // =========================================================================
  drawSectionHeading("4", "Confirmed Project Requirements", "Verbatim Evidence");
  if (confirmedList.length > 0) {
    runTable(
      ["Requirement", "Category", "Explanation", "Original Evidence"],
      confirmedList.map((item) => [
        item.name,
        item.category || "Scope",
        item.explanation,
        item.evidence ? `"${item.evidence}"` : "N/A",
      ]),
      {
        columnStyles: {
          0: { cellWidth: 115, fontStyle: "bold" },
          1: { cellWidth: 65 },
          2: { cellWidth: 195 },
          3: { cellWidth: contentWidth - 375 },
        },
      }
    );
  } else {
    drawParagraph(
      "No explicit confirmed requirements could be extracted from the original request.",
      { color: SLATE_MUTED }
    );
  }

  // =========================================================================
  // 6. UNCLEAR & MISSING REQUIREMENTS (+ ADVISORY DEPENDENCIES)
  // =========================================================================
  drawSectionHeading("5", "Unclear & Missing Requirements", "Gaps Requiring Confirmation");
  const gapRows = [
    ...unclearList.map((u) => [
      u.severity ? `Unclear (${u.severity})` : "Unclear",
      u.name,
      u.category || "Scope",
      u.suggested_action ? `${u.explanation}\nAction: ${u.suggested_action}` : u.explanation,
      u.evidence ? `"${u.evidence}"` : "Ambiguous wording",
    ]),
    ...missingList.map((m) => {
      const resolvedQ = questions.find(
        (q) =>
          q.answer &&
          q.answer.trim() &&
          (q.related_to || "").trim().toLowerCase() === m.name.trim().toLowerCase()
      );
      const baseText = resolvedQ
        ? `${m.explanation} | Client answer: "${resolvedQ.answer}"`
        : m.suggested_action
        ? `${m.explanation}\nAction: ${m.suggested_action}`
        : m.explanation;
      return [
        resolvedQ ? "Missing (Client Answered)" : m.severity ? `Missing (${m.severity})` : "Missing",
        m.name,
        m.category || "Scope",
        baseText,
        "Not supplied in original request",
      ];
    }),
  ];

  if (gapRows.length > 0) {
    runTable(
      ["Status", "Requirement / Gap", "Category", "Explanation", "Source Note"],
      gapRows,
      {
        columnStyles: {
          0: { cellWidth: 74, fontStyle: "bold" },
          1: { cellWidth: 105, fontStyle: "bold" },
          2: { cellWidth: 58 },
          3: { cellWidth: 175 },
          4: { cellWidth: contentWidth - 412 },
        },
      }
    );
  } else {
    drawParagraph("No unclear or missing requirements identified.", { color: SLATE_MUTED });
  }

  const missingDeps = result.missing_dependencies || [];
  if (missingDeps.length > 0) {
    drawParagraph(
      "Potential Missing Dependencies (Advisory AI Suggestions -- NOT Confirmed Requirements):",
      { style: "bold", fontSize: 9, color: BRAND_MIDNIGHT, afterSpace: 3 }
    );
    runTable(
      ["Potential Dependency (Unconfirmed)", "Triggered By", "Category", "Advisory Rationale"],
      missingDeps.map((d) => [
        d.potential_dependency,
        d.evidence ? `${d.source_requirement} ("${d.evidence}")` : d.source_requirement,
        d.category,
        d.rationale,
      ]),
      {
        columnStyles: {
          0: { cellWidth: 130, fontStyle: "bold" },
          1: { cellWidth: 110 },
          2: { cellWidth: 65 },
          3: { cellWidth: contentWidth - 305 },
        },
      }
    );
  }

  // =========================================================================
  // 7. DETECTED CONFLICTS
  // =========================================================================
  drawSectionHeading("6", "Detected Requirement Conflicts", "Contradiction Check");
  const conflicts = result.conflicts || [];
  if (conflicts.length > 0) {
    runTable(
      ["Conflict", "Severity", "Supporting Evidence", "Explanation & Resolution"],
      conflicts.map((c) => [
        c.title,
        c.severity,
        (c.supporting_evidence || []).map((e) => `"${e}"`).join(", ") || "N/A",
        `${c.explanation}${c.suggested_action ? `\nSuggested Action: ${c.suggested_action}` : ""}\nSuggested Question: ${c.suggested_question}`,
      ]),
      {
        columnStyles: {
          0: { cellWidth: 115, fontStyle: "bold" },
          1: { cellWidth: 52 },
          2: { cellWidth: 115 },
          3: { cellWidth: contentWidth - 282 },
        },
      }
    );
  } else {
    drawParagraph("No direct contradictions detected among the stated requirements.", {
      color: SLATE_MUTED,
    });
  }

  // =========================================================================
  // 8. FEASIBILITY ANALYSIS & RISK BREAKDOWN
  // =========================================================================
  drawSectionHeading("7", "Feasibility Analysis & Risk Breakdown", "Advisory Estimate Only");
  const feas = result.feasibility_analysis;
  if (feas) {
    drawParagraph(feas.advisory_note || "Advisory assessment -- not a guaranteed delivery commitment.", {
      style: "italic",
      fontSize: 8.8,
      color: SLATE_MUTED,
    });
    const ind = feas.complexity_indicators || {};
    drawParagraph(
      `Overall Advisory Risk: ${feas.overall_risk}  |  Scope Tier: ${ind.scope_tier || "N/A"}  |  Platforms: ${ind.platform_count ?? 0}  |  Integrations: ${ind.integration_count ?? 0}  |  Missing Critical: ${ind.missing_critical_count ?? 0}`,
      { style: "bold", color: BRAND_NAVY }
    );

    const riskDims = [
      feas.timeline_risk,
      feas.budget_risk,
      feas.technical_complexity_risk,
      feas.dependency_risk,
    ].filter(Boolean);
    if (riskDims.length > 0) {
      runTable(
        ["Risk Dimension", "Level", "Advisory Assessment"],
        riskDims.map((r) => [r.dimension, r.level, r.summary]),
        {
          columnStyles: {
            0: { cellWidth: 145, fontStyle: "bold" },
            1: { cellWidth: 55 },
            2: { cellWidth: contentWidth - 200 },
          },
        }
      );
    }

    if (Array.isArray(feas.risks) && feas.risks.length > 0) {
      runTable(
        ["Identified Risk Driver", "Severity", "Evidence", "Explanation & Recommended Action"],
        feas.risks.map((r) => [
          r.title,
          r.severity,
          r.supporting_evidence && r.supporting_evidence.length
            ? r.supporting_evidence.map((e) => `"${e}"`).join(", ")
            : "Not supplied in original request",
          `${r.explanation}\nAction: ${r.recommended_action}`,
        ]),
        {
          columnStyles: {
            0: { cellWidth: 115, fontStyle: "bold" },
            1: { cellWidth: 52 },
            2: { cellWidth: 105 },
            3: { cellWidth: contentWidth - 272 },
          },
        }
      );
    }
  } else {
    drawParagraph("Feasibility analysis data was not available for this saved analysis.", {
      color: SLATE_MUTED,
    });
  }

  // =========================================================================
  // 9. DELIVERABLES & CHECKLIST
  // =========================================================================
  drawSectionHeading("8", "Confirmed Deliverables Checklist", "Agreed Scope Only");
  const deliverables = result.deliverables || [];
  if (deliverables.length > 0) {
    const doneCount = deliverables.filter((d) => d.completed).length;
    drawParagraph(`Completion Status: ${doneCount} of ${deliverables.length} deliverable(s) completed.`);
    runTable(
      ["Status", "Deliverable", "Source Evidence"],
      deliverables.map((d) => [
        d.completed ? "[x] Completed" : "[ ] Pending",
        d.title,
        d.evidence ? `"${d.evidence}"` : "Confirmed in session",
      ]),
      {
        columnStyles: {
          0: { cellWidth: 85, fontStyle: "bold" },
          1: { cellWidth: 230 },
          2: { cellWidth: contentWidth - 315 },
        },
      }
    );
  } else {
    drawParagraph("No confirmed deliverables recorded.", { color: SLATE_MUTED });
  }

  // =========================================================================
  // 10. CLARIFICATION QUESTIONS & RECORDED CLIENT ANSWERS
  // =========================================================================
  drawSectionHeading(
    "9",
    "Clarification Questions & Client Answers",
    `${answeredCount}/${questions.length} Answered`
  );
  if (questions.length > 0) {
    runTable(
      ["#", "Priority", "Status", "Question & Target", "Client Answer / Pending Note"],
      questions.map((q, idx) => {
        const isAns = Boolean(q.answer && q.answer.trim());
        return [
          String(idx + 1),
          q.priority,
          isAns ? "Confirmed Client Answer" : "Pending (AI Prompt)",
          `${q.question}\n(Relates to: ${q.related_to})`,
          isAns
            ? `${q.answer}\n[Recorded: ${formatDateTime(q.answeredAt)}]`
            : `Pending client reply.\nPrompt rationale: ${q.reason}`,
        ];
      }),
      {
        columnStyles: {
          0: { cellWidth: 24 },
          1: { cellWidth: 50 },
          2: { cellWidth: 84, fontStyle: "bold" },
          3: { cellWidth: 185 },
          4: { cellWidth: contentWidth - 343 },
        },
      }
    );
  } else {
    drawParagraph("No clarification questions recorded for this analysis.", {
      color: SLATE_MUTED,
    });
  }

  // =========================================================================
  // 11. SCOPE CREEP FINDINGS (IF AVAILABLE)
  // =========================================================================
  drawSectionHeading("10", "Scope Creep Findings", "Follow-Up Comparisons");
  const scopeChecks = entry.scopeChecks || [];
  if (scopeChecks.length > 0) {
    scopeChecks.forEach((sc, scIdx) => {
      drawParagraph(
        `Scope Check #${scopeChecks.length - scIdx} (${formatDateTime(sc.checkedAt)}) -- Risk: ${sc.overall_creep_risk} | Follow-Up: "${sc.follow_up_message}"`,
        { style: "bold", fontSize: 9, color: BRAND_NAVY }
      );
      drawParagraph(sc.summary, { fontSize: 9, afterSpace: 4 });

      if (Array.isArray(sc.changes) && sc.changes.length > 0) {
        runTable(
          ["Change", "Category / Severity", "Follow-Up Evidence", "Qualitative Impact & Action"],
          sc.changes.map((ch) => [
            `${ch.description}\n(${ch.included_in_original_scope ? "Expanded baseline" : "Not in original scope"})`,
            `${ch.category}\n${ch.severity} Severity`,
            `"${ch.evidence}"`,
            `Timeline: ${ch.timeline_impact}\nBudget: ${ch.budget_impact}\nAction: ${ch.recommended_action}`,
          ]),
          {
            columnStyles: {
              0: { cellWidth: 115, fontStyle: "bold" },
              1: { cellWidth: 78 },
              2: { cellWidth: 95 },
              3: { cellWidth: contentWidth - 288 },
            },
          }
        );
      } else {
        drawParagraph("No scope expansion was identified in this follow-up message.", {
          fontSize: 9,
          color: SLATE_MUTED,
        });
      }
    });
  } else {
    drawParagraph("No follow-up scope creep checks have been run for this project analysis.", {
      color: SLATE_MUTED,
    });
  }

  // =========================================================================
  // 12. PROJECT DECISIONS & CHANGE HISTORY
  // =========================================================================
  drawSectionHeading("11", "Project Decisions & Change History", "Chronological Audit Log");
  const decisions = entry.decisions || [];
  if (decisions.length > 0) {
    runTable(
      ["Date & Time", "Event Type", "Decision / Change Summary", "Details"],
      decisions.map((d) => [
        formatDateTime(d.timestamp),
        d.type,
        d.summary,
        d.detail || "--",
      ]),
      {
        columnStyles: {
          0: { cellWidth: 95 },
          1: { cellWidth: 76, fontStyle: "bold" },
          2: { cellWidth: 145 },
          3: { cellWidth: contentWidth - 316 },
        },
      }
    );
  } else {
    drawParagraph("No decision history events recorded for this analysis.", {
      color: SLATE_MUTED,
    });
  }

  // =========================================================================
  // RUNNING HEADER & FOOTER WITH PAGE NUMBERS ON EVERY PAGE
  // =========================================================================
  const totalPages = doc.getNumberOfPages();
  for (let pageNum = 1; pageNum <= totalPages; pageNum += 1) {
    doc.setPage(pageNum);

    if (pageNum > 1) {
      doc.setFont("helvetica", "bold");
      doc.setFontSize(8);
      doc.setTextColor(...SLATE_MUTED);
      doc.text("BriefReady  |  Client-Ready Project Requirement Report", marginX, 24);
      doc.setFont("helvetica", "normal");
      doc.text(
        sanitizePdfText(projectName).slice(0, 48),
        pageWidth - marginX,
        24,
        { align: "right" }
      );
      doc.setDrawColor(...BORDER_GRAY);
      doc.setLineWidth(0.5);
      doc.line(marginX, 30, pageWidth - marginX, 30);
    }

    // Footer bar
    doc.setDrawColor(...BORDER_GRAY);
    doc.setLineWidth(0.6);
    doc.line(marginX, pageHeight - 34, pageWidth - marginX, pageHeight - 34);

    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(...SLATE_MUTED);
    doc.text(
      `BriefReady Clarity Engine  |  Analysis ${analysisId}  |  Generated ${formatDateTime(generatedAt)}`,
      marginX,
      pageHeight - 20
    );
    doc.setFont("helvetica", "bold");
    doc.text(`Page ${pageNum} of ${totalPages}`, pageWidth - marginX, pageHeight - 20, {
      align: "right",
    });
  }

  const filename = `briefready-${slugifyFilename(projectName)}.pdf`;
  return { doc, filename, projectName, totalPages };
}

export function exportProjectBriefPdf(entry) {
  const { doc, filename, projectName, totalPages } = buildBriefPdfDocument(entry);
  doc.save(filename);
  return { filename, projectName, totalPages };
}
