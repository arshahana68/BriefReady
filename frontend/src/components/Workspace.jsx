import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Copy,
  Cpu,
  Download,
  ExternalLink,
  FileText,
  HelpCircle,
  Inbox,
  Info,
  LayoutDashboard,
  Link2,
  Menu,
  PlusCircle,
  Quote,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  UserCheck,
  X,
  XCircle,
} from "lucide-react";
import Logo from "./Logo";
import RequestInput from "./workspace/RequestInput";
import ResultsDashboard from "./workspace/ResultsDashboard";
import ProjectBriefPanel from "./workspace/ProjectBriefPanel";
import DeliverablesChecklist from "./workspace/DeliverablesChecklist";
import ClarificationQuestionsPanel from "./workspace/ClarificationQuestionsPanel";
import ScopeCreepPanel from "./workspace/ScopeCreepPanel";
import NegotiationAssistantPanel from "./workspace/NegotiationAssistantPanel";
import DecisionHistoryPanel from "./workspace/DecisionHistoryPanel";
import {
  analyzeProjectRequest,
  checkApiHealth,
  checkScopeCreep,
  fetchConnectedProject,
  generateNegotiationDraft,
  listConnectedProjects,
  reconcileAnalysis,
  submitConnectedAnswers,
  syncCreatorProject,
} from "../api/analyzeClient";
import { SAMPLE_REQUESTS } from "../data/samples";
import {
  appendDecisionUnique,
  createDecisionEntry,
  generateAnalysisId,
  loadWorkspaceState,
  mergeDeliverablesPreservingEdits,
  mergeQuestionsPreservingEdits,
  normalizeAnalysisEntry,
  saveWorkspaceState,
} from "../utils/storage";

const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "analyze", label: "New Analysis", icon: PlusCircle },
  { id: "how-it-works", label: "How It Works", icon: HelpCircle },
  { id: "about", label: "About BriefReady", icon: Info },
];

export default function Workspace({
  initialTab = "analyze",
  initialPrompt = "",
  initialProjectCode = "",
  onTabChange,
  onOpenClientPortal,
  onBackHome,
  onCopyText,
  onShowToast,
}) {
  const [initialStore] = useState(() => loadWorkspaceState());
  const restoredActiveEntry =
    !initialPrompt && initialStore.activeAnalysisId
      ? initialStore.analyses.find(
          (entry) => entry.analysisId === initialStore.activeAnalysisId
        ) || null
      : null;

  const [activeTab, setActiveTab] = useState(initialTab);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const mobileOpenBtnRef = useRef(null);
  const mobileCloseBtnRef = useRef(null);

  const selectTab = (nextTab) => {
    setActiveTab(nextTab);
    if (onTabChange) {
      onTabChange(nextTab);
    }
  };

  useEffect(() => {
    if (!mobileNavOpen) return;
    mobileCloseBtnRef.current?.focus();
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setMobileNavOpen(false);
        mobileOpenBtnRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileNavOpen]);

  const [requestText, setRequestText] = useState(
    initialPrompt
      ? initialPrompt
      : restoredActiveEntry?.result?.uploaded_documents?.length > 0
      ? restoredActiveEntry?.result?.manual_request || ""
      : restoredActiveEntry?.request || ""
  );
  const [uploadedDocuments, setUploadedDocuments] = useState(
    initialPrompt ? [] : restoredActiveEntry?.result?.uploaded_documents || []
  );
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [activeAnalysisId, setActiveAnalysisId] = useState(
    initialPrompt ? null : restoredActiveEntry?.analysisId || null
  );
  const [analysisResult, setAnalysisResult] = useState(
    initialPrompt ? null : restoredActiveEntry?.result || null
  );
  const [sessionHistory, setSessionHistory] = useState(initialStore.analyses);
  const [healthInfo, setHealthInfo] = useState(null);
  const [outputSectionFilter, setOutputSectionFilter] = useState("all");
  const [isExportingPdf, setIsExportingPdf] = useState(false);
  const [connectedProjects, setConnectedProjects] = useState([]);
  const [isLoadingInbox, setIsLoadingInbox] = useState(false);
  const [isSyncingProject, setIsSyncingProject] = useState(false);
  const [inboxLookupCode, setInboxLookupCode] = useState("");
  const sessionHistoryRef = useRef(sessionHistory);
  sessionHistoryRef.current = sessionHistory;
  const activeAnalysisIdRef = useRef(activeAnalysisId);
  activeAnalysisIdRef.current = activeAnalysisId;

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    if (initialPrompt) {
      setRequestText(initialPrompt);
      setUploadedDocuments([]);
      setActiveAnalysisId(null);
      setAnalysisResult(null);
    }
  }, [initialPrompt]);

  useEffect(() => {
    saveWorkspaceState({
      activeAnalysisId,
      analyses: sessionHistory,
    });
  }, [activeAnalysisId, sessionHistory]);

  useEffect(() => {
    let mounted = true;
    checkApiHealth()
      .then((data) => {
        if (mounted) setHealthInfo(data);
      })
      .catch(() => {
        if (mounted) {
          setHealthInfo({
            status: "unreachable",
            analysis_mode: "unknown",
            provider_info: "Backend connecting...",
          });
        }
      });
    return () => {
      mounted = false;
    };
  }, []);

  const refreshConnectedInbox = async () => {
    setIsLoadingInbox(true);
    try {
      const list = await listConnectedProjects();
      setConnectedProjects(Array.isArray(list) ? list : []);
    } catch {
      // Non-blocking if backend is offline
    } finally {
      setIsLoadingInbox(false);
    }
  };

  useEffect(() => {
    refreshConnectedInbox();
    if (!initialPrompt && !initialProjectCode && restoredActiveEntry?.projectCode) {
      handleOpenConnectedProject(restoredActiveEntry.projectCode, false, {
        silent: true,
      });
    }
  }, []);

  const mergeReconciledPayload = (
    reconciledData,
    prevEntry,
    mergedQuestions,
    { preserveManualBrief = false } = {}
  ) => {
    const mergedDeliverables = mergeDeliverablesPreservingEdits(
      reconciledData.deliverables || [],
      prevEntry?.result?.deliverables || [],
      prevEntry?.deletedDeliverableIds || []
    );

    return {
      ...reconciledData,
      project_brief:
        preserveManualBrief && prevEntry?.result?.project_brief
          ? prevEntry.result.project_brief
          : reconciledData.project_brief,
      deliverables: mergedDeliverables,
      clarification_questions: mergedQuestions,
    };
  };

  const mergeConnectedProjectIntoWorkspace = (
    projectDetail,
    { openInAnalyze = true, notify = true } = {}
  ) => {
    if (!projectDetail || !projectDetail.project_code) return;
    const code = projectDetail.project_code;
    const remoteAnswers = projectDetail.answers || {};
    const nowIso = new Date().toISOString();

    const existing = sessionHistoryRef.current.find((e) => e.projectCode === code);
    const baseAnalysisId = existing?.analysisId || generateAnalysisId();
    // Always use latest backend reconciled analysis so brief, counts, and clarity update!
    const serverAnalysis = projectDetail.analysis;
    const serverBaseline =
      projectDetail.baseline_analysis ||
      existing?.baselineResult ||
      projectDetail.analysis;

    const mergedQuestions = mergeQuestionsPreservingEdits(
      serverAnalysis?.clarification_questions || [],
      existing?.result?.clarification_questions || [],
      remoteAnswers,
      existing?.deletedQuestionIds || [],
      baseAnalysisId,
      nowIso
    );

    const mergedQuestionAnswers = {};
    let nextDecisions = existing?.decisions
      ? [...existing.decisions]
      : [
          createDecisionEntry(
            "analysis_created",
            `Loaded Client submission ${code}`,
            projectDetail.client_name
              ? `Client: ${projectDetail.client_name}`
              : "Connected Client & Creator workflow",
            { relatedId: `proj-${code}` }
          ),
        ];

    Object.values(remoteAnswers).forEach((remote) => {
      if (!remote || !remote.answer || !remote.answer.trim()) return;
      const prevAnswerText =
        existing?.questionAnswers?.[remote.question_id]?.answer || "";
      mergedQuestionAnswers[remote.question_id] = {
        questionId: remote.question_id,
        question: remote.question,
        answer: remote.answer,
        recordedAt: remote.answered_at || nowIso,
        updatedAt: remote.answered_at || nowIso,
        analysisId: baseAnalysisId,
        relatedTo: remote.related_to,
        status: "Answered",
        answeredBy: remote.answered_by || "Client",
      };
      if (remote.answered_by === "Client" && prevAnswerText !== remote.answer) {
        nextDecisions = appendDecisionUnique(
          nextDecisions,
          createDecisionEntry(
            "client_answer",
            `Client answered "${remote.related_to}" via Client Portal (${code})`,
            `Q: ${remote.question} — A: ${remote.answer}`,
            { relatedId: `portal-${code}-${remote.question_id}-${remote.answered_at}` }
          )
        );
      }
    });

    const reconciledResult = mergeReconciledPayload(
      {
        ...serverAnalysis,
        manual_request:
          projectDetail.manual_request ?? serverAnalysis?.manual_request ?? null,
        uploaded_documents:
          projectDetail.uploaded_documents && projectDetail.uploaded_documents.length > 0
            ? projectDetail.uploaded_documents
            : serverAnalysis?.uploaded_documents || [],
      },
      existing,
      mergedQuestions,
      { preserveManualBrief: Boolean(existing?.briefEditedManually) }
    );

    const nextEntry = normalizeAnalysisEntry({
      ...(existing || {}),
      analysisId: baseAnalysisId,
      projectCode: code,
      clientName: projectDetail.client_name || existing?.clientName || null,
      connectedStatus: projectDetail.status,
      briefEditedManually: Boolean(existing?.briefEditedManually),
      timestamp:
        existing?.timestamp ||
        new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      createdAt: existing?.createdAt || projectDetail.created_at || nowIso,
      updatedAt: nowIso,
      request: existing?.request || projectDetail.original_request,
      result: reconciledResult,
      baselineResult: serverBaseline,
      questionAnswers: mergedQuestionAnswers,
      decisions: nextDecisions,
    });

    setSessionHistory((prev) => {
      const others = prev.filter((e) => e.analysisId !== baseAnalysisId);
      return [nextEntry, ...others].slice(0, 20);
    });

    if (openInAnalyze) {
      setActiveTab("analyze");
      if (onTabChange) onTabChange("analyze");
    }
    const docsForEntry = nextEntry.result?.uploaded_documents || [];
    setRequestText(
      docsForEntry.length > 0
        ? nextEntry.result?.manual_request || ""
        : projectDetail.original_request
    );
    setUploadedDocuments(docsForEntry);
    setActiveAnalysisId(nextEntry.analysisId);
    setAnalysisResult(nextEntry.result);
    setError("");
    if (notify) {
      const ansCount = Object.keys(remoteAnswers).length;
      onShowToast(
        ansCount > 0
          ? `Synced ${code}: ${ansCount} client answer(s) & brief updated`
          : `Loaded connected project ${code}`
      );
    }
  };

  const handleOpenConnectedProject = async (
    codeToLoad,
    openInAnalyze = true,
    { silent = false } = {}
  ) => {
    const clean = String(codeToLoad || "").trim().toUpperCase();
    if (!clean) return;
    setIsSyncingProject(true);
    try {
      const detail = await fetchConnectedProject(clean);
      mergeConnectedProjectIntoWorkspace(detail, {
        openInAnalyze,
        notify: !silent,
      });
      refreshConnectedInbox();
    } catch (err) {
      if (!silent) {
        onShowToast(err?.message || `Could not find project '${clean}'`);
      }
    } finally {
      setIsSyncingProject(false);
    }
  };

  useEffect(() => {
    if (initialProjectCode) {
      handleOpenConnectedProject(initialProjectCode, true);
    }
  }, [initialProjectCode]);

  const handleAnalyze = async (promptToAnalyze, docsToAnalyze = uploadedDocuments) => {
    setIsLoading(true);
    setError("");
    const safeDocs = Array.isArray(docsToAnalyze) ? docsToAnalyze : [];
    try {
      const data = await analyzeProjectRequest(promptToAnalyze, safeDocs);
      const newAnalysisId = generateAnalysisId();
      const nowIso = new Date().toISOString();
      const storedRequestText = data.original_request || promptToAnalyze;
      const docCountLabel =
        safeDocs.length > 0 ? ` (${safeDocs.length} doc${safeDocs.length > 1 ? "s" : ""})` : "";
      const newEntry = normalizeAnalysisEntry({
        analysisId: newAnalysisId,
        timestamp: new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
        }),
        createdAt: nowIso,
        updatedAt: nowIso,
        request: storedRequestText,
        result: data,
        baselineResult: data,
        questionAnswers: {},
        decisions: [
          createDecisionEntry(
            "analysis_created",
            `Initial requirement analysis generated${docCountLabel}`,
            `Confirmed: ${data.confirmed.length}, Unclear: ${data.unclear.length}, Missing: ${data.missing.length}`
          ),
        ],
      });

      setActiveAnalysisId(newEntry.analysisId);
      setAnalysisResult(newEntry.result);
      setUploadedDocuments(newEntry.result.uploaded_documents || []);
      setOutputSectionFilter("all");
      setSessionHistory((prev) => [newEntry, ...prev].slice(0, 20));
      // Scroll smoothly to results on smaller screens
      setTimeout(() => {
        const el = document.getElementById("results-anchor");
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 100);
    } catch (err) {
      setError(
        err.message ||
          "Could not reach the BriefReady analysis server. Make sure the backend is running."
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleStartNewAnalysis = (prefillText = "") => {
    setActiveTab("analyze");
    setMobileNavOpen(false);
    setError("");
    setActiveAnalysisId(null);
    setUploadedDocuments([]);
    if (typeof prefillText === "string" && prefillText.length > 0) {
      setRequestText(prefillText);
      setAnalysisResult(null);
    } else {
      setAnalysisResult(null);
      setRequestText("");
    }
  };

  const syncHistoryItem = (
    targetAnalysisId,
    updatedResult,
    decisionEntry = null,
    extraFields = {}
  ) => {
    if (!targetAnalysisId) return;
    const nowIso = new Date().toISOString();
    setSessionHistory((prev) =>
      prev.map((entry) => {
        if (entry.analysisId !== targetAnalysisId) return entry;
        const nextDecisions = decisionEntry
          ? appendDecisionUnique(entry.decisions || [], decisionEntry)
          : entry.decisions || [];
        return normalizeAnalysisEntry({
          ...entry,
          ...extraFields,
          updatedAt: nowIso,
          result: updatedResult,
          decisions: nextDecisions,
        });
      })
    );
  };

  const handleSaveBrief = (updatedBrief) => {
    if (!analysisResult) return;
    const updated = { ...analysisResult, project_brief: updatedBrief };
    setAnalysisResult(updated);
    syncHistoryItem(
      activeAnalysisId,
      updated,
      createDecisionEntry(
        "brief_updated",
        "Project brief edited",
        "Updated confirmed brief sections in workspace."
      ),
      { briefEditedManually: true }
    );
    onShowToast("Project brief changes saved for this session");
  };

  const handleUpdateDeliverables = (updatedDeliverables) => {
    if (!analysisResult) return;
    const completedCount = updatedDeliverables.filter((d) => d.completed).length;
    const currentEntry = sessionHistoryRef.current.find(
      (e) => e.analysisId === activeAnalysisId
    );
    const remainingIds = new Set(updatedDeliverables.map((d) => d.id));
    const baselineDelivIds = (
      currentEntry?.baselineResult?.deliverables ||
      analysisResult.deliverables ||
      []
    ).map((d) => d.id);
    const nextDeletedDeliverableIds = Array.from(
      new Set([
        ...(currentEntry?.deletedDeliverableIds || []).filter((id) => !remainingIds.has(id)),
        ...baselineDelivIds.filter(
          (id) => !String(id).startsWith("del-custom-") && !remainingIds.has(id)
        ),
      ])
    );

    const updated = { ...analysisResult, deliverables: updatedDeliverables };
    setAnalysisResult(updated);
    syncHistoryItem(
      activeAnalysisId,
      updated,
      createDecisionEntry(
        "deliverable_updated",
        "Deliverables checklist updated",
        `${completedCount}/${updatedDeliverables.length} deliverables marked completed.`
      ),
      { deletedDeliverableIds: nextDeletedDeliverableIds }
    );
  };

  const handleUpdateQuestions = (updatedQuestions) => {
    if (!analysisResult) return;
    const currentEntry = sessionHistoryRef.current.find(
      (e) => e.analysisId === activeAnalysisId
    );
    const prevQuestions = analysisResult.clarification_questions || [];
    const nextIds = new Set(updatedQuestions.map((q) => q.id));
    const baselineQIds = (
      currentEntry?.baselineResult?.clarification_questions ||
      prevQuestions
    ).map((q) => q.id);

    const nextDeletedQuestionIds = Array.from(
      new Set([
        ...(currentEntry?.deletedQuestionIds || []).filter((id) => !nextIds.has(id)),
        ...baselineQIds.filter(
          (id) => !String(id).startsWith("q-custom-") && !nextIds.has(id)
        ),
      ])
    );

    // Keep questionAnswers synced with question deletions and wording/topic edits
    const nextQuestionAnswers = {};
    const qMap = new Map(updatedQuestions.map((q) => [q.id, q]));
    for (const [qId, ansObj] of Object.entries(currentEntry?.questionAnswers || {})) {
      if (!nextIds.has(qId) || !ansObj) continue;
      const matchingQ = qMap.get(qId);
      nextQuestionAnswers[qId] = {
        ...ansObj,
        question: matchingQ?.question || ansObj.question,
        relatedTo: matchingQ?.related_to || ansObj.relatedTo,
      };
    }

    const changeLabel =
      updatedQuestions.length > prevQuestions.length
        ? "Clarification question added"
        : updatedQuestions.length < prevQuestions.length
        ? "Clarification question removed"
        : "Clarification question edited";

    const updated = {
      ...analysisResult,
      clarification_questions: updatedQuestions,
    };
    setAnalysisResult(updated);
    syncHistoryItem(
      activeAnalysisId,
      updated,
      createDecisionEntry(
        "question_updated",
        changeLabel,
        `${updatedQuestions.length} clarification questions saved.`
      ),
      {
        deletedQuestionIds: nextDeletedQuestionIds,
        questionAnswers: nextQuestionAnswers,
      }
    );
    onShowToast("Clarification questions saved for this session");
  };

  const handleRecordAnswer = (questionObj, answerText) => {
    const targetId = activeAnalysisId;
    if (!targetId || !questionObj || !analysisResult) return;

    const nowIso = new Date().toISOString();
    const isUpdate =
      typeof questionObj.answer === "string" &&
      questionObj.answer.trim().length > 0;

    const updatedQuestions = (analysisResult.clarification_questions || []).map(
      (q) =>
        q.id === questionObj.id
          ? {
              ...q,
              answer: answerText,
              answeredAt: q.answeredAt || nowIso,
              status: "Answered",
              analysisId: targetId,
            }
          : q
    );
    const updatedResult = {
      ...analysisResult,
      clarification_questions: updatedQuestions,
    };
    setAnalysisResult(updatedResult);

    setSessionHistory((histPrev) =>
      histPrev.map((entry) => {
        if (entry.analysisId !== targetId) return entry;
        const nextAnswers = {
          ...(entry.questionAnswers || {}),
          [questionObj.id]: {
            questionId: questionObj.id,
            question: questionObj.question,
            answer: answerText,
            recordedAt:
              entry.questionAnswers?.[questionObj.id]?.recordedAt || nowIso,
            updatedAt: nowIso,
            analysisId: targetId,
            relatedTo: questionObj.related_to,
            status: "Answered",
          },
        };

        const matchesMissingOrUnclear = [
          ...(updatedResult.missing || []),
          ...(updatedResult.unclear || []),
        ].some(
          (reqItem) =>
            reqItem.name.trim().toLowerCase() ===
            (questionObj.related_to || "").trim().toLowerCase()
        );

        let nextDecisions = appendDecisionUnique(
          entry.decisions || [],
          createDecisionEntry(
            "client_answer",
            isUpdate
              ? `Updated client answer for "${questionObj.related_to}"`
              : `Recorded client answer for "${questionObj.related_to}"`,
            `Q: ${questionObj.question} — A: ${answerText}`,
            { relatedId: questionObj.id }
          )
        );

        if (!isUpdate && matchesMissingOrUnclear) {
          nextDecisions = appendDecisionUnique(
            nextDecisions,
            createDecisionEntry(
              "requirement_resolved",
              `Clarification status updated: "${questionObj.related_to}" resolved by client`,
              `Client confirmation recorded: "${answerText}"`,
              { relatedId: `resolve-${questionObj.id}` }
            )
          );
        }

        return normalizeAnalysisEntry({
          ...entry,
          updatedAt: nowIso,
          result: updatedResult,
          questionAnswers: nextAnswers,
          decisions: nextDecisions,
        });
      })
    );

    const syncReconciledState = async (entrySnapshot, nextQuestions, nextAnswersObj) => {
      const baseline = entrySnapshot?.baselineResult || entrySnapshot?.result || updatedResult;
      const answerPayload = Object.values(nextAnswersObj).map((item) => ({
        question_id: item.questionId,
        question: item.question,
        related_to: item.relatedTo,
        answer: item.answer,
        answered_by: item.answeredBy || "Creator",
        answered_at: item.updatedAt || item.recordedAt || nowIso,
      }));
      try {
        const reconciled = await reconcileAnalysis(baseline, answerPayload);
        const merged = mergeReconciledPayload(
          reconciled,
          entrySnapshot,
          nextQuestions,
          { preserveManualBrief: Boolean(entrySnapshot?.briefEditedManually) }
        );
        setAnalysisResult((current) =>
          activeAnalysisIdRef.current === targetId ? merged : current
        );
        setSessionHistory((prev) =>
          prev.map((entry) =>
            entry.analysisId === targetId
              ? normalizeAnalysisEntry({
                  ...entry,
                  updatedAt: new Date().toISOString(),
                  baselineResult: entry.baselineResult || baseline,
                  result: merged,
                })
              : entry
          )
        );
      } catch {
        // Non-blocking fallback if reconcile endpoint fails
      }
    };

    const currentEntry = sessionHistoryRef.current.find((e) => e.analysisId === targetId);
    const nextAnswersForReconcile = {
      ...(currentEntry?.questionAnswers || {}),
      [questionObj.id]: {
        questionId: questionObj.id,
        question: questionObj.question,
        answer: answerText,
        recordedAt:
          currentEntry?.questionAnswers?.[questionObj.id]?.recordedAt || nowIso,
        updatedAt: nowIso,
        analysisId: targetId,
        relatedTo: questionObj.related_to,
        status: "Answered",
        answeredBy: "Creator",
      },
    };

    onShowToast(
      isUpdate
        ? "Client answer updated"
        : `Client answer recorded for "${questionObj.related_to}"`
    );

    const activeLinkedCode = currentEntry?.projectCode;
    if (activeLinkedCode) {
      submitConnectedAnswers(
        activeLinkedCode,
        [{ question_id: questionObj.id, answer: answerText }],
        "Creator"
      )
        .then((detail) => {
          refreshConnectedInbox();
          if (detail) {
            mergeConnectedProjectIntoWorkspace(detail, {
              openInAnalyze: false,
              notify: false,
            });
          }
        })
        .catch(() => {
          syncReconciledState(currentEntry, updatedQuestions, nextAnswersForReconcile);
        });
    } else {
      syncReconciledState(currentEntry, updatedQuestions, nextAnswersForReconcile);
    }
  };

  const handleDeleteAnswer = (questionObj) => {
    const targetId = activeAnalysisId;
    if (!targetId || !questionObj || !analysisResult) return;
    const nowIso = new Date().toISOString();

    const updatedQuestions = (analysisResult.clarification_questions || []).map(
      (q) => {
        if (q.id !== questionObj.id) return q;
        const { answer, answeredAt, ...rest } = q;
        return { ...rest, status: "Pending" };
      }
    );
    const updatedResult = {
      ...analysisResult,
      clarification_questions: updatedQuestions,
    };
    setAnalysisResult(updatedResult);

    setSessionHistory((histPrev) =>
      histPrev.map((entry) => {
        if (entry.analysisId !== targetId) return entry;
        const nextAnswers = { ...(entry.questionAnswers || {}) };
        delete nextAnswers[questionObj.id];

        const nextDecisions = appendDecisionUnique(
          entry.decisions || [],
          createDecisionEntry(
            "client_answer",
            `Deleted client answer for "${questionObj.related_to}"`,
            `Reverted clarification status for "${questionObj.related_to}" to Pending.`,
            { relatedId: `del-${questionObj.id}` }
          )
        );

        return normalizeAnalysisEntry({
          ...entry,
          updatedAt: nowIso,
          result: updatedResult,
          questionAnswers: nextAnswers,
          decisions: nextDecisions,
        });
      })
    );

    const currentEntry = sessionHistoryRef.current.find((e) => e.analysisId === targetId);
    const nextAnswersForReconcile = { ...(currentEntry?.questionAnswers || {}) };
    delete nextAnswersForReconcile[questionObj.id];

    const runLocalReconcile = async () => {
      const baseline = currentEntry?.baselineResult || currentEntry?.result || updatedResult;
      const answerPayload = Object.values(nextAnswersForReconcile).map((item) => ({
        question_id: item.questionId,
        question: item.question,
        related_to: item.relatedTo,
        answer: item.answer,
        answered_by: item.answeredBy || "Creator",
        answered_at: item.updatedAt || item.recordedAt || nowIso,
      }));
      try {
        const reconciled = await reconcileAnalysis(baseline, answerPayload);
        const merged = mergeReconciledPayload(
          reconciled,
          currentEntry,
          updatedQuestions,
          { preserveManualBrief: Boolean(currentEntry?.briefEditedManually) }
        );
        setAnalysisResult((current) =>
          activeAnalysisIdRef.current === targetId ? merged : current
        );
        setSessionHistory((prev) =>
          prev.map((entry) =>
            entry.analysisId === targetId
              ? normalizeAnalysisEntry({
                  ...entry,
                  updatedAt: new Date().toISOString(),
                  baselineResult: entry.baselineResult || baseline,
                  result: merged,
                })
              : entry
          )
        );
      } catch {
        // ignore non-blocking failure
      }
    };

    onShowToast("Client answer removed");

    const activeLinkedCode = currentEntry?.projectCode;
    if (activeLinkedCode) {
      submitConnectedAnswers(
        activeLinkedCode,
        [{ question_id: questionObj.id, answer: "" }],
        "Creator"
      )
        .then((detail) => {
          refreshConnectedInbox();
          if (detail) {
            mergeConnectedProjectIntoWorkspace(detail, {
              openInAnalyze: false,
              notify: false,
            });
          }
        })
        .catch(() => {
          runLocalReconcile();
        });
    } else {
      runLocalReconcile();
    }
  };

  const handleAddCustomDecision = (noteText) => {
    const targetId = activeAnalysisId;
    if (!targetId || !noteText.trim()) return;
    const nowIso = new Date().toISOString();
    setSessionHistory((prev) =>
      prev.map((entry) => {
        if (entry.analysisId !== targetId) return entry;
        const nextDecisions = appendDecisionUnique(
          entry.decisions || [],
          createDecisionEntry("decision", noteText.trim(), "Logged manually in workspace.")
        );
        return normalizeAnalysisEntry({
          ...entry,
          updatedAt: nowIso,
          decisions: nextDecisions,
        });
      })
    );
    onShowToast("Project decision recorded");
  };

  const handleOpenHistoryItem = (entry) => {
    const docs = entry.result?.uploaded_documents || [];
    setActiveAnalysisId(entry.analysisId);
    setRequestText(docs.length > 0 ? entry.result?.manual_request || "" : entry.request);
    setUploadedDocuments(docs);
    setAnalysisResult(entry.result);
    setActiveTab("analyze");
    setError("");
    if (entry.projectCode) {
      handleOpenConnectedProject(entry.projectCode, true, { silent: true });
    }
  };

  const activeEntry =
    sessionHistory.find((entry) => entry.analysisId === activeAnalysisId) || null;

  const handlePublishOrSyncConnected = async () => {
    if (!activeEntry || !analysisResult || isSyncingProject) return;
    if (activeEntry.projectCode) {
      await handleOpenConnectedProject(activeEntry.projectCode, false);
      return;
    }

    setIsSyncingProject(true);
    try {
      const initialAnswers = Object.values(activeEntry.questionAnswers || {})
        .filter((qa) => qa && qa.answer && qa.answer.trim())
        .map((qa) => ({
          question_id: qa.questionId,
          answer: qa.answer,
          answered_by: qa.answeredBy || "Creator",
          answered_at: qa.updatedAt || qa.recordedAt || new Date().toISOString(),
        }));

      const detail = await syncCreatorProject({
        project_request: activeEntry.request || analysisResult.original_request,
        manual_request: analysisResult.manual_request ?? null,
        uploaded_documents: analysisResult.uploaded_documents || [],
        client_name: activeEntry.clientName || null,
        existing_project_code: activeEntry.projectCode || null,
        analysis: analysisResult,
        baseline_analysis: activeEntry.baselineResult || analysisResult,
        initial_answers: initialAnswers,
      });

      const nowIso = new Date().toISOString();
      setSessionHistory((prev) =>
        prev.map((entry) => {
          if (entry.analysisId !== activeEntry.analysisId) return entry;
          const nextDecisions = appendDecisionUnique(
            entry.decisions || [],
            createDecisionEntry(
              "decision",
              `Published connected Client Q&A link (${detail.project_code})`,
              "Clients can now view scope summary and submit clarification answers via the Client Portal.",
              { relatedId: `share-${detail.project_code}` }
            )
          );
          return normalizeAnalysisEntry({
            ...entry,
            projectCode: detail.project_code,
            connectedStatus: detail.status,
            updatedAt: nowIso,
            decisions: nextDecisions,
          });
        })
      );
      refreshConnectedInbox();
      if (typeof window !== "undefined") {
        const shareUrl = `${window.location.origin}/#/client/${detail.project_code}`;
        await onCopyText(
          shareUrl,
          `Created & copied Client Q&A link (${detail.project_code})`
        );
      } else {
        onShowToast(`Connected Project Code: ${detail.project_code}`);
      }
    } catch (err) {
      onShowToast(err?.message || "Could not create shareable client link");
    } finally {
      setIsSyncingProject(false);
    }
  };

  const handleRunScopeCheck = async (targetEntry, followUpMessage) => {
    const baseline = targetEntry?.result;
    if (!baseline) {
      throw new Error("No baseline analysis selected.");
    }

    const confirmedScope = Array.from(
      new Set([
        ...(baseline.confirmed || []).map((c) => c.name),
        ...(baseline.deliverables || []).map((d) => d.title),
        ...(baseline.project_brief?.confirmed_features || []),
        ...(baseline.project_brief?.deliverables || []),
      ])
    ).filter(
      (item) => item && !item.trim().toLowerCase().startsWith("to be confirmed")
    );

    const originalBudget =
      (baseline.project_brief?.constraints || []).find(
        (c) => c && !c.trim().toLowerCase().startsWith("to be confirmed")
      ) || "To be confirmed.";

    const report = await checkScopeCreep({
      original_request: targetEntry.request || baseline.original_request,
      confirmed_scope: confirmedScope,
      original_timeline: baseline.project_brief?.timeline || "To be confirmed.",
      original_budget: originalBudget,
      follow_up_message: followUpMessage,
    });

    const savedReport = {
      ...report,
      id: `sc-run-${Date.now()}`,
      checkedAt: new Date().toISOString(),
    };

    const nowIso = new Date().toISOString();
    const decisionSummary = report.scope_creep_detected
      ? `Scope creep check flagged ${report.changes.length} change(s) (${report.overall_creep_risk} risk)`
      : "Scope creep check passed with no scope expansion";

    setSessionHistory((prev) =>
      prev.map((entry) => {
        if (entry.analysisId !== targetEntry.analysisId) return entry;
        const nextScopeChecks = [savedReport, ...(entry.scopeChecks || [])].slice(
          0,
          20
        );
        const nextDecisions = appendDecisionUnique(
          entry.decisions || [],
          createDecisionEntry("scope_check", decisionSummary, report.summary, {
            relatedId: savedReport.id,
          })
        );
        return normalizeAnalysisEntry({
          ...entry,
          updatedAt: nowIso,
          scopeChecks: nextScopeChecks,
          decisions: nextDecisions,
        });
      })
    );

    onShowToast(
      report.scope_creep_detected
        ? `Detected ${report.changes.length} scope change(s)`
        : "No scope expansion detected"
    );

    return savedReport;
  };

  const handleGenerateNegotiation = async (
    targetEntry,
    { scenario = "auto", tone = "collaborative", customNotes = "" }
  ) => {
    const baseline = targetEntry?.result;
    if (!baseline) {
      throw new Error("No baseline analysis selected.");
    }

    const confirmedScope = Array.from(
      new Set([
        ...(baseline.confirmed || []).map((c) => c.name),
        ...(baseline.deliverables || []).map((d) => d.title),
        ...(baseline.project_brief?.confirmed_features || []),
        ...(baseline.project_brief?.deliverables || []),
      ])
    ).filter(
      (item) => item && !item.trim().toLowerCase().startsWith("to be confirmed")
    );

    const originalBudget =
      (baseline.project_brief?.constraints || []).find(
        (c) => c && !c.trim().toLowerCase().startsWith("to be confirmed")
      ) || "To be confirmed.";

    const latestScopeCheck = (targetEntry.scopeChecks || [])[0] || null;
    const scopeChanges = (latestScopeCheck?.changes || []).map((sc) => ({
      description: sc.description,
      category: sc.category,
      severity: sc.severity,
      evidence: sc.evidence,
      timeline_impact: sc.timeline_impact,
      budget_impact: sc.budget_impact,
    }));

    const unclearItems = (baseline.unclear || []).map((u) => ({
      name: u.name,
      evidence: u.evidence,
      explanation: u.explanation,
    }));
    const conflicts = (baseline.conflicts || []).map((c) => ({
      name: c.title,
      evidence: (c.supporting_evidence || [])[0] || null,
      explanation: c.explanation,
    }));
    const missingItems = (baseline.missing || []).map((m) => m.name);
    const clarificationQuestions = (baseline.clarification_questions || []).map(
      (q) => q.question
    );

    const response = await generateNegotiationDraft({
      original_request: targetEntry.request || baseline.original_request,
      scenario,
      tone,
      confirmed_scope: confirmedScope,
      unclear_items: unclearItems,
      missing_items: missingItems,
      clarification_questions: clarificationQuestions,
      conflicts,
      scope_changes: scopeChanges,
      follow_up_message: latestScopeCheck?.follow_up_message || null,
      original_timeline: baseline.project_brief?.timeline || "To be confirmed.",
      original_budget: originalBudget,
      custom_notes: customNotes?.trim() || null,
    });

    const nowIso = new Date().toISOString();
    const savedDraft = {
      ...response.draft,
      id: `neg-${Date.now()}`,
      generatedSubject: response.draft.subject,
      generatedMessage: response.draft.message,
      analysis_mode: response.analysis_mode,
      provider_info: response.provider_info,
      notice: response.notice || null,
      createdAt: nowIso,
      updatedAt: nowIso,
      isEdited: false,
    };

    setSessionHistory((prev) =>
      prev.map((entry) => {
        if (entry.analysisId !== targetEntry.analysisId) return entry;
        const nextDrafts = [savedDraft, ...(entry.negotiationDrafts || [])].slice(
          0,
          20
        );
        const nextDecisions = appendDecisionUnique(
          entry.decisions || [],
          createDecisionEntry(
            "negotiation_draft",
            `Generated client negotiation message (${savedDraft.scenario_label})`,
            `Tone: ${savedDraft.tone} · Subject: ${savedDraft.subject}`,
            { relatedId: savedDraft.id }
          )
        );
        return normalizeAnalysisEntry({
          ...entry,
          updatedAt: nowIso,
          negotiationDrafts: nextDrafts,
          decisions: nextDecisions,
        });
      })
    );

    onShowToast(`Negotiation draft generated (${savedDraft.scenario_label})`);
    return savedDraft;
  };

  const handleSaveNegotiationDraftEdits = (
    targetAnalysisId,
    draftId,
    { subject, message }
  ) => {
    if (!targetAnalysisId || !draftId) return;
    const nowIso = new Date().toISOString();
    setSessionHistory((prev) =>
      prev.map((entry) => {
        if (entry.analysisId !== targetAnalysisId) return entry;
        const nextDrafts = (entry.negotiationDrafts || []).map((d) =>
          d.id === draftId
            ? {
                ...d,
                subject,
                message,
                updatedAt: nowIso,
                isEdited: true,
              }
            : d
        );
        const nextDecisions = appendDecisionUnique(
          entry.decisions || [],
          createDecisionEntry(
            "negotiation_draft",
            "Edited client negotiation draft",
            `Updated subject: ${subject}`,
            { relatedId: `edit-${draftId}` }
          )
        );
        return normalizeAnalysisEntry({
          ...entry,
          updatedAt: nowIso,
          negotiationDrafts: nextDrafts,
          decisions: nextDecisions,
        });
      })
    );
    onShowToast("Negotiation draft edits saved");
  };

  const handleExportPdf = async () => {
    if (isExportingPdf) return;
    const entryToExport = activeEntry || (
      analysisResult
        ? normalizeAnalysisEntry({
            analysisId: activeAnalysisId || generateAnalysisId(),
            request: requestText || analysisResult.original_request,
            result: analysisResult,
            questionAnswers: {},
            decisions: [],
            scopeChecks: [],
          })
        : null
    );
    if (!entryToExport) return;
    setIsExportingPdf(true);
    try {
      const { exportProjectBriefPdf } = await import("../utils/pdfExport");
      const { filename, totalPages } = exportProjectBriefPdf(entryToExport);
      if (activeEntry?.analysisId) {
        const nowIso = new Date().toISOString();
        setSessionHistory((prev) =>
          prev.map((entry) => {
            if (entry.analysisId !== activeEntry.analysisId) return entry;
            const nextDecisions = appendDecisionUnique(
              entry.decisions || [],
              createDecisionEntry(
                "decision",
                "Exported client-ready PDF brief",
                `Generated ${filename} (${totalPages} page${totalPages > 1 ? "s" : ""}).`,
                { relatedId: `pdf-${filename}` }
              )
            );
            return normalizeAnalysisEntry({
              ...entry,
              updatedAt: nowIso,
              decisions: nextDecisions,
            });
          })
        );
      }
      onShowToast(`Downloaded ${filename} (${totalPages} pages)`);
    } catch (err) {
      onShowToast(err?.message || "Failed to generate PDF report");
    } finally {
      setIsExportingPdf(false);
    }
  };

  const activeNavTitle =
    NAV_ITEMS.find((item) => item.id === activeTab)?.label || "Workspace";

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#10172A] flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:w-64 lg:flex-col lg:fixed lg:inset-y-0 bg-[#10172A] text-white border-r border-slate-800 z-30">
        <div className="flex h-16 items-center px-5 border-b border-white/10">
          <button
            type="button"
            onClick={onBackHome}
            className="focus:outline-none text-left"
          >
            <Logo dark />
          </button>
        </div>

        <nav className="flex-1 px-3 py-5 space-y-1.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => selectTab(item.id)}
                className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-all ${
                  isActive
                    ? "bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] text-white shadow-md shadow-[#7C3AED]/25"
                    : "text-slate-300 hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-white/10 space-y-3">
          <div className="rounded-xl bg-white/5 border border-white/10 p-3 text-xs">
            <div className="font-semibold text-slate-200 mb-1 flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              Core Rule
            </div>
            <p className="text-slate-400 leading-relaxed">
              Never convert assumptions into confirmed facts.
            </p>
          </div>

          {onOpenClientPortal && (
            <button
              type="button"
              onClick={() => onOpenClientPortal(activeEntry?.projectCode || "")}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-blue-400/30 bg-blue-500/10 px-3 py-2 text-xs font-semibold text-blue-200 hover:bg-blue-500/20 hover:text-white transition-colors"
            >
              <UserCheck className="h-3.5 w-3.5" />
              Open Client Portal
            </button>
          )}

          <button
            type="button"
            onClick={onBackHome}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/5 px-3 py-2 text-xs font-semibold text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Home
          </button>
        </div>
      </aside>

      {/* Mobile Sidebar Overlay */}
      {mobileNavOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Workspace navigation"
          className="fixed inset-0 z-50 lg:hidden flex"
        >
          <div
            className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm"
            onClick={() => {
              setMobileNavOpen(false);
              mobileOpenBtnRef.current?.focus();
            }}
          />
          <aside className="relative flex w-72 max-w-[80vw] flex-col bg-[#10172A] text-white shadow-2xl z-10">
            <div className="flex h-16 items-center justify-between px-5 border-b border-white/10">
              <Logo dark />
              <button
                ref={mobileCloseBtnRef}
                type="button"
                onClick={() => {
                  setMobileNavOpen(false);
                  mobileOpenBtnRef.current?.focus();
                }}
                className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10"
                aria-label="Close navigation"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="flex-1 px-3 py-5 space-y-1.5">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      selectTab(item.id);
                      setMobileNavOpen(false);
                    }}
                    className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-all ${
                      isActive
                        ? "bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] text-white"
                        : "text-slate-300 hover:bg-white/10 hover:text-white"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </nav>
            <div className="p-4 border-t border-white/10">
              <button
                type="button"
                onClick={() => {
                  setMobileNavOpen(false);
                  onBackHome();
                }}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/5 px-3 py-2.5 text-xs font-semibold text-slate-200"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Back to Home
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0">
        {/* Workspace Top Header */}
        <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur-md">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3 min-w-0">
              <button
                ref={mobileOpenBtnRef}
                type="button"
                onClick={() => setMobileNavOpen(true)}
                className="lg:hidden rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-100"
                aria-label="Open navigation"
                aria-expanded={mobileNavOpen}
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="min-w-0">
                <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  BriefReady Workspace
                </div>
                <h1 className="text-lg sm:text-xl font-extrabold text-[#10172A] truncate">
                  {activeNavTitle}
                </h1>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 sm:gap-3">
              {healthInfo && (
                <div
                  title={healthInfo.provider_info}
                  className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-[#F8FAFC] px-3 py-1.5 text-xs font-medium text-slate-600"
                >
                  {healthInfo.analysis_mode === "llm" ? (
                    <Bot className="h-3.5 w-3.5 text-[#7C3AED]" />
                  ) : (
                    <Cpu className="h-3.5 w-3.5 text-slate-500" />
                  )}
                  <span className="truncate max-w-[180px]">
                    {healthInfo.provider_info}
                  </span>
                </div>
              )}

              {analysisResult && activeTab === "analyze" && (
                <button
                  type="button"
                  onClick={handleExportPdf}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 sm:px-3.5 py-2 text-xs sm:text-sm font-semibold text-[#10172A] hover:bg-slate-50 transition-colors"
                >
                  <Download className="h-4 w-4 text-[#7C3AED]" />
                  <span className="hidden sm:inline">Download Client-Ready PDF</span>
                  <span className="sm:hidden">PDF</span>
                </button>
              )}

              <button
                type="button"
                onClick={() => handleStartNewAnalysis("")}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2 text-xs sm:text-sm font-semibold text-white shadow-sm hover:brightness-110 transition-all"
              >
                <PlusCircle className="h-4 w-4" />
                <span>New Analysis</span>
              </button>
            </div>
          </div>
        </header>

        {/* Main Workspace Body */}
        <main className="flex-1 mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8 space-y-8">
          {/* VIEW 1: OVERVIEW */}
          {activeTab === "overview" && (
            <div className="space-y-6 animate-fadeInUp">
              <div className="rounded-2xl bg-gradient-to-br from-[#10172A] via-[#172554] to-[#312E81] p-6 sm:p-8 text-white shadow-xl">
                <div className="max-w-2xl space-y-4">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-blue-200 border border-white/15">
                    <Sparkles className="h-3.5 w-3.5 text-[#A78BFA]" />
                    Requirement Clarification Workspace
                  </span>
                  <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight">
                    Don&apos;t start building on assumptions. Start with clarity.
                  </h2>
                  <p className="text-sm sm:text-base text-slate-300 leading-relaxed">
                    Paste any client project message to extract confirmed facts
                    with verbatim evidence, flag unclear wording, spot missing
                    scope, and generate an editable brief, checklist, and client
                    clarification questions.
                  </p>
                  <div className="pt-1 flex flex-wrap gap-3">
                    <button
                      type="button"
                      onClick={() => handleStartNewAnalysis("")}
                      className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-5 py-3 text-sm font-semibold text-white shadow-glow hover:brightness-110 transition-all"
                    >
                      Start New Analysis
                      <ArrowRight className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              </div>

              {/* Connected Client & Creator Project Inbox */}
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <Inbox className="h-4 w-4 text-[#7C3AED]" />
                      <h3 className="text-base font-extrabold text-[#10172A]">
                        Connected Client &amp; Creator Inbox
                      </h3>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Open requests submitted from the Client Portal, review
                      Client clarification answers, or load any Project Code.
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        handleOpenConnectedProject(inboxLookupCode, true);
                      }}
                      className="flex items-center gap-1.5"
                    >
                      <input
                        type="text"
                        aria-label="Load project by code"
                        value={inboxLookupCode}
                        onChange={(e) =>
                          setInboxLookupCode(e.target.value.toUpperCase())
                        }
                        placeholder="BR-XXXXXX"
                        className="w-28 rounded-lg border border-slate-200 bg-[#F8FAFC] px-2.5 py-1.5 font-mono text-xs uppercase text-[#10172A]"
                      />
                      <button
                        type="submit"
                        disabled={!inboxLookupCode.trim() || isSyncingProject}
                        className="rounded-lg border border-slate-200 bg-[#F8FAFC] px-2.5 py-1.5 text-xs font-semibold text-[#10172A] hover:bg-slate-100 disabled:opacity-50"
                      >
                        Load Code
                      </button>
                    </form>
                    <button
                      type="button"
                      onClick={refreshConnectedInbox}
                      disabled={isLoadingInbox}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <RefreshCw
                        className={`h-3.5 w-3.5 ${
                          isLoadingInbox ? "animate-spin" : ""
                        }`}
                      />
                      Refresh
                    </button>
                    {onOpenClientPortal && (
                      <button
                        type="button"
                        onClick={() => onOpenClientPortal("")}
                        className="inline-flex items-center gap-1 rounded-lg bg-[#10172A] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#172554]"
                      >
                        <UserCheck className="h-3.5 w-3.5" />
                        Client Portal
                      </button>
                    )}
                  </div>
                </div>

                {connectedProjects.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-300 bg-[#F8FAFC] p-6 text-center text-xs text-slate-500">
                    No Client Portal submissions yet. Submit a project from the{" "}
                    <button
                      type="button"
                      onClick={() => onOpenClientPortal && onOpenClientPortal("")}
                      className="font-semibold text-[#7C3AED] underline"
                    >
                      Client Portal
                    </button>{" "}
                    or share a Workspace analysis to connect Client and Creator
                    Q&amp;A.
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {connectedProjects.map((proj) => (
                      <button
                        key={proj.project_code}
                        type="button"
                        onClick={() =>
                          handleOpenConnectedProject(proj.project_code, true)
                        }
                        className="w-full text-left rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 hover:bg-white hover:border-[#7C3AED]/40 transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="rounded-md bg-[#10172A] px-2 py-0.5 font-mono text-[11px] font-bold text-white">
                              {proj.project_code}
                            </span>
                            <span className="text-sm font-bold text-[#10172A] truncate">
                              {proj.project_title}
                            </span>
                          </div>
                          <p className="text-xs text-slate-600 truncate">
                            &ldquo;{proj.original_request}&rdquo;
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2 shrink-0 text-[11px] font-bold">
                          <span className="rounded-md bg-blue-100 text-blue-800 px-2 py-1">
                            {proj.status}
                          </span>
                          <span className="rounded-md bg-emerald-100 text-emerald-800 px-2 py-1">
                            {proj.answered_count}/{proj.total_questions} Answered
                          </span>
                          {proj.document_count > 0 && (
                            <span className="rounded-md bg-sky-100 text-sky-800 px-2 py-1">
                              {proj.document_count} Doc{proj.document_count > 1 ? "s" : ""}
                            </span>
                          )}
                          {proj.decision && (
                            <span className="rounded-md bg-violet-100 text-[#7C3AED] px-2 py-1">
                              {proj.decision}
                            </span>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Quick Launch Sample Requests */}
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <h3 className="text-base font-extrabold text-[#10172A] mb-1">
                  Test With Realistic Client Requests
                </h3>
                <p className="text-xs sm:text-sm text-slate-500 mb-4">
                  Select a sample below to pre-load it into the analyser.
                </p>
                <div className="grid gap-3 md:grid-cols-3">
                  {SAMPLE_REQUESTS.map((sample) => (
                    <button
                      key={sample.id}
                      type="button"
                      onClick={() => handleStartNewAnalysis(sample.text)}
                      className="text-left rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 hover:border-[#7C3AED]/40 hover:bg-white hover:shadow-md transition-all group"
                    >
                      <div className="flex items-center justify-between mb-1.5">
                        <span className="text-xs font-bold uppercase tracking-wider text-[#7C3AED]">
                          {sample.label}
                        </span>
                        <ArrowRight className="h-3.5 w-3.5 text-slate-400 group-hover:text-[#7C3AED] transition-colors" />
                      </div>
                      <p className="text-xs sm:text-sm text-slate-700 leading-relaxed">
                        &ldquo;{sample.text}&rdquo;
                      </p>
                    </button>
                  ))}
                </div>
              </div>

              {/* Current Session Analyses */}
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <div className="flex items-center justify-between mb-4">
                  <div>
                    <h3 className="text-base font-extrabold text-[#10172A]">
                      Current Session Analyses
                    </h3>
                    <p className="text-xs text-slate-500">
                      Analyses you run in this session stay accessible here
                      with your edits.
                    </p>
                  </div>
                </div>

                {sessionHistory.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-300 bg-[#F8FAFC] p-8 text-center">
                    <Clock className="mx-auto h-7 w-7 text-slate-400 mb-2" />
                    <p className="text-sm font-semibold text-slate-700">
                      No analyses run in this session yet
                    </p>
                    <p className="text-xs text-slate-500 mt-1 mb-4">
                      Click &ldquo;New Analysis&rdquo; to evaluate your first client
                      request.
                    </p>
                    <button
                      type="button"
                      onClick={() => handleStartNewAnalysis("")}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-[#10172A] px-4 py-2 text-xs font-semibold text-white hover:bg-[#172554]"
                    >
                      Go to New Analysis
                    </button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {sessionHistory.map((entry) => (
                      <button
                        key={entry.analysisId}
                        type="button"
                        onClick={() => handleOpenHistoryItem(entry)}
                        className="w-full text-left rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 hover:bg-white hover:border-[#7C3AED]/40 transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <div className="text-xs text-slate-500 font-mono mb-1">
                            Analysed at {entry.timestamp}
                          </div>
                          <p className="text-sm font-semibold text-[#10172A] truncate">
                            &ldquo;{entry.request}&rdquo;
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2 shrink-0 text-xs font-bold">
                          <span className="rounded-md bg-emerald-100 text-emerald-800 px-2 py-1">
                            {entry.result.confirmed.length} Confirmed
                          </span>
                          <span className="rounded-md bg-amber-100 text-amber-800 px-2 py-1">
                            {entry.result.unclear.length} Unclear
                          </span>
                          <span className="rounded-md bg-rose-100 text-rose-800 px-2 py-1">
                            {entry.result.missing.length} Missing
                          </span>
                          {(entry.scopeChecks || []).length > 0 && (
                            <span className="rounded-md bg-violet-100 text-[#7C3AED] px-2 py-1">
                              {entry.scopeChecks.length} Scope Check
                              {entry.scopeChecks.length > 1 ? "s" : ""}
                            </span>
                          )}
                          {(entry.result?.uploaded_documents || []).length > 0 && (
                            <span className="rounded-md bg-sky-100 text-sky-800 px-2 py-1">
                              {entry.result.uploaded_documents.length} Doc
                              {entry.result.uploaded_documents.length > 1 ? "s" : ""}
                            </span>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* VIEW 2: NEW ANALYSIS & FULL RESULTS */}
          {activeTab === "analyze" && (
            <div className="space-y-8">
              <RequestInput
                value={requestText}
                documents={uploadedDocuments}
                onChange={setRequestText}
                onDocumentsChange={setUploadedDocuments}
                onAnalyze={handleAnalyze}
                isLoading={isLoading}
                error={error}
              />

              {analysisResult && (
                <div id="results-anchor" className="space-y-8">
                  {/* Connected Client <-> Creator Sync Bar */}
                  <div className="rounded-2xl border border-blue-200/80 bg-gradient-to-r from-slate-900 via-[#172554] to-[#1E1B4B] px-5 py-4 text-white shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/10 border border-white/15">
                        <Link2 className="h-4 w-4 text-blue-300" />
                      </div>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-extrabold uppercase tracking-wider text-blue-200">
                            Connected Client &amp; Creator Workflow
                          </span>
                          {activeEntry?.projectCode && (
                            <span className="rounded-md bg-white/15 px-2 py-0.5 font-mono text-xs font-bold text-white">
                              {activeEntry.projectCode}
                            </span>
                          )}
                          {activeEntry?.connectedStatus && (
                            <span className="rounded-full bg-emerald-500/20 border border-emerald-400/30 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-200">
                              {activeEntry.connectedStatus}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-slate-300 mt-0.5">
                          {activeEntry?.projectCode
                            ? "Share the Client Portal link so your client can submit clarification answers, then sync them directly into this workspace."
                            : "Publish this analysis to generate a shareable Client Portal link & Project Code for two-way Q&A."}
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={handlePublishOrSyncConnected}
                        disabled={isSyncingProject}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3.5 py-2 text-xs font-bold text-[#10172A] hover:bg-blue-50 transition-colors disabled:opacity-60"
                      >
                        <RefreshCw
                          className={`h-3.5 w-3.5 ${
                            isSyncingProject ? "animate-spin" : ""
                          }`}
                        />
                        <span>
                          {activeEntry?.projectCode
                            ? "Sync Client Answers"
                            : "Share Client Q&A Link"}
                        </span>
                      </button>

                      {activeEntry?.projectCode && (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              if (typeof window !== "undefined") {
                                onCopyText(
                                  `${window.location.origin}/#/client/${activeEntry.projectCode}`,
                                  `Copied Client Portal link (${activeEntry.projectCode})`
                                );
                              }
                            }}
                            className="inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/10 px-3 py-2 text-xs font-semibold text-white hover:bg-white/20"
                          >
                            <Copy className="h-3.5 w-3.5" />
                            Copy Client Link
                          </button>
                          {onOpenClientPortal && (
                            <button
                              type="button"
                              onClick={() =>
                                onOpenClientPortal(activeEntry.projectCode)
                              }
                              className="inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/10 px-3 py-2 text-xs font-semibold text-white hover:bg-white/20"
                            >
                              <ExternalLink className="h-3.5 w-3.5" />
                              Client View
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </div>

                  <ResultsDashboard
                    result={analysisResult}
                    questionAnswers={activeEntry?.questionAnswers || {}}
                    onCopyText={onCopyText}
                    onResetInput={() => handleStartNewAnalysis("")}
                    onExportPdf={handleExportPdf}
                  />

                  {/* Output Studio Navigation Pills */}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
                    <div>
                      <h3 className="text-lg font-extrabold text-[#10172A]">
                        Actionable Project Deliverables &amp; Client Pack
                      </h3>
                      <p className="text-xs text-slate-500">
                        Edit any section inline and copy directly into your
                        client proposal or email.
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {[
                        { id: "all", label: "All Sections" },
                        { id: "brief", label: "Project Brief" },
                        { id: "checklist", label: "Deliverables" },
                        { id: "questions", label: "Client Questions" },
                        { id: "scope-check", label: "Scope Creep Check" },
                        { id: "negotiation", label: "Negotiation Assistant" },
                        { id: "history", label: "Decision History" },
                      ].map((tab) => (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => setOutputSectionFilter(tab.id)}
                          className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition-colors ${
                            outputSectionFilter === tab.id
                              ? "bg-[#10172A] text-white"
                              : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-50"
                          }`}
                        >
                          {tab.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  {(outputSectionFilter === "all" ||
                    outputSectionFilter === "brief") && (
                    <ProjectBriefPanel
                      brief={analysisResult.project_brief}
                      onSaveBrief={handleSaveBrief}
                      onCopyText={onCopyText}
                      onExportPdf={handleExportPdf}
                    />
                  )}

                  <div
                    className={`grid gap-6 ${
                      outputSectionFilter === "all" ? "lg:grid-cols-12" : ""
                    }`}
                  >
                    {(outputSectionFilter === "all" ||
                      outputSectionFilter === "checklist") && (
                      <div
                        className={
                          outputSectionFilter === "all" ? "lg:col-span-5" : ""
                        }
                      >
                        <DeliverablesChecklist
                          deliverables={analysisResult.deliverables}
                          onUpdateDeliverables={handleUpdateDeliverables}
                          onCopyText={onCopyText}
                        />
                      </div>
                    )}

                    {(outputSectionFilter === "all" ||
                      outputSectionFilter === "questions") && (
                      <div
                        className={
                          outputSectionFilter === "all" ? "lg:col-span-7" : ""
                        }
                      >
                        <ClarificationQuestionsPanel
                          questions={analysisResult.clarification_questions}
                          analysisId={activeEntry?.analysisId || activeAnalysisId}
                          onUpdateQuestions={handleUpdateQuestions}
                          onRecordAnswer={handleRecordAnswer}
                          onDeleteAnswer={handleDeleteAnswer}
                          onCopyText={onCopyText}
                        />
                      </div>
                    )}
                  </div>

                  {(outputSectionFilter === "all" ||
                    outputSectionFilter === "scope-check") &&
                    activeEntry && (
                      <ScopeCreepPanel
                        activeEntry={activeEntry}
                        savedAnalyses={sessionHistory}
                        onSelectBaseline={handleOpenHistoryItem}
                        onRunScopeCheck={handleRunScopeCheck}
                        onCopyText={onCopyText}
                      />
                    )}

                  {(outputSectionFilter === "all" ||
                    outputSectionFilter === "negotiation") &&
                    activeEntry && (
                      <NegotiationAssistantPanel
                        activeEntry={activeEntry}
                        onGenerateDraft={handleGenerateNegotiation}
                        onSaveDraftEdits={handleSaveNegotiationDraftEdits}
                        onCopyText={onCopyText}
                      />
                    )}

                  {(outputSectionFilter === "all" ||
                    outputSectionFilter === "history") &&
                    activeEntry && (
                      <DecisionHistoryPanel
                        analysisId={activeEntry.analysisId}
                        decisions={activeEntry.decisions || []}
                        onAddDecision={handleAddCustomDecision}
                        onCopyText={onCopyText}
                      />
                    )}
                </div>
              )}
            </div>
          )}

          {/* VIEW 3: HOW IT WORKS */}
          {activeTab === "how-it-works" && (
            <div className="space-y-6 animate-fadeInUp">
              <div className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm space-y-6">
                <div>
                  <span className="inline-block rounded-full bg-blue-50 px-3 py-1 text-xs font-bold uppercase tracking-wider text-[#3B82F6] border border-blue-200 mb-2">
                    Methodology
                  </span>
                  <h2 className="text-2xl font-extrabold text-[#10172A]">
                    How BriefReady Analyses Client Requests
                  </h2>
                  <p className="mt-2 text-sm sm:text-base text-slate-600 max-w-3xl">
                    BriefReady prevents costly scope misunderstandings by
                    auditing raw client messages before estimation or coding
                    begins.
                  </p>
                </div>

                <div className="grid gap-5 md:grid-cols-3">
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-5">
                    <div className="flex items-center gap-2 text-sm font-bold text-emerald-800 mb-2">
                      <CheckCircle2 className="h-4 w-4" />
                      1. Confirmed
                    </div>
                    <p className="text-xs sm:text-sm text-emerald-950/80 leading-relaxed">
                      Only facts, features, deliverables, timelines, or
                      constraints explicitly stated by the client—backed by a
                      verbatim quote from the original message.
                    </p>
                  </div>

                  <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-5">
                    <div className="flex items-center gap-2 text-sm font-bold text-amber-800 mb-2">
                      <AlertTriangle className="h-4 w-4" />
                      2. Unclear
                    </div>
                    <p className="text-xs sm:text-sm text-amber-950/80 leading-relaxed">
                      Subjective or ambiguous expressions like
                      &ldquo;modern&rdquo;, &ldquo;simple&rdquo;,
                      &ldquo;user-friendly&rdquo;, or &ldquo;ASAP&rdquo; that
                      need measurable acceptance criteria.
                    </p>
                  </div>

                  <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-5">
                    <div className="flex items-center gap-2 text-sm font-bold text-rose-800 mb-2">
                      <XCircle className="h-4 w-4" />
                      3. Missing
                    </div>
                    <p className="text-xs sm:text-sm text-rose-950/80 leading-relaxed">
                      Essential scope details not supplied at all—such as
                      payment providers, page counts, user roles, exact launch
                      dates, and asset responsibilities.
                    </p>
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 text-sm font-bold text-[#10172A]">
                      <Quote className="h-4 w-4 text-[#7C3AED]" />
                      Strict Evidence Verification Layer
                    </div>
                    <p className="text-xs sm:text-sm text-slate-600">
                      Every Confirmed and Unclear item is verified by the
                      backend to confirm its evidence phrase appears verbatim in
                      your input text. Unavailable brief fields always remain
                      &ldquo;To be confirmed.&rdquo;
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleStartNewAnalysis("")}
                    className="shrink-0 inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-5 py-2.5 text-xs font-semibold text-white"
                  >
                    Try It Now
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* VIEW 4: ABOUT BRIEFREADY */}
          {activeTab === "about" && (
            <div className="space-y-6 animate-fadeInUp">
              <div className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm space-y-6">
                <div className="space-y-2">
                  <span className="inline-block rounded-full bg-violet-50 px-3 py-1 text-xs font-bold uppercase tracking-wider text-[#7C3AED] border border-violet-200">
                    About BriefReady
                  </span>
                  <h2 className="text-2xl font-extrabold text-[#10172A]">
                    Don&apos;t start building on assumptions. Start with clarity.
                  </h2>
                  <p className="text-sm sm:text-base text-slate-600 leading-relaxed max-w-3xl">
                    BriefReady is an AI-Powered Project Requirement Clarification
                    System built for freelancers, software engineers, agencies,
                    and project managers. Instead of guessing what a client
                    meant, BriefReady transforms raw requests into transparent,
                    evidence-backed clarity.
                  </p>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-5 space-y-2">
                    <div className="flex items-center gap-2 text-sm font-bold text-[#10172A]">
                      <FileText className="h-4 w-4 text-[#7C3AED]" />
                      Core Engineering Principle
                    </div>
                    <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">
                      Never convert assumptions into confirmed facts. Preserve
                      original client wording and keep every unverified detail
                      explicitly marked &ldquo;To be confirmed.&rdquo;
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-5 space-y-2">
                    <div className="flex items-center gap-2 text-sm font-bold text-[#10172A]">
                      <ClipboardCheck className="h-4 w-4 text-emerald-600" />
                      Transparent AI + Fallback Architecture
                    </div>
                    <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">
                      Powered by a FastAPI + Pydantic backend with structured
                      LLM extraction and a transparent rule-based NLP fallback
                      when no external LLM API key is configured.
                    </p>
                  </div>
                </div>

                <div className="pt-2">
                  <button
                    type="button"
                    onClick={() => handleStartNewAnalysis("")}
                    className="inline-flex items-center gap-2 rounded-xl bg-[#10172A] px-5 py-3 text-sm font-semibold text-white hover:bg-[#172554] transition-colors"
                  >
                    Launch Requirement Analyser
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
