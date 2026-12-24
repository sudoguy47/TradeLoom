"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { Icons } from "./Icons";
import { TradeLoomSymbol } from "./TradeLoomLogo";

export interface TourStep {
  target: string;
  badge: string;
  title: string;
  description: string;
  operationalNote?: string;
  preferredPosition?: "bottom" | "top" | "right" | "left" | "auto";
  route?: string;
}

const TOUR_STEPS: TourStep[] = [
  {
    target: '[data-tour="dashboard-metrics"]',
    badge: "STEP 01/06 · PORTFOLIO KPIS",
    title: "Audit Command Center & Metrics",
    description:
      "Monitor institutional presentation volume, verified compliance completions, and open discrepancy counts across your documentary credit portfolio in real time.",
    operationalNote:
      "With database records reset, metrics currently reflect a clean initial state. Metrics calculate dynamically upon document upload.",
    preferredPosition: "bottom",
    route: "/dashboard",
  },
  {
    target: '[data-tour="new-audit-btn"]',
    badge: "STEP 02/06 · INTAKE WORKFLOW",
    title: "Initiate LC Examination (+ New Audit)",
    description:
      "Register a new documentary credit presentation. This creates the audit envelope where the MT700 Swift message, commercial invoice, and transport documents are uploaded.",
    operationalNote:
      "Leaving the reference blank auto-generates a standardized institutional audit reference code.",
    preferredPosition: "bottom",
    route: "/dashboard",
  },
  {
    target: '[data-tour="analytics-charts"]',
    badge: "STEP 03/06 · RISK ANALYTICS",
    title: "Activity Trends & Discrepancy Severity",
    description:
      "Examine presentation velocity over the trailing 14-day window and review detected findings grouped by ICC risk severity (Critical, High, Medium, Low).",
    operationalNote:
      "High and Critical discrepancies require explicit human examiner sign-off prior to releasing any bank rejection notice.",
    preferredPosition: "top",
    route: "/dashboard",
  },
  {
    target: '[data-tour="rules-breakdown"]',
    badge: "STEP 04/06 · UCP 600 COMPLIANCE",
    title: "Deterministic Rule Verification",
    description:
      "Audit pass rates across Financial (Art. 18/30), Date Consistency (Art. 14/29), Goods Description (Art. 14/18), and Weight/Packaging checks.",
    operationalNote:
      "The TradeLoom engine executes 100% deterministically in code—every finding cites specific UCP 600 articles and ISBP 821 paragraphs.",
    preferredPosition: "top",
    route: "/dashboard",
  },
  {
    target: '[data-tour="sidebar-nav"]',
    badge: "STEP 05/06 · WORKSPACE CONTROLS",
    title: "Presentations, Raw Documents & Reports",
    description:
      "Navigate between active presentations in Audits, original source PDFs in Documents, and official bank compliance certificates in Reports.",
    operationalNote:
      "Press ⌘K or Ctrl+K from any screen to summon the global command palette and jump instantly to any LC reference or counterparty.",
    preferredPosition: "right",
    route: "/dashboard",
  },
  {
    target: '[data-tour="nav-settings-link"]',
    badge: "STEP 06/06 · SYSTEM CONFIGURATION",
    title: "Engine Controls & AI Refinement",
    description:
      "TradeLoom runs entirely offline without third-party dependencies. You may optionally configure Google Gemini or OpenAI API keys in Settings for unstructured document scans.",
    operationalNote:
      "You can re-launch this interactive tour anytime via the top navigation bar or the Settings page.",
    preferredPosition: "right",
    route: "/dashboard",
  },
];

interface TourContextType {
  isActive: boolean;
  currentStepIndex: number;
  currentStep: TourStep | null;
  totalSteps: number;
  startTour: () => void;
  nextStep: () => void;
  prevStep: () => void;
  closeTour: () => void;
  isWelcomeOpen: boolean;
  dismissWelcome: () => void;
  isCompletedOpen: boolean;
  closeCompleted: () => void;
}

const TourContext = createContext<TourContextType | null>(null);

export function TourProvider({ children }: { children: React.ReactNode }) {
  const [isActive, setIsActive] = useState(false);
  const [currentStepIndex, setCurrentStepIndex] = useState(0);
  const [isWelcomeOpen, setIsWelcomeOpen] = useState(false);
  const [isCompletedOpen, setIsCompletedOpen] = useState(false);
  const router = useRouter();
  const pathname = usePathname();
  const { user, loading: authLoading } = useAuth();

  // The tour targets authenticated workspace UI (dashboard steps), so it must
  // never surface before sign-in. "/" is the unauthenticated redirect stub.
  const isPublicRoute =
    pathname === "/" || pathname.startsWith("/login") || pathname.startsWith("/register");
  const canShowTourUI = Boolean(user) && !isPublicRoute;
  const canShowWelcome = canShowTourUI && !authLoading;

  // First-time visit detection — only once authenticated, off public routes.
  // After login, AuthProvider sets `user` and the login page navigates to
  // /dashboard, so the welcome prompt appears there instead of on /login.
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!canShowWelcome) {
      setIsWelcomeOpen(false);
      return;
    }
    const completed = localStorage.getItem("tradeloom_tour_completed");
    if (completed) return;
    const timer = setTimeout(() => {
      setIsWelcomeOpen(true);
    }, 700);
    return () => clearTimeout(timer);
  }, [canShowWelcome]);

  const startTour = useCallback(() => {
    setIsWelcomeOpen(false);
    setIsCompletedOpen(false);
    setCurrentStepIndex(0);
    setIsActive(true);
    if (pathname !== "/dashboard") {
      router.push("/dashboard");
    }
  }, [pathname, router]);

  const closeTour = useCallback(() => {
    setIsActive(false);
    if (typeof window !== "undefined") {
      localStorage.setItem("tradeloom_tour_completed", "true");
    }
  }, []);

  const dismissWelcome = useCallback(() => {
    setIsWelcomeOpen(false);
    if (typeof window !== "undefined") {
      localStorage.setItem("tradeloom_tour_completed", "true");
    }
  }, []);

  const closeCompleted = useCallback(() => {
    setIsCompletedOpen(false);
  }, []);

  const nextStep = useCallback(() => {
    if (currentStepIndex < TOUR_STEPS.length - 1) {
      setCurrentStepIndex((prev) => prev + 1);
    } else {
      setIsActive(false);
      setIsCompletedOpen(true);
      if (typeof window !== "undefined") {
        localStorage.setItem("tradeloom_tour_completed", "true");
      }
    }
  }, [currentStepIndex]);

  const prevStep = useCallback(() => {
    if (currentStepIndex > 0) {
      setCurrentStepIndex((prev) => prev - 1);
    }
  }, [currentStepIndex]);

  // Keyboard navigation: Escape closes, ArrowRight advances, ArrowLeft goes back
  useEffect(() => {
    if (!isActive) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeTour();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        nextStep();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        prevStep();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isActive, closeTour, nextStep, prevStep]);

  const currentStep = useMemo(() => {
    return isActive ? TOUR_STEPS[currentStepIndex] : null;
  }, [isActive, currentStepIndex]);

  return (
    <TourContext.Provider
      value={{
        isActive,
        currentStepIndex,
        currentStep,
        totalSteps: TOUR_STEPS.length,
        startTour,
        nextStep,
        prevStep,
        closeTour,
        isWelcomeOpen,
        dismissWelcome,
        isCompletedOpen,
        closeCompleted,
      }}
    >
      {children}

      {/* Active Spotlight & Tooltip Card */}
      {canShowTourUI && isActive && currentStep && (
        <TourSpotlight
          step={currentStep}
          stepIndex={currentStepIndex}
          totalSteps={TOUR_STEPS.length}
          onNext={nextStep}
          onPrev={prevStep}
          onClose={closeTour}
        />
      )}

      {/* First-time Welcome Prompt */}
      {canShowWelcome && isWelcomeOpen && !isActive && (
        <TourWelcomeModal onStart={startTour} onSkip={dismissWelcome} />
      )}

      {/* Tour Completion Modal */}
      {canShowTourUI && isCompletedOpen && !isActive && (
        <TourCompletionModal
          onClose={closeCompleted}
          onCreateAudit={() => {
            closeCompleted();
            router.push("/audits/new");
          }}
        />
      )}
    </TourContext.Provider>
  );
}

export function useTour() {
  const ctx = useContext(TourContext);
  if (!ctx) {
    throw new Error("useTour must be used within a TourProvider");
  }
  return ctx;
}

/**
 * High-precision Spotlight Overlay & Non-AI Slop Tooltip Card
 * Strict Linear Precision design tokens: 1px hairlines, neutral surfaces, tabular numbers.
 */
function TourSpotlight({
  step,
  stepIndex,
  totalSteps,
  onNext,
  onPrev,
  onClose,
}: {
  step: TourStep;
  stepIndex: number;
  totalSteps: number;
  onNext: () => void;
  onPrev: () => void;
  onClose: () => void;
}) {
  const [targetRect, setTargetRect] = useState<DOMRect | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  const measureElement = useCallback(() => {
    if (typeof document === "undefined") return;
    const el = document.querySelector(step.target);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      setTargetRect(el.getBoundingClientRect());
    } else {
      setTargetRect(null);
    }
  }, [step.target]);

  useEffect(() => {
    measureElement();
    const t = setTimeout(measureElement, 180);
    window.addEventListener("resize", measureElement);
    window.addEventListener("scroll", measureElement, true);
    return () => {
      clearTimeout(t);
      window.removeEventListener("resize", measureElement);
      window.removeEventListener("scroll", measureElement, true);
    };
  }, [measureElement]);

  // Compute tooltip position with optical clamping
  const popoverStyle = useMemo(() => {
    if (!targetRect || typeof window === "undefined") {
      return { top: "50%", left: "50%", transform: "translate(-50%, -50%)" };
    }

    const gap = 12;
    const cardWidth = 430;
    const cardHeight = 290;
    const winW = window.innerWidth;
    const winH = window.innerHeight;

    let pos = step.preferredPosition || "auto";
    if (pos === "auto") {
      if (targetRect.left < 280) {
        pos = "right";
      } else if (targetRect.top + targetRect.height + cardHeight + gap < winH) {
        pos = "bottom";
      } else {
        pos = "top";
      }
    }

    let top = 0;
    let left = 0;

    if (pos === "right") {
      left = targetRect.right + gap;
      top = Math.max(16, Math.min(targetRect.top, winH - cardHeight - 16));
    } else if (pos === "bottom") {
      top = targetRect.bottom + gap;
      left = Math.max(16, Math.min(targetRect.left, winW - cardWidth - 16));
    } else if (pos === "top") {
      top = Math.max(16, targetRect.top - cardHeight - gap);
      left = Math.max(16, Math.min(targetRect.left, winW - cardWidth - 16));
    } else {
      left = Math.max(16, targetRect.left - cardWidth - gap);
      top = Math.max(16, Math.min(targetRect.top, winH - cardHeight - 16));
    }

    return {
      top: `${top}px`,
      left: `${left}px`,
      width: `${Math.min(cardWidth, winW - 32)}px`,
    };
  }, [targetRect, step.preferredPosition]);

  return (
    <div
      className="fixed inset-0 z-[9990] overflow-hidden"
      aria-modal="true"
      role="dialog"
      aria-label={step.title}
    >
      {/* Target Cutout Spotlight */}
      {targetRect && (
        <div
          className="fixed pointer-events-none transition-all duration-200 ease-out"
          style={{
            top: targetRect.top - 6,
            left: targetRect.left - 6,
            width: targetRect.width + 12,
            height: targetRect.height + 12,
            borderRadius: "6px",
            boxShadow:
              "0 0 0 9999px rgba(8, 9, 10, 0.82), 0 0 0 1px rgba(255, 255, 255, 0.12)",
            border: "1.5px solid #5e6ad2",
          }}
        />
      )}

      {/* Global Click Barrier: protects background buttons from accidental clicks during tour */}
      <div
        className="fixed inset-0 z-[9991] cursor-default"
        onClick={(e) => e.stopPropagation()}
      />

      {/* Floating Tour Tooltip Card */}
      <div
        ref={cardRef}
        style={popoverStyle}
        className="fixed z-[9995] rounded-lg border border-white/10 bg-surface-elevated p-5 text-ink shadow-[0_0_0_1px_rgba(255,255,255,0.06),0_16px_48px_rgba(0,0,0,0.48)] transition-all duration-200 ease-out"
      >
        {/* Step Progress Segment */}
        <div className="flex items-center justify-between border-b border-line pb-3">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center rounded px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-[#a8b1f0] bg-accent/15 border border-accent/25">
              {step.badge}
            </span>
            <span className="font-mono text-[11px] tabular-nums text-muted">
              {stepIndex + 1} of {totalSteps}
            </span>
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-muted hover:bg-white/5 hover:text-ink transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            title="Exit Tour (Esc)"
            aria-label="Close tour"
          >
            <Icons.x width={15} height={15} />
          </button>
        </div>

        {/* Content Body */}
        <div className="pt-3 pb-3">
          <h3 className="text-[14px] font-semibold tracking-[-0.015em] text-ink">
            {step.title}
          </h3>
          <p className="mt-2 text-[12px] leading-relaxed text-ink/85">
            {step.description}
          </p>

          {step.operationalNote && (
            <div className="mt-3 rounded border border-line bg-surface p-2.5 text-[11px] leading-snug text-muted">
              <span className="font-medium text-ink/90 mr-1.5">Note:</span>
              <span>{step.operationalNote}</span>
            </div>
          )}
        </div>

        {/* Progress Dots & Nav Controls */}
        <div className="flex items-center justify-between border-t border-line pt-3">
          {/* Progress Indicators */}
          <div className="flex items-center gap-1.5" aria-hidden="true">
            {Array.from({ length: totalSteps }).map((_, i) => (
              <span
                key={i}
                className={`h-1 rounded-full transition-all duration-150 ${
                  i === stepIndex ? "w-4 bg-accent" : "w-1.5 bg-white/15"
                }`}
              />
            ))}
          </div>

          {/* Button Group */}
          <div className="flex items-center gap-2">
            <button
              onClick={onClose}
              className="text-[11px] text-muted hover:text-ink px-2 py-1 transition-colors"
            >
              Skip
            </button>
            {stepIndex > 0 && (
              <button
                onClick={onPrev}
                className="h-8 rounded-md border border-line bg-surface px-3 text-[12px] font-medium text-muted hover:bg-white/5 hover:text-ink transition-colors"
              >
                Previous
              </button>
            )}
            <button
              onClick={onNext}
              className="btn-primary h-8 px-3.5 text-[12px] font-semibold"
            >
              {stepIndex === totalSteps - 1 ? "Finish Tour" : "Next Step →"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * Non-intrusive First-time Welcome Prompt
 */
function TourWelcomeModal({
  onStart,
  onSkip,
}: {
  onStart: () => void;
  onSkip: () => void;
}) {
  return (
    <div
      className="fixed bottom-6 right-6 z-[9999] w-[390px] rounded-lg border border-white/10 bg-surface-elevated p-5 shadow-[0_16px_48px_rgba(0,0,0,0.48)] animate-fade-slide"
      role="dialog"
      aria-labelledby="welcome-tour-title"
    >
      <div className="flex items-start gap-3">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#16A6A0]/30 bg-[#0e171b] p-1 shadow-sm">
          <TradeLoomSymbol size={18} />
        </div>
        <div className="min-w-0 flex-1">
          <h2
            id="welcome-tour-title"
            className="text-[13px] font-semibold text-ink leading-snug"
          >
            Welcome to TradeLoom UCP-600
          </h2>
          <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
            Would you like a 2-minute interactive product tour covering Letter of
            Credit intake, discrepancy detection, and compliance report export?
          </p>
          <div className="mt-3.5 flex items-center gap-2">
            <button
              onClick={onStart}
              className="btn-primary h-7 px-3 text-[11.5px] font-medium"
            >
              Start Product Tour
            </button>
            <button
              onClick={onSkip}
              className="h-7 rounded-md border border-line px-2.5 text-[11.5px] font-medium text-muted hover:bg-white/5 hover:text-ink transition-colors"
            >
              Dismiss
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * Tour Completion Screen
 */
function TourCompletionModal({
  onClose,
  onCreateAudit,
}: {
  onClose: () => void;
  onCreateAudit: () => void;
}) {
  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm animate-fade-slide">
      <div className="w-full max-w-md rounded-lg border border-white/10 bg-surface-elevated p-6 shadow-[0_16px_48px_rgba(0,0,0,0.48)]">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-[#4cb782]/15 text-[#4cb782]">
            <Icons.check width={20} height={20} />
          </div>
          <div>
            <h2 className="text-[15px] font-semibold text-ink">
              Product Tour Complete
            </h2>
            <p className="text-[11px] font-mono text-muted uppercase tracking-wider">
              Examination Environment Ready
            </p>
          </div>
        </div>

        <p className="mt-3.5 text-[12px] leading-relaxed text-muted">
          You are now ready to examine documentary credit presentations. All
          examinations execute against our deterministic UCP 600 &amp; ISBP 821
          engine. You can re-open this tour at any time from the top bar or
          Settings.
        </p>

        <div className="mt-5 flex items-center justify-end gap-2.5">
          <button
            onClick={onClose}
            className="h-8 rounded-md border border-line px-3 text-[12px] font-medium text-muted hover:bg-white/5 hover:text-ink transition-colors"
          >
            Go to Dashboard
          </button>
          <button
            onClick={onCreateAudit}
            className="btn-primary h-8 px-3.5 text-[12px] font-semibold"
          >
            <Icons.plus width={14} height={14} />
            <span>New LC Audit</span>
          </button>
        </div>
      </div>
    </div>
  );
}
