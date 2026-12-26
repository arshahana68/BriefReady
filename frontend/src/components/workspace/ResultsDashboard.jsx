import React from "react";
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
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
  High: "bg-rose-50 text-rose-700 border-rose-200",
  Medium: "bg-amber-50 text-amber-800 border-amber-200",
  Low: "bg-blue-50 text-blue-700 border-blue-200",
};

function RequirementCard({ item, theme, resolution, hasDocuments = false, onCopyItem }) {
  const [copied, setCopied] = React.useState(false);

  const styles = {
    Confirmed: {
      border: "border-emerald-200 hover:border-emerald-300",
      bg: "bg-white",
      badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
      evidenceBox: "bg-emerald-50/70 border-emerald-200 text-emerald-900",
      icon: CheckCircle2,
      iconColor: "text-emerald-600",
    },
    Unclear: {
      border: "border-amber-200 hover:border-amber-300",
      bg: "bg-white",
      badge: "bg-amber-50 text-amber-700 border-amber-200",
      evidenceBox: "bg-amber-50/70 border-amber-200 text-amber-900",
      icon: AlertTriangle,
      iconColor: "text-amber-600",
    },
    Missing: {
      border: "border-rose-200 hover:border-rose-300",
      bg: "bg-white",
      badge: "bg-rose-50 text-rose-700 border-rose-200",
      evidenceBox: "bg-rose-50/60 border-rose-200 text-rose-800",
      icon: XCircle,
      iconColor: "text-rose-600",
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
      className={`rounded-xl border ${styles.border} ${styles.bg} p-4 shadow-sm transition-all hover:shadow-md flex flex-col justify-between gap-3`}
    >
      <div className="space-y-2.5">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-start gap-2 min-w-0">
            <Icon className={`h-4 w-4 shrink-0 mt-0.5 ${styles.iconColor}`} />
            <h4 className="text-sm font-bold text-[#10172A] leading-snug">
              {item.name}
            </h4>
          </div>
          <button
            type="button"
            onClick={handleCopy}
            title="Copy requirement"
            className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition-colors"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600" />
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
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-300 bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-800">
              <ShieldCheck className="h-3 w-3" />
              Resolved by Client
            </span>
          )}
          {item.category && (
            <span className="inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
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
          {item.source_type === "clarification" && theme === "Confirmed" && (
            <span className="inline-flex items-center gap-1 rounded-md border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-semibold text-teal-800">
              <ShieldCheck className="h-3 w-3" />
              <span>{item.source_document || "Client Q&A"}</span>
            </span>
          )}
          {hasDocuments && theme !== "Missing" && item.source_type !== "clarification" && (
            <span
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                item.source_type === "document"
                  ? "border-violet-200 bg-violet-50 text-[#7C3AED]"
                  : item.source_type === "both"
                  ? "border-teal-200 bg-teal-50 text-teal-800"
                  : "border-blue-200 bg-blue-50 text-[#3B82F6]"
              }`}
            >
              {item.source_type === "document" ? (
                <>
                  <FileText className="h-3 w-3" />
                  <span>Doc: {item.source_document || "Uploaded"}</span>
                </>
              ) : item.source_type === "both" ? (
                <>
                  <FileText className="h-3 w-3" />
                  <span>Typed + Doc</span>
                </>
              ) : (
                <>
                  <Keyboard className="h-3 w-3" />
                  <span>Typed Request</span>
                </>
              )}
            </span>
          )}
        </div>

        <p className="text-xs sm:text-sm leading-relaxed text-slate-600">
          {item.explanation}
        </p>
      </div>

      {theme !== "Confirmed" && item.suggested_action && !resolution && (
        <div className="rounded-lg border border-slate-200 bg-[#F8FAFC] px-3 py-2 text-xs text-slate-700">
          <span className="font-bold text-[#10172A]">Suggested Action: </span>
          <span>{item.suggested_action}</span>
        </div>
      )}

      {resolution && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-xs text-emerald-900">
          <div className="font-bold text-emerald-800 mb-0.5">
            Recorded Client Clarification:
          </div>
          <div>{resolution.answer}</div>
        </div>
      )}

      {item.evidence ? (
        <div className={`rounded-lg border px-3 py-2 text-xs ${styles.evidenceBox}`}>
          <div className="flex items-center gap-1.5 font-semibold mb-0.5 opacity-80">
            <Quote className="h-3 w-3" />
            <span>Original Evidence</span>
          </div>
          <div className="font-mono break-words">&ldquo;{item.evidence}&rdquo;</div>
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

  const isLlm = result.analysis_mode === "llm";

  return (
    <div className="space-y-6 animate-fadeInUp">
      {/* Top Analysis Summary Strip */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-5 border-b border-slate-100">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-xs font-bold text-emerald-700">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Analysis Completed
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                  isLlm
                    ? "bg-violet-50 border-violet-200 text-[#7C3AED]"
                    : "bg-slate-100 border-slate-200 text-slate-700"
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
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300 bg-emerald-50 px-3 py-1 text-xs font-bold text-emerald-700">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {totalResolvedByClient} Resolved by Client
                </span>
              )}
              {hasDocuments && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-200 bg-violet-50 px-3 py-1 text-xs font-bold text-[#7C3AED]">
                  <FileText className="h-3.5 w-3.5" />
                  {uploadedDocsCount} Document{uploadedDocsCount > 1 ? "s" : ""} Included
                </span>
              )}
            </div>
            <h3 className="text-xl font-extrabold text-[#10172A]">
              Requirement Classification Summary
            </h3>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {onExportPdf && (
              <button
                type="button"
                onClick={onExportPdf}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2.5 text-xs font-semibold text-white shadow-sm hover:brightness-110 transition-all"
              >
                <Download className="h-3.5 w-3.5" />
                Download Client-Ready PDF
              </button>
            )}
            <button
              type="button"
              onClick={onResetInput}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-[#F8FAFC] px-4 py-2.5 text-xs font-semibold text-[#10172A] hover:bg-slate-100 transition-colors"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Analyse Another Request
            </button>
          </div>
        </div>

        {result.notice && (
          <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-blue-200 bg-blue-50/80 px-4 py-3 text-xs sm:text-sm text-blue-900">
            <Info className="h-4 w-4 shrink-0 mt-0.5 text-[#3B82F6]" />
            <span>{result.notice}</span>
          </div>
        )}

        {/* 4 Summary Counters */}
        <div className="mt-5 grid grid-cols-2 lg:grid-cols-4 gap-3.5">
          <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4">
            <div className="text-xs font-semibold text-slate-500">
              Total Identified Items
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold text-[#10172A]">
              {totalCount}
            </div>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4">
            <div className="text-xs font-semibold text-emerald-700">
              Confirmed
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold text-emerald-700">
              {confirmedCount}
            </div>
          </div>
          <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="text-xs font-semibold text-amber-700">
              Unclear
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold text-amber-700">
              {unclearCount}
            </div>
          </div>
          <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-4">
            <div className="text-xs font-semibold text-rose-700">
              Missing
            </div>
            <div className="mt-1 text-2xl sm:text-3xl font-extrabold text-rose-700">
              {missingCount}
            </div>
          </div>
        </div>
      </div>

      {/* Original Request Verbatim Evidence Highlighter */}
      <EvidenceHighlighter
        originalText={result.original_request}
        manualRequest={result.manual_request}
        uploadedDocuments={result.uploaded_documents || []}
        confirmed={result.confirmed}
        unclear={result.unclear}
      />

      {/* Smart Requirement Intelligence (Acceptance, Clarity Score, Conflicts, Missing Dependencies, Feasibility) */}
      <IntelligenceSummary
        clarityScore={result.clarity_score}
        conflicts={result.conflicts || []}
        missingDependencies={result.missing_dependencies || []}
        feasibilityAnalysis={result.feasibility_analysis}
        acceptanceRecommendation={result.acceptance_recommendation}
        onCopyText={onCopyText}
      />

      {/* Three Visually Distinct Classification Sections */}
      <div className="grid gap-6 lg:grid-cols-3 items-start">
        {/* CONFIRMED */}
        <section className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-emerald-200/80 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-600 text-white">
                <CheckCircle2 className="h-4 w-4" />
              </span>
              <div>
                <h4 className="text-sm font-extrabold uppercase tracking-wide text-emerald-900">
                  Confirmed
                </h4>
                <p className="text-[11px] text-emerald-700">
                  Explicitly stated facts
                </p>
              </div>
            </div>
            <span className="rounded-full bg-emerald-600 px-2.5 py-0.5 text-xs font-bold text-white">
              {confirmedCount}
            </span>
          </div>

          {confirmedCount === 0 ? (
            <p className="text-xs text-emerald-800 py-4 text-center">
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

        {/* UNCLEAR */}
        <section className="rounded-2xl border border-amber-200 bg-amber-50/40 p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-amber-200/80 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-500 text-white">
                <AlertTriangle className="h-4 w-4" />
              </span>
              <div>
                <h4 className="text-sm font-extrabold uppercase tracking-wide text-amber-900">
                  Unclear
                </h4>
                <p className="text-[11px] text-amber-700">
                  Ambiguous or vague wording
                </p>
              </div>
            </div>
            <span className="rounded-full bg-amber-500 px-2.5 py-0.5 text-xs font-bold text-white">
              {unclearCount}
            </span>
          </div>

          {unclearCount === 0 ? (
            <p className="text-xs text-amber-800 py-4 text-center">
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

        {/* MISSING */}
        <section className="rounded-2xl border border-rose-200 bg-rose-50/40 p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-rose-200/80 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-600 text-white">
                <XCircle className="h-4 w-4" />
              </span>
              <div>
                <h4 className="text-sm font-extrabold uppercase tracking-wide text-rose-900">
                  Missing
                </h4>
                <p className="text-[11px] text-rose-700">
                  Important gaps not supplied
                </p>
              </div>
            </div>
            <span className="rounded-full bg-rose-600 px-2.5 py-0.5 text-xs font-bold text-white">
              {missingCount}
            </span>
          </div>

          {missingCount === 0 ? (
            <p className="text-xs text-rose-800 py-4 text-center">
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
