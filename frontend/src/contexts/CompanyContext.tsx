import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { branchApi, organizationApi } from '../api';
import { getSelectedOrgHeaderStorage, setSelectedOrgHeaderStorage } from '../api/client';
import { Branch, Organization } from '../types';
import { useAuth } from './AuthContext';

interface CompanyContextType {
  authorizedCompanies: Organization[];
  selectedOrganizationId: number | null;
  activeCompany: Organization | null;
  branches: Branch[];
  selectedBranchId: number | 'ALL';
  contextVersion: number;
  switching: boolean;
  switchCompany: (orgId: number) => void;
  switchBranch: (branchId: number | 'ALL') => void;
  refreshContext: () => Promise<void>;
}

const CompanyContext = createContext<CompanyContextType | undefined>(undefined);

export const CompanyProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, token } = useAuth();
  const queryClient = useQueryClient();

  const [authorizedCompanies, setAuthorizedCompanies] = useState<Organization[]>([]);
  const [selectedOrganizationId, setSelectedOrganizationId] = useState<number | null>(null);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<number | 'ALL'>('ALL');
  const [contextVersion, setContextVersion] = useState<number>(0);
  const [switching, setSwitching] = useState<boolean>(false);

  const loadAuthorizedAndBranches = useCallback(async () => {
    if (!user || !token) {
      setAuthorizedCompanies([]);
      setSelectedOrganizationId(null);
      setBranches([]);
      setSelectedBranchId('ALL');
      setSelectedOrgHeaderStorage(null);
      return;
    }

    try {
      const companies = await organizationApi.listAuthorized();
      setAuthorizedCompanies(companies);

      let targetOrgId: number | null = null;
      if (user.role === 'SUPER_ADMIN') {
        const stored = getSelectedOrgHeaderStorage();
        const storedExists = stored ? companies.some((c) => c.id === stored) : false;
        const tnDemoFirst = companies.find((c) => c.code.startsWith('TN-DEMO-'));
        targetOrgId = storedExists
          ? stored
          : tnDemoFirst?.id ?? companies[0]?.id ?? user.organization_id ?? null;
      } else {
        targetOrgId = user.organization_id ?? companies[0]?.id ?? null;
      }

      setSelectedOrgHeaderStorage(targetOrgId);
      setSelectedOrganizationId(targetOrgId);

      if (user.role !== 'CUSTOMER') {
        const brs = await branchApi.list().catch(() => []);
        setBranches(brs);
        if (user.role === 'BRANCH_MANAGER' && user.branch_id) {
          setSelectedBranchId(user.branch_id);
        } else {
          setSelectedBranchId('ALL');
        }
      } else {
        setBranches([]);
        setSelectedBranchId('ALL');
      }
    } catch {
      // Leave gracefully empty if user has no authorized organizations
    }
  }, [user, token]);

  useEffect(() => {
    loadAuthorizedAndBranches();
  }, [loadAuthorizedAndBranches]);

  const switchCompany = useCallback(
    async (orgId: number) => {
      if (!user || user.role !== 'SUPER_ADMIN') return;
      if (orgId === selectedOrganizationId) return;

      // Immediately clear stale previous company data and invalidate queries (§5)
      setSwitching(true);
      setBranches([]);
      setSelectedBranchId('ALL');
      setSelectedOrgHeaderStorage(orgId);
      setSelectedOrganizationId(orgId);
      queryClient.clear();
      setContextVersion((v) => v + 1);

      try {
        const brs = await branchApi.list().catch(() => []);
        setBranches(brs);
      } finally {
        setTimeout(() => setSwitching(false), 180);
      }
    },
    [user, selectedOrganizationId, queryClient],
  );

  const switchBranch = useCallback((branchId: number | 'ALL') => {
    setSelectedBranchId(branchId);
    setContextVersion((v) => v + 1);
  }, []);

  const refreshContext = useCallback(async () => {
    await loadAuthorizedAndBranches();
    queryClient.clear();
    setContextVersion((v) => v + 1);
  }, [loadAuthorizedAndBranches, queryClient]);

  const activeCompany = useMemo(
    () => authorizedCompanies.find((c) => c.id === selectedOrganizationId) || authorizedCompanies[0] || null,
    [authorizedCompanies, selectedOrganizationId],
  );

  return (
    <CompanyContext.Provider
      value={{
        authorizedCompanies,
        selectedOrganizationId,
        activeCompany,
        branches,
        selectedBranchId,
        contextVersion,
        switching,
        switchCompany,
        switchBranch,
        refreshContext,
      }}
    >
      {children}
    </CompanyContext.Provider>
  );
};

export const useCompany = (): CompanyContextType => {
  const ctx = useContext(CompanyContext);
  if (!ctx) {
    // Graceful default for standalone component unit tests wrapped only in AuthProvider
    return {
      authorizedCompanies: [],
      selectedOrganizationId: null,
      activeCompany: null,
      branches: [],
      selectedBranchId: 'ALL',
      contextVersion: 0,
      switching: false,
      switchCompany: () => {},
      switchBranch: () => {},
      refreshContext: async () => {},
    };
  }
  return ctx;
};
