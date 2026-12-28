import React, { useState } from "react";
import { ChevronDown, ChevronUp, FileText, Keyboard, Quote, ShieldCheck } from "lucide-react";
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
    <p className="rounded-xl bg-[#080B12] border border-white/[0.08] p-4 text-sm sm:text-[15px] leading-relaxed text-slate-200 whitespace-pre-wrap break-words">
      {segments.map((seg, i) => {
        if (seg.type === "confirmed") {
          return (
            <mark
              key={i}
              title={`Confirmed: ${seg.label}`}
              className="rounded bg-emerald-500/20 px-1 py-0.5 text-emerald-200 border-b-2 border-emerald-400 font-medium"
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
              className="rounded bg-amber-500/20 px-1 py-0.5 text-amber-200 border-b-2 border-amber-400 font-medium"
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
 * Highlights all verbatim Confirmed (emerald) and Unclear (amber) evidence spans
 * inside manually typed requirements and uploaded documents with expandable source details.
 */
export default function EvidenceHighlighter({
  originalText,
  manualRequest = null,
  uploadedDocuments = [],
  confirmed,
  unclear,
}) {
  const hasDocuments = Array.isArray(uploadedDocuments) && uploadedDocuments.length > 0;
  const manualTextToRender = hasDocuments
    ? (manualRequest || "").trim()
    : (originalText || "").trim();

  const [sourcePanelOpen, setSourcePanelOpen] = useState(() => !hasDocuments);
  const [expandedDocs, setExpandedDocs] = useState({});

  if (!originalText && !hasDocuments) return null;

  const manualSpans = manualTextToRender
    ? findEvidenceSpans(manualTextToRender, confirmed, unclear)
    : [];

  const toggleDoc = (docId) => {
    setExpandedDocs((prev) => ({
      ...prev,
      [docId]: !prev[docId],
    }));
  };

  return (
    <div className="rounded-2xl border border-white/[0.08] bg-[#0D1322] p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-300">
            <Quote className="h-4 w-4 text-[#A78BFA]" />
            <span>
              {hasDocuments
                ? "Source Corpus & Verbatim Evidence Map"
                : "Original Client Request — Verified Evidence Map"}
            </span>
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-500/10 px-2.5 py-0.5 text-[10px] font-semibold normal-case tracking-normal text-emerald-300">
              <ShieldCheck className="h-3 w-3" />
              Verbatim Grounded
            </span>
          </div>
          <p className="text-[11px] text-slate-400">
            {manualTextToRender
              ? `${manualTextToRender.length.toLocaleString()} typed chars · ${manualSpans.length} matched phrase${manualSpans.length === 1 ? "" : "s"}`
              : "Document-only submission"}
            {hasDocuments
              ? ` · ${uploadedDocuments.length} attached source document${uploadedDocuments.length > 1 ? "s" : ""}`
              : ""}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-3 text-xs font-medium">
            <span className="inline-flex items-center gap-1.5 text-emerald-300">
              <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500/30 border border-emerald-400" />
              Confirmed phrase
            </span>
            <span className="inline-flex items-center gap-1.5 text-amber-300">
              <span className="h-2.5 w-2.5 rounded-sm bg-amber-500/30 border border-amber-400" />
              Unclear phrase
            </span>
          </div>

          <button
            type="button"
            onClick={() => setSourcePanelOpen((prev) => !prev)}
            aria-expanded={sourcePanelOpen}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-white/[0.08] transition-colors"
          >
            {sourcePanelOpen ? (
              <>
                <ChevronUp className="h-3.5 w-3.5 text-slate-400" />
                Collapse Sources
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                Expand Source Details
              </>
            )}
          </button>
        </div>
      </div>

      {sourcePanelOpen && (
        <div className="space-y-4 pt-1">
          {!hasDocuments ? (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                <span className="inline-flex items-center gap-1.5 font-semibold text-blue-300">
                  <Keyboard className="h-3.5 w-3.5" />
                  Primary Client Input (Unmodified Original Text)
                </span>
                <span className="font-mono text-slate-400">
                  {manualTextToRender.length.toLocaleString()} chars
                </span>
              </div>
              <HighlightedTextBlock
                text={manualTextToRender}
                confirmed={confirmed}
                unclear={unclear}
              />
            </div>
          ) : (
            <div className="space-y-4">
              {/* Manually Typed Section */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-1.5 font-bold text-slate-200">
                    <Keyboard className="h-3.5 w-3.5 text-[#60A5FA]" />
                    <span>Manually Typed Requirements</span>
                    <span className="rounded bg-blue-500/15 border border-blue-400/25 px-1.5 py-0.5 text-[10px] font-semibold text-blue-300">
                      Direct Input
                    </span>
                  </div>
                  {manualTextToRender && (
                    <span className="font-mono text-[11px] text-slate-400">
                      {manualTextToRender.length.toLocaleString()} chars · {manualSpans.length} span{manualSpans.length === 1 ? "" : "s"}
                    </span>
                  )}
                </div>
                {manualTextToRender ? (
                  <HighlightedTextBlock
                    text={manualTextToRender}
                    confirmed={confirmed}
                    unclear={unclear}
                  />
                ) : (
                  <div className="rounded-xl border border-dashed border-white/10 bg-[#080B12] px-4 py-3 text-xs text-slate-400">
                    No text was typed manually — requirements were extracted solely from uploaded document(s) below.
                  </div>
                )}
              </div>

              {/* Document Extracted Sections (Expandable per document) */}
              <div className="space-y-3">
                {uploadedDocuments.map((doc, idx) => {
                  const isDocExpanded = expandedDocs[doc.id] ?? idx === 0;
                  const docSpans = findEvidenceSpans(doc.extracted_text || "", confirmed, unclear);
                  return (
                    <div
                      key={doc.id}
                      className="rounded-xl border border-violet-400/25 bg-violet-500/[0.04] p-4 space-y-2.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex flex-wrap items-center gap-2 font-bold text-slate-100">
                          <FileText className="h-3.5 w-3.5 text-[#A78BFA]" />
                          <span>Document: {doc.filename}</span>
                          <span className="rounded bg-violet-500/20 border border-violet-400/30 px-1.5 py-0.5 text-[10px] font-bold uppercase text-violet-200">
                            {doc.file_type}
                          </span>
                          <span className="rounded bg-emerald-500/15 border border-emerald-400/25 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                            {docSpans.length} evidence match{docSpans.length === 1 ? "" : "es"}
                          </span>
                        </div>
                        <div className="flex items-center gap-3">
                          <span className="text-[11px] font-mono text-slate-400">
                            {formatFileSize(doc.size_bytes)}
                            {doc.page_count ? ` · ${doc.page_count} page${doc.page_count > 1 ? "s" : ""}` : ""}
                            {` · ${(doc.char_count || doc.extracted_text?.length || 0).toLocaleString()} chars`}
                          </span>
                          <button
                            type="button"
                            onClick={() => toggleDoc(doc.id)}
                            aria-expanded={isDocExpanded}
                            className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.05] px-2.5 py-1 text-[11px] font-semibold text-slate-200 hover:bg-white/[0.1]"
                          >
                            {isDocExpanded ? (
                              <>
                                <ChevronUp className="h-3 w-3" />
                                Hide Text
                              </>
                            ) : (
                              <>
                                <ChevronDown className="h-3 w-3" />
                                Inspect Text
                              </>
                            )}
                          </button>
                        </div>
                      </div>
                      {isDocExpanded && (
                        <HighlightedTextBlock
                          text={doc.extracted_text}
                          confirmed={confirmed}
                          unclear={unclear}
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
