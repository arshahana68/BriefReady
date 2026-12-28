import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  HelpCircle,
  Layers,
  Menu,
  MessageSquareWarning,
  Quote,
  SearchCheck,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import Logo from "./Logo";
import { LANDING_PREVIEW_SAMPLES } from "../data/samples";

// Play cinematic hero entrance once per full page load
let hasPlayedLandingOpening = false;

const HERO_HEADLINE_LEAD = ["Turn", "Unclear", "Ideas", "Into"];
const HERO_HEADLINE_ACCENT = ["Clear", "Project", "Briefs."];

const HERO_PARTICLES = [
  { id: "p1", top: "18%", left: "9%", size: 12, delay: "0s", dur: "7.5s", color: "rgba(167, 139, 250, 0.85)" },
  { id: "p2", top: "70%", left: "15%", size: 10, delay: "0.7s", dur: "8.5s", color: "rgba(96, 165, 250, 0.8)" },
  { id: "p3", top: "24%", left: "46%", size: 14, delay: "0.3s", dur: "9.5s", color: "rgba(192, 132, 252, 0.78)" },
  { id: "p4", top: "78%", left: "52%", size: 11, delay: "1.1s", dur: "8s", color: "rgba(59, 130, 246, 0.8)" },
  { id: "p5", top: "15%", left: "84%", size: 13, delay: "0.5s", dur: "9s", color: "rgba(167, 139, 250, 0.85)" },
  { id: "p6", top: "64%", left: "90%", size: 10, delay: "1.3s", dur: "7s", color: "rgba(96, 165, 250, 0.82)" },
];

export default function LandingPage({
  onLaunchWorkspace,
  onOpenClientPortal,
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activePreviewId, setActivePreviewId] = useState(LANDING_PREVIEW_SAMPLES[0].id);
  const [playEntrance] = useState(() => !hasPlayedLandingOpening);
  const mobileToggleBtnRef = useRef(null);

  // Set played flag only after entrance finishes so React StrictMode dev double-mount does not cancel it
  useEffect(() => {
    const timer = window.setTimeout(() => {
      hasPlayedLandingOpening = true;
    }, 2400);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setMobileMenuOpen(false);
        mobileToggleBtnRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileMenuOpen]);

  const activePreview =
    LANDING_PREVIEW_SAMPLES.find((item) => item.id === activePreviewId) ||
    LANDING_PREVIEW_SAMPLES[0];

  const scrollToSection = (id) => {
    setMobileMenuOpen(false);
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: "smooth" });
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#10172A]">
      <style>{`
        @keyframes brHeroIlluminate {
          0% {
            opacity: 0;
            transform: scale(0.84);
          }
          100% {
            opacity: 1;
            transform: scale(1);
          }
        }
        @keyframes brGradientShift {
          0% {
            background-position: 0% 50%;
          }
          50% {
            background-position: 100% 50%;
          }
          100% {
            background-position: 0% 50%;
          }
        }
        @keyframes brAmbientDrift {
          0% {
            transform: translate3d(-40px, -24px, 0) scale(0.96);
          }
          50% {
            transform: translate3d(52px, 34px, 0) scale(1.16);
          }
          100% {
            transform: translate3d(-24px, 42px, 0) scale(1.04);
          }
        }
        @keyframes brAmbientDriftAlt {
          0% {
            transform: translate3d(42px, 26px, 0) scale(0.98);
          }
          50% {
            transform: translate3d(-56px, -32px, 0) scale(1.15);
          }
          100% {
            transform: translate3d(24px, -24px, 0) scale(1.05);
          }
        }
        @keyframes brLogoReveal {
          0% {
            opacity: 0;
            transform: scale(0.76) translateY(-6px);
          }
          65% {
            opacity: 1;
            transform: scale(1.04) translateY(0);
          }
          100% {
            opacity: 1;
            transform: scale(1) translateY(0);
          }
        }
        @keyframes brWordReveal {
          0% {
            opacity: 0;
            transform: translate3d(0, 24px, 0) scale(0.95);
          }
          100% {
            opacity: 1;
            transform: translate3d(0, 0, 0) scale(1);
          }
        }
        @keyframes brFadeSlideUp {
          0% {
            opacity: 0;
            transform: translate3d(0, 26px, 0);
          }
          100% {
            opacity: 1;
            transform: translate3d(0, 0, 0);
          }
        }
        @keyframes brPreviewCardIn {
          0% {
            opacity: 0;
            transform: translate3d(0, 32px, 0) scale(0.94);
          }
          100% {
            opacity: 1;
            transform: translate3d(0, 0, 0) scale(1);
          }
        }
        @keyframes brParticleFloat {
          0%, 100% {
            transform: translate3d(0, 0, 0) scale(0.92);
            opacity: 0.45;
          }
          50% {
            transform: translate3d(14px, -30px, 0) scale(1.3);
            opacity: 1;
          }
        }
        @keyframes brRingSpin {
          from {
            transform: rotate(0deg);
          }
          to {
            transform: rotate(360deg);
          }
        }
        @keyframes brCardFloat {
          0%, 100% {
            transform: translate3d(0, 0, 0);
          }
          50% {
            transform: translate3d(0, -10px, 0);
          }
        }
        @keyframes brScanBeam {
          0% {
            transform: translateX(-130%);
            opacity: 0;
          }
          25% {
            opacity: 0.85;
          }
          75% {
            opacity: 0.85;
          }
          100% {
            transform: translateX(260%);
            opacity: 0;
          }
        }
        @keyframes brChipGlow {
          0%, 100% {
            box-shadow: 0 0 0 0 rgba(167, 139, 250, 0);
          }
          50% {
            box-shadow: 0 0 18px 2px rgba(167, 139, 250, 0.45);
          }
        }

        .br-anim-active .br-hero-illuminate {
          animation: brHeroIlluminate 1.15s cubic-bezier(0.22, 1, 0.36, 1) 0.1s both;
        }
        .br-gradient-flow {
          background-size: 200% 200%;
          animation: brGradientShift 12s ease-in-out infinite;
        }
        .br-ambient-a {
          animation: brAmbientDrift 11s ease-in-out infinite alternate;
          will-change: transform;
        }
        .br-ambient-b {
          animation: brAmbientDriftAlt 13s ease-in-out infinite alternate;
          will-change: transform;
        }
        .br-anim-active .br-logo-reveal {
          animation: brLogoReveal 0.8s cubic-bezier(0.22, 1, 0.36, 1) 0.1s both;
        }
        .br-anim-active .br-word-reveal {
          display: inline-block;
          animation: brWordReveal 0.6s cubic-bezier(0.22, 1, 0.36, 1) both;
        }
        .br-anim-active .br-stagger-fade {
          animation: brFadeSlideUp 0.68s cubic-bezier(0.22, 1, 0.36, 1) both;
        }
        .br-anim-active .br-preview-enter {
          animation: brPreviewCardIn 0.85s cubic-bezier(0.22, 1, 0.36, 1) 0.78s both;
        }
        .br-particle-float {
          animation: brParticleFloat var(--dur, 8s) ease-in-out var(--delay, 0s) infinite;
          will-change: transform, opacity;
        }
        .br-ring-slow {
          animation: brRingSpin 32s linear infinite;
          will-change: transform;
        }
        .br-preview-float {
          animation: brCardFloat 5.5s ease-in-out 1.7s infinite;
          will-change: transform;
        }
        .br-scan-beam {
          animation: brScanBeam 4s ease-in-out 1.4s infinite;
          will-change: transform, opacity;
        }
        .br-chip-pulse {
          animation: brChipGlow 3.2s ease-in-out 1.5s infinite;
        }

        @media (prefers-reduced-motion: reduce) {
          .br-hero-illuminate,
          .br-gradient-flow,
          .br-ambient-a,
          .br-ambient-b,
          .br-logo-reveal,
          .br-word-reveal,
          .br-stagger-fade,
          .br-preview-enter,
          .br-particle-float,
          .br-ring-slow,
          .br-preview-float,
          .br-scan-beam,
          .br-chip-pulse {
            animation: none !important;
            opacity: 1 !important;
            transform: none !important;
            box-shadow: none !important;
          }
        }
      `}</style>

      <div className={playEntrance ? "br-anim-active" : ""}>
      {/* Sticky Glass Navbar */}
      <header className="sticky top-0 z-40 border-b border-slate-200/70 glass-nav">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          <button
            type="button"
            onClick={() => scrollToSection("home")}
            className="focus:outline-none br-logo-reveal"
          >
            <Logo />
          </button>

          <nav className="hidden md:flex items-center gap-8 text-sm font-medium text-slate-600">
            <button
              type="button"
              onClick={() => scrollToSection("home")}
              className="hover:text-[#7C3AED] transition-colors"
            >
              Home
            </button>
            <button
              type="button"
              onClick={() => scrollToSection("how-it-works")}
              className="hover:text-[#7C3AED] transition-colors"
            >
              How It Works
            </button>
            <button
              type="button"
              onClick={() => scrollToSection("features")}
              className="hover:text-[#7C3AED] transition-colors"
            >
              Features
            </button>
            <button
              type="button"
              onClick={() => scrollToSection("about")}
              className="hover:text-[#7C3AED] transition-colors"
            >
              About
            </button>
          </nav>

          <div className="hidden md:flex items-center gap-2.5">
            {onOpenClientPortal && (
              <button
                type="button"
                onClick={onOpenClientPortal}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-[#10172A] hover:bg-slate-50 transition-colors"
              >
                Client Portal
              </button>
            )}
            <button
              type="button"
              onClick={() => onLaunchWorkspace("analyze")}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-5 py-2.5 text-sm font-semibold text-white shadow-md shadow-[#7C3AED]/25 transition-all hover:scale-[1.02] hover:shadow-lg hover:shadow-[#7C3AED]/30 active:scale-[0.99]"
            >
              Launch Workspace
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>

          <button
            ref={mobileToggleBtnRef}
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            className="md:hidden rounded-lg p-2 text-slate-700 hover:bg-slate-100"
            aria-label="Toggle navigation menu"
            aria-expanded={mobileMenuOpen}
            aria-controls="landing-mobile-menu"
          >
            {mobileMenuOpen ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
          </button>
        </div>

        {/* Mobile Drawer */}
        {mobileMenuOpen && (
          <div
            id="landing-mobile-menu"
            role="navigation"
            aria-label="Mobile navigation"
            className="md:hidden border-t border-slate-200 bg-white px-4 py-4 space-y-3 shadow-lg"
          >
            <button
              type="button"
              onClick={() => scrollToSection("home")}
              className="block w-full text-left py-2 text-sm font-medium text-slate-700"
            >
              Home
            </button>
            <button
              type="button"
              onClick={() => scrollToSection("how-it-works")}
              className="block w-full text-left py-2 text-sm font-medium text-slate-700"
            >
              How It Works
            </button>
            <button
              type="button"
              onClick={() => scrollToSection("features")}
              className="block w-full text-left py-2 text-sm font-medium text-slate-700"
            >
              Features
            </button>
            <button
              type="button"
              onClick={() => scrollToSection("about")}
              className="block w-full text-left py-2 text-sm font-medium text-slate-700"
            >
              About
            </button>
            {onOpenClientPortal && (
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  onOpenClientPortal();
                }}
                className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-[#F8FAFC] px-5 py-3 text-sm font-semibold text-[#10172A]"
              >
                Client Portal
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                onLaunchWorkspace("analyze");
              }}
              className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-5 py-3 text-sm font-semibold text-white"
            >
              Launch Workspace
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        )}
      </header>

      {/* Hero Section */}
      <section
        id="home"
        className="relative overflow-hidden bg-[#080B12] text-white"
      >
        {/* Step 1 + Step 7: Deep #080B12 backdrop illuminates with subtle violet & blue radial lighting */}
        <div className="br-hero-illuminate absolute inset-0 pointer-events-none">
          <div
            className="br-gradient-flow absolute inset-0"
            style={{
              backgroundImage:
                "radial-gradient(ellipse 80% 65% at 20% 20%, rgba(124, 58, 237, 0.24), transparent 65%), radial-gradient(ellipse 75% 60% at 84% 25%, rgba(59, 130, 246, 0.20), transparent 64%), linear-gradient(135deg, #080B12 0%, #0E152B 48%, #13112B 78%, #080B12 100%)",
            }}
          />

          {/* Step 7: Slow continuously drifting subtle violet & blue ambient lighting orbs */}
          <div
            className="br-ambient-a absolute -top-24 -left-24 h-[28rem] w-[28rem] rounded-full blur-3xl"
            style={{
              background:
                "radial-gradient(circle, rgba(124, 58, 237, 0.34) 0%, rgba(124, 58, 237, 0) 70%)",
            }}
          />
          <div
            className="br-ambient-b absolute top-10 -right-24 h-[28rem] w-[28rem] rounded-full blur-3xl"
            style={{
              background:
                "radial-gradient(circle, rgba(59, 130, 246, 0.26) 0%, rgba(59, 130, 246, 0) 70%)",
            }}
          />
          <div
            className="br-ambient-a absolute -bottom-28 left-1/3 h-80 w-80 rounded-full blur-3xl"
            style={{
              animationDelay: "-5s",
              background:
                "radial-gradient(circle, rgba(139, 92, 246, 0.24) 0%, rgba(139, 92, 246, 0) 70%)",
            }}
          />

          {/* Step 2: Abstract orbital AI rings & soft glowing floating particles */}
          <div className="absolute inset-0 overflow-hidden" aria-hidden="true">
            <div
              className="br-ring-slow absolute -right-20 top-8 h-96 w-96 rounded-full"
              style={{ border: "1px solid rgba(167, 139, 250, 0.16)" }}
            />
            <div
              className="br-ring-slow absolute -right-8 top-20 h-72 w-72 rounded-full"
              style={{
                border: "1px solid rgba(96, 165, 250, 0.14)",
                animationDirection: "reverse",
                animationDuration: "24s",
              }}
            />
            {HERO_PARTICLES.map((pt) => (
              <div
                key={pt.id}
                className="br-particle-float absolute rounded-full"
                style={{
                  top: pt.top,
                  left: pt.left,
                  width: `${pt.size}px`,
                  height: `${pt.size}px`,
                  background: `radial-gradient(circle, #ffffff 0%, ${pt.color} 45%, transparent 75%)`,
                  boxShadow: `0 0 18px 2px ${pt.color}`,
                  "--delay": pt.delay,
                  "--dur": pt.dur,
                }}
              />
            ))}
          </div>
        </div>

        <div className="relative mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <div className="grid items-center gap-12 lg:grid-cols-12">
            {/* Hero Left Copy */}
            <div className="lg:col-span-6 space-y-7">
              <div
                className="br-stagger-fade inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-4 py-1.5 text-xs font-semibold tracking-wide text-blue-200 backdrop-blur-md"
                style={{ animationDelay: "0.24s" }}
              >
                <Sparkles className="h-3.5 w-3.5 text-[#A78BFA]" />
                <span>AI-Powered Requirement Clarification System</span>
              </div>

              {/* Step 4: Word-by-word animated headline */}
              <h1 className="text-4xl font-extrabold tracking-tight text-white sm:text-5xl lg:text-[3.4rem] lg:leading-[1.12]">
                {HERO_HEADLINE_LEAD.map((word, idx) => (
                  <React.Fragment key={word}>
                    <span
                      className="br-word-reveal"
                      style={{ animationDelay: `${0.36 + idx * 0.11}s` }}
                    >
                      {word}
                    </span>{" "}
                  </React.Fragment>
                ))}
                <span>
                  {HERO_HEADLINE_ACCENT.map((word, idx) => (
                    <React.Fragment key={word}>
                      <span
                        className="br-word-reveal bg-gradient-to-r from-[#A78BFA] via-[#60A5FA] to-[#34D399] bg-clip-text text-transparent"
                        style={{
                          animationDelay: `${
                            0.36 + (HERO_HEADLINE_LEAD.length + idx) * 0.11
                          }s`,
                        }}
                      >
                        {word}
                      </span>
                      {idx < HERO_HEADLINE_ACCENT.length - 1 ? " " : ""}
                    </React.Fragment>
                  ))}
                </span>
              </h1>

              {/* Step 5: Staggered fade-and-slide description & CTAs */}
              <p
                className="br-stagger-fade max-w-xl text-base leading-relaxed text-slate-300 sm:text-lg"
                style={{ animationDelay: "1.05s" }}
              >
                Stop guessing what your clients want. Let AI identify missing
                requirements, uncover unclear expectations and transform project
                requests into actionable briefs.
              </p>

              <div
                className="br-stagger-fade flex flex-col sm:flex-row items-stretch sm:items-center gap-4 pt-1"
                style={{ animationDelay: "1.22s" }}
              >
                <button
                  type="button"
                  onClick={() => onLaunchWorkspace("analyze")}
                  className="inline-flex items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-7 py-3.5 text-base font-semibold text-white shadow-glow transition-all hover:scale-[1.02] hover:brightness-110 active:scale-[0.99]"
                >
                  Analyse Your First Brief
                  <ArrowRight className="h-5 w-5" />
                </button>
                <button
                  type="button"
                  onClick={() => scrollToSection("how-it-works")}
                  className="inline-flex items-center justify-center gap-2 rounded-xl border border-white/20 bg-white/5 px-6 py-3.5 text-base font-semibold text-white backdrop-blur-md transition-all hover:bg-white/10"
                >
                  Explore How It Works
                </button>
              </div>

              <div
                className="br-stagger-fade flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs font-medium text-slate-300"
                style={{ animationDelay: "1.38s" }}
              >
                <span className="inline-flex items-center gap-1.5">
                  <ShieldCheck className="h-4 w-4 text-emerald-400" />
                  Zero fabricated assumptions
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Quote className="h-4 w-4 text-blue-400" />
                  Exact verbatim evidence
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <ClipboardCheck className="h-4 w-4 text-violet-400" />
                  Editable brief &amp; checklist
                </span>
              </div>
            </div>

            {/* Step 6: Right-side AI preview with floating depth, animated highlights & subtle glow */}
            <div className="lg:col-span-6 br-preview-enter">
              <div className="br-preview-float relative rounded-2xl border border-white/15 bg-white/[0.06] p-5 sm:p-6 shadow-2xl shadow-violet-950/50 backdrop-blur-xl overflow-hidden">
                {/* Visible sweeping AI light beam */}
                <div
                  className="br-scan-beam pointer-events-none absolute inset-y-0 left-0 w-1/3"
                  style={{
                    background:
                      "linear-gradient(90deg, transparent 0%, rgba(167, 139, 250, 0.16) 50%, transparent 100%)",
                  }}
                  aria-hidden="true"
                />

                <div className="relative flex items-center justify-between border-b border-white/10 pb-3.5 mb-4">
                  <div className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full bg-rose-400" />
                    <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
                    <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
                    <span className="ml-2 text-xs font-mono text-slate-300">
                      briefready-analyzer
                    </span>
                  </div>
                  <span className="br-chip-pulse rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300 border border-emerald-400/30">
                    Evidence Verified
                  </span>
                </div>

                {/* Client Input Card with highlighted tokens */}
                <div className="relative rounded-xl border border-white/10 bg-[#10172A]/90 p-4 mb-4">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                    Raw Client Message
                  </div>
                  <p className="text-sm sm:text-base text-slate-100 leading-relaxed">
                    &ldquo;Build a{" "}
                    <span className="br-chip-pulse rounded bg-amber-500/25 px-1.5 py-0.5 text-amber-200 border border-amber-400/40">
                      modern
                    </span>{" "}
                    <span className="rounded bg-emerald-500/25 px-1.5 py-0.5 text-emerald-200 border border-emerald-400/40">
                      e-commerce website
                    </span>{" "}
                    with{" "}
                    <span className="rounded bg-emerald-500/25 px-1.5 py-0.5 text-emerald-200 border border-emerald-400/40">
                      payment functionality
                    </span>
                    . Complete it{" "}
                    <span className="br-chip-pulse rounded bg-amber-500/25 px-1.5 py-0.5 text-amber-200 border border-amber-400/40">
                      ASAP
                    </span>
                    .&rdquo;
                  </p>
                </div>

                {/* Animated connector */}
                <div className="relative flex items-center justify-center my-2">
                  <div className="inline-flex items-center gap-2 rounded-full border border-[#7C3AED]/45 bg-[#7C3AED]/20 px-3 py-1 text-[11px] font-semibold text-violet-200 shadow-sm shadow-[#7C3AED]/25">
                    <Sparkles className="h-3 w-3 animate-spin" style={{ animationDuration: "6s" }} />
                    Classified into 3 Clarity Buckets
                  </div>
                </div>

                {/* 3 Output Buckets */}
                <div className="relative grid gap-3 sm:grid-cols-3 mt-3">
                  <div
                    className="br-stagger-fade rounded-xl border border-emerald-400/30 bg-emerald-500/10 p-3.5 transition-all duration-300 hover:-translate-y-0.5 hover:border-emerald-400/50"
                    style={{ animationDelay: "1.22s" }}
                  >
                    <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-300 mb-2">
                      <CheckCircle2 className="h-4 w-4" />
                      CONFIRMED (2)
                    </div>
                    <ul className="space-y-1.5 text-xs text-slate-200">
                      <li>• E-commerce website</li>
                      <li>• Payment functionality</li>
                    </ul>
                  </div>

                  <div
                    className="br-stagger-fade rounded-xl border border-amber-400/30 bg-amber-500/10 p-3.5 transition-all duration-300 hover:-translate-y-0.5 hover:border-amber-400/50"
                    style={{ animationDelay: "1.36s" }}
                  >
                    <div className="flex items-center gap-1.5 text-xs font-bold text-amber-300 mb-2">
                      <AlertTriangle className="h-4 w-4" />
                      UNCLEAR (2)
                    </div>
                    <ul className="space-y-1.5 text-xs text-slate-200">
                      <li>• &ldquo;modern&rdquo; style</li>
                      <li>• &ldquo;ASAP&rdquo; timeline</li>
                    </ul>
                  </div>

                  <div
                    className="br-stagger-fade rounded-xl border border-rose-400/30 bg-rose-500/10 p-3.5 transition-all duration-300 hover:-translate-y-0.5 hover:border-rose-400/50"
                    style={{ animationDelay: "1.50s" }}
                  >
                    <div className="flex items-center gap-1.5 text-xs font-bold text-rose-300 mb-2">
                      <XCircle className="h-4 w-4" />
                      MISSING (8)
                    </div>
                    <ul className="space-y-1.5 text-xs text-slate-200">
                      <li>• Payment gateway</li>
                      <li>• Exact launch date</li>
                    </ul>
                  </div>
                </div>

                {/* Brief Preview Pill */}
                <div
                  className="br-stagger-fade relative mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 bg-white/5 px-4 py-2.5 text-xs text-slate-300"
                  style={{ animationDelay: "1.64s" }}
                >
                  <span>
                    Clarity Score: <strong className="text-amber-300">57/100</strong> · Timeline:{" "}
                    <strong className="text-amber-300">To be confirmed.</strong>
                  </span>
                  <span className="text-blue-300 font-medium">
                    + 9 Prioritised Client Questions Ready
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 1. The Problem We Solve */}
      <section className="py-20 bg-white border-b border-slate-200/70">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-3xl text-center space-y-4">
            <span className="inline-block rounded-full bg-rose-50 px-3.5 py-1 text-xs font-bold uppercase tracking-wider text-rose-600 border border-rose-200">
              The Problem We Solve
            </span>
            <h2 className="text-3xl font-extrabold tracking-tight text-[#10172A] sm:text-4xl">
              &ldquo;Don&apos;t start building on assumptions. Start with clarity.&rdquo;
            </h2>
            <p className="text-base text-slate-600 leading-relaxed sm:text-lg">
              Most software delays and client disputes start on Day 1—when a
              two-sentence message like &ldquo;build a modern app ASAP&rdquo; gets
              interpreted differently by the client and the developer.
            </p>
          </div>

          <div className="mt-12 grid gap-6 md:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-[#F8FAFC] p-7 transition-all hover:border-rose-200 hover:shadow-lg">
              <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-rose-100 text-rose-600">
                <MessageSquareWarning className="h-5 w-5" />
              </div>
              <h3 className="text-lg font-bold text-[#10172A] mb-2">
                Vague Client Messages
              </h3>
              <p className="text-sm leading-relaxed text-slate-600">
                Words like &ldquo;modern&rdquo;, &ldquo;simple&rdquo;, and
                &ldquo;ASAP&rdquo; sound clear until design revisions and missed
                expectations derail the sprint.
              </p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-[#F8FAFC] p-7 transition-all hover:border-amber-200 hover:shadow-lg">
              <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-amber-100 text-amber-600">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <h3 className="text-lg font-bold text-[#10172A] mb-2">
                Hidden Scope Gaps
              </h3>
              <p className="text-sm leading-relaxed text-slate-600">
                Missing details around payment providers, user roles, page
                counts, and content ownership turn fixed-price quotes into
                unpaid rework.
              </p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-[#F8FAFC] p-7 transition-all hover:border-violet-200 hover:shadow-lg">
              <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-violet-100 text-[#7C3AED]">
                <FileText className="h-5 w-5" />
              </div>
              <h3 className="text-lg font-bold text-[#10172A] mb-2">
                Hours Lost Writing Briefs
              </h3>
              <p className="text-sm leading-relaxed text-slate-600">
                Freelancers and small teams spend hours drafting discovery
                questions and structured briefs manually before writing a single
                line of code.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 2. How BriefReady Works */}
      <section id="how-it-works" className="py-20 bg-[#F8FAFC] bg-grid-pattern">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-2xl text-center space-y-3">
            <span className="inline-block rounded-full bg-blue-50 px-3.5 py-1 text-xs font-bold uppercase tracking-wider text-[#3B82F6] border border-blue-200">
              How BriefReady Works
            </span>
            <h2 className="text-3xl font-extrabold tracking-tight text-[#10172A] sm:text-4xl">
              From messy request to client-ready brief in 3 steps
            </h2>
          </div>

          <div className="mt-14 grid gap-8 md:grid-cols-3">
            {[
              {
                step: "01",
                title: "Paste the Original Request",
                desc: "Drop in an email, WhatsApp message, Upwork brief, or Slack note exactly as the client wrote it.",
                icon: FileText,
                accent: "from-[#7C3AED] to-[#6D28D9]",
              },
              {
                step: "02",
                title: "AI Extracts & Verifies Evidence",
                desc: "Our engine classifies every detail into Confirmed, Unclear, or Missing—attaching verbatim quotes checked against the source text.",
                icon: SearchCheck,
                accent: "from-[#3B82F6] to-[#2563EB]",
              },
              {
                step: "03",
                title: "Edit, Track & Send Questions",
                desc: "Review a factual brief (with 'To be confirmed.' for gaps), check off deliverables, and copy prioritised clarification questions.",
                icon: ClipboardCheck,
                accent: "from-emerald-500 to-teal-600",
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.step}
                  className="relative rounded-2xl border border-slate-200/90 bg-white p-8 shadow-sm transition-all hover:-translate-y-1 hover:shadow-xl"
                >
                  <div className="flex items-center justify-between mb-6">
                    <div
                      className={`inline-flex h-12 w-12 items-center justify-center rounded-xl bg-gradient-to-br ${item.accent} text-white shadow-md`}
                    >
                      <Icon className="h-6 w-6" />
                    </div>
                    <span className="text-3xl font-extrabold text-slate-200 font-mono">
                      {item.step}
                    </span>
                  </div>
                  <h3 className="text-xl font-bold text-[#10172A] mb-2.5">
                    {item.title}
                  </h3>
                  <p className="text-sm leading-relaxed text-slate-600">
                    {item.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* 3. Core Features */}
      <section
        id="features"
        className="relative py-24 bg-[#080B12] text-white border-t border-white/[0.06] overflow-hidden"
      >
        <div
          className="pointer-events-none absolute inset-x-0 top-0 h-72"
          style={{
            background:
              "radial-gradient(ellipse 60% 55% at 50% 0%, rgba(124, 58, 237, 0.09), transparent 72%)",
          }}
          aria-hidden="true"
        />

        <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-2xl text-center space-y-3.5">
            <span className="inline-block rounded-full border border-violet-400/20 bg-violet-500/[0.08] px-3.5 py-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-violet-300">
              Core Features
            </span>
            <h2 className="text-3xl font-extrabold tracking-tight text-white sm:text-4xl">
              Built for precision, transparency, and real workflows
            </h2>
            <p className="text-sm sm:text-base text-slate-400 leading-relaxed">
              Four targeted detection pillars paired with structured brief and clarification tools—without converting assumptions into facts.
            </p>
          </div>

          {/* Four Detection Areas */}
          <div className="mt-14">
            <div className="mb-5 flex items-center justify-between gap-4">
              <span className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">
                Intelligent Detection Engine
              </span>
              <span className="hidden sm:inline-block text-xs text-slate-500">
                Severity &amp; suggested action on every finding
              </span>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                {
                  num: "01",
                  icon: SearchCheck,
                  title: "Missing Requirements",
                  desc: "Flags absent timelines, budget caps, API specs, compliance rules, and user roles before estimation begins.",
                  meta: "Gap Detection",
                  accent: "text-violet-300 bg-violet-500/10 border-violet-400/20",
                },
                {
                  num: "02",
                  icon: AlertTriangle,
                  title: "Unclear Expectations",
                  desc: "Pinpoints subjective styling, urgency phrasing ('ASAP'), and open-ended scope wording lacking measurable criteria.",
                  meta: "Ambiguity Check",
                  accent: "text-blue-300 bg-blue-500/10 border-blue-400/20",
                },
                {
                  num: "03",
                  icon: ShieldAlert,
                  title: "Conflicting Requirements",
                  desc: "Detects contradictions across timeline, budget, login rules, and platform constraints using verbatim quotes.",
                  meta: "Conflict Analysis",
                  accent: "text-violet-300 bg-violet-500/10 border-violet-400/20",
                },
                {
                  num: "04",
                  icon: MessageSquareWarning,
                  title: "Potential Scope Creep",
                  desc: "Compares new follow-up messages against the agreed baseline to surface added platforms, features, or tighter deadlines.",
                  meta: "Scope Guard",
                  accent: "text-blue-300 bg-blue-500/10 border-blue-400/20",
                },
              ].map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.title}
                    className="group rounded-2xl border border-white/[0.08] bg-white/[0.025] p-6 transition-all duration-200 hover:-translate-y-0.5 hover:border-violet-400/30 hover:bg-white/[0.045]"
                  >
                    <div className="mb-5 flex items-center justify-between">
                      <div
                        className={`inline-flex h-10 w-10 items-center justify-center rounded-xl border ${item.accent} transition-colors duration-200 group-hover:border-violet-400/40`}
                      >
                        <Icon className="h-[18px] w-[18px]" />
                      </div>
                      <span className="font-mono text-xs font-medium text-slate-500">
                        {item.num}
                      </span>
                    </div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
                      {item.meta}
                    </div>
                    <h3 className="text-base font-bold text-white tracking-tight mb-2">
                      {item.title}
                    </h3>
                    <p className="text-[13.5px] leading-relaxed text-slate-400">
                      {item.desc}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Core Workflow Features */}
          <div className="mt-12 pt-10 border-t border-white/[0.06]">
            <div className="mb-5">
              <span className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">
                Structured Delivery Workflow
              </span>
            </div>

            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {[
                {
                  icon: Layers,
                  title: "3-Way Requirement Classification",
                  desc: "Instantly separates Confirmed facts, Unclear expectations, and Missing scope with clear reasoning for every item.",
                  accent: "text-violet-300 bg-violet-500/10 border-violet-400/20",
                },
                {
                  icon: Quote,
                  title: "Verified Verbatim Evidence",
                  desc: "Every Confirmed and Unclear card quotes the exact supporting phrase from the client message—zero hallucinated citations.",
                  accent: "text-blue-300 bg-blue-500/10 border-blue-400/20",
                },
                {
                  icon: ShieldCheck,
                  title: "Assumption-Free Project Brief",
                  desc: "Generates an 8-section structured brief from confirmed details only, marking every unresolved field 'To be confirmed.'",
                  accent: "text-violet-300 bg-violet-500/10 border-violet-400/20",
                },
                {
                  icon: ClipboardCheck,
                  title: "Interactive Deliverables Checklist",
                  desc: "Turns confirmed deliverables into a trackable checklist with live completion progress and inline editing.",
                  accent: "text-blue-300 bg-blue-500/10 border-blue-400/20",
                },
                {
                  icon: HelpCircle,
                  title: "Prioritised Client Questions",
                  desc: "Generates crisp High, Medium, and Low priority questions tied directly to unclear and missing items, ready to paste to your client.",
                  accent: "text-violet-300 bg-violet-500/10 border-violet-400/20",
                },
                {
                  icon: Zap,
                  title: "Edit & One-Click Copy",
                  desc: "Edit the brief, deliverables, and questions directly in your session and copy individual items or entire sections cleanly.",
                  accent: "text-blue-300 bg-blue-500/10 border-blue-400/20",
                },
              ].map((feat) => {
                const Icon = feat.icon;
                return (
                  <div
                    key={feat.title}
                    className="group rounded-2xl border border-white/[0.08] bg-white/[0.02] p-6 sm:p-7 transition-all duration-200 hover:-translate-y-0.5 hover:border-blue-400/30 hover:bg-white/[0.04]"
                  >
                    <div
                      className={`mb-4 inline-flex h-10 w-10 items-center justify-center rounded-xl border ${feat.accent} transition-transform duration-200 group-hover:scale-105`}
                    >
                      <Icon className="h-[18px] w-[18px]" />
                    </div>
                    <h3 className="text-base sm:text-[17px] font-bold text-white tracking-tight mb-2">
                      {feat.title}
                    </h3>
                    <p className="text-sm leading-relaxed text-slate-400">
                      {feat.desc}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* 4. Why BriefReady Is Different */}
      <section className="py-20 bg-[#10172A] text-white relative overflow-hidden">
        <div className="absolute inset-0 bg-grid-dark opacity-50 pointer-events-none" />
        <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid gap-10 lg:grid-cols-12 items-center">
            <div className="lg:col-span-5 space-y-5">
              <span className="inline-block rounded-full bg-white/10 px-3.5 py-1 text-xs font-bold uppercase tracking-wider text-blue-300 border border-white/15">
                Why BriefReady Is Different
              </span>
              <h2 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
                Most AI tools guess the gaps. BriefReady exposes them.
              </h2>
              <p className="text-slate-300 leading-relaxed">
                Ask a generic chatbot to write a project brief from a vague
                prompt and it will confidently invent timelines, tech stacks, and
                features the client never agreed to. BriefReady enforces a
                strict engineering rule:{" "}
                <strong className="text-white">
                  never convert assumptions into confirmed facts.
                </strong>
              </p>
            </div>

            <div className="lg:col-span-7 grid gap-5 sm:grid-cols-2">
              <div className="rounded-2xl border border-rose-400/25 bg-rose-500/5 p-6">
                <div className="text-xs font-bold uppercase tracking-wider text-rose-300 mb-4">
                  Generic AI Chatbots
                </div>
                <ul className="space-y-3 text-sm text-slate-300">
                  <li className="flex items-start gap-2.5">
                    <XCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
                    <span>Invents unapproved features &amp; timelines</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <XCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
                    <span>Blurs client facts with AI guesses</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <XCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
                    <span>No verbatim proof linking back to the request</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <XCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
                    <span>Unstructured wall of text you still have to rewrite</span>
                  </li>
                </ul>
              </div>

              <div className="rounded-2xl border border-emerald-400/35 bg-emerald-500/10 p-6 shadow-lg">
                <div className="text-xs font-bold uppercase tracking-wider text-emerald-300 mb-4">
                  BriefReady System
                </div>
                <ul className="space-y-3 text-sm text-slate-100">
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                    <span>Marks unresolved fields &ldquo;To be confirmed.&rdquo;</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                    <span>Verifies every evidence quote against input text</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                    <span>Separates Confirmed, Unclear, and Missing clearly</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                    <span>Outputs editable brief, checklist &amp; client Q&amp;A</span>
                  </li>
                </ul>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 5. Example Analysis Preview */}
      <section className="py-20 bg-[#F8FAFC]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-10">
            <div className="space-y-2 max-w-2xl">
              <span className="inline-block rounded-full bg-violet-50 px-3.5 py-1 text-xs font-bold uppercase tracking-wider text-[#7C3AED] border border-violet-200">
                Example Analysis Preview
              </span>
              <h2 className="text-3xl font-extrabold tracking-tight text-[#10172A] sm:text-4xl">
                See how BriefReady breaks down real client requests
              </h2>
            </div>

            <div className="flex flex-wrap gap-2">
              {LANDING_PREVIEW_SAMPLES.map((sample) => (
                <button
                  key={sample.id}
                  type="button"
                  onClick={() => setActivePreviewId(sample.id)}
                  className={`rounded-xl px-4 py-2 text-xs font-semibold border transition-all ${
                    activePreview.id === sample.id
                      ? "bg-[#10172A] text-white border-[#10172A] shadow-md"
                      : "bg-white text-slate-700 border-slate-200 hover:border-slate-300"
                  }`}
                >
                  {sample.label}
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 shadow-glass">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-100 pb-5 mb-6">
              <div>
                <div className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-1">
                  Sample Client Input
                </div>
                <p className="text-base sm:text-lg font-semibold text-[#10172A]">
                  &ldquo;{activePreview.request}&rdquo;
                </p>
              </div>
              <button
                type="button"
                onClick={() => onLaunchWorkspace("analyze", activePreview.request)}
                className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-4 py-2.5 text-xs font-semibold text-white shadow-sm hover:brightness-110 transition-all"
              >
                Run Live in Workspace
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="grid gap-5 lg:grid-cols-3">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-5">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-700 mb-3">
                  <CheckCircle2 className="h-4 w-4" />
                  Confirmed
                </div>
                <div className="space-y-3">
                  {activePreview.confirmed.map((item) => (
                    <div
                      key={item.name}
                      className="rounded-lg bg-white p-3.5 border border-emerald-100 shadow-sm"
                    >
                      <div className="text-sm font-bold text-[#10172A]">
                        {item.name}
                      </div>
                      <p className="text-xs text-slate-600 mt-1">
                        {item.explanation}
                      </p>
                      <div className="mt-2 inline-block rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-mono text-emerald-800 border border-emerald-200">
                        Evidence: &ldquo;{item.evidence}&rdquo;
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-5">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-700 mb-3">
                  <AlertTriangle className="h-4 w-4" />
                  Unclear
                </div>
                <div className="space-y-3">
                  {activePreview.unclear.map((item) => (
                    <div
                      key={item.name}
                      className="rounded-lg bg-white p-3.5 border border-amber-100 shadow-sm"
                    >
                      <div className="text-sm font-bold text-[#10172A]">
                        {item.name}
                      </div>
                      <p className="text-xs text-slate-600 mt-1">
                        {item.explanation}
                      </p>
                      <div className="mt-2 inline-block rounded bg-amber-50 px-2 py-0.5 text-[11px] font-mono text-amber-800 border border-amber-200">
                        Evidence: &ldquo;{item.evidence}&rdquo;
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-5">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-rose-700 mb-3">
                  <XCircle className="h-4 w-4" />
                  Missing &amp; Questions
                </div>
                <div className="space-y-3">
                  {activePreview.missing.map((item) => (
                    <div
                      key={item.name}
                      className="rounded-lg bg-white p-3.5 border border-rose-100 shadow-sm"
                    >
                      <div className="text-sm font-bold text-[#10172A]">
                        {item.name}
                      </div>
                      <p className="text-xs text-slate-600 mt-1">
                        {item.explanation}
                      </p>
                    </div>
                  ))}
                  <div className="rounded-lg bg-[#10172A] p-3.5 text-white">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-violet-300 mb-1.5">
                      Sample Client Questions
                    </div>
                    <ul className="space-y-1 text-xs text-slate-200">
                      {activePreview.questions.slice(0, 3).map((q) => (
                        <li key={q}>• {q}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 6. About & Final Call-To-Action */}
      <section id="about" className="py-20 bg-white border-t border-slate-200/70">
        <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8">
          <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#10172A] via-[#172554] to-[#312E81] p-8 sm:p-14 text-center text-white shadow-2xl">
            <div className="absolute -top-20 -right-20 h-64 w-64 rounded-full bg-[#7C3AED]/30 blur-3xl pointer-events-none" />
            <div className="absolute -bottom-20 -left-20 h-64 w-64 rounded-full bg-[#3B82F6]/25 blur-3xl pointer-events-none" />

            <div className="relative space-y-6">
              <span className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-4 py-1 text-xs font-semibold text-blue-200">
                Built for Freelancers, Developers &amp; Project Teams
              </span>
              <h2 className="text-3xl font-extrabold tracking-tight sm:text-4xl lg:text-5xl">
                Don&apos;t start building on assumptions. Start with clarity.
              </h2>
              <p className="mx-auto max-w-2xl text-base text-slate-300 sm:text-lg">
                BriefReady transforms ambiguous project requests into
                evidence-verified specifications, confirmed deliverables
                checklists, and ready-to-send client clarification questions.
              </p>
              <div className="flex flex-col sm:flex-row items-center justify-center gap-4 pt-2">
                <button
                  type="button"
                  onClick={() => onLaunchWorkspace("analyze")}
                  className="inline-flex w-full sm:w-auto items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#3B82F6] px-8 py-4 text-base font-semibold text-white shadow-glow transition-all hover:scale-[1.02] hover:brightness-110"
                >
                  Analyse Your First Brief
                  <ArrowRight className="h-5 w-5" />
                </button>
                <button
                  type="button"
                  onClick={() => onLaunchWorkspace("overview")}
                  className="inline-flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl border border-white/20 bg-white/10 px-7 py-4 text-base font-semibold text-white hover:bg-white/15 transition-all"
                >
                  Launch Workspace
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 7. Professional Footer */}
      <footer className="border-t border-slate-200 bg-[#10172A] text-slate-300">
        <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
          <div className="grid gap-8 md:grid-cols-12 items-start">
            <div className="md:col-span-5 space-y-3">
              <Logo dark />
              <p className="text-sm text-slate-400 max-w-sm leading-relaxed">
                AI-Powered Project Requirement Clarification System. Never
                convert assumptions into confirmed facts.
              </p>
            </div>
            <div className="md:col-span-4 space-y-2 text-sm">
              <div className="font-semibold text-white mb-3">Navigation</div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => scrollToSection("home")}
                  className="text-left text-slate-400 hover:text-white transition-colors"
                >
                  Home
                </button>
                <button
                  type="button"
                  onClick={() => scrollToSection("how-it-works")}
                  className="text-left text-slate-400 hover:text-white transition-colors"
                >
                  How It Works
                </button>
                <button
                  type="button"
                  onClick={() => scrollToSection("features")}
                  className="text-left text-slate-400 hover:text-white transition-colors"
                >
                  Features
                </button>
                <button
                  type="button"
                  onClick={() => onLaunchWorkspace("analyze")}
                  className="text-left text-slate-400 hover:text-white transition-colors"
                >
                  Workspace
                </button>
              </div>
            </div>
            <div className="md:col-span-3 space-y-2 text-sm">
              <div className="font-semibold text-white mb-2">Core Principle</div>
              <p className="text-xs leading-relaxed text-slate-400">
                Preserve original client wording. Verify evidence verbatim. Mark
                every unresolved detail &ldquo;To be confirmed.&rdquo;
              </p>
            </div>
          </div>
          <div className="mt-10 border-t border-white/10 pt-6 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-500">
            <span>© {new Date().getFullYear()} BriefReady • CodeWarriors India Round 2 MVP</span>
            <span>Don&apos;t start building on assumptions. Start with clarity.</span>
          </div>
        </div>
      </footer>
      </div>
    </div>
  );
}
