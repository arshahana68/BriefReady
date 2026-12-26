import React, { useEffect, useState } from "react";
import {
  Check,
  Copy,
  Download,
  Edit3,
  FileText,
  Save,
  ShieldCheck,
  X,
} from "lucide-react";
import { formatBriefAsText } from "../../utils/clipboard";

function BriefValueBadge({ value }) {
  const isTbc = value.trim().toLowerCase().startsWith("to be confirmed");
  if (isTbc) {
    return (
      <span className="inline-flex items-center rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800">
        {value}
      </span>
    );
  }
  return <span className="text-sm text-[#10172A] leading-relaxed">{value}</span>;
}

function BriefSectionList({ items }) {
  const safeItems = items && items.length ? items : ["To be confirmed."];
  return (
    <ul className="space-y-1.5">
      {safeItems.map((item, idx) => {
        const isTbc = item.trim().toLowerCase().startsWith("to be confirmed");
        return (
          <li key={idx} className="flex items-start gap-2">
            {!isTbc && (
              <span className="mt-2 h-1.5 w-1.5 rounded-full bg-[#7C3AED] shrink-0" />
            )}
            <BriefValueBadge value={item} />
          </li>
        );
      })}
    </ul>
  );
}

export default function ProjectBriefPanel({
  brief,
  onSaveBrief,
  onCopyText,
  onExportPdf,
}) {
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState(brief);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setDraft(brief);
    setIsEditing(false);
  }, [brief]);

  if (!brief) return null;

  const listToText = (arr) => (arr && arr.length ? arr.join("\n") : "To be confirmed.");
  const textToList = (str) => {
    const lines = str
      .split("\n")
      .map((line) => line.replace(/^[-•*]\s*/, "").trim())
      .filter(Boolean);
    return lines.length ? lines : ["To be confirmed."];
  };

  const handleSave = () => {
    const funcReqsList = Array.isArray(draft.functional_requirements)
      ? draft.functional_requirements
      : textToList(draft.functional_requirements);
    const sanitized = {
      project_overview: draft.project_overview.trim() || "To be confirmed.",
      project_objectives: Array.isArray(draft.project_objectives)
        ? draft.project_objectives
        : textToList(draft.project_objectives),
      functional_requirements: funcReqsList,
      confirmed_features: funcReqsList,
      deliverables: Array.isArray(draft.deliverables)
        ? draft.deliverables
        : textToList(draft.deliverables),
      technical_requirements: Array.isArray(draft.technical_requirements)
        ? draft.technical_requirements
        : textToList(draft.technical_requirements),
      constraints: Array.isArray(draft.constraints)
        ? draft.constraints
        : textToList(draft.constraints),
      priorities: Array.isArray(draft.priorities)
        ? draft.priorities
        : textToList(draft.priorities),
      timeline: draft.timeline.trim() || "To be confirmed.",
      responsibilities: Array.isArray(draft.responsibilities)
        ? draft.responsibilities
        : textToList(draft.responsibilities),
    };
    onSaveBrief(sanitized);
    setIsEditing(false);
  };

  const handleCopyBrief = async () => {
    const formatted = formatBriefAsText(brief);
    const ok = await onCopyText(formatted, "Structured project brief copied to clipboard");
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const startEditing = () => {
    setDraft({
      ...brief,
      project_objectives: listToText(brief.project_objectives),
      functional_requirements: listToText(
        brief.functional_requirements || brief.confirmed_features
      ),
      deliverables: listToText(brief.deliverables),
      technical_requirements: listToText(brief.technical_requirements),
      constraints: listToText(brief.constraints),
      priorities: listToText(brief.priorities),
      responsibilities: listToText(brief.responsibilities),
    });
    setIsEditing(true);
  };

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-100 pb-4 mb-5">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C3AED] to-[#3B82F6] text-white shadow-sm">
            <FileText className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-lg font-extrabold text-[#10172A]">
                Generated Project Brief
              </h3>
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                <ShieldCheck className="h-3 w-3" />
                Confirmed Facts Only
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Unresolved items remain marked &ldquo;To be confirmed.&rdquo; until
              verified with your client.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!isEditing ? (
            <button
              type="button"
              onClick={startEditing}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3.5 py-2 text-xs font-semibold text-[#10172A] hover:bg-slate-100 transition-colors"
            >
              <Edit3 className="h-3.5 w-3.5" />
              Edit Brief
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={() => setIsEditing(false)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              >
                <X className="h-3.5 w-3.5" />
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSave}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 transition-colors"
              >
                <Save className="h-3.5 w-3.5" />
                Save Changes
              </button>
            </>
          )}

          <button
            type="button"
            onClick={handleCopyBrief}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#10172A] px-4 py-2 text-xs font-semibold text-white hover:bg-[#172554] transition-colors"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                Copied Brief
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy Brief
              </>
            )}
          </button>

          {onExportPdf && (
            <button
              type="button"
              onClick={onExportPdf}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2 text-xs font-semibold text-white shadow-sm hover:brightness-110 transition-all"
            >
              <Download className="h-3.5 w-3.5" />
              Download Client-Ready PDF
            </button>
          )}
        </div>
      </div>

      {isEditing ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label
              htmlFor="brief-edit-overview"
              className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
            >
              Project Overview
            </label>
            <textarea
              id="brief-edit-overview"
              rows={3}
              value={draft.project_overview}
              onChange={(e) =>
                setDraft((p) => ({ ...p, project_overview: e.target.value }))
              }
              className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] p-3 text-sm text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
            />
          </div>

          {[
            { key: "project_objectives", label: "Project Objectives (one per line)" },
            { key: "functional_requirements", label: "Functional Requirements (one per line)" },
            { key: "deliverables", label: "Deliverables (one per line)" },
            { key: "constraints", label: "Constraints (one per line)" },
            { key: "priorities", label: "Priorities (one per line)" },
            { key: "technical_requirements", label: "Technical Requirements (one per line)" },
            { key: "responsibilities", label: "Responsibilities (one per line)" },
          ].map((field) => (
            <div key={field.key}>
              <label
                htmlFor={`brief-edit-${field.key}`}
                className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
              >
                {field.label}
              </label>
              <textarea
                id={`brief-edit-${field.key}`}
                rows={3}
                value={draft[field.key]}
                onChange={(e) =>
                  setDraft((p) => ({ ...p, [field.key]: e.target.value }))
                }
                className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] p-3 text-sm text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
              />
            </div>
          ))}

          <div className="sm:col-span-2">
            <label
              htmlFor="brief-edit-timeline"
              className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
            >
              Timeline
            </label>
            <input
              id="brief-edit-timeline"
              type="text"
              value={draft.timeline}
              onChange={(e) =>
                setDraft((p) => ({ ...p, timeline: e.target.value }))
              }
              className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] p-3 text-sm text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
            />
          </div>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2 rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-1.5">
              Project Overview
            </div>
            <BriefValueBadge value={brief.project_overview || "To be confirmed."} />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Project Objectives
            </div>
            <BriefSectionList items={brief.project_objectives} />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Functional Requirements
            </div>
            <BriefSectionList
              items={brief.functional_requirements || brief.confirmed_features}
            />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Deliverables
            </div>
            <BriefSectionList items={brief.deliverables} />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Constraints
            </div>
            <BriefSectionList items={brief.constraints} />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Priorities
            </div>
            <BriefSectionList items={brief.priorities} />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Technical Requirements
            </div>
            <BriefSectionList items={brief.technical_requirements} />
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Timeline
            </div>
            <BriefValueBadge value={brief.timeline || "To be confirmed."} />
          </div>

          <div className="sm:col-span-2 rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Responsibilities
            </div>
            <BriefSectionList items={brief.responsibilities} />
          </div>
        </div>
      )}
    </section>
  );
}
