import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { useAuth } from "./auth";
import { Spinner } from "./components/ui";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import OrganizationPage from "./pages/Organization";
import VMs from "./pages/VMs";
import VMDetail from "./pages/VMDetail";
import VMCreate from "./pages/VMCreate";
import Configurations from "./pages/Configurations";
import Nodes from "./pages/Nodes";
import Quotas from "./pages/Quotas";
import Jobs from "./pages/Jobs";
import Networking from "./pages/Networking";
import Storage from "./pages/Storage";
import Audit from "./pages/Audit";
import Health from "./pages/Health";
import Reconciliation from "./pages/Reconciliation";
import Members from "./pages/Members";
import APIKeys from "./pages/APIKeys";
import Scheduler from "./pages/Scheduler";

function Protected({ children }: { children: JSX.Element }) {
  const { me, loading } = useAuth();
  if (loading) {
    return (
      <div className="grid min-h-screen place-items-center">
        <Spinner label="Establishing session" />
      </div>
    );
  }
  if (!me) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  const { me, loading } = useAuth();

  return (
    <Routes>
      <Route
        path="/login"
        element={loading ? <Spinner /> : me ? <Navigate to="/" replace /> : <Login />}
      />
      <Route
        element={
          <Protected>
            <Layout />
          </Protected>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="organization" element={<OrganizationPage />} />
        <Route path="vms" element={<VMs />} />
        <Route path="vms/new" element={<VMCreate />} />
        <Route path="vms/:id" element={<VMDetail />} />
        <Route path="configurations" element={<Configurations />} />
        <Route path="nodes" element={<Nodes />} />
        <Route path="scheduler" element={<Scheduler />} />
        <Route path="jobs" element={<Jobs />} />
        <Route path="quotas" element={<Quotas />} />
        <Route path="reconciliation" element={<Reconciliation />} />
        <Route path="networking" element={<Networking />} />
        <Route path="storage" element={<Storage />} />
        <Route path="audit" element={<Audit />} />
        <Route path="health" element={<Health />} />
        <Route path="members" element={<Members />} />
        <Route path="api-keys" element={<APIKeys />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
