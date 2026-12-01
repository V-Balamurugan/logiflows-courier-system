export const tokens = {
  colors: {
    // Primary tokens
    bg: 'var(--bg)',
    surface: 'var(--surface)',
    surface2: 'var(--surface-2)',
    ink: 'var(--ink)',
    inkMuted: 'var(--ink-muted)',
    inkSubtle: 'var(--ink-subtle)',
    border: 'var(--border)',
    borderStrong: 'var(--border-strong)',
    accent: 'var(--accent)',
    accent2: 'var(--accent-2)',

    // Backward-compatible aliases
    canvas: 'var(--bg-canvas)',
    surfaceElevated: 'var(--bg-surface-elevated)',
    surfaceSubtle: 'var(--bg-surface-subtle)',
    textPrimary: 'var(--text-primary)',
    textSecondary: 'var(--text-secondary)',
    textTertiary: 'var(--text-tertiary)',
    borderSubtle: 'var(--border-subtle)',
    borderDefault: 'var(--border-default)',
    accentPrimary: 'var(--accent-primary)',
    accentSecondary: 'var(--accent-secondary)',
    statusInfo: 'var(--status-info)',
    statusSuccess: 'var(--status-success)',
    statusWarning: 'var(--status-warning)',
    statusDanger: 'var(--status-danger)',
  },
  radii: {
    card: 'var(--radius-card)',
    pill: 'var(--radius-pill)',
  },
  shadows: {
    warm: 'var(--shadow)',
    warmSm: 'var(--shadow-sm)',
    editorial: 'var(--shadow-editorial)',
    editorialSm: 'var(--shadow-editorial-sm)',
    card: 'var(--shadow-card)',
  },
  fonts: {
    heading: 'var(--font-heading)',
    sans: 'var(--font-sans)',
    mono: 'var(--font-mono)',
  },
} as const;
