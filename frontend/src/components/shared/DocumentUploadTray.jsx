import React, { useRef, useState } from "react";
import {
  AlertCircle,
  ChevronDown,
  ChevronUp,
  FileText,
  Loader2,
  Paperclip,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { extractDocuments } from "../../api/analyzeClient";

const MAX_FILES = 5;
const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024;
const ALLOWED_EXT_RE = /\.(pdf|docx|txt)$/i;

export function formatFileSize(bytes) {
  const num = Number(bytes) || 0;
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  return `${(num / (1024 * 1024)).toFixed(2)} MB`;
}

export function UploadDocumentTrigger({
  disabled = false,
  isUploading = false,
  fileInputRef,
  onFilesSelected,
  compact = false,
}) {
  return (
    <>
      <input
        ref={fileInputRef}
        type="file"
        multiple
        accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
        className="hidden"
        aria-label="Upload PDF, DOCX, or TXT requirement documents"
        onChange={(e) => {
          const picked = e.target.files;
          if (picked && picked.length > 0 && onFilesSelected) {
            onFilesSelected(picked);
          }
          e.target.value = "";
        }}
      />
      <button
        type="button"
        disabled={disabled || isUploading}
        onClick={() => fileInputRef.current?.click()}
        className={`inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white font-semibold text-[#10172A] hover:border-[#7C3AED]/40 hover:bg-violet-50/70 hover:text-[#7C3AED] transition-colors disabled:opacity-50 ${
          compact ? "px-2.5 py-1 text-xs" : "px-3 py-1.5 text-xs"
        }`}
      >
        {isUploading ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin text-[#7C3AED]" />
            <span>Extracting...</span>
          </>
        ) : (
          <>
            <UploadCloud className="h-3.5 w-3.5 text-[#7C3AED]" />
            <span>Upload Document</span>
          </>
        )}
      </button>
    </>
  );
}

export function useDocumentUploader({ documents = [], onDocumentsChange, disabled = false }) {
  const fileInputRef = useRef(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadError, setUploadError] = useState("");

  const processFiles = async (fileList) => {
    if (disabled || isUploading) return;
    const incoming = Array.from(fileList || []);
    if (incoming.length === 0) return;

    setUploadError("");

    if (documents.length + incoming.length > MAX_FILES) {
      setUploadError(
        `Maximum ${MAX_FILES} uploaded documents per analysis. Remove a file before adding more.`
      );
      return;
    }

    const validFiles = [];
    const errors = [];
    for (const file of incoming) {
      if (!ALLOWED_EXT_RE.test(file.name)) {
        errors.push(`Unsupported file type '${file.name}'. Allowed: PDF, DOCX, TXT.`);
        continue;
      }
      if (file.size === 0) {
        errors.push(`'${file.name}' is empty (0 bytes).`);
        continue;
      }
      if (file.size > MAX_FILE_SIZE_BYTES) {
        errors.push(`'${file.name}' exceeds the 5 MB limit.`);
        continue;
      }
      validFiles.push(file);
    }

    if (validFiles.length === 0) {
      setUploadError(errors.join(" "));
      return;
    }

    setIsUploading(true);
    try {
      const nextDocs = [...documents];
      const extractedErrors = [...errors];

      // Extract each file cleanly so one corrupt file doesn't discard valid files
      for (const file of validFiles) {
        try {
          const resp = await extractDocuments([file]);
          const returned = Array.isArray(resp?.documents) ? resp.documents : [];
          for (const doc of returned) {
            const existsIdx = nextDocs.findIndex(
              (d) => d.filename === doc.filename && d.size_bytes === doc.size_bytes
            );
            if (existsIdx >= 0) {
              nextDocs[existsIdx] = doc;
            } else {
              nextDocs.push(doc);
            }
          }
        } catch (err) {
          extractedErrors.push(err?.message || `Failed to read '${file.name}'.`);
        }
      }

      onDocumentsChange(nextDocs);
      if (extractedErrors.length > 0) {
        setUploadError(extractedErrors.join(" "));
      }
    } finally {
      setIsUploading(false);
    }
  };

  const handleRemoveDocument = (docId) => {
    setUploadError("");
    onDocumentsChange(documents.filter((d) => d.id !== docId));
  };

  const dragHandlers = {
    onDragEnter: (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!disabled) setIsDragging(true);
    },
    onDragOver: (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!disabled) setIsDragging(true);
    },
    onDragLeave: (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.currentTarget.contains(e.relatedTarget)) return;
      setIsDragging(false);
    },
    onDrop: (e) => {
      e.preventDefault();
      e.stopPropagation();
      setIsDragging(false);
      if (disabled) return;
      if (e.dataTransfer?.files?.length) {
        processFiles(e.dataTransfer.files);
      }
    },
  };

  return {
    fileInputRef,
    isUploading,
    isDragging,
    uploadError,
    setUploadError,
    processFiles,
    handleRemoveDocument,
    dragHandlers,
  };
}

export default function DocumentUploadTray({
  documents = [],
  onRemoveDocument,
  uploadError = "",
  isUploading = false,
  disabled = false,
  readOnly = false,
}) {
  const [expandedId, setExpandedId] = useState(null);

  if (!uploadError && !isUploading && documents.length === 0) {
    return null;
  }

  return (
    <div className="space-y-2.5 pt-2">
      {uploadError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{uploadError}</span>
        </div>
      )}

      {isUploading && (
        <div className="flex items-center gap-2 rounded-xl border border-violet-200 bg-violet-50/70 px-3.5 py-2 text-xs font-medium text-[#7C3AED]">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          <span>Extracting text securely from uploaded document...</span>
        </div>
      )}

      {documents.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <Paperclip className="h-3.5 w-3.5 text-[#7C3AED]" />
              Attached Requirement Documents ({documents.length})
            </span>
            <span className="font-normal normal-case text-slate-500">
              Combined with manually typed text during analysis
            </span>
          </div>

          <div className="space-y-2">
            {documents.map((doc) => {
              const isExpanded = expandedId === doc.id;
              return (
                <div
                  key={doc.id}
                  className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-2.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-violet-100 text-[#7C3AED] font-bold text-[10px] uppercase">
                        {doc.file_type}
                      </span>
                      <div className="min-w-0">
                        <div className="font-bold text-[#10172A] truncate">
                          {doc.filename}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {formatFileSize(doc.size_bytes)}
                          {doc.page_count ? ` · ${doc.page_count} page${doc.page_count > 1 ? "s" : ""}` : ""}
                          {` · ${(doc.char_count || doc.extracted_text?.length || 0).toLocaleString()} extracted chars`}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedId(isExpanded ? null : doc.id)
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        <FileText className="h-3 w-3 text-[#7C3AED]" />
                        <span>{isExpanded ? "Hide Text" : "Preview Text"}</span>
                        {isExpanded ? (
                          <ChevronUp className="h-3 w-3" />
                        ) : (
                          <ChevronDown className="h-3 w-3" />
                        )}
                      </button>

                      {!readOnly && onRemoveDocument && (
                        <button
                          type="button"
                          disabled={disabled}
                          onClick={() => onRemoveDocument(doc.id)}
                          aria-label={`Remove ${doc.filename}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-50 disabled:opacity-40"
                        >
                          <Trash2 className="h-3 w-3" />
                          <span>Remove</span>
                        </button>
                      )}
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-2 rounded-lg border border-slate-200 bg-white p-2.5 font-mono text-[11px] leading-relaxed text-slate-700 whitespace-pre-wrap max-h-44 overflow-y-auto">
                      {doc.extracted_text}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
