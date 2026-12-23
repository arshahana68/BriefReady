import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  Check,
  Clock,
  Copy,
  Edit3,
  FileCheck2,
  History,
  Info,
  Loader2,
  Mail,
  MessageSquareQuote,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { formatNegotiationDraftAsText } from "../../utils/clipboard";

const SCENARIO_OPTIONS = [
  {
    id: "unclear_requirements",
    label: "Unclear Requirements",
    shortDesc: "Clarify ambiguous wording & open project gaps",
  },
  {
    id: "added_scope",
    label: "Added Scope",
    shortDesc: "Separate Version 1 baseline from new requests",
  },
  {
    id: "reduced_deadline",
    label: "Reduced Deadline",
    shortDesc: "Explain timeline vs. scope trade-offs clearly",
  },
  {
    id: "additional_work",
    label: "Additional Work",
    shortDesc: "Structure out-of-scope or follow-on phases",
  },
];

const TONE_OPTIONS = [
  { id: "collaborative", label: "Collaborative" },
  { id: "firm", label: "Firm & Clear" },
  { id: "executive", label: "Executive Summary" },
];

function detectSuggestedScenario(activeEntry) {
  const scopeChecks = activeEntry?.scopeChecks || [];
  const latestScope = scopeChecks[0];
  const latestCats = new Set(
    (latestScope?.changes || []).map((c) => (c.category || "").toLowerCase())
  );
  if (
    latestCats.has("timeline change") ||
    (latestScope?.changes || []).some(
      (c) =>
        (c.description || "").toLowerCase().includes("deadline") ||
        (c.description || "").toLowerCase().includes("timeline")
    )
  ) {
    return "reduced_deadline";
  }
  if (
    latestCats.has("new platform") ||
    latestCats.has("new feature") ||
    latestCats.has("new integration") ||
    latestCats.has("expanded scope")
  ) {
    return "added_scope";
  }
  if (
    latestCats.has("additional deliverable") ||
    latestCats.has("budget change")
  ) {
    return "additional_work";
  }
  const conflicts = activeEntry?.result?.conflicts || [];
  if (
    conflicts.some(
      (c) =>
        (c.title || "").toLowerCase().includes("timeline") ||
        (c.title || "").toLowerCase().includes("deadline")
    )
  ) {
    return "reduced_deadline";
  }
  return "unclear_requirements";
}

export default function NegotiationAssistantPanel({
  activeEntry,
  onGenerateDraft,
  onSaveDraftEdits,
  onCopyText,
}) {
  const drafts = activeEntry?.negotiationDrafts || [];
  const suggestedScenario = detectSuggestedScenario(activeEntry);

  const [scenario, setScenario] = useState(suggestedScenario);
  const [tone, setTone] = useState("collaborative");
  const [customNotes, setCustomNotes] = useState("");
  const [selectedDraftId, setSelectedDraftId] = useState(null);
  const [editableSubject, setEditableSubject] = useState("");
  const [editableMessage, setEditableMessage] = useState("");
  const [isGenerating, setIsGenerating] = useState(false);
  const [error, setError] = useState("");
  const [copiedMode, setCopiedMode] = useState("");
  const [savedNotice, setSavedNotice] = useState(false);

  const activeDraft =
    drafts.find((d) => d.id === selectedDraftId) || drafts[0] || null;

  useEffect(() => {
    setError("");
    setSavedNotice(false);
    const nextSuggested = detectSuggestedScenario(activeEntry);
    setScenario(nextSuggested);
    if (drafts.length > 0) {
      setSelectedDraftId(drafts[0].id);
      setEditableSubject(drafts[0].subject || "");
      setEditableMessage(drafts[0].message || "");
    } else {
      setSelectedDraftId(null);
      setEditableSubject("");
      setEditableMessage("");
    }
  }, [activeEntry?.analysisId]);

  useEffect(() => {
    if (activeDraft) {
      setEditableSubject(activeDraft.subject || "");
      setEditableMessage(activeDraft.message || "");
    }
  }, [activeDraft?.id]);

  if (!activeEntry || !activeEntry.result) return null;

  const result = activeEntry.result;
  const latestScopeCheck = (activeEntry.scopeChecks || [])[0] || null;
  const hasDirtyEdits =
    Boolean(activeDraft) &&
    (editableSubject !== activeDraft.subject ||
      editableMessage !== activeDraft.message);

  const handleGenerate = async (e) => {
    if (e) e.preventDefault();
    setError("");
    setSavedNotice(false);
    setIsGenerating(true);
    try {
      const savedDraft = await onGenerateDraft(activeEntry, {
        scenario,
        tone,
        customNotes,
      });
      if (savedDraft?.id) {
        setSelectedDraftId(savedDraft.id);
        setEditableSubject(savedDraft.subject || "");
        setEditableMessage(savedDraft.message || "");
      }
    } catch (err) {
      setError(
        err?.message ||
          "Could not generate negotiation draft. Please ensure the backend is running."
      );
    } finally {
      setIsGenerating(false);
    }
  };

  const handleSaveEdits = () => {
    if (!activeDraft || !editableMessage.trim()) return;
    onSaveDraftEdits(activeEntry.analysisId, activeDraft.id, {
      subject: editableSubject.trim() || activeDraft.subject,
      message: editableMessage,
    });
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 2000);
  };

  const handleResetEdits = () => {
    if (!activeDraft) return;
    setEditableSubject(activeDraft.generatedSubject || activeDraft.subject || "");
    setEditableMessage(activeDraft.generatedMessage || activeDraft.message || "");
    setSavedNotice(false);
  };

  const handleCopyDraft = async (includeSubject) => {
    if (!editableMessage.trim()) return;
    const text = formatNegotiationDraftAsText(
      { subject: editableSubject, message: editableMessage },
      includeSubject
    );
    const label = includeSubject
      ? "Client email (subject + message) copied"
      : "Client message copied";
    const ok = await onCopyText(text, label);
    if (ok) {
      setCopiedMode(includeSubject ? "full" : "body");
      setTimeout(() => setCopiedMode(""), 1800);
    }
  };

  return (
    <section
      aria-label="Client Negotiation Assistant"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-6"
    >
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-slate-100 pb-4">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#10172A] via-[#172554] to-[#7C3AED] text-white shadow-sm">
            <MessageSquareQuote className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-lg font-extrabold text-[#10172A]">
                Client Negotiation Assistant
              </h3>
              <span className="rounded-full bg-sky-50 border border-sky-200 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-sky-700">
                Evidence-Grounded Drafts
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Draft professional, editable client messages for unclear scope,
              added requests, shortened timelines, or extra work—without
              inventing costs, dates, or agreements.
            </p>
          </div>
        </div>

        {/* Grounded Context Pills */}
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
          <span className="rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-emerald-800">
            {result.confirmed?.length || 0} Confirmed
          </span>
          <span className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-amber-800">
            {(result.unclear?.length || 0) + (result.missing?.length || 0)} Open Gaps
          </span>
          {latestScopeCheck?.changes?.length > 0 && (
            <span className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-rose-800">
              {latestScopeCheck.changes.length} Scope Check Change
              {latestScopeCheck.changes.length > 1 ? "s" : ""} Linked
            </span>
          )}
        </div>
      </div>

      {/* Scenario & Tone Controls */}
      <form onSubmit={handleGenerate} className="space-y-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-600">
              1. Select Negotiation Scenario
            </span>
            <span className="text-[11px] text-slate-500">
              Recommended based on your analysis:{" "}
              <strong className="text-[#7C3AED]">
                {SCENARIO_OPTIONS.find((s) => s.id === suggestedScenario)?.label}
              </strong>
            </span>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            {SCENARIO_OPTIONS.map((opt) => {
              const isSelected = scenario === opt.id;
              const isRecommended = suggestedScenario === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setScenario(opt.id)}
                  aria-pressed={isSelected}
                  className={`text-left rounded-xl border p-3.5 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#7C3AED] ${
                    isSelected
                      ? "border-[#7C3AED] bg-violet-50/70 shadow-sm ring-1 ring-[#7C3AED]/20"
                      : "border-slate-200 bg-[#F8FAFC] hover:bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5 mb-1">
                    <span
                      className={`text-xs font-bold ${
                        isSelected ? "text-[#7C3AED]" : "text-[#10172A]"
                      }`}
                    >
                      {opt.label}
                    </span>
                    {isRecommended && (
                      <span className="rounded-md bg-[#7C3AED]/10 px-1.5 py-0.5 text-[10px] font-bold text-[#7C3AED]">
                        Suggested
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-500 leading-snug">
                    {opt.shortDesc}
                  </p>
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid gap-4 lg:grid-cols-12 items-end">
          <div className="lg:col-span-5 space-y-1.5">
            <span className="block text-xs font-bold uppercase tracking-wider text-slate-600">
              2. Communication Tone
            </span>
            <div className="flex flex-wrap gap-2">
              {TONE_OPTIONS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setTone(t.id)}
                  aria-pressed={tone === t.id}
                  className={`rounded-xl border px-3 py-2 text-xs font-semibold transition-colors ${
                    tone === t.id
                      ? "border-[#10172A] bg-[#10172A] text-white"
                      : "border-slate-200 bg-[#F8FAFC] text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5 space-y-1.5">
            <label
              htmlFor="negotiation-custom-notes"
              className="block text-xs font-bold uppercase tracking-wider text-slate-600"
            >
              Optional Context / Priority Note
            </label>
            <input
              id="negotiation-custom-notes"
              type="text"
              value={customNotes}
              onChange={(e) => setCustomNotes(e.target.value)}
              disabled={isGenerating}
              placeholder="e.g., Suggest launching core website first, mobile app in Phase 2"
              className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] px-3.5 py-2 text-xs sm:text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:bg-white focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10"
            />
          </div>

          <div className="lg:col-span-2">
            <button
              type="submit"
              disabled={isGenerating}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2.5 text-xs sm:text-sm font-semibold text-white shadow-sm hover:brightness-110 transition-all disabled:opacity-60"
            >
              {isGenerating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Drafting...
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Generate Message
                </>
              )}
            </button>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs sm:text-sm text-rose-700"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}
      </form>

      {/* Active Editable Client Message Draft */}
      {activeDraft ? (
        <div className="space-y-5 border-t border-slate-100 pt-5 animate-fadeInUp">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-violet-50 border border-violet-200 px-3 py-1 text-xs font-bold text-[#7C3AED]">
                <Mail className="h-3.5 w-3.5" />
                {activeDraft.scenario_label}
              </span>
              <span className="rounded-full bg-slate-100 border border-slate-200 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700 capitalize">
                {activeDraft.tone} tone
              </span>
              <span className="text-xs text-slate-500">
                {activeDraft.provider_info}
              </span>
              {activeDraft.isEdited && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700">
                  <Edit3 className="h-3 w-3" />
                  Edited
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => handleCopyDraft(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#10172A] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#172554] transition-colors"
              >
                {copiedMode === "full" ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-400" />
                    Copied Email
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" />
                    Copy Subject &amp; Message
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => handleCopyDraft(false)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-[#10172A] hover:bg-slate-50 transition-colors"
              >
                {copiedMode === "body" ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-600" />
                    Copied Body
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" />
                    Copy Message Only
                  </>
                )}
              </button>
            </div>
          </div>

          {activeDraft.notice && (
            <div className="flex items-start gap-2 rounded-xl border border-blue-200 bg-blue-50/70 px-3.5 py-2.5 text-xs text-blue-900">
              <Info className="h-4 w-4 shrink-0 mt-0.5 text-[#3B82F6]" />
              <span>{activeDraft.notice}</span>
            </div>
          )}

          <div className="grid gap-5 lg:grid-cols-12 items-start">
            {/* Editable Subject & Body */}
            <div className="lg:col-span-8 space-y-3 rounded-xl border border-slate-200 bg-[#F8FAFC] p-4">
              <div>
                <label
                  htmlFor="negotiation-subject-input"
                  className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
                >
                  Editable Email Subject
                </label>
                <input
                  id="negotiation-subject-input"
                  type="text"
                  value={editableSubject}
                  onChange={(e) => setEditableSubject(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-[#10172A] focus:border-[#7C3AED] focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10"
                />
              </div>

              <div>
                <label
                  htmlFor="negotiation-message-input"
                  className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
                >
                  Editable Client Message
                </label>
                <textarea
                  id="negotiation-message-input"
                  rows={12}
                  value={editableMessage}
                  onChange={(e) => setEditableMessage(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white p-3.5 text-xs sm:text-sm leading-relaxed text-[#10172A] font-sans focus:border-[#7C3AED] focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <span className="text-[11px] text-slate-500">
                  {editableMessage.length} characters · Edits save to this
                  project session.
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  {(hasDirtyEdits || activeDraft.isEdited) && (
                    <button
                      type="button"
                      onClick={handleResetEdits}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Reset to Generated
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={handleSaveEdits}
                    disabled={!editableMessage.trim()}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-[#7C3AED] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#6D28D9] transition-colors disabled:opacity-50"
                  >
                    {savedNotice ? (
                      <>
                        <Check className="h-3.5 w-3.5" />
                        Saved Changes
                      </>
                    ) : (
                      <>
                        <Save className="h-3.5 w-3.5" />
                        Save Edits
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>

            {/* Grounding Evidence & Safeguard Summary */}
            <div className="lg:col-span-4 space-y-4">
              <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2.5">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-600">
                  <FileCheck2 className="h-4 w-4 text-[#7C3AED]" />
                  <span>Key Points Covered</span>
                </div>
                <ul className="space-y-1.5 text-xs text-slate-700 leading-relaxed">
                  {(activeDraft.key_points || []).map((pt, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <Check className="h-3.5 w-3.5 text-emerald-600 shrink-0 mt-0.5" />
                      <span>{pt}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2.5">
                <div className="text-xs font-bold uppercase tracking-wider text-slate-600">
                  Evidence Cited From Project
                </div>
                {activeDraft.evidence_used &&
                activeDraft.evidence_used.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {activeDraft.evidence_used.map((ev, idx) => (
                      <span
                        key={idx}
                        className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 font-mono text-[11px] text-amber-900"
                      >
                        &ldquo;{ev}&rdquo;
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">
                    Grounded in confirmed baseline deliverables and missing
                    requirement gaps.
                  </p>
                )}
              </div>

              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs text-emerald-900 flex items-start gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>{activeDraft.advisory_note}</span>
              </div>
            </div>
          </div>

          {/* Saved Drafts Switcher */}
          {drafts.length > 1 && (
            <div className="pt-2 border-t border-slate-100">
              <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                <History className="h-3.5 w-3.5" />
                <span>Saved Drafts for This Project ({drafts.length})</span>
              </div>
              <div className="flex flex-wrap gap-2">
                {drafts.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => {
                      setSelectedDraftId(d.id);
                      setEditableSubject(d.subject || "");
                      setEditableMessage(d.message || "");
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                      activeDraft.id === d.id
                        ? "border-[#7C3AED] bg-violet-50 text-[#7C3AED]"
                        : "border-slate-200 bg-[#F8FAFC] text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    <Clock className="h-3 w-3" />
                    <span>
                      {d.scenario_label} ({d.tone})
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-xl border border-dashed border-slate-300 bg-[#F8FAFC] p-6 text-center space-y-2">
          <MessageSquareQuote className="mx-auto h-6 w-6 text-[#7C3AED]" />
          <p className="text-sm font-semibold text-[#10172A]">
            Ready to draft a client-safe negotiation message
          </p>
          <p className="text-xs text-slate-500 max-w-xl mx-auto">
            Select a scenario and tone above, then click{" "}
            <strong>Generate Message</strong> to create an editable draft
            backed by your BriefReady evidence and scope-check history.
          </p>
        </div>
      )}
    </section>
  );
}
