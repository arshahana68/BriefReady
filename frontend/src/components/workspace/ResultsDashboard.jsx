import React, { useState } from "react";
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Cpu,
  Download,
  FileText,
  Info,
  Keyboard,
  Quote,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import EvidenceHighlighter from "./EvidenceHighlighter";
import IntelligenceSummary from "./IntelligenceSummary";
import { getResolvedRequirementMap } from "../../utils/storage";

const SEVERITY_PILL_STYLES = {
  High: "bg-rose-500/15 text-rose-300 border-rose-400/30",
  Medium: "bg-amber-500/15 text-amber-300 border-amber-400/30",
  Low: "bg-blue-500/15 text-blue-300 border-blue-400/30",
};

function SourceCredibilityBadge({ item, theme }) {
  if (theme === "Missing") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-rose-400/25 bg-rose-500/10 px-2 py-0.5 text-[10px] font-semibold text-rose-300">
        Unverified · Absent in Source
      </span>
    );
  }
  if (item.source_type === "clarification") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-emerald-400/30 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
        <ShieldCheck className="h-3 w-3" />
        <span>{item.source_document || "Client Q&A"}</span>
      </span>
    );
  }
  if (item.source_type === "document") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-violet-400/30 bg-violet-500/15 px-2 py-0.5 text-[10px] font-semibold text-violet-300">
        <FileText className="h-3 w-3" />
        <span>Doc: {item.source_document || "Uploaded"}</span>
      </span>
    );
  }
  if (item.source_type === "both") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-emerald-400/30 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
        <FileText className="h-3 w-3" />
        <span>Typed + Doc Verified</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-blue-400/25 bg-blue-500/10 px-2 py-0.5 text-[10px] font-semibold text-blue-300">
      <Keyboard className="h-3 w-3" />
      <span>Typed · Verbatim</span>
    </span>
  );
}

function RequirementCard({ item, theme, resolution, onCopyItem }) {
  const [copied, setCopied] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);

  const styles = {
    Confirmed: {
      border: "border-emerald-400/25 hover:border-emerald-400/45",
      bg: "bg-[#080B12]",
      badge: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
      evidenceBox: "bg-emerald-500/[0.06] border-emerald-400/25 text-emerald-200",
      icon: CheckCircle2,
      iconColor: "text-emerald-400",
    },
    Unclear: {
      border: "border-amber-400/25 hover:border-amber-400/45",
      bg: "bg-[#080B12]",
      badge: "bg-amber-500/15 text-amber-300 border-amber-400/30",
      evidenceBox: "bg-amber-500/[0.06] border-amber-400/25 text-amber-200",
      icon: AlertTriangle,
      iconColor: "text-amber-400",
    },
    Missing: {
      border: "border-rose-400/25 hover:border-rose-400/45",
      bg: "bg-[#080B12]",
      badge: "bg-rose-500/15 text-rose-300 border-rose-400/30",
      evidenceBox: "bg-rose-500/[0.06] border-rose-400/25 text-rose-200",
      icon: XCircle,
      iconColor: "text-rose-400",
    },
  }[theme];

  const Icon = styles.icon;

  const handleCopy = async () => {
    const lines = [
      `[${item.status.toUpperCase()}${item.severity ? ` · ${item.severity} Severity` : ""}] ${item.name}`,
      `Reason: ${item.explanation}`,
      ...(item.suggested_action ? [`Suggested Action: ${item.suggested_action}`] : []),
      item.evidence
        ? `Original Evidence: "${item.evidence}"`
        : "Original Evidence: Not supplied in client request.",
    ].join("\n");
    const ok = await onCopyItem(lines, `${item.name} copied`);
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  return (
    <div
      className={`rounded-xl border ${styles.border} ${styles.bg} p-4 transition-all flex flex-col justify-between gap-3`}
    >
      <div className="space-y-2.5">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-start gap-2 min-w-0">
            <Icon className={`h-4 w-4 shrink-0 mt-0.5 ${styles.iconColor}`} />
            <h4 className="text-sm font-bold text-white leading-snug">
              {item.name}
            </h4>
          </div>
          <button
            type="button"
            onClick={handleCopy}
            title="Copy requirement"
            className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2 py-1 text-[11px] font-medium text-slate-300 hover:bg-white/[0.1] hover:text-white transition-colors"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-400" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                Copy
              </>
            )}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold ${styles.badge}`}
          >
            {item.status}
          </span>
          {resolution && (
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-400/35 bg-emerald-500/20 px-2 py-0.5 text-[11px] font-bold text-emerald-200">
              <ShieldCheck className="h-3 w-3" />
              Resolved by Client
            </span>
          )}
          {item.category && (
            <span className="inline-flex items-center rounded-md bg-white/[0.06] border border-white/10 px-2 py-0.5 text-[11px] font-medium text-slate-300">
              {item.category}
            </span>
          )}
          {theme !== "Confirmed" && item.severity && (
            <span
              className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[10px] font-bold uppercase ${
                SEVERITY_PILL_STYLES[item.severity] || SEVERITY_PILL_STYLES.Medium
              }`}
            >
              {item.severity} Severity
            </span>
          )}
          <SourceCredibilityBadge item={item} theme={theme} />
        </div>

        <p className="text-xs sm:text-[13px] leading-relaxed text-slate-300">
          {item.explanation}
        </p>
      </div>

      {theme !== "Confirmed" && item.suggested_action && !resolution && (
        <div className="rounded-lg border border-white/[0.08] bg-white/[0.03] px-3 py-2 text-xs text-slate-200">
          <span className="font-bold text-violet-300">Suggested Action: </span>
          <span>{item.suggested_action}</span>
        </div>
      )}

      {resolution && (
        <div className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          <div className="font-bold text-emerald-300 mb-0.5">
            Recorded Client Clarification:
          </div>
          <div>{resolution.answer}</div>
        </div>
      )}

      {item.evidence ? (
        <div className={`rounded-lg border px-3 py-2 text-xs ${styles.evidenceBox}`}>
          <div className="flex items-center justify-between gap-2 mb-0.5">
            <span className="flex items-center gap-1.5 font-semibold opacity-90">
              <Quote className="h-3 w-3" />
              <span>Original Evidence</span>
            </span>
            <button
              type="button"
              onClick={() => setDetailsOpen((prev) => !prev)}
              aria-expanded={detailsOpen}
              className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-slate-300 hover:text-white"
            >
              {detailsOpen ? (
                <>
                  Less <ChevronUp className="h-3 w-3" />
                </>
              ) : (
                <>
                  Source Info <ChevronDown className="h-3 w-3" />
                </>
              )}
            </button>
          </div>
          <div className="font-mono break-words">&ldquo;{item.evidence}&rdquo;</div>
          {detailsOpen && (
            <div className="mt-2 pt-2 border-t border-white/10 text-[11px] text-slate-300 space-y-0.5">
              <div>
                <strong>Provenance:</strong>{" "}
                {item.source_type === "document"
                  ? `Extracted from uploaded file (${item.source_document || "Document"})`
                  : item.source_type === "clarification"
                  ? `Verified from ${item.source_document || "Client Q&A"}`
                  : item.source_type === "both"
                  ? `Cross-matched in typed input and ${item.source_document || "document"}`
                  : "Matched verbatim inside primary typed request"}
              </div>
              <div>
                <strong>Span Length:</strong> {item.evidence.length} characters
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className={`rounded-lg border px-3 py-2 text-xs ${styles.evidenceBox}`}>
          <span className="font-medium">
            Evidence: Detail not supplied in the original client request.
          </span>
        </div>
      )}
    </div>
  );
}

export default function ResultsDashboard({
  result,
  questionAnswers = {},
  onCopyText,
  onResetInput,
  onExportPdf,
}) {
  const [provenanceOpen, setProvenanceOpen] = useState(false);

  if (!result) return null;

  const resolvedMap = getResolvedRequirementMap(
    result.clarification_questions,
    questionAnswers
  );
  const resolvedMissingCount = result.missing.filter(
    (m) => Boolean(resolvedMap[m.name.trim().toLowerCase()])
  ).length;
  const resolvedUnclearCount = result.unclear.filter(
    (u) => Boolean(resolvedMap[u.name.trim().toLowerCase()])
  ).length;
  const clarifiedConfirmedCount = (result.confirmed || []).filter(
    (c) => c.source_type === "clarification"
  ).length;
  const totalResolvedByClient =
    clarifiedConfirmedCount + resolvedMissingCount + resolvedUnclearCount;
  const uploadedDocsCount = Array.isArray(result.uploaded_documents)
    ? result.uploaded_documents.length
    : 0;
  const hasDocuments = uploadedDocsCount > 0;

  const confirmedCount = result.confirmed.length;
  const unclearCount = result.unclear.length;
  const missingCount = result.missing.length;
  const totalCount = confirmedCount + unclearCount + missingCount;
  const verbatimBackedCount =
    result.confirmed.filter((c) => Boolean(c.evidence)).length +
    result.unclear.filter((u) => Boolean(u.evidence)).length;

  const isLlm = result.analysis_mode === "llm";

  return (
    <div className="rounded-3xl border border-white/[0.08] bg-[#080B12] p-4 sm:p-6 lg:p-7 text-slate-100 shadow-2xl space-y-6 animate-fadeInUp">
      {/* Top Investigation Header & Credibility Telemetry */}
      <div className="rounded-2xl border border-white/[0.08] bg-[#0D1322] p-5 sm:p-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-5 border-b border-white/[0.08]">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 border border-emerald-400/30 px-3 py-1 text-xs font-bold text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Analysis Completed
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                  isLlm
                    ? "bg-violet-500/15 border-violet-400/30 text-violet-300"
                    : "bg-blue-500/15 border-blue-400/25 text-blue-200"
                }`}
              >
                {isLlm ? (
                  <Bot className="h-3.5 w-3.5" />
                ) : (
                  <Cpu className="h-3.5 w-3.5" />
                )}
                {result.provider_info}
              </span>
              {totalResolvedByClient > 0 && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/35 bg-emerald-500/15 px-3 py-1 text-xs font-bold text-emerald-300">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {totalResolvedByClient} Resolved by Client
                </span>
              )}
              {hasDocuments && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-400/30 bg-violet-500/15 px-3 py-1 text-xs font-bold text-violet-300">
                  <FileText className="h-3.5 w-3.5" />
                  {uploadedDocsCount} Document{uploadedDocsCount > 1 ? "s" : ""} Included
                </span>
              )}
            </div>
            <h3 className="text-xl sm:text-2xl font-extrabold tracking-tight text-white">
              AI Requirement Investigation Report
            </h3>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {onExportPdf && (
              <button
                type="button"
                onClick={onExportPdf}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2.5 text-xs font-semibold text-white shadow-md shadow-[#7C3AED]/25 hover:brightness-110 transition-all"
              >
                <Download className="h-3.5 w-3.5" />
                Download Client-Ready PDF
              </button>
            )}
            <button
              type="button"
              onClick={onResetInput}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/[0.05] px-4 py-2.5 text-xs font-semibold text-slate-200 hover:bg-white/[0.1] transition-colors"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Analyse Another Request
            </button>
          </div>
        </div>

        {result.notice && (
          <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-blue-400/25 bg-blue-500/[0.08] px-4 py-3 text-xs sm:text-sm text-blue-200">
            <Info className="h-4 w-4 shrink-0 mt-0.5 text-blue-300" />
            <span>{result.notice}</span>
          </div>
        )}

        {/* 4 Summary Counters */}
        <div className="mt-5 grid grid-cols-2 lg:grid-cols-4 gap-3.5">
          <div className="rounded-xl border border-white/[0.08] bg-[#080B12] p-4">
            <div className="text-xs font-semibold text-slate-400">
              Total Identified Items
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold font-mono text-white">
              {totalCount}
            </div>
          </div>
          <div className="rounded-xl border border-emerald-400/25 bg-emerald-500/[0.06] p-4">
            <div className="text-xs font-semibold text-emerald-300">
              Confirmed
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold font-mono text-emerald-300">
              {confirmedCount}
            </div>
          </div>
          <div className="rounded-xl border border-amber-400/25 bg-amber-500/[0.06] p-4">
            <div className="text-xs font-semibold text-amber-300">
              Unclear
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold font-mono text-amber-300">
              {unclearCount}
            </div>
          </div>
          <div className="rounded-xl border border-rose-400/25 bg-rose-500/[0.06] p-4">
            <div className="text-xs font-semibold text-rose-300">
              Missing
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold font-mono text-rose-300">
              {missingCount}
            </div>
          </div>
        </div>

        {/* Expandable Source Credibility & Provenance Telemetry */}
        <div className="mt-4 pt-3 border-t border-white/[0.07]">
          <button
            type="button"
            onClick={() => setProvenanceOpen((prev) => !prev)}
            aria-expanded={provenanceOpen}
            className="inline-flex items-center gap-2 text-xs font-semibold text-slate-300 hover:text-white transition-colors"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
            <span>
              Source Credibility &amp; Provenance: {verbatimBackedCount} verbatim-grounded ·{" "}
              {missingCount} unverified gap{missingCount === 1 ? "" : "s"}
            </span>
            {provenanceOpen ? (
              <ChevronUp className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            )}
          </button>

          {provenanceOpen && (
            <div className="mt-3 grid gap-3 sm:grid-cols-3 rounded-xl border border-white/[0.07] bg-[#080B12] p-3.5 text-xs text-slate-300">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Analysis Mode
                </div>
                <div className="mt-1 font-semibold text-white">
                  {isLlm ? "LLM Structured Verification" : "Deterministic Rule-Based Demo"}
                </div>
                <div className="text-[11px] text-slate-400 mt-0.5">
                  Provider: {result.provider_info}
                </div>
              </div>
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Evidence Grounding
                </div>
                <div className="mt-1 font-semibold text-emerald-300">
                  {verbatimBackedCount} of {confirmedCount + unclearCount} cited items checked verbatim
                </div>
                <div className="text-[11px] text-slate-400 mt-0.5">
                  Missing gaps carry no invented quotes
                </div>
              </div>
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Input Sources
                </div>
                <div className="mt-1 font-semibold text-blue-300">
                  {hasDocuments
                    ? `Typed input + ${uploadedDocsCount} uploaded document${uploadedDocsCount > 1 ? "s" : ""}`
                    : "Direct client message text"}
                </div>
                <div className="text-[11px] text-slate-400 mt-0.5">
                  {(result.original_request || "").length.toLocaleString()} total analyzed characters
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Prominent Verdict + Smart Requirement Intelligence */}
      <IntelligenceSummary
        clarityScore={result.clarity_score}
        conflicts={result.conflicts || []}
        missingDependencies={result.missing_dependencies || []}
        feasibilityAnalysis={result.feasibility_analysis}
        acceptanceRecommendation={result.acceptance_recommendation}
        onCopyText={onCopyText}
      />

      {/* Original Request & Document Verbatim Evidence Map */}
      <EvidenceHighlighter
        originalText={result.original_request}
        manualRequest={result.manual_request}
        uploadedDocuments={result.uploaded_documents || []}
        confirmed={result.confirmed}
        unclear={result.unclear}
      />

      {/* Supporting & Gap Classification Evidence Columns */}
      <div className="grid gap-6 lg:grid-cols-3 items-start">
        {/* SUPPORTING EVIDENCE: CONFIRMED */}
        <section className="rounded-2xl border border-emerald-400/25 bg-emerald-500/[0.04] p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-emerald-400/20 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/20 border border-emerald-400/30 text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
              </span>
              <div>
                <h4 className="text-sm font-extrabold uppercase tracking-wide text-emerald-300">
                  Confirmed
                </h4>
                <p className="text-[11px] text-slate-400">
                  Supporting verbatim facts
                </p>
              </div>
            </div>
            <span className="rounded-full bg-emerald-500/20 border border-emerald-400/30 px-2.5 py-0.5 text-xs font-bold font-mono text-emerald-200">
              {confirmedCount}
            </span>
          </div>

          {confirmedCount === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No explicit confirmed items were extracted.
            </p>
          ) : (
            <div className="space-y-3">
              {result.confirmed.map((item) => (
                <RequirementCard
                  key={item.id}
                  item={item}
                  theme="Confirmed"
                  hasDocuments={hasDocuments}
                  onCopyItem={onCopyText}
                />
              ))}
            </div>
          )}
        </section>

        {/* AMBIGUOUS EVIDENCE: UNCLEAR */}
        <section className="rounded-2xl border border-amber-400/25 bg-amber-500/[0.04] p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-amber-400/20 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-500/20 border border-amber-400/30 text-amber-300">
                <AlertTriangle className="h-4 w-4" />
              </span>
              <div>
                <h4 className="text-sm font-extrabold uppercase tracking-wide text-amber-300">
                  Unclear
                </h4>
                <p className="text-[11px] text-slate-400">
                  Ambiguous or vague wording
                </p>
              </div>
            </div>
            <span className="rounded-full bg-amber-500/20 border border-amber-400/30 px-2.5 py-0.5 text-xs font-bold font-mono text-amber-200">
              {unclearCount}
            </span>
          </div>

          {unclearCount === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No vague or ambiguous expressions detected.
            </p>
          ) : (
            <div className="space-y-3">
              {result.unclear.map((item) => (
                <RequirementCard
                  key={item.id}
                  item={item}
                  theme="Unclear"
                  hasDocuments={hasDocuments}
                  resolution={resolvedMap[item.name.trim().toLowerCase()] || null}
                  onCopyItem={onCopyText}
                />
              ))}
            </div>
          )}
        </section>

        {/* CONTRADICTING / UNSUPPLIED GAPS: MISSING */}
        <section className="rounded-2xl border border-rose-400/25 bg-rose-500/[0.04] p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-rose-400/20 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-500/20 border border-rose-400/30 text-rose-300">
                <XCircle className="h-4 w-4" />
              </span>
              <div>
                <h4 className="text-sm font-extrabold uppercase tracking-wide text-rose-300">
                  Missing
                </h4>
                <p className="text-[11px] text-slate-400">
                  Important gaps not supplied
                </p>
              </div>
            </div>
            <span className="rounded-full bg-rose-500/20 border border-rose-400/30 px-2.5 py-0.5 text-xs font-bold font-mono text-rose-200">
              {missingCount}
            </span>
          </div>

          {missingCount === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No critical missing requirements detected.
            </p>
          ) : (
            <div className="space-y-3">
              {result.missing.map((item) => (
                <RequirementCard
                  key={item.id}
                  item={item}
                  theme="Missing"
                  resolution={resolvedMap[item.name.trim().toLowerCase()] || null}
                  onCopyItem={onCopyText}
                />
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
