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
    <div className={`pb-5 border-b border-[var(--border)] flex flex-col md:flex-row md:items-end justify-between gap-4 ${className}`}>
      <div>
        {/* Breadcrumb trace */}
        {breadcrumbs && breadcrumbs.length > 0 && (
          <nav className="flex items-center gap-1.5 text-xs font-mono text-[var(--ink-muted)] mb-2">
            {breadcrumbs.map((crumb, idx) => (
              <React.Fragment key={idx}>
                {idx > 0 && <ChevronRight className="w-3 h-3 text-[var(--ink-subtle)]" />}
                {crumb.path ? (
                  inRouter ? (
                    <Link
                      to={crumb.path}
                      className="hover:text-[var(--accent)] transition-colors"
                    >
                      {crumb.label}
                    </Link>
                  ) : (
                    <a
                      href={crumb.path}
                      className="hover:text-[var(--accent)] transition-colors"
                    >
                      {crumb.label}
                    </a>
                  )
                ) : (
                  <span className="text-[var(--ink)] font-semibold">
                    {crumb.label}
                  </span>
                )}
              </React.Fragment>
            ))}
          </nav>
        )}

        {/* Title and Badge */}
        <div className="flex items-center gap-3">
          <h1 className="text-2xl sm:text-3xl font-heading font-semibold tracking-tight text-[var(--ink)]">
            {title}
          </h1>
          {badge}
        </div>

        {subtitle && (
          <p className="text-xs sm:text-sm text-[var(--ink-muted)] mt-1 max-w-2xl leading-relaxed">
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
