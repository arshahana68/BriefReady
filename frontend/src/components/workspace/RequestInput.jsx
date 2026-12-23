import React, { useState } from "react";
import {
  AlertCircle,
  Eraser,
  FileInput,
  Loader2,
  Sparkles,
  Wand2,
} from "lucide-react";
import { SAMPLE_REQUESTS } from "../../data/samples";
import DocumentUploadTray, {
  UploadDocumentTrigger,
  useDocumentUploader,
} from "../shared/DocumentUploadTray";

const LOADING_STEPS = [
  "Parsing client message & preserving original wording...",
  "Extracting confirmed deliverables with verbatim evidence...",
  "Detecting vague expectations & missing project scope...",
  "Generating structured brief, checklist & client questions...",
];

export default function RequestInput({
  value,
  documents = [],
  onChange,
  onDocumentsChange,
  onAnalyze,
  isLoading,
  error,
}) {
  const [validationError, setValidationError] = useState("");
  const [sampleIndex, setSampleIndex] = useState(0);
  const [loadingStepIdx, setLoadingStepIdx] = useState(0);

  const safeOnDocsChange = onDocumentsChange || (() => {});
  const uploader = useDocumentUploader({
    documents,
    onDocumentsChange: (nextDocs) => {
      safeOnDocsChange(nextDocs);
      setValidationError("");
    },
    disabled: isLoading,
  });

  React.useEffect(() => {
    if (!isLoading) {
      setLoadingStepIdx(0);
      return;
    }
    const timer = setInterval(() => {
      setLoadingStepIdx((prev) => (prev + 1) % LOADING_STEPS.length);
    }, 1100);
    return () => clearInterval(timer);
  }, [isLoading]);

  const handleInsertExample = () => {
    const sample = SAMPLE_REQUESTS[sampleIndex % SAMPLE_REQUESTS.length];
    onChange(sample.text);
    setSampleIndex((prev) => (prev + 1) % SAMPLE_REQUESTS.length);
    setValidationError("");
  };

  const handleSelectSample = (text) => {
    onChange(text);
    setValidationError("");
  };

  const handleClear = () => {
    onChange("");
    safeOnDocsChange([]);
    uploader.setUploadError("");
    setValidationError("");
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    const trimmed = value.trim();
    const hasDocs = Array.isArray(documents) && documents.length > 0;
    if (!trimmed && !hasDocs) {
      setValidationError(
        "Please enter a client project request or upload a PDF, DOCX, or TXT document before analysing."
      );
      return;
    }
    if (trimmed && trimmed.length < 5 && !hasDocs) {
      setValidationError("Please enter at least 5 characters so BriefReady can analyse the request.");
      return;
    }
    setValidationError("");
    onAnalyze(trimmed, documents);
  };

  const charCount = value.length;
  const wordCount = value.trim() ? value.trim().split(/\s+/).length : 0;

  return (
    <div className="rounded-2xl border border-slate-200/90 bg-white p-6 sm:p-8 shadow-glass">
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 mb-6">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-2 rounded-full bg-violet-50 px-3 py-1 text-xs font-semibold text-[#7C3AED] border border-violet-200">
            <FileInput className="h-3.5 w-3.5" />
            <span>Client Request Intake</span>
          </div>
          <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-[#10172A]">
            Let&apos;s understand your project.
          </h2>
          <p className="text-sm sm:text-base text-slate-600 max-w-2xl">
            Paste your client&apos;s original project request. Our AI will
            identify what is clear, what needs clarification and what is
            missing.
          </p>
        </div>

        <button
          type="button"
          onClick={handleInsertExample}
          disabled={isLoading}
          className="inline-flex shrink-0 items-center gap-2 rounded-xl border border-[#7C3AED]/30 bg-violet-50/70 px-4 py-2.5 text-xs font-semibold text-[#7C3AED] hover:bg-violet-100/80 transition-colors disabled:opacity-50"
        >
          <Wand2 className="h-4 w-4" />
          Example Request
        </button>
      </div>

      {/* Quick sample pills */}
      <div className="flex flex-wrap items-center gap-2 mb-4">
        <span className="text-xs font-medium text-slate-500 mr-1">
          Quick presets:
        </span>
        {SAMPLE_REQUESTS.map((sample) => (
          <button
            key={sample.id}
            type="button"
            disabled={isLoading}
            onClick={() => handleSelectSample(sample.text)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-all border ${
              value.trim() === sample.text
                ? "border-[#7C3AED] bg-[#7C3AED]/10 text-[#7C3AED]"
                : "border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
            }`}
          >
            {sample.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div
          {...uploader.dragHandlers}
          className={`relative rounded-2xl border p-3 sm:p-4 transition-all ${
            uploader.isDragging
              ? "border-[#7C3AED] bg-violet-50/70 ring-4 ring-[#7C3AED]/15"
              : "border-slate-300 bg-[#F8FAFC]"
          }`}
        >
          {/* Typing area toolbar with Upload Document */}
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 mb-2 border-b border-slate-200/80">
            <span className="text-[11px] font-semibold text-slate-600">
              {uploader.isDragging
                ? "Drop PDF, DOCX, or TXT files here..."
                : "Type requirements below or drag & drop PDF, DOCX, TXT files"}
            </span>
            <UploadDocumentTrigger
              disabled={isLoading}
              isUploading={uploader.isUploading}
              fileInputRef={uploader.fileInputRef}
              onFilesSelected={uploader.processFiles}
            />
          </div>

          <textarea
            value={value}
            onChange={(e) => {
              onChange(e.target.value);
              if (validationError) setValidationError("");
            }}
            disabled={isLoading}
            rows={6}
            maxLength={15000}
            placeholder='Example: "Build a modern e-commerce website with payment functionality. Complete it ASAP." (or upload a scope PDF/DOCX/TXT above)'
            aria-label="Client project request"
            className="w-full rounded-xl border border-slate-200 bg-white p-3.5 text-sm sm:text-base text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:outline-none focus:ring-4 focus:ring-[#7C3AED]/10 transition-all resize-y min-h-[140px] disabled:opacity-60"
          />

          <DocumentUploadTray
            documents={documents}
            onRemoveDocument={uploader.handleRemoveDocument}
            uploadError={uploader.uploadError}
            isUploading={uploader.isUploading}
            disabled={isLoading}
          />

          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <span>
              Core rule: Manual &amp; document text are kept distinct; unresolved gaps are never guessed.
            </span>
            <span className="font-mono font-medium text-slate-600">
              {charCount.toLocaleString()} / 15,000 typed chars · {wordCount} words
              {documents.length > 0 ? ` · ${documents.length} doc${documents.length > 1 ? "s" : ""}` : ""}
            </span>
          </div>
        </div>

        {(validationError || error) && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-600" />
            <span>{validationError || error}</span>
          </div>
        )}

        {isLoading && (
          <div className="rounded-xl border border-violet-200 bg-gradient-to-r from-violet-50 via-blue-50 to-indigo-50 p-4 animate-fadeInUp">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-[#7C3AED] to-[#3B82F6] text-white shadow-sm">
                <Loader2 className="h-5 w-5 animate-spin" />
              </div>
              <div className="flex-1 min-w-0">
                <div className="text-sm font-bold text-[#10172A]">
                  Analysing client requirements...
                </div>
                <div className="text-xs text-slate-600 truncate">
                  {LOADING_STEPS[loadingStepIdx]}
                </div>
              </div>
            </div>
            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-white/80">
              <div
                className="h-full rounded-full bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] transition-all duration-500"
                style={{ width: `${((loadingStepIdx + 1) / LOADING_STEPS.length) * 100}%` }}
              />
            </div>
          </div>
        )}

        <div className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-1">
          <button
            type="button"
            onClick={handleClear}
            disabled={isLoading || (!value && documents.length === 0)}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-semibold text-slate-600 hover:bg-slate-50 hover:text-slate-900 transition-colors disabled:opacity-40"
          >
            <Eraser className="h-4 w-4" />
            Clear
          </button>

          <button
            type="submit"
            disabled={isLoading}
            className="inline-flex items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-7 py-3.5 text-sm sm:text-base font-semibold text-white shadow-md shadow-[#7C3AED]/25 transition-all hover:brightness-110 hover:shadow-lg disabled:opacity-60 disabled:cursor-not-allowed"
          >
            {isLoading ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Analysing...
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" />
                Analyse Requirements
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  );
}
