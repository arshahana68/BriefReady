import React from "react";
import { FileText, Keyboard, Quote } from "lucide-react";
import { findEvidenceSpans } from "../../utils/evidence";
import { formatFileSize } from "../shared/DocumentUploadTray";

function HighlightedTextBlock({ text, confirmed, unclear }) {
  const nonOverlapping = findEvidenceSpans(text, confirmed, unclear);

  const segments = [];
  let pos = 0;
  for (const span of nonOverlapping) {
    if (span.start > pos) {
      segments.push({ text: text.slice(pos, span.start), type: "plain" });
    }
    segments.push({
      text: text.slice(span.start, span.end),
      type: span.type,
      label: span.label,
    });
    pos = span.end;
  }
  if (pos < text.length) {
    segments.push({ text: text.slice(pos), type: "plain" });
  }

  return (
    <p className="rounded-xl bg-[#F8FAFC] border border-slate-200/80 p-4 text-sm sm:text-base leading-relaxed text-[#10172A] whitespace-pre-wrap break-words">
      {segments.map((seg, i) => {
        if (seg.type === "confirmed") {
          return (
            <mark
              key={i}
              title={`Confirmed: ${seg.label}`}
              className="rounded bg-emerald-100 px-1 py-0.5 text-emerald-900 border-b-2 border-emerald-500 font-medium"
            >
              {seg.text}
            </mark>
          );
        }
        if (seg.type === "unclear") {
          return (
            <mark
              key={i}
              title={`Unclear: ${seg.label}`}
              className="rounded bg-amber-100 px-1 py-0.5 text-amber-900 border-b-2 border-amber-500 font-medium"
            >
              {seg.text}
            </mark>
          );
        }
        return <React.Fragment key={i}>{seg.text}</React.Fragment>;
      })}
    </p>
  );
}

/**
 * Highlights all verbatim Confirmed (green) and Unclear (amber) evidence spans
 * inside manually typed requirements and uploaded documents separately.
 */
export default function EvidenceHighlighter({
  originalText,
  manualRequest = null,
  uploadedDocuments = [],
  confirmed,
  unclear,
}) {
  const hasDocuments = Array.isArray(uploadedDocuments) && uploadedDocuments.length > 0;
  if (!originalText && !hasDocuments) return null;

  const manualTextToRender = hasDocuments
    ? (manualRequest || "").trim()
    : (originalText || "").trim();

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-500">
          <Quote className="h-4 w-4 text-[#7C3AED]" />
          <span>
            {hasDocuments
              ? "Input Sources — Manually Typed vs. Uploaded Documents"
              : "Original Client Request — Verified Evidence Map"}
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs font-medium">
          <span className="inline-flex items-center gap-1.5 text-emerald-700">
            <span className="h-2.5 w-2.5 rounded-sm bg-emerald-200 border border-emerald-400" />
            Confirmed phrase
          </span>
          <span className="inline-flex items-center gap-1.5 text-amber-700">
            <span className="h-2.5 w-2.5 rounded-sm bg-amber-200 border border-amber-400" />
            Unclear phrase
          </span>
        </div>
      </div>

      {!hasDocuments ? (
        <HighlightedTextBlock
          text={manualTextToRender}
          confirmed={confirmed}
          unclear={unclear}
        />
      ) : (
        <div className="space-y-4">
          {/* Manually Typed Section */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-bold text-[#10172A]">
              <Keyboard className="h-3.5 w-3.5 text-[#3B82F6]" />
              <span>Manually Typed Requirements</span>
            </div>
            {manualTextToRender ? (
              <HighlightedTextBlock
                text={manualTextToRender}
                confirmed={confirmed}
                unclear={unclear}
              />
            ) : (
              <div className="rounded-xl border border-dashed border-slate-200 bg-[#F8FAFC] px-4 py-3 text-xs text-slate-500">
                No text was typed manually — requirements were extracted solely from uploaded document(s) below.
              </div>
            )}
          </div>

          {/* Document Extracted Sections */}
          <div className="space-y-3">
            {uploadedDocuments.map((doc) => (
              <div
                key={doc.id}
                className="rounded-xl border border-violet-200/80 bg-violet-50/30 p-3.5 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 font-bold text-[#10172A]">
                    <FileText className="h-3.5 w-3.5 text-[#7C3AED]" />
                    <span>Document: {doc.filename}</span>
                    <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-[#7C3AED]">
                      {doc.file_type}
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-500">
                    {formatFileSize(doc.size_bytes)}
                    {doc.page_count ? ` · ${doc.page_count} page${doc.page_count > 1 ? "s" : ""}` : ""}
                    {` · ${(doc.char_count || doc.extracted_text?.length || 0).toLocaleString()} chars`}
                  </span>
                </div>
                <HighlightedTextBlock
                  text={doc.extracted_text}
                  confirmed={confirmed}
                  unclear={unclear}
                />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
