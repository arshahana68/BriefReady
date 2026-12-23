import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Copy,
  HelpCircle,
  Loader2,
  PlusCircle,
  Send,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from "lucide-react";
import Logo from "./Logo";
import {
  fetchConnectedProject,
  submitClientProject,
  submitConnectedAnswers,
} from "../api/analyzeClient";
import DocumentUploadTray, {
  UploadDocumentTrigger,
  useDocumentUploader,
} from "./shared/DocumentUploadTray";

const EXAMPLE_CLIENT_REQUEST =
  "Build a modern e-commerce website with payment functionality. Complete it ASAP.";

export default function ClientPortal({
  initialProjectCode = "",
  onOpenCreatorWorkspace,
  onBackHome,
  onCopyText,
  onShowToast,
}) {
  const [lookupCode, setLookupCode] = useState(initialProjectCode);
  const [clientName, setClientName] = useState("");
  const [projectTitle, setProjectTitle] = useState("");
  const [requestText, setRequestText] = useState("");
  const [uploadedDocs, setUploadedDocs] = useState([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isLoadingProject, setIsLoadingProject] = useState(false);
  const [isSavingAnswers, setIsSavingAnswers] = useState(false);
  const [error, setError] = useState("");
  const [activeProject, setActiveProject] = useState(null);
  const [answerDrafts, setAnswerDrafts] = useState({});
  const [copiedLink, setCopiedLink] = useState(false);

  const uploader = useDocumentUploader({
    documents: uploadedDocs,
    onDocumentsChange: (nextDocs) => {
      setUploadedDocs(nextDocs);
      if (error) setError("");
    },
    disabled: isSubmitting,
  });

  const hydrateDraftsFromProject = (project) => {
    const questions = project?.analysis?.clarification_questions || [];
    const savedAnswers = project?.answers || {};
    const nextDrafts = {};
    for (const q of questions) {
      nextDrafts[q.id] = savedAnswers[q.id]?.answer || "";
    }
    setAnswerDrafts(nextDrafts);
  };

  const loadProjectByCode = async (codeToLoad, updateHash = true) => {
    const clean = String(codeToLoad || "").trim().toUpperCase();
    if (!clean) {
      setError("Please enter a valid Project Code (e.g., BR-XXXXXX).");
      return;
    }
    setError("");
    setIsLoadingProject(true);
    try {
      const project = await fetchConnectedProject(clean);
      setActiveProject(project);
      setLookupCode(project.project_code);
      hydrateDraftsFromProject(project);
      if (updateHash && typeof window !== "undefined") {
        const target = `#/client/${project.project_code}`;
        if (window.location.hash !== target) {
          window.location.hash = target;
        }
      }
    } catch (err) {
      setError(err?.message || `Could not find project '${clean}'.`);
    } finally {
      setIsLoadingProject(false);
    }
  };

  useEffect(() => {
    if (initialProjectCode) {
      loadProjectByCode(initialProjectCode, false);
    } else {
      setActiveProject(null);
      setLookupCode("");
    }
  }, [initialProjectCode]);

  const handleSubmitNewRequest = async (e) => {
    e.preventDefault();
    const cleaned = requestText.trim();
    if (cleaned.length < 5 && uploadedDocs.length === 0) {
      setError(
        "Please describe your project request (at least 5 characters) or upload a PDF, DOCX, or TXT document."
      );
      return;
    }
    setError("");
    setIsSubmitting(true);
    try {
      const project = await submitClientProject({
        client_name: clientName,
        project_title: projectTitle,
        project_request: cleaned,
        documents: uploadedDocs,
      });
      setActiveProject(project);
      setLookupCode(project.project_code);
      hydrateDraftsFromProject(project);
      if (typeof window !== "undefined") {
        window.location.hash = `#/client/${project.project_code}`;
      }
      onShowToast(
        `Project submitted (${project.project_code}) — Clarification questions ready`
      );
    } catch (err) {
      setError(
        err?.message ||
          "Could not submit your project right now. Please try again."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitAnswers = async (e) => {
    e.preventDefault();
    if (!activeProject) return;
    const questions = activeProject.analysis?.clarification_questions || [];
    const payload = questions.map((q) => ({
      question_id: q.id,
      answer: (answerDrafts[q.id] || "").trim(),
    }));
    if (!payload.some((item) => item.answer.length > 0)) {
      setError("Please enter at least one answer before submitting.");
      return;
    }

    setError("");
    setIsSavingAnswers(true);
    try {
      const updated = await submitConnectedAnswers(
        activeProject.project_code,
        payload,
        "Client"
      );
      setActiveProject(updated);
      hydrateDraftsFromProject(updated);
      onShowToast("Your clarification answers were sent to the Creator");
    } catch (err) {
      setError(err?.message || "Could not save your clarification answers.");
    } finally {
      setIsSavingAnswers(false);
    }
  };

  const handleCopyShareLink = async () => {
    if (!activeProject || typeof window === "undefined") return;
    const url = `${window.location.origin}/#/client/${activeProject.project_code}`;
    const ok = await onCopyText(
      url,
      `Copied Client Link for ${activeProject.project_code}`
    );
    if (ok) {
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 1800);
    }
  };

  const questions = activeProject?.analysis?.clarification_questions || [];
  const savedAnswers = activeProject?.answers || {};
  const answeredCount = questions.filter(
    (q) => savedAnswers[q.id]?.answer?.trim().length > 0
  ).length;
  const progressPct = questions.length
    ? Math.round((answeredCount / questions.length) * 100)
    : 0;

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#10172A]">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={onBackHome}
              className="focus:outline-none shrink-0"
            >
              <Logo />
            </button>
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[11px] font-bold text-[#3B82F6]">
              <UserCheck className="h-3.5 w-3.5" />
              Client Portal
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onBackHome}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Home</span>
            </button>
            <button
              type="button"
              onClick={() =>
                onOpenCreatorWorkspace(
                  activeProject ? activeProject.project_code : ""
                )
              }
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#10172A] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#172554] transition-colors"
            >
              <span>
                {activeProject ? "Open in Creator Workspace" : "Creator Workspace"}
              </span>
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8 space-y-6">
        {/* Track Existing Project Bar */}
        <section className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5 shadow-sm">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              loadProjectByCode(lookupCode, true);
            }}
            className="flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          >
            <div>
              <h2 className="text-sm font-extrabold text-[#10172A]">
                Already have a BriefReady Project Code?
              </h2>
              <p className="text-xs text-slate-500">
                Enter your code (e.g. BR-XXXXXX) to view your submitted brief and
                answer Creator clarification questions.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <label htmlFor="client-lookup-code" className="sr-only">
                Project Code
              </label>
              <input
                id="client-lookup-code"
                type="text"
                value={lookupCode}
                onChange={(e) => setLookupCode(e.target.value.toUpperCase())}
                placeholder="BR-XXXXXX"
                className="w-36 sm:w-40 rounded-xl border border-slate-300 bg-[#F8FAFC] px-3 py-2 font-mono text-xs sm:text-sm font-semibold uppercase text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
              />
              <button
                type="submit"
                disabled={isLoadingProject}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2 text-xs sm:text-sm font-semibold text-white hover:brightness-110 disabled:opacity-60"
              >
                {isLoadingProject ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  "Load Project"
                )}
              </button>
            </div>
          </form>
        </section>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs sm:text-sm text-rose-700"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {!activeProject ? (
          /* Client Project Submission Form */
          <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-7 shadow-sm space-y-5">
            <div className="space-y-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-violet-50 border border-violet-200 px-3 py-1 text-xs font-bold text-[#7C3AED]">
                <Sparkles className="h-3.5 w-3.5" />
                Step 1 · Submit Your Project Idea
              </span>
              <h1 className="text-xl sm:text-2xl font-extrabold text-[#10172A]">
                Share your project request with your Creator
              </h1>
              <p className="text-xs sm:text-sm text-slate-600">
                BriefReady immediately identifies what is clear, highlights open
                questions, and connects your answers directly to the Creator
                workspace—without guessing prices or timelines.
              </p>
            </div>

            <form onSubmit={handleSubmitNewRequest} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="client-name-input"
                    className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
                  >
                    Your Name / Company (Optional)
                  </label>
                  <input
                    id="client-name-input"
                    type="text"
                    value={clientName}
                    onChange={(e) => setClientName(e.target.value)}
                    disabled={isSubmitting}
                    placeholder="e.g., Nova Bakery"
                    className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] px-3.5 py-2.5 text-sm text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
                  />
                </div>
                <div>
                  <label
                    htmlFor="client-title-input"
                    className="block text-xs font-bold uppercase tracking-wider text-slate-600 mb-1.5"
                  >
                    Project Name (Optional)
                  </label>
                  <input
                    id="client-title-input"
                    type="text"
                    value={projectTitle}
                    onChange={(e) => setProjectTitle(e.target.value)}
                    disabled={isSubmitting}
                    placeholder="e.g., Online Storefront Revamp"
                    className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] px-3.5 py-2.5 text-sm text-[#10172A] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                  <label
                    htmlFor="client-request-input"
                    className="text-xs font-bold uppercase tracking-wider text-slate-600"
                  >
                    Describe What You Want Built
                  </label>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setRequestText(EXAMPLE_CLIENT_REQUEST);
                        setError("");
                      }}
                      className="rounded-lg border border-slate-200 bg-[#F8FAFC] px-2.5 py-1 text-xs font-semibold text-[#7C3AED] hover:bg-violet-50"
                    >
                      Load Example Request
                    </button>
                    {(requestText || uploadedDocs.length > 0) && (
                      <button
                        type="button"
                        onClick={() => {
                          setRequestText("");
                          setUploadedDocs([]);
                          uploader.setUploadError("");
                        }}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </div>
                <div
                  {...uploader.dragHandlers}
                  className={`rounded-2xl border p-3 transition-all ${
                    uploader.isDragging
                      ? "border-[#7C3AED] bg-violet-50/70 ring-4 ring-[#7C3AED]/15"
                      : "border-slate-300 bg-[#F8FAFC]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2 border-b border-slate-200/80">
                    <span className="text-[11px] font-semibold text-slate-600">
                      {uploader.isDragging
                        ? "Drop PDF, DOCX, or TXT files here..."
                        : "Type details below or attach a scope PDF, DOCX, or TXT document"}
                    </span>
                    <UploadDocumentTrigger
                      disabled={isSubmitting}
                      isUploading={uploader.isUploading}
                      fileInputRef={uploader.fileInputRef}
                      onFilesSelected={uploader.processFiles}
                      compact
                    />
                  </div>
                  <textarea
                    id="client-request-input"
                    rows={5}
                    value={requestText}
                    onChange={(e) => {
                      setRequestText(e.target.value);
                      if (error) setError("");
                    }}
                    disabled={isSubmitting}
                    placeholder="Describe your product idea, key features, deadline, or target audience (or upload a document above)..."
                    className="w-full rounded-xl border border-slate-200 bg-white p-3.5 text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10"
                  />
                  <DocumentUploadTray
                    documents={uploadedDocs}
                    onRemoveDocument={uploader.handleRemoveDocument}
                    uploadError={uploader.uploadError}
                    isUploading={uploader.isUploading}
                    disabled={isSubmitting}
                  />
                </div>
                <div className="mt-1.5 flex items-center justify-between text-xs text-slate-500">
                  <span>
                    {requestText.length} characters
                    {uploadedDocs.length > 0
                      ? ` · ${uploadedDocs.length} uploaded doc${uploadedDocs.length > 1 ? "s" : ""}`
                      : ""}
                  </span>
                  <span>Unconfirmed details stay marked &ldquo;To be confirmed.&rdquo;</span>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-3 pt-1">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-6 py-3 text-sm font-semibold text-white shadow-md hover:brightness-110 transition-all disabled:opacity-60"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Submitting &amp; Analysing...
                    </>
                  ) : (
                    <>
                      <Send className="h-4 w-4" />
                      Submit Request &amp; Get Questions
                    </>
                  )}
                </button>
              </div>
            </form>
          </section>
        ) : (
          /* Connected Client Clarification View */
          <div className="space-y-6 animate-fadeInUp">
            {/* Project Status Banner */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-4">
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-lg bg-[#10172A] px-2.5 py-1 font-mono text-xs font-bold text-white">
                      {activeProject.project_code}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-3 py-0.5 text-xs font-bold text-[#3B82F6]">
                      <Clock className="h-3.5 w-3.5" />
                      {activeProject.status}
                    </span>
                    <span className="text-xs text-slate-500">
                      {answeredCount} of {questions.length} clarified
                    </span>
                    {activeProject.analysis?.clarity_score && (
                      <span className="rounded-full border border-violet-200 bg-violet-50 px-2.5 py-0.5 text-xs font-bold text-[#7C3AED]">
                        Clarity: {activeProject.analysis.clarity_score.overall_score}/100
                      </span>
                    )}
                  </div>
                  <h1 className="text-xl font-extrabold text-[#10172A]">
                    {activeProject.project_title}
                  </h1>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleCopyShareLink}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3.5 py-2 text-xs font-semibold text-[#10172A] hover:bg-slate-100"
                  >
                    {copiedLink ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                        Copied Link
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" />
                        Copy Client Link
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setActiveProject(null);
                      setLookupCode("");
                      setRequestText("");
                      setUploadedDocs([]);
                      uploader.setUploadError("");
                      setClientName("");
                      setProjectTitle("");
                      if (typeof window !== "undefined") {
                        window.location.hash = "#/client";
                      }
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                  >
                    <PlusCircle className="h-3.5 w-3.5" />
                    New Submission
                  </button>
                </div>
              </div>

              {/* Original Message + Uploaded Docs + Understood Scope */}
              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 space-y-2.5">
                  <div className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    {activeProject.uploaded_documents?.length > 0
                      ? "Your Typed Notes & Attached Documents"
                      : "Your Original Request"}
                  </div>
                  {activeProject.uploaded_documents?.length > 0 ? (
                    <>
                      <p className="text-xs sm:text-sm text-[#10172A] leading-relaxed whitespace-pre-wrap">
                        {activeProject.manual_request ||
                          activeProject.analysis?.manual_request ||
                          "No additional text typed — submitted via uploaded document(s)."}
                      </p>
                      <DocumentUploadTray
                        documents={activeProject.uploaded_documents}
                        readOnly
                      />
                    </>
                  ) : (
                    <p className="text-xs sm:text-sm text-[#10172A] leading-relaxed whitespace-pre-wrap">
                      {activeProject.original_request}
                    </p>
                  )}
                </div>

                <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 space-y-2">
                  <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-emerald-800">
                    <ClipboardCheck className="h-3.5 w-3.5" />
                    <span>Confirmed Scope Captured</span>
                  </div>
                  <ul className="space-y-1 text-xs sm:text-sm text-slate-700">
                    {(activeProject.analysis?.confirmed || []).length > 0 ? (
                      activeProject.analysis.confirmed.map((c) => (
                        <li key={c.id} className="flex items-start gap-1.5">
                          <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                          <span>
                            {c.name}
                            {c.source_type === "clarification" && (
                              <span className="ml-1.5 inline-block rounded bg-teal-100 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800">
                                Clarified via Q&amp;A
                              </span>
                            )}
                            {c.source_type === "document" && c.source_document && (
                              <span className="ml-1.5 inline-block rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-[#7C3AED]">
                                Doc: {c.source_document}
                              </span>
                            )}
                          </span>
                        </li>
                      ))
                    ) : (
                      <li className="text-slate-500">
                        Details are awaiting clarification below.
                      </li>
                    )}
                  </ul>
                </div>
              </div>

              {/* Clarification Progress Bar */}
              <div>
                <div className="flex items-center justify-between text-xs font-semibold text-slate-600 mb-1.5">
                  <span>Clarification Progress</span>
                  <span>{progressPct}% complete</span>
                </div>
                <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-[#7C3AED] to-[#10B981] transition-all duration-300"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>
            </section>

            {/* Client Clarification Q&A Form */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-5">
              <div className="flex items-start gap-3 border-b border-slate-100 pb-4">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-50 border border-amber-200 text-amber-600">
                  <HelpCircle className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-lg font-extrabold text-[#10172A]">
                    Clarification Questions From Your Creator
                  </h2>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Answer the open questions below so the Creator can lock in an
                    accurate brief and estimate. Your replies sync directly to
                    the Creator Workspace.
                  </p>
                </div>
              </div>

              <form onSubmit={handleSubmitAnswers} className="space-y-4">
                {questions.map((q, idx) => {
                  const existing = savedAnswers[q.id];
                  const isAnswered = Boolean(existing?.answer?.trim());
                  return (
                    <div
                      key={q.id}
                      className={`rounded-xl border p-4 space-y-2.5 transition-colors ${
                        isAnswered
                          ? "border-emerald-200 bg-emerald-50/30"
                          : "border-slate-200 bg-[#F8FAFC]"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-bold text-slate-500">
                            Q{idx + 1}
                          </span>
                          <span
                            className={`rounded-md border px-2 py-0.5 text-[11px] font-bold ${
                              q.priority === "High"
                                ? "bg-rose-50 text-rose-700 border-rose-200"
                                : q.priority === "Medium"
                                ? "bg-amber-50 text-amber-800 border-amber-200"
                                : "bg-blue-50 text-blue-700 border-blue-200"
                            }`}
                          >
                            {q.priority} Priority
                          </span>
                          <span className="rounded-md bg-white border border-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                            Topic: {q.related_to}
                          </span>
                        </div>
                        {isAnswered && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-bold text-emerald-800">
                            <ShieldCheck className="h-3 w-3" />
                            Saved ({existing.answered_by})
                          </span>
                        )}
                      </div>

                      <label
                        htmlFor={`client-qa-${q.id}`}
                        className="block text-sm font-bold text-[#10172A]"
                      >
                        {q.question}
                      </label>
                      <p className="text-xs text-slate-500">{q.reason}</p>

                      <textarea
                        id={`client-qa-${q.id}`}
                        rows={2}
                        value={answerDrafts[q.id] || ""}
                        onChange={(e) =>
                          setAnswerDrafts((prev) => ({
                            ...prev,
                            [q.id]: e.target.value,
                          }))
                        }
                        placeholder="Type your answer here (leave blank if still unsure)..."
                        className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10"
                      />
                    </div>
                  );
                })}

                <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                  <span className="text-xs text-slate-500">
                    Need changes later? You can revisit{" "}
                    <strong className="font-mono text-[#10172A]">
                      {activeProject.project_code}
                    </strong>{" "}
                    anytime to update answers.
                  </span>
                  <button
                    type="submit"
                    disabled={isSavingAnswers}
                    className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-6 py-3 text-sm font-semibold text-white shadow-md hover:brightness-110 transition-all disabled:opacity-60"
                  >
                    {isSavingAnswers ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Sending Answers...
                      </>
                    ) : (
                      <>
                        <Send className="h-4 w-4" />
                        Submit Clarification Answers
                      </>
                    )}
                  </button>
                </div>
              </form>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
