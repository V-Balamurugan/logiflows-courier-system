import React from 'react';
import { ChevronRight } from 'lucide-react';
import { Link, useInRouterContext } from 'react-router-dom';

export interface BreadcrumbItem {
  label: string;
  path?: string;
}

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  breadcrumbs?: BreadcrumbItem[];
  actions?: React.ReactNode;
  badge?: React.ReactNode;
  className?: string;
}

export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  subtitle,
  breadcrumbs = [{ label: 'LogiFlows', path: '/dashboard' }],
  actions,
  badge,
  className = '',
}) => {
  const inRouter = useInRouterContext();

  return (
    <div className={`pb-4 border-b border-[#DDD3C5] dark:border-[#342F28] flex flex-col md:flex-row md:items-end justify-between gap-4 ${className}`}>
      <div>
        {/* Breadcrumb trace */}
        {breadcrumbs && breadcrumbs.length > 0 && (
          <nav className="flex items-center gap-1.5 text-xs font-mono text-[#777168] dark:text-[#A3998B] mb-1.5">
            {breadcrumbs.map((crumb, idx) => (
              <React.Fragment key={idx}>
                {idx > 0 && <ChevronRight className="w-3 h-3 text-[#A29B90] dark:text-[#71685C]" />}
                {crumb.path ? (
                  inRouter ? (
                    <Link
                      to={crumb.path}
                      className="hover:text-[#B76E43] dark:hover:text-[#D07A4F] transition-colors"
                    >
                      {crumb.label}
                    </Link>
                  ) : (
                    <a
                      href={crumb.path}
                      className="hover:text-[#B76E43] dark:hover:text-[#D07A4F] transition-colors"
                    >
                      {crumb.label}
                    </a>
                  )
                ) : (
                  <span className="text-[#25231F] dark:text-[#EFE6D6] font-semibold">
                    {crumb.label}
                  </span>
                )}
              </React.Fragment>
            ))}
          </nav>
        )}

        {/* Title and Badge */}
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold font-mono tracking-tight text-[#25231F] dark:text-[#EFE6D6]">
            {title}
          </h1>
          {badge}
        </div>

        {subtitle && (
          <p className="text-xs text-[#777168] dark:text-[#A3998B] mt-1 max-w-2xl leading-relaxed">
            {subtitle}
          </p>
        )}
      </div>

      {actions && (
        <div className="flex items-center gap-2 shrink-0 flex-wrap">
          {actions}
        </div>
      )}
    </div>
  );
};
