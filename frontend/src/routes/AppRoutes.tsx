import React, { Suspense, lazy } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { PublicLayout } from '../layouts/PublicLayout';
import { DashboardLayout } from '../layouts/DashboardLayout';
import { ProtectedRoute } from './ProtectedRoute';

import { LandingPage } from '../pages/LandingPage';
import { LoginPage } from '../pages/LoginPage';
import { RegisterPage } from '../pages/RegisterPage';
import { VerifyEmailPage } from '../pages/VerifyEmailPage';
import { ForgotPasswordPage } from '../pages/ForgotPasswordPage';
import { CompleteProfilePage } from '../pages/CompleteProfilePage';
import { PublicTrackingPage } from '../pages/PublicTrackingPage';
import { ReceiverConfirmDeliveryPage } from '../pages/ReceiverConfirmDeliveryPage';

const DashboardPage = lazy(() =>
  import('../pages/DashboardPage').then((m) => ({ default: m.DashboardPage })),
);
const BookParcelPage = lazy(() =>
  import('../pages/BookParcelPage').then((m) => ({ default: m.BookParcelPage })),
);
const ParcelsPage = lazy(() =>
  import('../pages/ParcelsPage').then((m) => ({ default: m.ParcelsPage })),
);
const ParcelDetailPage = lazy(() =>
  import('../pages/ParcelDetailPage').then((m) => ({ default: m.ParcelDetailPage })),
);
const AssignmentsPage = lazy(() =>
  import('../pages/AssignmentsPage').then((m) => ({ default: m.AssignmentsPage })),
);
const RoutesPage = lazy(() =>
  import('../pages/RoutesPage').then((m) => ({ default: m.RoutesPage })),
);
const FleetLiveMapPage = lazy(() =>
  import('../pages/FleetLiveMapPage').then((m) => ({ default: m.FleetLiveMapPage })),
);
const DriverModePage = lazy(() =>
  import('../pages/DriverModePage').then((m) => ({ default: m.DriverModePage })),
);
const LinehaulPage = lazy(() =>
  import('../pages/LinehaulPage').then((m) => ({ default: m.LinehaulPage })),
);
const QRScannerPage = lazy(() =>
  import('../pages/QRScannerPage').then((m) => ({ default: m.QRScannerPage })),
);
const BranchesPage = lazy(() =>
  import('../pages/BranchesPage').then((m) => ({ default: m.BranchesPage })),
);
const BranchHubsPage = lazy(() =>
  import('../pages/BranchHubsPage').then((m) => ({ default: m.BranchHubsPage })),
);
const EmployeesPage = lazy(() =>
  import('../pages/EmployeesPage').then((m) => ({ default: m.EmployeesPage })),
);
const VehiclesPage = lazy(() =>
  import('../pages/VehiclesPage').then((m) => ({ default: m.VehiclesPage })),
);
const ProfilePage = lazy(() =>
  import('../pages/ProfilePage').then((m) => ({ default: m.ProfilePage })),
);
const TamilNaduLogisticsPage = lazy(() =>
  import('../pages/TamilNaduLogisticsPage').then((m) => ({ default: m.TamilNaduLogisticsPage })),
);
const RoutePlannerPage = lazy(() =>
  import('../pages/RoutePlannerPage').then((m) => ({ default: m.RoutePlannerPage })),
);
const PartnerNetworkPage = lazy(() =>
  import('../pages/PartnerNetworkPage').then((m) => ({ default: m.PartnerNetworkPage })),
);
const BillingAndIntelligencePage = lazy(() =>
  import('../pages/BillingAndIntelligencePage').then((m) => ({
    default: m.BillingAndIntelligencePage,
  })),
);
const AIIntelligencePage = lazy(() =>
  import('../pages/AIIntelligencePage').then((m) => ({ default: m.AIIntelligencePage })),
);
const LiveTrackingPage = lazy(() =>
  import('../pages/LiveTrackingPage').then((m) => ({ default: m.LiveTrackingPage })),
);
const LogisticsCompaniesPage = lazy(() =>
  import('../pages/LogisticsCompaniesPage').then((m) => ({ default: m.LogisticsCompaniesPage })),
);
const RouteHistoryPage = lazy(() =>
  import('../pages/RouteHistoryPage').then((m) => ({ default: m.RouteHistoryPage })),
);
const ReportsInsightsPage = lazy(() =>
  import('../pages/ReportsInsightsPage').then((m) => ({ default: m.ReportsInsightsPage })),
);
const ControlTowerPage = lazy(() =>
  import('../pages/ControlTowerPage').then((m) => ({ default: m.ControlTowerPage })),
);
const WarehouseOperationsPage = lazy(() =>
  import('../pages/WarehouseOperationsPage').then((m) => ({ default: m.WarehouseOperationsPage })),
);
const ReturnsAndNdrPage = lazy(() =>
  import('../pages/ReturnsAndNdrPage').then((m) => ({ default: m.ReturnsAndNdrPage })),
);
const SupportCenterPage = lazy(() =>
  import('../pages/SupportCenterPage').then((m) => ({ default: m.SupportCenterPage })),
);
const WorkforceFleetSlaPage = lazy(() =>
  import('../pages/WorkforceFleetSlaPage').then((m) => ({ default: m.WorkforceFleetSlaPage })),
);
const BulkBookingPage = lazy(() =>
  import('../pages/BulkBookingPage').then((m) => ({ default: m.BulkBookingPage })),
);
const UsersAccessPage = lazy(() =>
  import('../pages/UsersAccessPage').then((m) => ({ default: m.UsersAccessPage })),
);
const AuditLogsPage = lazy(() =>
  import('../pages/AuditLogsPage').then((m) => ({ default: m.AuditLogsPage })),
);
const AcceptInvitePage = lazy(() =>
  import('../pages/AcceptInvitePage').then((m) => ({ default: m.AcceptInvitePage })),
);
const BranchOrganizationsPage = lazy(() =>
  import('../pages/BranchOrganizationsPage').then((m) => ({ default: m.BranchOrganizationsPage })),
);
const CustomersPage = lazy(() =>
  import('../pages/CustomersPage').then((m) => ({ default: m.CustomersPage })),
);
const NotificationsPage = lazy(() =>
  import('../pages/NotificationsPage').then((m) => ({ default: m.NotificationsPage })),
);
const ExceptionsPage = lazy(() =>
  import('../pages/ExceptionsPage').then((m) => ({ default: m.ExceptionsPage })),
);
const SystemHealthPage = lazy(() =>
  import('../pages/SystemHealthPage').then((m) => ({ default: m.SystemHealthPage })),
);

const RouteFallback: React.FC = () => (
  <div className="min-h-[50vh] flex items-center justify-center">
    <div className="flex flex-col items-center gap-2">
      <div className="w-7 h-7 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
      <p className="text-xs font-medium text-slate-500">Loading workspace module...</p>
    </div>
  </div>
);

export const AppRoutes: React.FC = () => {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        {/* Public Pages */}
        <Route element={<PublicLayout />}>
          <Route path="/" element={<LandingPage />} />
          <Route path="/tracking" element={<PublicTrackingPage />} />
          <Route path="/confirm-delivery/:token" element={<ReceiverConfirmDeliveryPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        </Route>
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/complete-profile" element={<CompleteProfilePage />} />
        </Route>
        <Route path="/set-password" element={<AcceptInvitePage />} />

        {/* Authenticated Dashboard Pages */}
        <Route element={<ProtectedRoute />}>
          <Route element={<DashboardLayout />}>
            {/* Universal authenticated routes */}
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/parcels" element={<ParcelsPage />} />
            <Route path="/parcels/:trackingNumber" element={<ParcelDetailPage />} />
            <Route path="/billing-intelligence" element={<BillingAndIntelligencePage />} />
            <Route path="/finance" element={<BillingAndIntelligencePage />} />
            <Route path="/returns-ndr" element={<ReturnsAndNdrPage />} />
            <Route path="/support" element={<SupportCenterPage />} />

            {/* Booking routes: Admins, Branch Managers, Customers */}
            <Route
              element={<ProtectedRoute allowedRoles={['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'CUSTOMER']} />}
            >
              <Route path="/book-parcel" element={<BookParcelPage />} />
              <Route path="/bulk-booking" element={<BulkBookingPage />} />
            </Route>

            {/* Operational routes: Admins, Branch Managers, Delivery Agents */}
            <Route
              element={
                <ProtectedRoute
                  allowedRoles={['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT']}
                />
              }
            >
              <Route path="/live-tracking" element={<LiveTrackingPage />} />
              <Route path="/assignments" element={<AssignmentsPage />} />
              <Route path="/driver" element={<DriverModePage />} />
              <Route path="/routes" element={<RoutesPage />} />
              <Route path="/linehaul" element={<LinehaulPage />} />
              <Route path="/qr-scanner" element={<QRScannerPage />} />
              <Route path="/workforce-fleet" element={<WorkforceFleetSlaPage />} />
            </Route>

            {/* Management routes: Super Admin, Org Admin, Branch Manager */}
            <Route
              element={<ProtectedRoute allowedRoles={['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER']} />}
            >
              <Route path="/control-tower" element={<ControlTowerPage />} />
              <Route path="/warehouse" element={<WarehouseOperationsPage />} />
              <Route path="/route-planner" element={<RoutePlannerPage />} />
              <Route path="/logistics-companies" element={<LogisticsCompaniesPage />} />
              <Route path="/branch-organizations" element={<BranchOrganizationsPage />} />
              <Route path="/customers" element={<CustomersPage />} />
              <Route path="/route-history" element={<RouteHistoryPage />} />
              <Route path="/tn-logistics" element={<TamilNaduLogisticsPage />} />
              <Route path="/live" element={<FleetLiveMapPage />} />
              <Route path="/employees" element={<EmployeesPage />} />
              <Route path="/vehicles" element={<VehiclesPage />} />
              <Route path="/branches" element={<BranchesPage />} />
              <Route path="/branch-hubs" element={<BranchHubsPage />} />
              <Route path="/partner-network" element={<PartnerNetworkPage />} />
              <Route path="/ai-intelligence" element={<AIIntelligencePage />} />
              <Route path="/reports" element={<ReportsInsightsPage />} />
              <Route path="/exceptions" element={<ExceptionsPage />} />
            </Route>

            {/* Administration routes: Super Admin & Org Admin */}
            <Route element={<ProtectedRoute allowedRoles={['SUPER_ADMIN', 'ORG_ADMIN']} />}>
              <Route path="/users-access" element={<UsersAccessPage />} />
              <Route path="/audit-logs" element={<AuditLogsPage />} />
              <Route path="/system-health" element={<SystemHealthPage />} />
            </Route>
          </Route>
        </Route>

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
};
