import React, { useEffect, useRef, useState } from "react";
import LandingPage from "./components/LandingPage";
import Workspace from "./components/Workspace";
import ClientPortal from "./components/ClientPortal";
import Toast from "./components/Toast";
import { copyTextToClipboard } from "./utils/clipboard";

const VALID_WORKSPACE_TABS = new Set([
  "overview",
  "analyze",
  "how-it-works",
  "about",
]);

function parseHashRoute() {
  if (typeof window === "undefined") {
    return { view: "landing", tab: "analyze", projectCode: "" };
  }
  const hash = (window.location.hash || "").replace(/^#/, "");
  if (hash.startsWith("/workspace")) {
    const parts = hash.split("/").filter(Boolean);
    const candidateTab = parts[1] || "analyze";
    const candidateCode = (parts[2] || "").toUpperCase();
    return {
      view: "workspace",
      tab: VALID_WORKSPACE_TABS.has(candidateTab) ? candidateTab : "analyze",
      projectCode: candidateCode,
    };
  }
  if (hash.startsWith("/client")) {
    const parts = hash.split("/").filter(Boolean);
    return {
      view: "client",
      tab: "analyze",
      projectCode: (parts[1] || "").toUpperCase(),
    };
  }
  return { view: "landing", tab: "analyze", projectCode: "" };
}

export default function App() {
  const initialRoute = parseHashRoute();
  const [view, setView] = useState(initialRoute.view);
  const [workspaceTab, setWorkspaceTab] = useState(initialRoute.tab);
  const [activeProjectCode, setActiveProjectCode] = useState(initialRoute.projectCode);
  const [prefillPrompt, setPrefillPrompt] = useState("");
  const [toastMessage, setToastMessage] = useState("");
  const toastTimerRef = useRef(null);

  useEffect(() => {
    const handleHashChange = () => {
      const next = parseHashRoute();
      setView(next.view);
      setWorkspaceTab(next.tab);
      setActiveProjectCode(next.projectCode);
    };
    window.addEventListener("hashchange", handleHashChange);
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, []);

  const showToast = (msg) => {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
    }
    setToastMessage(msg);
    toastTimerRef.current = setTimeout(() => {
      setToastMessage("");
      toastTimerRef.current = null;
    }, 2400);
  };

  const handleCopyText = async (text, feedbackMessage = "Copied to clipboard") => {
    const ok = await copyTextToClipboard(text);
    if (ok) {
      showToast(feedbackMessage);
    }
    return ok;
  };

  const handleLaunchWorkspace = (tab = "analyze", prompt = "", projectCode = "") => {
    const safeTab = VALID_WORKSPACE_TABS.has(tab) ? tab : "analyze";
    const cleanCode = String(projectCode || "").trim().toUpperCase();
    setWorkspaceTab(safeTab);
    setPrefillPrompt(prompt);
    setActiveProjectCode(cleanCode);
    setView("workspace");
    if (typeof window !== "undefined") {
      const targetHash = cleanCode
        ? `#/workspace/${safeTab}/${cleanCode}`
        : `#/workspace/${safeTab}`;
      if (window.location.hash !== targetHash) {
        window.location.hash = targetHash;
      }
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleOpenClientPortal = (projectCode = "") => {
    const cleanCode = String(projectCode || "").trim().toUpperCase();
    setActiveProjectCode(cleanCode);
    setView("client");
    if (typeof window !== "undefined") {
      const targetHash = cleanCode ? `#/client/${cleanCode}` : "#/client";
      if (window.location.hash !== targetHash) {
        window.location.hash = targetHash;
      }
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleTabChange = (nextTab) => {
    const safeTab = VALID_WORKSPACE_TABS.has(nextTab) ? nextTab : "analyze";
    setWorkspaceTab(safeTab);
    if (typeof window !== "undefined") {
      const targetHash = `#/workspace/${safeTab}`;
      if (window.location.hash !== targetHash) {
        window.location.hash = targetHash;
      }
    }
  };

  const handleBackHome = () => {
    setView("landing");
    setActiveProjectCode("");
    if (typeof window !== "undefined" && window.location.hash !== "#/") {
      window.location.hash = "#/";
    }
  };

  return (
    <>
      {view === "landing" ? (
        <LandingPage
          onLaunchWorkspace={handleLaunchWorkspace}
          onOpenClientPortal={() => handleOpenClientPortal("")}
        />
      ) : view === "client" ? (
        <ClientPortal
          initialProjectCode={activeProjectCode}
          onOpenCreatorWorkspace={(code) =>
            handleLaunchWorkspace(code ? "analyze" : "overview", "", code)
          }
          onBackHome={handleBackHome}
          onCopyText={handleCopyText}
          onShowToast={showToast}
        />
      ) : (
        <Workspace
          initialTab={workspaceTab}
          initialPrompt={prefillPrompt}
          initialProjectCode={activeProjectCode}
          onTabChange={handleTabChange}
          onOpenClientPortal={handleOpenClientPortal}
          onBackHome={handleBackHome}
          onCopyText={handleCopyText}
          onShowToast={showToast}
        />
      )}
      <Toast message={toastMessage} />
    </>
  );
}
