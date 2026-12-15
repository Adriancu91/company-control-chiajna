import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import AuditPage from "./pages/AuditPage";
import ChangePasswordPage from "./pages/ChangePasswordPage";
import HomePage from "./pages/HomePage";
import LoginPage from "./pages/LoginPage";
import ProfilePage from "./pages/ProfilePage";
import RolesPage from "./pages/RolesPage";
import UserDetailPage from "./pages/UserDetailPage";
import UsersPage, { NewUserPage } from "./pages/UsersPage";
import AdminPage, { NomenclaturePage } from "./pages/AdminPage";
import IncidentsPage, { IncidentDetailPage, NewIncidentPage } from "./pages/IncidentsPage";
import TransportDetailPage from "./pages/TransportDetailPage";
import TransportFormPage from "./pages/TransportFormPage";
import PricesPage from "./pages/PricesPage";
import TransportsPage from "./pages/TransportsPage";
import { SyncPage } from "./components/Sync";
import GatePage, { SecurityHubPage, VehicleExceptionsPage } from "./pages/GatePage";
import RemovalsPage, { NewRemovalPage, RemovalDetailPage } from "./pages/RemovalsPage";
import ShiftsPage from "./pages/ShiftsPage";

function Guard({ perm, children }: { perm?: string; children: ReactNode }) {
  const { can } = useAuth();
  if (perm && !perm.split("|").some((p) => can(p))) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export default function App() {
  const { user, ready } = useAuth();
  if (!ready) return <main><Loading /></main>;
  if (!user) {
    return (
      <Routes>
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  }
  if (user.must_change_password) return <ChangePasswordPage forced />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HomePage />} />
        <Route path="admin/utilizatori" element={<Guard perm="user.read"><UsersPage /></Guard>} />
        <Route path="admin/utilizatori/nou" element={<Guard perm="user.manage"><NewUserPage /></Guard>} />
        <Route path="admin/utilizatori/:id" element={<Guard perm="user.read"><UserDetailPage /></Guard>} />
        <Route path="admin/roluri" element={<Guard perm="role.manage"><RolesPage /></Guard>} />
        <Route path="audit" element={<Guard perm="audit.read"><AuditPage /></Guard>} />
        <Route path="profil" element={<ProfilePage />} />
        <Route path="transporturi" element={<Guard perm="transport.read"><TransportsPage /></Guard>} />
        <Route path="transporturi/nou" element={<Guard perm="transport.create"><TransportFormPage /></Guard>} />
        <Route path="transporturi/:id" element={<Guard perm="transport.read"><TransportDetailPage /></Guard>} />
        <Route path="transporturi/:id/editare" element={<Guard perm="transport.edit"><TransportFormPage /></Guard>} />
        <Route path="preturi" element={<Guard perm="price.read"><PricesPage /></Guard>} />
        <Route path="incidente" element={<IncidentsPage />} />
        <Route path="incidente/nou" element={<Guard perm="incident.report"><NewIncidentPage /></Guard>} />
        <Route path="incidente/:id" element={<IncidentDetailPage />} />
        <Route path="paza" element={<SecurityHubPage />} />
        <Route path="poarta" element={<Guard perm="visitor.read|visitor.register"><GatePage /></Guard>} />
        <Route path="poarta/exceptii" element={<VehicleExceptionsPage />} />
        <Route path="iesiri" element={<Guard perm="removal.request|removal.read|removal.approve"><RemovalsPage /></Guard>} />
        <Route path="iesiri/nou" element={<Guard perm="removal.request"><NewRemovalPage /></Guard>} />
        <Route path="iesiri/:id" element={<RemovalDetailPage />} />
        <Route path="ture" element={<Guard perm="shift.read|shift.start_end"><ShiftsPage /></Guard>} />
        <Route path="admin" element={<AdminPage />} />
        <Route path="admin/nomenclatoare" element={<Guard perm="nomenclature.manage"><NomenclaturePage /></Guard>} />
        <Route path="sincronizare" element={<SyncPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
