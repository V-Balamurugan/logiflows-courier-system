import React from 'react';
import { twMerge } from 'tailwind-merge';

export const Table: React.FC<React.TableHTMLAttributes<HTMLTableElement>> = ({ className, ...props }) => (
  <div className="w-full overflow-x-auto rounded-[16px] border border-[var(--color-line)] bg-[var(--color-surface)] shadow-card">
    <table className={twMerge('w-full text-left border-collapse text-sm', className)} {...props} />
  </div>
);

export const TableHeader: React.FC<React.HTMLAttributes<HTMLTableSectionElement>> = ({ className, ...props }) => (
  <thead className={twMerge('bg-[var(--color-paper-2)] border-b border-[var(--color-line)] text-xs font-mono font-semibold uppercase text-[var(--color-ink-2)]', className)} {...props} />
);

export const TableBody: React.FC<React.HTMLAttributes<HTMLTableSectionElement>> = ({ className, ...props }) => (
  <tbody className={twMerge('divide-y divide-[var(--color-line)] font-medium text-[var(--color-ink)]', className)} {...props} />
);

export const TableRow: React.FC<React.HTMLAttributes<HTMLTableRowElement>> = ({ className, ...props }) => (
  <tr className={twMerge('hover:bg-[var(--color-paper-2)]/60 transition-colors', className)} {...props} />
);

export const TableHead: React.FC<React.ThHTMLAttributes<HTMLTableCellElement>> = ({ className, ...props }) => (
  <th className={twMerge('py-3.5 px-4 font-mono tracking-wider', className)} {...props} />
);

export const TableCell: React.FC<React.TdHTMLAttributes<HTMLTableCellElement>> = ({ className, ...props }) => (
  <td className={twMerge('py-3.5 px-4 align-middle leading-normal', className)} {...props} />
);
