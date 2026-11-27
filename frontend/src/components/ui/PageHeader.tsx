import React from 'react';
import { ChevronRight } from 'lucide-react';
import { Link, useInRouterContext } from 'react-router-dom';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface BreadcrumbItem {
  label: string;
  path?: string;
}

export interface PageHeaderProps {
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
    <div
      className={twMerge(
        'pb-5 border-b border-[var(--color-line)] flex flex-col md:flex-row md:items-end justify-between gap-4',
        className
      )}
    >
      <div>
        {/* Breadcrumb trace */}
        {breadcrumbs && breadcrumbs.length > 0 && (
          <nav className="flex items-center gap-1.5 text-xs font-mono text-[var(--color-ink-2)] mb-2">
            {breadcrumbs.map((crumb, idx) => (
              <React.Fragment key={idx}>
                {idx > 0 && <ChevronRight className="w-3 h-3 text-[var(--color-ink-3)]" />}
                {crumb.path ? (
                  inRouter ? (
                    <Link
                      to={crumb.path}
                      className="hover:text-[var(--color-accent)] transition-colors"
                    >
                      {crumb.label}
                    </Link>
                  ) : (
                    <a
                      href={crumb.path}
                      className="hover:text-[var(--color-accent)] transition-colors"
                    >
                      {crumb.label}
                    </a>
                  )
                ) : (
                  <span className="text-[var(--color-ink)] font-semibold">
                    {crumb.label}
                  </span>
                )}
              </React.Fragment>
            ))}
          </nav>
        )}

        {/* Title and Badge */}
        <div className="flex items-center gap-3">
          <h1 className="text-2xl sm:text-3xl font-heading font-semibold tracking-tight text-[var(--color-ink)]">
            {title}
          </h1>
          {badge}
        </div>

        {subtitle && (
          <p className="text-xs sm:text-sm text-[var(--color-ink-2)] mt-1 max-w-2xl leading-relaxed">
            {subtitle}
          </p>
        )}
      </div>

      {actions && (
        <div className="flex items-center gap-2.5 shrink-0 flex-wrap">
          {actions}
        </div>
      )}
    </div>
  );
};
