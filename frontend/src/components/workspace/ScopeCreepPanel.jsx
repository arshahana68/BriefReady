import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  GitCompare,
  History,
  Info,
  Loader2,
  Quote,
  Radar,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { formatScopeCheckAsText } from "../../utils/clipboard";

const FOLLOWUP_PRESETS = [
  {
    id: "android",
    label: "Add Android App",
    text: "Actually, can we also build an Android app alongside the website?",
  },
  {
    id: "chatbot",
    label: "Add AI Chatbot",
    text: "Please also add an AI chatbot for automated customer support.",
  },
  {
    id: "timeline",
    label: "Shorten Timeline",
    text: "We need to reduce the timeline and complete everything within 5 days.",
  },
  {
    id: "no-change",
    label: "No Scope Change",
    text: "Thanks! Everything looks good, please proceed as discussed.",
  },
];

const RISK_BADGE_STYLES = {
  None: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Low: "bg-blue-50 text-blue-700 border-blue-200",
  Medium: "bg-amber-50 text-amber-800 border-amber-200",
  High: "bg-rose-50 text-rose-700 border-rose-200",
};

const SEVERITY_CARD_STYLES = {
  High: {
    card: "border-rose-200 bg-rose-50/50",
    badge: "bg-rose-600 text-white",
  },
  Medium: {
    card: "border-amber-200 bg-amber-50/50",
    badge: "bg-amber-500 text-white",
  },
  Low: {
    card: "border-blue-200 bg-blue-50/50",
    badge: "bg-blue-600 text-white",
  },
};

export default function ScopeCreepPanel({
  activeEntry,
  savedAnalyses = [],
  onSelectBaseline,
  onRunScopeCheck,
  onCopyText,
}) {
  const [followUpText, setFollowUpText] = useState("");
  const [isChecking, setIsChecking] = useState(false);
  const [error, setError] = useState("");
  const [validationError, setValidationError] = useState("");
  const [selectedReportId, setSelectedReportId] = useState(null);
  const [copiedReport, setCopiedReport] = useState(false);

  const scopeChecks = activeEntry?.scopeChecks || [];

  useEffect(() => {
    setError("");
    setValidationError("");
    if (scopeChecks.length > 0) {
      setSelectedReportId(scopeChecks[0].id);
    } else {
      setSelectedReportId(null);
    }
  }, [activeEntry?.analysisId]);

  if (!activeEntry || !activeEntry.result) return null;

  const activeReport =
    scopeChecks.find((sc) => sc.id === selectedReportId) ||
    scopeChecks[0] ||
    null;

  const baselineItems = Array.from(
    new Set([
      ...(activeEntry.result.confirmed || []).map((c) => c.name),
      ...(activeEntry.result.deliverables || []).map((d) => d.title),
    ])
  ).filter(Boolean);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmed = followUpText.trim();
    if (!trimmed) {
      setValidationError(
        "Please enter a follow-up client message to check for scope changes."
      );
      return;
    }
    if (trimmed.length < 3) {
      setValidationError("Please enter at least 3 characters.");
      return;
    }

    setValidationError("");
    setError("");
    setIsChecking(true);
    try {
      const savedReport = await onRunScopeCheck(activeEntry, trimmed);
      if (savedReport?.id) {
        setSelectedReportId(savedReport.id);
      }
    } catch (err) {
      setError(
        err.message ||
          "Could not complete scope check. Please verify the backend is running."
      );
    } finally {
      setIsChecking(false);
    }
  };

  const handleCopyReport = async () => {
    if (!activeReport) return;
    const ok = await onCopyText(
      formatScopeCheckAsText(activeReport),
      "Scope change report copied to clipboard"
    );
    if (ok) {
      setCopiedReport(true);
      setTimeout(() => setCopiedReport(false), 1800);
    }
  };

  return (
    <section
      aria-label="Scope Creep Detection Engine"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-6"
    >
      {/* Header + Baseline Selector */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-slate-100 pb-4">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C3AED] to-[#3B82F6] text-white shadow-sm">
            <Radar className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-lg font-extrabold text-[#10172A]">
                Scope Creep Detection Engine
              </h3>
              <span className="rounded-full bg-violet-50 border border-violet-200 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-[#7C3AED]">
                Baseline Comparison
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Compare any new client follow-up message against your confirmed
              project baseline without overwriting original requirements.
            </p>
          </div>
        </div>

        {savedAnalyses.length > 1 && onSelectBaseline && (
          <div className="flex items-center gap-2">
            <label
              htmlFor="scope-baseline-select"
              className="text-xs font-semibold text-slate-600 shrink-0"
            >
              Saved Baseline:
            </label>
            <select
              id="scope-baseline-select"
              value={activeEntry.analysisId}
              onChange={(e) => {
                const chosen = savedAnalyses.find(
                  (a) => a.analysisId === e.target.value
                );
                if (chosen) onSelectBaseline(chosen);
              }}
              className="max-w-[260px] rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 text-xs font-semibold text-[#10172A] focus:border-[#7C3AED] focus:outline-none"
            >
              {savedAnalyses.map((entry) => (
                <option key={entry.analysisId} value={entry.analysisId}>
                  {entry.request.length > 48
                    ? `${entry.request.slice(0, 48)}...`
                    : entry.request}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Follow-up Message Form */}
      <form onSubmit={handleSubmit} className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label
            htmlFor="followup-message-input"
            className="text-xs font-bold uppercase tracking-wider text-slate-600"
          >
            New Client Follow-Up Message
          </label>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-slate-400">
              Try sample:
            </span>
            {FOLLOWUP_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                disabled={isChecking}
                onClick={() => {
                  setFollowUpText(preset.text);
                  setValidationError("");
                }}
                className="rounded-lg border border-slate-200 bg-[#F8FAFC] px-2.5 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-100 hover:text-[#10172A] transition-colors"
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        <textarea
          id="followup-message-input"
          rows={3}
          value={followUpText}
          onChange={(e) => {
            setFollowUpText(e.target.value);
            if (validationError) setValidationError("");
          }}
          disabled={isChecking}
          placeholder='Example: "Can we also add an Android app and AI chatbot, and launch within 5 days?"'
          className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] p-3.5 text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:bg-white focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10 transition-all"
        />

        {(validationError || error) && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs sm:text-sm text-rose-700"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{validationError || error}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-slate-500">
            Baseline timeline:{" "}
            <strong className="text-slate-700">
              {activeEntry.result.project_brief?.timeline || "To be confirmed."}
            </strong>{" "}
            · Confirmed items:{" "}
            <strong className="text-slate-700">{baselineItems.length}</strong>
          </div>

          <button
            type="submit"
            disabled={isChecking}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-5 py-2.5 text-xs sm:text-sm font-semibold text-white shadow-sm hover:brightness-110 transition-all disabled:opacity-60"
          >
            {isChecking ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Checking Scope...
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" />
                Check for Scope Changes
              </>
            )}
          </button>
        </div>
      </form>

      {/* Active Scope Check Result */}
      {activeReport && (
        <div className="space-y-5 border-t border-slate-100 pt-5 animate-fadeInUp">
          {/* Risk & Summary Banner */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-xl border border-slate-200 bg-[#F8FAFC] p-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-extrabold ${
                    RISK_BADGE_STYLES[activeReport.overall_creep_risk] ||
                    RISK_BADGE_STYLES.None
                  }`}
                >
                  {activeReport.scope_creep_detected ? (
                    <ShieldAlert className="h-3.5 w-3.5" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  )}
                  Scope Creep Risk: {activeReport.overall_creep_risk}
                </span>
                <span className="text-xs font-medium text-slate-500">
                  {activeReport.provider_info}
                </span>
              </div>
              <p className="text-xs sm:text-sm text-[#10172A] font-medium leading-relaxed">
                {activeReport.summary}
              </p>
            </div>

            <button
              type="button"
              onClick={handleCopyReport}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[#10172A] px-4 py-2 text-xs font-semibold text-white hover:bg-[#172554] transition-colors"
            >
              {copiedReport ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  Copied Report
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  Copy Change Report
                </>
              )}
            </button>
          </div>

          {activeReport.notice && (
            <div className="flex items-start gap-2 rounded-xl border border-blue-200 bg-blue-50/70 px-3.5 py-2.5 text-xs text-blue-900">
              <Info className="h-4 w-4 shrink-0 mt-0.5 text-[#3B82F6]" />
              <span>{activeReport.notice}</span>
            </div>
          )}

          {/* Original vs New Scope Comparison */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-500">
              <GitCompare className="h-4 w-4 text-[#7C3AED]" />
              <span>Original vs. New Scope Comparison</span>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3.5 space-y-2">
                <div className="text-xs font-bold text-emerald-800 uppercase tracking-wide">
                  Original Confirmed Scope ({baselineItems.length})
                </div>
                <ul className="space-y-1 text-xs text-slate-700">
                  {baselineItems.length > 0 ? (
                    baselineItems.map((item, i) => (
                      <li key={i} className="flex items-start gap-1.5">
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0 mt-0.5" />
                        <span>{item}</span>
                      </li>
                    ))
                  ) : (
                    <li className="text-slate-500">Original baseline request</li>
                  )}
                </ul>
              </div>

              <div
                className={`rounded-xl border p-3.5 space-y-2 ${
                  activeReport.scope_creep_detected
                    ? "border-rose-200 bg-rose-50/40"
                    : "border-slate-200 bg-[#F8FAFC]"
                }`}
              >
                <div
                  className={`text-xs font-bold uppercase tracking-wide ${
                    activeReport.scope_creep_detected
                      ? "text-rose-800"
                      : "text-slate-600"
                  }`}
                >
                  Newly Detected Requirements / Changes (
                  {activeReport.new_scope_items?.length || 0})
                </div>
                {activeReport.new_scope_items &&
                activeReport.new_scope_items.length > 0 ? (
                  <ul className="space-y-1 text-xs text-slate-800">
                    {activeReport.new_scope_items.map((item, i) => (
                      <li key={i} className="flex items-start gap-1.5 font-medium">
                        <ArrowRight className="h-3.5 w-3.5 text-rose-600 shrink-0 mt-0.5" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-emerald-700 font-medium">
                    No new scope additions or changes detected.
                  </p>
                )}
              </div>
            </div>
          </div>

          {/* Detailed Change Cards */}
          {activeReport.changes && activeReport.changes.length > 0 && (
            <div className="space-y-3">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Detected Change Breakdown ({activeReport.changes.length})
              </h4>
              <div className="grid gap-3 md:grid-cols-2">
                {activeReport.changes.map((change) => {
                  const sevStyle =
                    SEVERITY_CARD_STYLES[change.severity] ||
                    SEVERITY_CARD_STYLES.Medium;
                  return (
                    <div
                      key={change.id}
                      className={`rounded-xl border p-4 space-y-2.5 ${sevStyle.card}`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-start gap-2 min-w-0">
                          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-600" />
                          <h5 className="text-sm font-bold text-[#10172A] leading-snug">
                            {change.description}
                          </h5>
                        </div>
                        <span
                          className={`shrink-0 rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${sevStyle.badge}`}
                        >
                          {change.severity}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded-md bg-white border border-slate-200 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                          {change.category}
                        </span>
                        <span
                          className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                            change.included_in_original_scope
                              ? "bg-amber-100 border-amber-200 text-amber-900"
                              : "bg-rose-100 border-rose-200 text-rose-800"
                          }`}
                        >
                          {change.included_in_original_scope
                            ? "Expanded Existing Requirement"
                            : "Not in Original Scope"}
                        </span>
                      </div>

                      <p className="text-xs text-slate-700 leading-relaxed">
                        {change.explanation}
                      </p>

                      <div className="rounded-lg bg-white/90 border border-slate-200 px-3 py-2 text-xs">
                        <div className="flex items-center gap-1 font-semibold text-slate-500 mb-0.5">
                          <Quote className="h-3 w-3" />
                          <span>Follow-Up Evidence</span>
                        </div>
                        <div className="font-mono text-[#10172A]">
                          &ldquo;{change.evidence}&rdquo;
                        </div>
                      </div>

                      <div className="grid gap-2 text-[11px] text-slate-700 bg-white/80 rounded-lg border border-slate-200 p-2.5">
                        <div>
                          <strong className="text-[#10172A]">
                            Potential Timeline Impact:{" "}
                          </strong>
                          {change.timeline_impact}
                        </div>
                        <div>
                          <strong className="text-[#10172A]">
                            Potential Budget Impact:{" "}
                          </strong>
                          {change.budget_impact}
                        </div>
                        <div>
                          <strong className="text-[#10172A]">
                            Recommended Action:{" "}
                          </strong>
                          {change.recommended_action}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Previous Scope Checks on this Analysis */}
          {scopeChecks.length > 1 && (
            <div className="pt-2 border-t border-slate-100">
              <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                <History className="h-3.5 w-3.5" />
                <span>Saved Scope Checks for This Project ({scopeChecks.length})</span>
              </div>
              <div className="flex flex-wrap gap-2">
                {scopeChecks.map((sc, idx) => (
                  <button
                    key={sc.id}
                    type="button"
                    onClick={() => setSelectedReportId(sc.id)}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                      activeReport.id === sc.id
                        ? "border-[#7C3AED] bg-violet-50 text-[#7C3AED]"
                        : "border-slate-200 bg-[#F8FAFC] text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    <Clock className="h-3 w-3" />
                    <span>
                      Check #{scopeChecks.length - idx} ({sc.overall_creep_risk})
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
