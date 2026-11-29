import { createBrowserRouter, Navigate } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { LandingPage } from "@/pages/LandingPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { CasesPage } from "@/pages/CasesPage";
import { CaseDetailPage } from "@/pages/CaseDetailPage";
import { EvidencePage } from "@/pages/EvidencePage";
import { EventsPage } from "@/pages/EventsPage";
import { TimelinePage } from "@/pages/TimelinePage";
import { SessionsPage } from "@/pages/SessionsPage";
import { RetrievalPage } from "@/pages/RetrievalPage";
import { ClaimVerificationPage } from "@/pages/ClaimVerificationPage";
import { InvestigationPage } from "@/pages/InvestigationPage";
import { FindingsPage } from "@/pages/FindingsPage";
import { IntelligencePage } from "@/pages/IntelligencePage";
import { LegalPage } from "@/pages/LegalPage";
import { ReportsPage } from "@/pages/ReportsPage";
import { AuditPage } from "@/pages/AuditPage";
import { PrivacyPage } from "@/pages/PrivacyPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { InvestigationWorkflowPage } from "@/pages/InvestigationWorkflowPage";

export const router = createBrowserRouter([
  {
    path: "/",
    element: <LandingPage />,
  },
  {
    path: "/",
    element: <AppShell />,
    children: [
      {
        path: "dashboard",
        element: <DashboardPage />,
      },
      {
        path: "workflow",
        element: <InvestigationWorkflowPage />,
      },
      {
        path: "new-investigation",
        element: <InvestigationWorkflowPage />,
      },
      {
        path: "cases",
        element: <CasesPage />,
      },
      {
        path: "cases/:caseId",
        element: <CaseDetailPage />,
      },
      {
        path: "evidence",
        element: <EvidencePage />,
      },
      {
        path: "events",
        element: <EventsPage />,
      },
      {
        path: "timeline",
        element: <TimelinePage />,
      },
      {
        path: "sessions",
        element: <SessionsPage />,
      },
      {
        path: "retrieval",
        element: <RetrievalPage />,
      },
      {
        path: "claims",
        element: <ClaimVerificationPage />,
      },
      {
        path: "investigation",
        element: <InvestigationPage />,
      },
      {
        path: "findings",
        element: <FindingsPage />,
      },
      {
        path: "intelligence",
        element: <IntelligencePage />,
      },
      {
        path: "legal",
        element: <LegalPage />,
      },
      {
        path: "reports",
        element: <ReportsPage />,
      },
      {
        path: "audit",
        element: <AuditPage />,
      },
      {
        path: "privacy",
        element: <PrivacyPage />,
      },
      {
        path: "settings",
        element: <SettingsPage />,
      },
      {
        path: "*",
        element: <Navigate to="/dashboard" replace />,
      },
    ],
  },
]);
