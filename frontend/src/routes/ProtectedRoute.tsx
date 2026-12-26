import React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { Truck } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { UserRole } from '../types';

interface ProtectedRouteProps {
  allowedRoles?: UserRole[];
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ allowedRoles }) => {
  const { user, loading, requiresEmailVerification } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="flex flex-col items-center gap-3 lf-panel-enter">
          <div className="relative w-12 h-12 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-xs animate-pulse-soft">
            <Truck className="w-5 h-5" />
          </div>
          <p className="text-xs font-medium text-slate-500">Initializing LogiFlows workspace...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (
    user.role === 'CUSTOMER' &&
    requiresEmailVerification &&
    location.pathname !== '/verify-email' &&
    location.pathname !== '/profile'
  ) {
    return <Navigate to="/verify-email" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to="/dashboard" replace />;
  }

  return <Outlet />;
};
