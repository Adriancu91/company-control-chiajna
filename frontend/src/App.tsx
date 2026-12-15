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

function Guard({ perm, children }: { perm?: string; children: ReactNode }) {
  const { can } = useAuth();
  if (perm && !can(perm)) return <Navigate to="/" replace />;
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
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
