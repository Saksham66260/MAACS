import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "@/components/Layout";
import { ToastProvider } from "@/components/Toast";
import { Empty } from "@/components/ui";
import { LoginPage } from "@/features/authentication/LoginPage";
import { AuthProvider, useAuth } from "@/hooks/useAuth";
import { AuditPage } from "@/pages/AuditPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { ModelsPage } from "@/pages/ModelsPage";
import { PatientDetailPage } from "@/pages/PatientDetailPage";
import { PatientsPage } from "@/pages/PatientsPage";
import { ReportPage } from "@/pages/ReportPage";
import { ScanPage } from "@/pages/ScanPage";
import { StudyPage } from "@/pages/StudyPage";
import { UsersPage } from "@/pages/UsersPage";
import { WorklistPage } from "@/pages/WorklistPage";
import type { Role } from "@/types";

function Protected({ children, roles }: { children: ReactNode; roles?: Role[] }) {
  const { user } = useAuth();
  const location = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (roles && !roles.includes(user.role)) {
    return (
      <div className="page">
        <Empty title="Access restricted" icon="warning">
          Your role does not have access to this page.
        </Empty>
      </div>
    );
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              element={
                <Protected>
                  <Layout />
                </Protected>
              }
            >
              <Route index element={<DashboardPage />} />
              <Route path="patients" element={<PatientsPage />} />
              <Route path="patients/:id" element={<PatientDetailPage />} />
              <Route path="studies/:id" element={<StudyPage />} />
              <Route path="studies/:id/report" element={<ReportPage />} />
              <Route path="scans/:id" element={<ScanPage />} />
              <Route path="worklist" element={<WorklistPage />} />
              <Route path="models" element={<ModelsPage />} />
              <Route
                path="users"
                element={
                  <Protected roles={["admin"]}>
                    <UsersPage />
                  </Protected>
                }
              />
              <Route
                path="audit"
                element={
                  <Protected roles={["admin"]}>
                    <AuditPage />
                  </Protected>
                }
              />
              <Route
                path="*"
                element={
                  <div className="page">
                    <Empty title="Page not found" icon="warning" />
                  </div>
                }
              />
            </Route>
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  );
}
