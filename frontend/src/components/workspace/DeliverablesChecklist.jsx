import React, { useState } from "react";
import {
  AlertCircle,
  Check,
  CheckSquare,
  Copy,
  Edit3,
  Plus,
  Save,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { formatDeliverablesAsText } from "../../utils/clipboard";

export default function DeliverablesChecklist({
  deliverables,
  onUpdateDeliverables,
  onCopyText,
}) {
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [newItemTitle, setNewItemTitle] = useState("");
  const [itemError, setItemError] = useState("");
  const [copied, setCopied] = useState(false);

  if (!deliverables) return null;

  const total = deliverables.length;
  const completedCount = deliverables.filter((d) => d.completed).length;
  const progress = total > 0 ? Math.round((completedCount / total) * 100) : 0;

  const toggleItem = (id) => {
    onUpdateDeliverables(
      deliverables.map((d) =>
        d.id === id ? { ...d, completed: !d.completed } : d
      )
    );
  };

  const startEdit = (item) => {
    setEditingId(item.id);
    setEditingTitle(item.title);
    setItemError("");
  };

  const saveEdit = (id) => {
    const trimmed = editingTitle.trim();
    if (!trimmed) {
      setItemError("Deliverable title cannot be empty.");
      return;
    }
    const isDup = deliverables.some(
      (d) => d.id !== id && d.title.trim().toLowerCase() === trimmed.toLowerCase()
    );
    if (isDup) {
      setItemError("A deliverable with this title already exists.");
      return;
    }
    onUpdateDeliverables(
      deliverables.map((d) =>
        d.id === id ? { ...d, title: trimmed, isEdited: true } : d
      )
    );
    setEditingId(null);
    setEditingTitle("");
    setItemError("");
  };

  const deleteItem = (id) => {
    if (editingId === id) {
      setEditingId(null);
      setEditingTitle("");
    }
    setItemError("");
    onUpdateDeliverables(deliverables.filter((d) => d.id !== id));
  };

  const handleAddItem = (e) => {
    e.preventDefault();
    const trimmed = newItemTitle.trim();
    if (!trimmed) return;
    const isDup = deliverables.some(
      (d) => d.title.trim().toLowerCase() === trimmed.toLowerCase()
    );
    if (isDup) {
      setItemError("This deliverable is already in your checklist.");
      return;
    }
    setItemError("");
    onUpdateDeliverables([
      ...deliverables,
      {
        id: `del-custom-${Date.now()}`,
        title: trimmed,
        completed: false,
        evidence: "Added manually by user during session",
        isCustom: true,
      },
    ]);
    setNewItemTitle("");
  };

  const handleCopy = async () => {
    const text = formatDeliverablesAsText(deliverables);
    const ok = await onCopyText(text, "Deliverables checklist copied");
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm flex flex-col justify-between">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4 mb-4">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white shadow-sm">
              <CheckSquare className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-lg font-extrabold text-[#10172A]">
                Deliverables Checklist
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Generated strictly from confirmed client deliverables.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3.5 py-2 text-xs font-semibold text-[#10172A] hover:bg-slate-100 transition-colors"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-600" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy Checklist
              </>
            )}
          </button>
        </div>

        {/* Progress Bar */}
        <div className="mb-4 rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-3.5">
          <div className="flex items-center justify-between text-xs font-semibold mb-2">
            <span className="text-slate-600">
              Completion Progress ({completedCount} of {total} tasks)
            </span>
            <span className="text-emerald-700 font-mono">{progress}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-teal-500 transition-all duration-300"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>

        {/* Items */}
        {deliverables.length === 0 ? (
          <p className="text-sm text-slate-500 py-4 text-center">
            No confirmed deliverables found yet.
          </p>
        ) : (
          <ul className="space-y-2.5">
            {deliverables.map((item) => {
              const isEditingThis = editingId === item.id;
              return (
                <li
                  key={item.id}
                  className={`rounded-xl border p-3 transition-all ${
                    item.completed
                      ? "border-emerald-200 bg-emerald-50/40"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  {isEditingThis ? (
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={editingTitle}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveEdit(item.id);
                          if (e.key === "Escape") setEditingId(null);
                        }}
                        className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm focus:border-[#7C3AED] focus:outline-none"
                        autoFocus
                      />
                      <button
                        type="button"
                        onClick={() => saveEdit(item.id)}
                        className="rounded-lg bg-emerald-600 p-1.5 text-white hover:bg-emerald-700"
                        title="Save"
                      >
                        <Save className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg bg-slate-100 p-1.5 text-slate-600 hover:bg-slate-200"
                        title="Cancel"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => toggleItem(item.id)}
                        className="flex items-start gap-2.5 text-left flex-1 min-w-0"
                      >
                        {item.completed ? (
                          <CheckSquare className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                        ) : (
                          <Square className="h-4 w-4 text-slate-400 shrink-0 mt-0.5" />
                        )}
                        <div className="min-w-0">
                          <span
                            className={`text-sm font-semibold block ${
                              item.completed
                                ? "line-through text-slate-400"
                                : "text-[#10172A]"
                            }`}
                          >
                            {item.title}
                          </span>
                          {item.evidence && (
                            <span className="text-[11px] font-mono text-slate-500 block mt-0.5 truncate">
                              Source: &ldquo;{item.evidence}&rdquo;
                              {item.source_type === "clarification"
                                ? " (Client Q&A)"
                                : item.source_type === "document" && item.source_document
                                ? ` (Doc: ${item.source_document})`
                                : item.source_type === "both" && item.source_document
                                ? ` (Typed + ${item.source_document})`
                                : ""}
                            </span>
                          )}
                        </div>
                      </button>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => startEdit(item)}
                          title="Edit deliverable item"
                          aria-label={`Edit ${item.title}`}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => deleteItem(item.id)}
                          title="Delete deliverable item"
                          aria-label={`Delete ${item.title}`}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Add confirmed deliverable item */}
      <form onSubmit={handleAddItem} className="mt-4 pt-3 border-t border-slate-100 space-y-2">
        {itemError && (
          <div role="alert" className="flex items-center gap-1.5 text-xs font-medium text-rose-600">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            <span>{itemError}</span>
          </div>
        )}
        <div className="flex gap-2">
          <input
            type="text"
            value={newItemTitle}
            onChange={(e) => {
              setNewItemTitle(e.target.value);
              if (itemError) setItemError("");
            }}
            placeholder="Add agreed deliverable..."
            aria-label="New deliverable title"
            className="flex-1 rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 text-xs sm:text-sm text-[#10172A] placeholder:text-slate-400 focus:border-[#7C3AED] focus:bg-white focus:outline-none"
          />
          <button
            type="submit"
            disabled={!newItemTitle.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-[#10172A] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#172554] disabled:opacity-40 transition-colors"
          >
            <Plus className="h-3.5 w-3.5" />
            Add
          </button>
        </div>
      </form>
    </section>
  );
}
