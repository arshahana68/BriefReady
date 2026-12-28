import React, { useState } from "react";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowRightCircle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Gauge,
  GitBranch,
  Layers,
  Lightbulb,
  Quote,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

const GRADE_STYLES = {
  Ready: {
    ring: "#10B981",
    badge: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
    bar: "from-emerald-500 to-teal-400",
  },
  Moderate: {
    ring: "#3B82F6",
    badge: "bg-blue-500/15 text-blue-300 border-blue-400/30",
    bar: "from-blue-500 to-indigo-400",
  },
  "Needs Clarification": {
    ring: "#F59E0B",
    badge: "bg-amber-500/15 text-amber-300 border-amber-400/30",
    bar: "from-amber-500 to-orange-400",
  },
  "Critical Gaps": {
    ring: "#F43F5E",
    badge: "bg-rose-500/15 text-rose-300 border-rose-400/30",
    bar: "from-rose-500 to-red-500",
  },
};

const FACTOR_STATUS_BADGE = {
  Clear: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
  Partial: "bg-blue-500/15 text-blue-300 border-blue-400/30",
  Unclear: "bg-amber-500/15 text-amber-300 border-amber-400/30",
  Missing: "bg-rose-500/15 text-rose-300 border-rose-400/30",
};

const CONFLICT_SEVERITY_STYLES = {
  High: {
    card: "border-rose-400/30 bg-rose-500/[0.06]",
    badge: "bg-rose-600 text-white",
    icon: "text-rose-400",
  },
  Medium: {
    card: "border-amber-400/30 bg-amber-500/[0.06]",
    badge: "bg-amber-500 text-slate-950",
    icon: "text-amber-400",
  },
  Low: {
    card: "border-blue-400/30 bg-blue-500/[0.06]",
    badge: "bg-blue-600 text-white",
    icon: "text-blue-400",
  },
};

const RISK_LEVEL_STYLES = {
  Low: {
    pill: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
    solid: "bg-emerald-600 text-white",
    card: "border-emerald-400/20 bg-emerald-500/[0.05]",
    icon: CheckCircle2,
    iconColor: "text-emerald-400",
  },
  Medium: {
    pill: "bg-amber-500/15 text-amber-300 border-amber-400/30",
    solid: "bg-amber-500 text-slate-950",
    card: "border-amber-400/20 bg-amber-500/[0.05]",
    icon: AlertTriangle,
    iconColor: "text-amber-400",
  },
  High: {
    pill: "bg-rose-500/15 text-rose-300 border-rose-400/30",
    solid: "bg-rose-600 text-white",
    card: "border-rose-400/20 bg-rose-500/[0.05]",
    icon: AlertOctagon,
    iconColor: "text-rose-400",
  },
};

const ACCEPTANCE_STYLES = {
  "Ready to Accept": {
    card: "border-emerald-400/35 bg-gradient-to-br from-emerald-500/[0.11] via-[#0D1322] to-[#0B1424]",
    accentBar: "from-emerald-400 to-teal-400",
    badge: "bg-emerald-500 text-slate-950",
    pill: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
    icon: CheckCircle2,
    iconColor: "text-emerald-400",
  },
  "Clarify First": {
    card: "border-amber-400/35 bg-gradient-to-br from-amber-500/[0.09] via-[#0D1322] to-[#11172A]",
    accentBar: "from-amber-400 to-[#7C3AED]",
    badge: "bg-amber-400 text-slate-950",
    pill: "bg-amber-500/15 text-amber-300 border-amber-400/30",
    icon: AlertTriangle,
    iconColor: "text-amber-400",
  },
  "High Risk": {
    card: "border-rose-400/35 bg-gradient-to-br from-rose-500/[0.10] via-[#0D1322] to-[#121329]",
    accentBar: "from-rose-500 to-[#7C3AED]",
    badge: "bg-rose-600 text-white",
    pill: "bg-rose-500/15 text-rose-300 border-rose-400/30",
    icon: AlertOctagon,
    iconColor: "text-rose-400",
  },
};

export default function IntelligenceSummary({
  clarityScore,
  conflicts = [],
  missingDependencies = [],
  feasibilityAnalysis = null,
  acceptanceRecommendation = null,
  onCopyText,
}) {
  const [copiedQuestionId, setCopiedQuestionId] = useState(null);
  const [copiedRecommendation, setCopiedRecommendation] = useState(false);
  const [showFactors, setShowFactors] = useState(true);

  if (
    !clarityScore &&
    conflicts.length === 0 &&
    missingDependencies.length === 0 &&
    !feasibilityAnalysis &&
    !acceptanceRecommendation
  ) {
    return null;
  }

  const handleCopyAcceptance = async () => {
    if (!onCopyText || !acceptanceRecommendation) return;
    const lines = [
      `PROJECT ACCEPTANCE RECOMMENDATION: ${acceptanceRecommendation.decision.toUpperCase()}`,
      acceptanceRecommendation.headline,
      "",
      `Rationale: ${acceptanceRecommendation.rationale}`,
      "",
      "TOP PROJECT RISKS:",
      ...(acceptanceRecommendation.top_risks || []).map(
        (r, i) =>
          `${i + 1}. [${r.severity} · ${r.source}] ${r.title}\n   Why it matters: ${r.why_it_matters}\n   Solution: ${r.actionable_solution}`
      ),
      "",
      "ACTIONABLE SOLUTIONS:",
      ...(acceptanceRecommendation.actionable_solutions || []).map(
        (s, i) => `${i + 1}. ${s}`
      ),
    ].join("\n");
    const ok = await onCopyText(lines, "Acceptance recommendation copied");
    if (ok) {
      setCopiedRecommendation(true);
      setTimeout(() => setCopiedRecommendation(false), 1800);
    }
  };

  const score = clarityScore?.overall_score ?? 0;
  const grade = clarityScore?.grade || "Needs Clarification";
  const gradeStyle = GRADE_STYLES[grade] || GRADE_STYLES["Needs Clarification"];

  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (score / 100) * circumference;

  const handleCopyConflictQuestion = async (conflict) => {
    if (!onCopyText || !conflict.suggested_question) return;
    const ok = await onCopyText(
      conflict.suggested_question,
      "Conflict clarification question copied"
    );
    if (ok) {
      setCopiedQuestionId(conflict.id);
      setTimeout(() => setCopiedQuestionId(null), 1800);
    }
  };

  return (
    <section
      aria-label="Smart Requirement Intelligence"
      className="space-y-6 animate-fadeInUp"
    >
      {/* Prominent Research Verdict Section (Acceptance Recommendation) */}
      {acceptanceRecommendation && (() => {
        const accStyle =
          ACCEPTANCE_STYLES[acceptanceRecommendation.decision] ||
          ACCEPTANCE_STYLES["Clarify First"];
        const AccIcon = accStyle.icon;
        const topRisks = acceptanceRecommendation.top_risks || [];
        const solutions = acceptanceRecommendation.actionable_solutions || [];

        return (
          <div
            aria-label="Project Acceptance Recommendation"
            className={`relative overflow-hidden rounded-2xl border p-5 sm:p-6 shadow-xl space-y-5 ${accStyle.card}`}
          >
            <div
              className={`absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${accStyle.accentBar}`}
              aria-hidden="true"
            />

            <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4 border-b border-white/[0.08] pb-5">
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-slate-400">
                    Investigation Verdict
                  </span>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 text-xs font-extrabold uppercase tracking-wide shadow-sm ${accStyle.badge}`}
                  >
                    <AccIcon className="h-3.5 w-3.5" />
                    {acceptanceRecommendation.decision}
                  </span>
                  <span className="rounded-full bg-white/[0.06] border border-white/10 px-2.5 py-0.5 text-[11px] font-semibold font-mono text-slate-200">
                    Clarity: {acceptanceRecommendation.clarity_score_value}/100
                  </span>
                  <span className="rounded-full bg-white/[0.06] border border-white/10 px-2.5 py-0.5 text-[11px] font-semibold text-slate-200">
                    Feasibility Risk: {acceptanceRecommendation.overall_feasibility_risk}
                  </span>
                  <span className="rounded-full bg-white/[0.06] border border-white/10 px-2.5 py-0.5 text-[11px] font-semibold font-mono text-slate-200">
                    Conflicts: {acceptanceRecommendation.conflict_count}
                  </span>
                </div>

                <h3 className="text-xl sm:text-2xl font-extrabold tracking-tight text-white">
                  {acceptanceRecommendation.headline}
                </h3>
                <p className="text-sm text-slate-300 leading-relaxed max-w-4xl">
                  {acceptanceRecommendation.rationale}
                </p>
                <p className="text-[11px] text-slate-400">
                  {acceptanceRecommendation.advisory_note}
                </p>
              </div>

              <button
                type="button"
                onClick={handleCopyAcceptance}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.08] px-4 py-2.5 text-xs font-semibold text-white hover:bg-white/[0.14] transition-colors"
              >
                {copiedRecommendation ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-400" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" />
                    Copy Recommendation
                  </>
                )}
              </button>
            </div>

            <div className="grid gap-5 lg:grid-cols-12 items-start">
              {/* Top Project Risks */}
              <div className="lg:col-span-7 space-y-3">
                <h4 className="text-xs font-bold uppercase tracking-[0.12em] text-slate-300">
                  Top {topRisks.length} Project Risk{topRisks.length === 1 ? "" : "s"}
                </h4>
                {topRisks.length === 0 ? (
                  <div className="rounded-xl border border-emerald-400/25 bg-emerald-500/[0.06] p-4 text-xs sm:text-sm text-emerald-200 flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                    <span>No major risks or unresolved blockers identified.</span>
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {topRisks.map((risk, idx) => {
                      const rStyle =
                        RISK_LEVEL_STYLES[risk.severity] ||
                        RISK_LEVEL_STYLES.Medium;
                      return (
                        <div
                          key={risk.id}
                          className="rounded-xl border border-white/[0.08] bg-[#080B12]/90 p-4 space-y-2"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-violet-500/20 border border-violet-400/30 text-[11px] font-bold text-violet-200 font-mono">
                                {idx + 1}
                              </span>
                              <span className="text-xs sm:text-sm font-bold text-white">
                                {risk.title}
                              </span>
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <span className="rounded bg-white/[0.06] border border-white/10 px-2 py-0.5 text-[10px] font-semibold text-slate-300">
                                {risk.source}
                              </span>
                              <span
                                className={`rounded border px-2 py-0.5 text-[10px] font-bold uppercase ${rStyle.pill}`}
                              >
                                {risk.severity}
                              </span>
                            </div>
                          </div>
                          <p className="text-xs text-slate-300 leading-relaxed">
                            {risk.why_it_matters}
                          </p>
                          {Array.isArray(risk.supporting_evidence) &&
                            risk.supporting_evidence.length > 0 && (
                              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                                <span className="text-[11px] font-semibold text-slate-400">
                                  Evidence:
                                </span>
                                {risk.supporting_evidence.map((ev, i) => (
                                  <span
                                    key={i}
                                    className="rounded bg-white/[0.04] border border-white/10 px-1.5 py-0.5 text-[11px] font-mono text-slate-200"
                                  >
                                    &ldquo;{ev}&rdquo;
                                  </span>
                                ))}
                              </div>
                            )}
                          <div className="rounded-lg bg-white/[0.03] border border-white/[0.07] px-3 py-2 text-xs text-slate-200">
                            <strong className="text-emerald-300">Solution: </strong>
                            {risk.actionable_solution}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Actionable Solutions */}
              <div className="lg:col-span-5 space-y-3">
                <h4 className="text-xs font-bold uppercase tracking-[0.12em] text-slate-300">
                  Actionable Solutions Before Kickoff
                </h4>
                <div className="rounded-xl border border-white/[0.08] bg-[#080B12]/90 p-4">
                  <ul className="space-y-3">
                    {solutions.map((sol, idx) => (
                      <li
                        key={idx}
                        className="flex items-start gap-2.5 text-xs sm:text-sm text-slate-200 leading-relaxed"
                      >
                        <ArrowRightCircle className="h-4 w-4 text-[#A78BFA] shrink-0 mt-0.5" />
                        <span>{sol}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          </div>
        );
      })()}

      {/* Clarity Score & Recommendations */}
      {clarityScore && (
        <div className="rounded-2xl border border-white/[0.08] bg-[#0D1322] p-5 sm:p-6">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6 border-b border-white/[0.08] pb-6">
            <div className="flex items-center gap-5">
              {/* Circular Gauge */}
              <div className="relative flex h-24 w-24 shrink-0 items-center justify-center">
                <svg className="h-24 w-24 -rotate-90" viewBox="0 0 96 96">
                  <circle
                    cx="48"
                    cy="48"
                    r={radius}
                    fill="none"
                    stroke="rgba(255,255,255,0.08)"
                    strokeWidth="8"
                  />
                  <circle
                    cx="48"
                    cy="48"
                    r={radius}
                    fill="none"
                    stroke={gradeStyle.ring}
                    strokeWidth="8"
                    strokeLinecap="round"
                    strokeDasharray={circumference}
                    strokeDashoffset={strokeDashoffset}
                    className="transition-all duration-700"
                  />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-2xl font-extrabold text-white leading-none font-mono">
                    {score}
                  </span>
                  <span className="text-[10px] font-bold text-slate-400 uppercase mt-0.5">
                    / 100
                  </span>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#A78BFA]">
                    <Gauge className="h-3.5 w-3.5" />
                    Smart Requirement Intelligence
                  </span>
                  <span
                    className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-bold ${gradeStyle.badge}`}
                  >
                    {grade}
                  </span>
                </div>
                <h3 className="text-xl font-extrabold text-white">
                  Requirement Clarity Score: {score}%
                </h3>
                <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
                  <span className="inline-flex items-center gap-1 font-semibold text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {clarityScore.clear_items_count} Clear requirements
                  </span>
                  <span className="inline-flex items-center gap-1 font-semibold text-rose-300">
                    <AlertOctagon className="h-3.5 w-3.5" />
                    {clarityScore.missing_items_count} Missing information items
                  </span>
                </div>
              </div>
            </div>

            <div className="w-full lg:w-72 space-y-2">
              <div className="flex items-center justify-between text-xs font-semibold text-slate-300">
                <span>Development Readiness</span>
                <span className="font-mono">{score}%</span>
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-white/[0.08]">
                <div
                  className={`h-full rounded-full bg-gradient-to-r ${gradeStyle.bar} transition-all duration-700`}
                  style={{ width: `${score}%` }}
                />
              </div>
              <p className="text-[11px] text-slate-400">
                Deterministic score across 7 scope, audience, platform, budget,
                and timeline dimensions.
              </p>
            </div>
          </div>

          {/* 7 Clarity Dimension Breakdown (Expandable) */}
          {Array.isArray(clarityScore.factors) && clarityScore.factors.length > 0 && (
            <div className="mt-5">
              <div className="flex items-center justify-between gap-2 mb-3">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Factors Affecting Clarity Score ({clarityScore.factors.length} Dimensions)
                </h4>
                <button
                  type="button"
                  onClick={() => setShowFactors((prev) => !prev)}
                  aria-expanded={showFactors}
                  className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-semibold text-slate-300 hover:bg-white/[0.08]"
                >
                  {showFactors ? (
                    <>
                      <ChevronUp className="h-3 w-3" />
                      Collapse
                    </>
                  ) : (
                    <>
                      <ChevronDown className="h-3 w-3" />
                      Expand
                    </>
                  )}
                </button>
              </div>
              {showFactors && (
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {clarityScore.factors.map((factor) => {
                    const pct = Math.round((factor.score / factor.max_score) * 100);
                    return (
                      <div
                        key={factor.dimension}
                        className="rounded-xl border border-white/[0.07] bg-[#080B12] p-3.5 space-y-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="text-xs font-bold text-white leading-snug">
                            {factor.dimension}
                          </span>
                          <span
                            className={`inline-flex shrink-0 items-center rounded-md border px-1.5 py-0.5 text-[10px] font-bold ${
                              FACTOR_STATUS_BADGE[factor.status] ||
                              FACTOR_STATUS_BADGE.Missing
                            }`}
                          >
                            {factor.status}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.08]">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-[#7C3AED] to-[#3B82F6]"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <span className="text-[11px] font-mono font-semibold text-slate-300">
                            {factor.score}/{factor.max_score}
                          </span>
                        </div>
                        <p className="text-[11px] leading-relaxed text-slate-400">
                          {factor.detail}
                        </p>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* Recommendations */}
          {Array.isArray(clarityScore.recommendations) &&
            clarityScore.recommendations.length > 0 && (
              <div className="mt-5 rounded-xl border border-violet-400/20 bg-violet-500/[0.06] p-4">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#A78BFA] mb-2">
                  <Lightbulb className="h-4 w-4" />
                  <span>Recommendations to Improve Clarity</span>
                </div>
                <ul className="space-y-1.5">
                  {clarityScore.recommendations.map((rec, idx) => (
                    <li
                      key={idx}
                      className="flex items-start gap-2 text-xs sm:text-sm text-slate-200"
                    >
                      <span className="mt-2 h-1.5 w-1.5 rounded-full bg-[#A78BFA] shrink-0" />
                      <span>{rec}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
        </div>
      )}

      {/* Contradicting Evidence (Conflict Alerts) + Potential Missing Dependencies */}
      <div className="grid gap-6 lg:grid-cols-2 items-start">
        {/* Contradicting Evidence / Conflict Detection */}
        <div className="rounded-2xl border border-white/[0.08] bg-[#0D1322] p-5 sm:p-6 space-y-4">
          <div className="flex items-center justify-between gap-3 border-b border-white/[0.08] pb-3.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-rose-500/15 border border-rose-400/25 text-rose-300">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <div>
                <h4 className="text-base font-extrabold text-white">
                  Contradicting Evidence &amp; Conflict Alerts
                </h4>
                <p className="text-xs text-slate-400">
                  Contradictions or unrealistic scope, budget, or timeline constraints.
                </p>
              </div>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-bold font-mono ${
                conflicts.length > 0
                  ? "bg-rose-600 text-white"
                  : "bg-emerald-500/15 text-emerald-300 border border-emerald-400/30"
              }`}
            >
              {conflicts.length}
            </span>
          </div>

          {conflicts.length === 0 ? (
            <div className="rounded-xl border border-emerald-400/20 bg-emerald-500/[0.05] p-4 flex items-center gap-3 text-xs sm:text-sm text-emerald-200">
              <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />
              <span>
                No direct contradictions detected among the stated requirements.
              </span>
            </div>
          ) : (
            <div className="space-y-3">
              {conflicts.map((conflict) => {
                const sevStyle =
                  CONFLICT_SEVERITY_STYLES[conflict.severity] ||
                  CONFLICT_SEVERITY_STYLES.Medium;
                return (
                  <div
                    key={conflict.id}
                    className={`rounded-xl border p-4 space-y-2.5 ${sevStyle.card}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2 min-w-0">
                        <AlertTriangle
                          className={`h-4 w-4 shrink-0 mt-0.5 ${sevStyle.icon}`}
                        />
                        <h5 className="text-sm font-bold text-white">
                          {conflict.title}
                        </h5>
                      </div>
                      <span
                        className={`shrink-0 rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${sevStyle.badge}`}
                      >
                        {conflict.severity} Severity
                      </span>
                    </div>

                    <p className="text-xs sm:text-sm text-slate-200 leading-relaxed">
                      {conflict.explanation}
                    </p>

                    {conflict.suggested_action && (
                      <div className="rounded-lg border border-white/10 bg-[#080B12]/80 px-3 py-2 text-xs text-slate-200">
                        <span className="font-bold text-violet-300">Suggested Action: </span>
                        <span>{conflict.suggested_action}</span>
                      </div>
                    )}

                    {Array.isArray(conflict.supporting_evidence) &&
                      conflict.supporting_evidence.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-400">
                            <Quote className="h-3 w-3" />
                            Contradicting Phrases:
                          </span>
                          {conflict.supporting_evidence.map((ev, i) => (
                            <span
                              key={i}
                              className="rounded bg-[#080B12] border border-white/15 px-2 py-0.5 text-[11px] font-mono text-slate-100"
                            >
                              &ldquo;{ev}&rdquo;
                            </span>
                          ))}
                        </div>
                      )}

                    {conflict.suggested_question && (
                      <div className="rounded-lg bg-[#080B12] border border-white/10 p-3 flex items-start justify-between gap-2">
                        <div className="text-xs text-slate-300">
                          <span className="font-bold text-white block mb-0.5">
                            Suggested Clarification Question:
                          </span>
                          {conflict.suggested_question}
                        </div>
                        <button
                          type="button"
                          onClick={() => handleCopyConflictQuestion(conflict)}
                          className="shrink-0 inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.05] px-2 py-1 text-[11px] font-semibold text-slate-200 hover:bg-white/[0.1]"
                        >
                          {copiedQuestionId === conflict.id ? (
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
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Potential Missing Dependencies */}
        <div className="rounded-2xl border border-white/[0.08] bg-[#0D1322] p-5 sm:p-6 space-y-4">
          <div className="flex items-center justify-between gap-3 border-b border-white/[0.08] pb-3.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-500/15 border border-violet-400/25 text-[#A78BFA]">
                <GitBranch className="h-5 w-5" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h4 className="text-base font-extrabold text-white">
                    Potential Missing Dependencies
                  </h4>
                  <span className="rounded-full bg-amber-500/15 border border-amber-400/30 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-300">
                    Advisory · Not Confirmed
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  Likely technical dependencies implied by requested features—confirm
                  before adding to scope.
                </p>
              </div>
            </div>
            <span className="rounded-full bg-white/10 border border-white/15 px-2.5 py-0.5 text-xs font-bold font-mono text-white">
              {missingDependencies.length}
            </span>
          </div>

          {missingDependencies.length === 0 ? (
            <div className="rounded-xl border border-white/[0.08] bg-[#080B12] p-4 flex items-center gap-3 text-xs sm:text-sm text-slate-300">
              <Sparkles className="h-5 w-5 text-[#A78BFA] shrink-0" />
              <span>
                No additional unstated technical dependencies flagged for this request.
              </span>
            </div>
          ) : (
            <ul className="space-y-3">
              {missingDependencies.map((dep) => (
                <li
                  key={dep.id}
                  className="rounded-xl border border-white/[0.08] bg-[#080B12] p-4 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-bold text-white">
                      {dep.potential_dependency}
                    </span>
                    <span className="rounded-md bg-blue-500/15 border border-blue-400/25 px-2 py-0.5 text-[10px] font-bold text-blue-300">
                      {dep.category}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {dep.rationale}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400 pt-0.5">
                    <span>
                      Triggered by:{" "}
                      <strong className="text-slate-200">
                        {dep.source_requirement}
                      </strong>
                    </span>
                    {dep.evidence && (
                      <span className="rounded bg-white/[0.05] border border-white/10 px-1.5 py-0.5 font-mono text-slate-200">
                        &ldquo;{dep.evidence}&rdquo;
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Feasibility & Risk Analysis Panel */}
      {feasibilityAnalysis && (() => {
        const overallStyle =
          RISK_LEVEL_STYLES[feasibilityAnalysis.overall_risk] ||
          RISK_LEVEL_STYLES.Medium;
        const OverallIcon = overallStyle.icon;
        const riskDimensions = [
          feasibilityAnalysis.timeline_risk,
          feasibilityAnalysis.budget_risk,
          feasibilityAnalysis.technical_complexity_risk,
          feasibilityAnalysis.dependency_risk,
        ].filter(Boolean);
        const indicators = feasibilityAnalysis.complexity_indicators;

        return (
          <div
            aria-label="Project Feasibility and Risk Analysis"
            className="rounded-2xl border border-white/[0.08] bg-[#0D1322] p-5 sm:p-6 space-y-5"
          >
            {/* Header & Overall Risk */}
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-white/[0.08] pb-4">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C3AED] to-[#3B82F6] text-white">
                  <Activity className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h4 className="text-lg font-extrabold text-white">
                      Project Feasibility &amp; Risk Analysis
                    </h4>
                    <span className="rounded-full bg-white/[0.06] border border-white/10 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-slate-300">
                      Advisory Assessment
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {feasibilityAnalysis.advisory_note}
                  </p>
                </div>
              </div>

              <div
                className={`inline-flex shrink-0 items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-extrabold ${overallStyle.pill}`}
              >
                <OverallIcon className={`h-4 w-4 ${overallStyle.iconColor}`} />
                <span>Overall Risk: {feasibilityAnalysis.overall_risk}</span>
              </div>
            </div>

            {/* 4 Dimension Risk Classification Cards */}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {riskDimensions.map((dim) => {
                const dimStyle =
                  RISK_LEVEL_STYLES[dim.level] || RISK_LEVEL_STYLES.Medium;
                return (
                  <div
                    key={dim.dimension}
                    className={`rounded-xl border p-4 space-y-2 ${dimStyle.card}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-bold text-white leading-snug">
                        {dim.dimension}
                      </span>
                      <span
                        className={`shrink-0 rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${dimStyle.solid}`}
                      >
                        {dim.level}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-slate-300">
                      {dim.summary}
                    </p>
                  </div>
                );
              })}
            </div>

            {/* Complexity Indicators */}
            {indicators && (
              <div className="rounded-xl border border-white/[0.07] bg-[#080B12] p-4">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
                  <Layers className="h-3.5 w-3.5 text-[#A78BFA]" />
                  <span>Complexity Indicators</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                  <div className="rounded-lg bg-white/[0.03] border border-white/[0.08] p-3">
                    <div className="text-[11px] font-medium text-slate-400">
                      Scope Tier
                    </div>
                    <div className="text-sm font-extrabold text-white mt-0.5">
                      {indicators.scope_tier}
                    </div>
                  </div>
                  <div className="rounded-lg bg-white/[0.03] border border-white/[0.08] p-3">
                    <div className="text-[11px] font-medium text-slate-400">
                      Platforms
                    </div>
                    <div className="text-sm font-extrabold text-white mt-0.5 font-mono">
                      {indicators.platform_count}
                    </div>
                  </div>
                  <div className="rounded-lg bg-white/[0.03] border border-white/[0.08] p-3">
                    <div className="text-[11px] font-medium text-slate-400">
                      Integrations
                    </div>
                    <div className="text-sm font-extrabold text-white mt-0.5 font-mono">
                      {indicators.integration_count}
                    </div>
                  </div>
                  <div className="rounded-lg bg-white/[0.03] border border-white/[0.08] p-3">
                    <div className="text-[11px] font-medium text-slate-400">
                      Missing Critical
                    </div>
                    <div className="text-sm font-extrabold text-rose-300 mt-0.5 font-mono">
                      {indicators.missing_critical_count}
                    </div>
                  </div>
                  <div className="col-span-2 sm:col-span-1 rounded-lg bg-white/[0.03] border border-white/[0.08] p-3">
                    <div className="text-[11px] font-medium text-slate-400">
                      Advisory Deps
                    </div>
                    <div className="text-sm font-extrabold text-[#A78BFA] mt-0.5 font-mono">
                      {indicators.potential_dependency_count}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Individual Explainable Risk Cards */}
            {Array.isArray(feasibilityAnalysis.risks) &&
              feasibilityAnalysis.risks.length > 0 && (
                <div className="space-y-3">
                  <h5 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                    Identified Risk Drivers ({feasibilityAnalysis.risks.length})
                  </h5>
                  <div className="grid gap-3 md:grid-cols-2">
                    {feasibilityAnalysis.risks.map((risk) => {
                      const rStyle =
                        RISK_LEVEL_STYLES[risk.severity] ||
                        RISK_LEVEL_STYLES.Medium;
                      const RIcon = rStyle.icon;
                      return (
                        <div
                          key={risk.id}
                          className="rounded-xl border border-white/[0.08] bg-[#080B12] p-4 flex flex-col justify-between gap-3"
                        >
                          <div className="space-y-2">
                            <div className="flex items-start justify-between gap-2">
                              <div className="flex items-start gap-2 min-w-0">
                                <RIcon
                                  className={`h-4 w-4 shrink-0 mt-0.5 ${rStyle.iconColor}`}
                                />
                                <h6 className="text-sm font-bold text-white leading-snug">
                                  {risk.title}
                                </h6>
                              </div>
                              <span
                                className={`shrink-0 rounded-md border px-2 py-0.5 text-[10px] font-bold uppercase ${rStyle.pill}`}
                              >
                                {risk.severity}
                              </span>
                            </div>

                            <p className="text-xs text-slate-300 leading-relaxed">
                              {risk.explanation}
                            </p>

                            {Array.isArray(risk.supporting_evidence) &&
                            risk.supporting_evidence.length > 0 ? (
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-400">
                                  <Quote className="h-3 w-3" />
                                  Evidence:
                                </span>
                                {risk.supporting_evidence.map((ev, i) => (
                                  <span
                                    key={i}
                                    className="rounded bg-white/[0.04] border border-white/10 px-1.5 py-0.5 text-[11px] font-mono text-slate-200"
                                  >
                                    &ldquo;{ev}&rdquo;
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <div className="text-[11px] font-medium text-slate-400">
                                Evidence: Information not supplied in original request.
                              </div>
                            )}
                          </div>

                          <div className="rounded-lg bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-slate-200">
                            <span className="font-bold text-blue-300">
                              Recommended Action:{" "}
                            </span>
                            {risk.recommended_action}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

            {/* Recommended Next Steps */}
            {Array.isArray(feasibilityAnalysis.recommended_next_steps) &&
              feasibilityAnalysis.recommended_next_steps.length > 0 && (
                <div className="rounded-xl border border-blue-400/20 bg-blue-500/[0.06] p-4">
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-blue-300 mb-2">
                    <ShieldCheck className="h-4 w-4" />
                    <span>Recommended Next Steps</span>
                  </div>
                  <ul className="space-y-1.5">
                    {feasibilityAnalysis.recommended_next_steps.map((step, i) => (
                      <li
                        key={i}
                        className="flex items-start gap-2 text-xs sm:text-sm text-slate-200"
                      >
                        <ArrowRightCircle className="h-4 w-4 text-blue-400 shrink-0 mt-0.5" />
                        <span>{step}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
          </div>
        );
      })()}
    </section>
  );
}
