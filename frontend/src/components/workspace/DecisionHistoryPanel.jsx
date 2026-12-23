import React, { useState } from "react";
import {
  Check,
  CheckSquare,
  Clock,
  Copy,
  Edit3,
  FileText,
  History,
  MessageSquare,
  Plus,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

const EVENT_META = {
  analysis_created: {
    label: "Initial Analysis",
    badge: "bg-violet-50 text-[#7C3AED] border-violet-200",
    dot: "bg-[#7C3AED]",
    icon: Sparkles,
    group: "decisions",
  },
  client_answer: {
    label: "Client Answer",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
    dot: "bg-emerald-600",
    icon: MessageSquare,
    group: "answers",
  },
  requirement_resolved: {
    label: "Requirement Status",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
    dot: "bg-emerald-500",
    icon: ShieldCheck,
    group: "answers",
  },
  brief_updated: {
    label: "Brief Change",
    badge: "bg-blue-50 text-[#3B82F6] border-blue-200",
    dot: "bg-[#3B82F6]",
    icon: FileText,
    group: "brief",
  },
  deliverable_updated: {
    label: "Deliverables Update",
    badge: "bg-teal-50 text-teal-700 border-teal-200",
    dot: "bg-teal-600",
    icon: CheckSquare,
    group: "brief",
  },
  question_updated: {
    label: "Question Edit",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
    dot: "bg-amber-500",
    icon: Edit3,
    group: "brief",
  },
  scope_check: {
    label: "Scope Check",
    badge: "bg-rose-50 text-rose-700 border-rose-200",
    dot: "bg-rose-600",
    icon: Radar,
    group: "scope",
  },
  negotiation_draft: {
    label: "Negotiation Draft",
    badge: "bg-sky-50 text-sky-700 border-sky-200",
    dot: "bg-sky-600",
    icon: MessageSquare,
    group: "decisions",
  },
  decision: {
    label: "Project Decision",
    badge: "bg-indigo-50 text-indigo-700 border-indigo-200",
    dot: "bg-indigo-600",
    icon: ShieldCheck,
    group: "decisions",
  },
};

const FILTER_TABS = [
  { id: "all", label: "All" },
  { id: "answers", label: "Client Answers" },
  { id: "brief", label: "Brief Changes" },
  { id: "scope", label: "Scope Checks" },
  { id: "decisions", label: "Decisions" },
];

function formatTimelineDate(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString([], {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}

export default function DecisionHistoryPanel({
  analysisId,
  decisions = [],
  onAddDecision,
  onCopyText,
}) {
  const [activeFilter, setActiveFilter] = useState("all");
  const [sortOrder, setSortOrder] = useState("newest");
  const [decisionNote, setDecisionNote] = useState("");
  const [copiedLog, setCopiedLog] = useState(false);

  const getGroup = (type) => EVENT_META[type]?.group || "decisions";

  const filteredDecisions = decisions.filter((item) => {
    if (activeFilter === "all") return true;
    return getGroup(item.type) === activeFilter;
  });

  const orderedDecisions =
    sortOrder === "oldest"
      ? [...filteredDecisions].reverse()
      : filteredDecisions;

  const countForFilter = (filterId) => {
    if (filterId === "all") return decisions.length;
    return decisions.filter((d) => getGroup(d.type) === filterId).length;
  };

  const handleAddNote = (e) => {
    e.preventDefault();
    const trimmed = decisionNote.trim();
    if (!trimmed || !onAddDecision) return;
    onAddDecision(trimmed);
    setDecisionNote("");
  };

  const handleCopyHistory = async () => {
    if (!orderedDecisions.length || !onCopyText) return;
    const text = [
      `PROJECT DECISION & CHANGE HISTORY (${analysisId || "Session"})`,
      "=========================================================",
      ...orderedDecisions.map((d, i) => {
        const meta = EVENT_META[d.type]?.label || d.type;
        const lines = [
          `${i + 1}. [${meta}] ${d.summary} (${formatTimelineDate(d.timestamp)})`,
        ];
        if (d.detail) lines.push(`   Detail: ${d.detail}`);
        return lines.join("\n");
      }),
    ].join("\n");
    const ok = await onCopyText(text, "Decision history copied to clipboard");
    if (ok) {
      setCopiedLog(true);
      setTimeout(() => setCopiedLog(false), 1800);
    }
  };

  return (
    <section
      aria-label="Project Decision and Change History"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-5"
    >
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-100 pb-4">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#10172A] text-white shadow-sm">
            <History className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-lg font-extrabold text-[#10172A]">
                Project Decision &amp; Change History
              </h3>
              <span className="rounded-full bg-slate-100 border border-slate-200 px-2.5 py-0.5 text-[11px] font-bold text-slate-700">
                {decisions.length} Events
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Chronological audit log isolated to this project analysis (
              <span className="font-mono">{analysisId || "active"}</span>).
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() =>
              setSortOrder((prev) => (prev === "newest" ? "oldest" : "newest"))
            }
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
          >
            <Clock className="h-3.5 w-3.5" />
            {sortOrder === "newest" ? "Newest First" : "Chronological"}
          </button>

          <button
            type="button"
            onClick={handleCopyHistory}
            disabled={orderedDecisions.length === 0}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#10172A] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#172554] disabled:opacity-40 transition-colors"
          >
            {copiedLog ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                Copied Log
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy Log
              </>
            )}
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-1.5">
        {FILTER_TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveFilter(tab.id)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeFilter === tab.id
                ? "bg-[#10172A] text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            {tab.label} ({countForFilter(tab.id)})
          </button>
        ))}
      </div>

      {/* Log Custom Project Decision */}
      {onAddDecision && (
        <form onSubmit={handleAddNote} className="flex flex-col sm:flex-row gap-2">
          <label htmlFor={`decision-note-${analysisId}`} className="sr-only">
            Record a project decision
          </label>
          <input
            id={`decision-note-${analysisId}`}
            type="text"
            value={decisionNote}
            onChange={(e) => setDecisionNote(e.target.value)}
            placeholder="Log an important project decision (e.g., 'Client approved Stripe for V1 payments')..."
            className="flex-1 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3.5 py-2 text-xs sm:text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:bg-white focus:outline-none"
          />
          <button
            type="submit"
            disabled={!decisionNote.trim()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-40 transition-all"
          >
            <Plus className="h-3.5 w-3.5" />
            Record Decision
          </button>
        </form>
      )}

      {/* Timeline */}
      {orderedDecisions.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-[#F8FAFC] p-8 text-center">
          <History className="mx-auto h-7 w-7 text-slate-400 mb-2" />
          <p className="text-sm font-semibold text-slate-700">
            No events recorded for this filter
          </p>
          <p className="text-xs text-slate-500 mt-1">
            Client answers, brief edits, scope checks, and project decisions
            appear here chronologically.
          </p>
        </div>
      ) : (
        <ol className="relative border-l-2 border-slate-200 ml-3 space-y-4 pl-6">
          {orderedDecisions.map((entry) => {
            const meta = EVENT_META[entry.type] || {
              label: "Update",
              badge: "bg-slate-100 text-slate-700 border-slate-200",
              dot: "bg-slate-500",
              icon: Clock,
            };
            const Icon = meta.icon;
            return (
              <li key={entry.id} className="relative">
                <span
                  className={`absolute -left-[31px] top-3 flex h-4 w-4 items-center justify-center rounded-full ring-4 ring-white ${meta.dot}`}
                />
                <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 hover:bg-white transition-colors">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-bold ${meta.badge}`}
                    >
                      <Icon className="h-3 w-3" />
                      {meta.label}
                    </span>
                    <time
                      dateTime={entry.timestamp}
                      className="text-[11px] font-mono text-slate-500"
                    >
                      {formatTimelineDate(entry.timestamp)}
                    </time>
                  </div>
                  <p className="text-sm font-bold text-[#10172A]">
                    {entry.summary}
                  </p>
                  {entry.detail && (
                    <p className="mt-1 text-xs text-slate-600 leading-relaxed break-words">
                      {entry.detail}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
