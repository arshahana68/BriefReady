import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Edit3,
  HelpCircle,
  MessageSquarePlus,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { formatQuestionsAsText } from "../../utils/clipboard";

const PRIORITY_STYLES = {
  High: "bg-rose-50 text-rose-700 border-rose-200",
  Medium: "bg-amber-50 text-amber-700 border-amber-200",
  Low: "bg-blue-50 text-blue-700 border-blue-200",
};

function formatDateTime(isoString) {
  if (!isoString) return "";
  try {
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return isoString;
    return d.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return isoString;
  }
}

export default function ClarificationQuestionsPanel({
  questions,
  analysisId,
  onUpdateQuestions,
  onRecordAnswer,
  onDeleteAnswer,
  onCopyText,
}) {
  const [filterPriority, setFilterPriority] = useState("All");
  const [filterStatus, setFilterStatus] = useState("All");

  // Editing question text & metadata
  const [editingId, setEditingId] = useState(null);
  const [editingText, setEditingText] = useState("");
  const [editingPriority, setEditingPriority] = useState("Medium");
  const [editingRelatedTo, setEditingRelatedTo] = useState("");
  const [editError, setEditError] = useState("");

  // Adding a new clarification question
  const [showAddForm, setShowAddForm] = useState(false);
  const [newQuestionText, setNewQuestionText] = useState("");
  const [newQuestionPriority, setNewQuestionPriority] = useState("Medium");
  const [newQuestionTopic, setNewQuestionTopic] = useState("");
  const [addError, setAddError] = useState("");

  // Recording / editing client answer or deleting question
  const [answeringId, setAnsweringId] = useState(null);
  const [answerDraft, setAnswerDraft] = useState("");
  const [answerError, setAnswerError] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [confirmDeleteQuestionId, setConfirmDeleteQuestionId] = useState(null);
  const [statusFeedback, setStatusFeedback] = useState("");

  const [copiedId, setCopiedId] = useState(null);
  const [copiedAll, setCopiedAll] = useState(false);

  // Reset active drafts when switching between saved analyses
  useEffect(() => {
    setEditingId(null);
    setEditError("");
    setShowAddForm(false);
    setNewQuestionText("");
    setNewQuestionTopic("");
    setAddError("");
    setAnsweringId(null);
    setAnswerDraft("");
    setAnswerError("");
    setConfirmDeleteId(null);
    setConfirmDeleteQuestionId(null);
    setStatusFeedback("");
  }, [analysisId]);

  if (!questions) return null;

  const answeredCount = questions.filter(
    (q) => typeof q.answer === "string" && q.answer.trim().length > 0
  ).length;
  const pendingCount = questions.length - answeredCount;

  const filteredQuestions = questions.filter((q) => {
    const matchesPriority =
      filterPriority === "All" || q.priority === filterPriority;
    const isAnswered =
      typeof q.answer === "string" && q.answer.trim().length > 0;
    const matchesStatus =
      filterStatus === "All" ||
      (filterStatus === "Answered" && isAnswered) ||
      (filterStatus === "Pending" && !isAnswered);
    return matchesPriority && matchesStatus;
  });

  const showInlineFeedback = (msg) => {
    setStatusFeedback(msg);
    setTimeout(() => {
      setStatusFeedback((cur) => (cur === msg ? "" : cur));
    }, 3000);
  };

  const handleCopyAll = async () => {
    const formatted = formatQuestionsAsText(filteredQuestions);
    const ok = await onCopyText(
      formatted,
      `Copied ${filteredQuestions.length} clarification questions`
    );
    if (ok) {
      setCopiedAll(true);
      setTimeout(() => setCopiedAll(false), 1800);
    }
  };

  const handleCopySingle = async (q) => {
    const payload = q.answer
      ? `${q.question}\nClient Answer: ${q.answer}`
      : q.question;
    const ok = await onCopyText(payload, "Clarification question copied");
    if (ok) {
      setCopiedId(q.id);
      setTimeout(() => setCopiedId(null), 1600);
    }
  };

  const normalizeQText = (val) =>
    String(val || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();

  const startEditQuestion = (q) => {
    setEditingId(q.id);
    setEditingText(q.question);
    setEditingPriority(q.priority || "Medium");
    setEditingRelatedTo(q.related_to || "Project Scope");
    setEditError("");
    setAnsweringId(null);
    setConfirmDeleteId(null);
    setConfirmDeleteQuestionId(null);
  };

  const saveEditQuestion = (id) => {
    const trimmed = editingText.trim();
    if (!trimmed) {
      setEditError("Question text cannot be empty.");
      return;
    }
    const normNew = normalizeQText(trimmed);
    const isDuplicate = questions.some(
      (q) => q.id !== id && normalizeQText(q.question) === normNew
    );
    if (isDuplicate) {
      setEditError("Another clarification question already asks this.");
      return;
    }
    const cleanedTopic = editingRelatedTo.trim() || "Project Scope";
    onUpdateQuestions(
      questions.map((q) =>
        q.id === id
          ? {
              ...q,
              question: trimmed,
              priority: editingPriority,
              related_to: cleanedTopic,
              isEdited: true,
            }
          : q
      )
    );
    setEditingId(null);
    setEditingText("");
    setEditError("");
    showInlineFeedback("Clarification question updated.");
  };

  const handleAddQuestion = (e) => {
    e.preventDefault();
    const trimmed = newQuestionText.trim();
    if (!trimmed) {
      setAddError("Please enter a clarification question before adding.");
      return;
    }
    const normNew = normalizeQText(trimmed);
    if (questions.some((q) => normalizeQText(q.question) === normNew)) {
      setAddError("This clarification question is already on your list.");
      return;
    }
    const topic = newQuestionTopic.trim() || "Custom Clarification";
    const newQuestion = {
      id: `q-custom-${Date.now()}`,
      question: trimmed,
      priority: newQuestionPriority,
      related_to: topic,
      reason: "Added manually during project review.",
      status: "Pending",
      isCustom: true,
      ...(analysisId ? { analysisId } : {}),
    };
    onUpdateQuestions([...questions, newQuestion]);
    setNewQuestionText("");
    setNewQuestionTopic("");
    setNewQuestionPriority("Medium");
    setAddError("");
    setShowAddForm(false);
    showInlineFeedback(`Added clarification question for "${topic}".`);
  };

  const handleConfirmDeleteQuestion = (q) => {
    onUpdateQuestions(questions.filter((item) => item.id !== q.id));
    setConfirmDeleteQuestionId(null);
    if (editingId === q.id) setEditingId(null);
    if (answeringId === q.id) setAnsweringId(null);
    showInlineFeedback(`Removed clarification question for "${q.related_to}".`);
  };

  const openAnswerForm = (q) => {
    setAnsweringId(q.id);
    setAnswerDraft(q.answer || "");
    setAnswerError("");
    setConfirmDeleteId(null);
    setEditingId(null);
  };

  const handleSaveAnswer = (q) => {
    const trimmed = answerDraft.trim();
    if (!trimmed) {
      setAnswerError("Please enter the client's answer before saving.");
      return;
    }
    if (onRecordAnswer) {
      onRecordAnswer(q, trimmed);
    }
    setAnsweringId(null);
    setAnswerDraft("");
    setAnswerError("");
    showInlineFeedback(
      q.answer
        ? `Updated client answer for "${q.related_to}".`
        : `Recorded confirmed client answer for "${q.related_to}".`
    );
  };

  const handleConfirmDeleteAnswer = (q) => {
    if (onDeleteAnswer) {
      onDeleteAnswer(q);
    }
    setConfirmDeleteId(null);
    showInlineFeedback(
      `Removed client answer; "${q.related_to}" returned to Pending.`
    );
  };

  return (
    <section
      aria-label="Client Clarification Questions"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm"
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-100 pb-4 mb-4">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500 text-white shadow-sm">
            <HelpCircle className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-lg font-extrabold text-[#10172A]">
                Client Clarification Questions
              </h3>
              <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700">
                {answeredCount}/{questions.length} Answered
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              AI-generated clarification prompts vs. confirmed client answers
              recorded in this workspace.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setShowAddForm((prev) => !prev);
              setAddError("");
            }}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3.5 py-2 text-xs font-semibold text-[#10172A] hover:bg-slate-100 transition-colors"
          >
            <Plus className="h-3.5 w-3.5" />
            {showAddForm ? "Close Form" : "Add Question"}
          </button>
          <button
            type="button"
            onClick={handleCopyAll}
            disabled={filteredQuestions.length === 0}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2 text-xs font-semibold text-white shadow-sm hover:brightness-110 transition-all disabled:opacity-40"
          >
            {copiedAll ? (
              <>
                <Check className="h-3.5 w-3.5" />
                Copied All
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy All Questions
              </>
            )}
          </button>
        </div>
      </div>

      {/* Add Custom Question Form */}
      {showAddForm && (
        <form
          onSubmit={handleAddQuestion}
          className="mb-4 rounded-xl border border-[#7C3AED]/25 bg-[#F8FAFC] p-4 space-y-3 animate-fadeInUp"
        >
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="add-question-input"
              className="text-xs font-bold uppercase tracking-wider text-[#10172A]"
            >
              Add Clarification Question
            </label>
            <button
              type="button"
              onClick={() => {
                setShowAddForm(false);
                setAddError("");
              }}
              className="text-xs font-medium text-slate-500 hover:text-slate-700"
            >
              Cancel
            </button>
          </div>

          <input
            id="add-question-input"
            type="text"
            value={newQuestionText}
            onChange={(e) => {
              setNewQuestionText(e.target.value);
              if (addError) setAddError("");
            }}
            placeholder="e.g., Should invoice PDFs include custom tax numbers per region?"
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:outline-none"
            autoFocus
          />

          <div className="grid gap-2.5 sm:grid-cols-2">
            <div>
              <label
                htmlFor="add-question-topic"
                className="block text-[11px] font-semibold text-slate-600 mb-1"
              >
                Related Requirement / Topic
              </label>
              <input
                id="add-question-topic"
                type="text"
                value={newQuestionTopic}
                onChange={(e) => setNewQuestionTopic(e.target.value)}
                placeholder="e.g., Billing & Taxes"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-[#10172A] focus:border-[#7C3AED] focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="add-question-priority"
                className="block text-[11px] font-semibold text-slate-600 mb-1"
              >
                Priority
              </label>
              <select
                id="add-question-priority"
                value={newQuestionPriority}
                onChange={(e) => setNewQuestionPriority(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-[#10172A] focus:border-[#7C3AED] focus:outline-none"
              >
                <option value="High">High Priority</option>
                <option value="Medium">Medium Priority</option>
                <option value="Low">Low Priority</option>
              </select>
            </div>
          </div>

          {addError && (
            <div
              role="alert"
              className="flex items-center gap-1.5 text-xs font-medium text-rose-600"
            >
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>{addError}</span>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#10172A] px-4 py-2 text-xs font-semibold text-white hover:bg-[#172554]"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Question
            </button>
          </div>
        </form>
      )}

      {/* Inline Feedback Banner */}
      {statusFeedback && (
        <div
          role="status"
          className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-semibold text-emerald-800 animate-fadeInUp"
        >
          <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
          <span>{statusFeedback}</span>
        </div>
      )}

      {/* Priority & Status Filters */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 mb-4">
        <div className="flex flex-wrap items-center gap-1.5">
          {["All", "High", "Medium", "Low"].map((prio) => (
            <button
              key={prio}
              type="button"
              onClick={() => setFilterPriority(prio)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                filterPriority === prio
                  ? "bg-[#10172A] text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {prio}
              {prio === "All"
                ? ` (${questions.length})`
                : ` (${questions.filter((q) => q.priority === prio).length})`}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "All", label: "All Status" },
            { id: "Pending", label: `Pending (${pendingCount})` },
            { id: "Answered", label: `Answered (${answeredCount})` },
          ].map((st) => (
            <button
              key={st.id}
              type="button"
              onClick={() => setFilterStatus(st.id)}
              className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition-colors ${
                filterStatus === st.id
                  ? "border-[#7C3AED] bg-violet-50 text-[#7C3AED]"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {st.label}
            </button>
          ))}
        </div>
      </div>

      {questions.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-[#F8FAFC] p-6 text-center">
          <HelpCircle className="mx-auto h-6 w-6 text-slate-400 mb-1.5" />
          <p className="text-sm font-semibold text-slate-700">
            No clarification questions generated
          </p>
          <p className="text-xs text-slate-500 mt-1">
            Run a requirement analysis to generate client clarification prompts.
          </p>
        </div>
      ) : filteredQuestions.length === 0 ? (
        <p className="text-sm text-slate-500 py-6 text-center">
          No questions match the selected priority and status filters.
        </p>
      ) : (
        <ol className="space-y-3">
          {filteredQuestions.map((q, index) => {
            const isEditingThis = editingId === q.id;
            const isAnsweringThis = answeringId === q.id;
            const isConfirmingDelete = confirmDeleteId === q.id;
            const isAnswered =
              typeof q.answer === "string" && q.answer.trim().length > 0;

            return (
              <li
                key={q.id}
                className={`rounded-xl border p-4 transition-all ${
                  isAnswered
                    ? "border-emerald-200 bg-emerald-50/30"
                    : "border-slate-200 bg-[#F8FAFC] hover:bg-white hover:border-slate-300"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-[#10172A] text-xs font-bold text-white font-mono">
                      {index + 1}
                    </span>
                    <span
                      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-bold ${
                        PRIORITY_STYLES[q.priority] || PRIORITY_STYLES.Medium
                      }`}
                    >
                      {q.priority} Priority
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-bold ${
                        isAnswered
                          ? "border-emerald-300 bg-emerald-100 text-emerald-800"
                          : "border-amber-200 bg-amber-50 text-amber-800"
                      }`}
                    >
                      {isAnswered ? (
                        <>
                          <CheckCircle2 className="h-3 w-3" />
                          Answered
                        </>
                      ) : (
                        <>
                          <Clock className="h-3 w-3" />
                          Pending · AI Suggestion
                        </>
                      )}
                    </span>
                    <span className="text-[11px] font-medium text-slate-500">
                      Resolves:{" "}
                      <strong className="text-slate-700">{q.related_to}</strong>
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {!isAnsweringThis && (
                      <button
                        type="button"
                        onClick={() => openAnswerForm(q)}
                        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                          isAnswered
                            ? "border-emerald-200 bg-white text-emerald-700 hover:bg-emerald-50"
                            : "border-[#7C3AED]/30 bg-violet-50 text-[#7C3AED] hover:bg-violet-100"
                        }`}
                      >
                        <MessageSquarePlus className="h-3 w-3" />
                        {isAnswered ? "Edit Answer" : "Record Client Answer"}
                      </button>
                    )}

                    {!isEditingThis && (
                      <button
                        type="button"
                        onClick={() => startEditQuestion(q)}
                        title="Edit question text"
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
                      >
                        <Edit3 className="h-3 w-3" />
                        Edit Q
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() => {
                        setConfirmDeleteQuestionId(q.id);
                        setConfirmDeleteId(null);
                      }}
                      title="Delete question"
                      aria-label={`Delete question ${index + 1}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-500 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
                    >
                      <Trash2 className="h-3 w-3" />
                      Delete Q
                    </button>

                    <button
                      type="button"
                      onClick={() => handleCopySingle(q)}
                      title="Copy question"
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                    >
                      {copiedId === q.id ? (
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
                </div>

                {/* Inline Confirm Delete Question */}
                {confirmDeleteQuestionId === q.id && (
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                    <span className="font-semibold">
                      Remove this clarification question{isAnswered ? " and its recorded answer" : ""}?
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleConfirmDeleteQuestion(q)}
                        className="rounded-md bg-rose-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-rose-700"
                      >
                        Confirm Remove
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteQuestionId(null)}
                        className="rounded-md bg-white border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {/* Question Text / Edit Question Form */}
                {isEditingThis ? (
                  <div className="space-y-2 mt-2">
                    <div className="flex flex-col sm:flex-row gap-2">
                      <label htmlFor={`edit-q-${q.id}`} className="sr-only">
                        Edit clarification question
                      </label>
                      <input
                        id={`edit-q-${q.id}`}
                        type="text"
                        value={editingText}
                        onChange={(e) => {
                          setEditingText(e.target.value);
                          if (editError) setEditError("");
                        }}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveEditQuestion(q.id);
                          if (e.key === "Escape") {
                            setEditingId(null);
                            setEditError("");
                          }
                        }}
                        className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-[#10172A] focus:border-[#7C3AED] focus:outline-none"
                        autoFocus
                      />
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => saveEditQuestion(q.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                        >
                          <Save className="h-3.5 w-3.5" />
                          Save
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(null);
                            setEditError("");
                          }}
                          className="inline-flex items-center gap-1 rounded-lg bg-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-300"
                        >
                          <X className="h-3.5 w-3.5" />
                          Cancel
                        </button>
                      </div>
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <input
                        type="text"
                        aria-label="Edit related topic"
                        value={editingRelatedTo}
                        onChange={(e) => setEditingRelatedTo(e.target.value)}
                        placeholder="Related requirement"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-[#10172A] focus:border-[#7C3AED] focus:outline-none"
                      />
                      <select
                        aria-label="Edit question priority"
                        value={editingPriority}
                        onChange={(e) => setEditingPriority(e.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-[#10172A] focus:border-[#7C3AED] focus:outline-none"
                      >
                        <option value="High">High Priority</option>
                        <option value="Medium">Medium Priority</option>
                        <option value="Low">Low Priority</option>
                      </select>
                    </div>
                    {editError && (
                      <div role="alert" className="flex items-center gap-1.5 text-xs font-medium text-rose-600">
                        <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                        <span>{editError}</span>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-sm font-semibold text-[#10172A] leading-snug">
                    {q.question}
                  </p>
                )}

                {q.reason && (
                  <p className="mt-1.5 text-xs text-slate-500">
                    AI Prompt Rationale: {q.reason}
                  </p>
                )}

                {/* Recorded Confirmed Client Answer Display */}
                {isAnswered && !isAnsweringThis && (
                  <div className="mt-3 rounded-xl border border-emerald-200 bg-white p-3.5 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-emerald-700">
                        <ShieldCheck className="h-3.5 w-3.5" />
                        Confirmed Client Answer
                      </span>
                      <div className="flex items-center gap-2">
                        {q.answeredAt && (
                          <span className="text-[11px] text-slate-400 font-mono">
                            Recorded {formatDateTime(q.answeredAt)}
                          </span>
                        )}
                        {!isConfirmingDelete && (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(q.id)}
                            title="Delete recorded client answer"
                            className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                          >
                            <Trash2 className="h-3 w-3" />
                            Delete
                          </button>
                        )}
                      </div>
                    </div>

                    <p className="text-sm text-[#10172A] leading-relaxed">
                      {q.answer}
                    </p>

                    {isConfirmingDelete && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                        <span className="font-semibold">
                          Delete this client answer and mark &ldquo;{q.related_to}&rdquo; back as Pending?
                        </span>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleConfirmDeleteAnswer(q)}
                            className="rounded-md bg-rose-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-rose-700"
                          >
                            Confirm Delete
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="rounded-md bg-white border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Record / Edit Client Answer Form */}
                {isAnsweringThis && (
                  <div className="mt-3 rounded-xl border border-[#7C3AED]/30 bg-white p-3.5 space-y-2.5">
                    <label
                      htmlFor={`answer-input-${q.id}`}
                      className="block text-xs font-bold text-[#10172A]"
                    >
                      Client&apos;s Answer for &ldquo;{q.related_to}&rdquo;
                    </label>
                    <textarea
                      id={`answer-input-${q.id}`}
                      rows={2}
                      value={answerDraft}
                      onChange={(e) => {
                        setAnswerDraft(e.target.value);
                        if (answerError) setAnswerError("");
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Escape") {
                          setAnsweringId(null);
                          setAnswerError("");
                        }
                      }}
                      placeholder="Enter the exact answer or confirmation provided by the client..."
                      className="w-full rounded-lg border border-slate-300 bg-[#F8FAFC] p-2.5 text-sm text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
                      autoFocus
                    />
                    {answerError && (
                      <div
                        role="alert"
                        className="flex items-center gap-1.5 text-xs font-medium text-rose-600"
                      >
                        <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                        <span>{answerError}</span>
                      </div>
                    )}
                    <div className="flex flex-wrap items-center justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setAnsweringId(null);
                          setAnswerError("");
                        }}
                        className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSaveAnswer(q)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                      >
                        <Save className="h-3.5 w-3.5" />
                        Save Client Answer
                      </button>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
