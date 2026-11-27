import React from 'react';

/**
 * Pure SVG Isometric 30-degree projection illustrations
 * Palette: Warm paper cream, terracotta accent, sage secondary, 1.5px ink stroke
 */

export interface IsometricProps {
  className?: string;
  size?: number;
}

export const IsometricHeroScene: React.FC<{ className?: string }> = ({ className = '' }) => {
  return (
    <svg
      viewBox="0 0 800 420"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`w-full max-w-3xl mx-auto h-auto select-none ${className}`}
      aria-label="Isometric illustration of intelligent courier routing, custody transfers, and fleet delivery"
      role="img"
    >
      <defs>
        {/* Soft Warm Ground Shadows */}
        <filter id="isometric-shadow" x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="8" stdDeviation="12" floodColor="#2b2118" floodOpacity="0.09" />
        </filter>
        <linearGradient id="warm-surface" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#fbf6ee" />
          <stop offset="100%" stopColor="#efe3d3" />
        </linearGradient>
        <linearGradient id="terracotta-grad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#d9634b" />
          <stop offset="100%" stopColor="#c8553d" />
        </linearGradient>
        <linearGradient id="sage-grad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#3d8c86" />
          <stop offset="100%" stopColor="#2f6f6a" />
        </linearGradient>
      </defs>

      {/* Grid Floor Lines (Isometric 30 deg projection) */}
      <g stroke="#e0d2bf" strokeWidth="1" strokeDasharray="4 6" opacity="0.75">
        <line x1="120" y1="210" x2="680" y2="210" />
        <line x1="200" y1="130" x2="600" y2="360" />
        <line x1="600" y1="130" x2="200" y2="360" />
      </g>

      {/* Ground shadows for all 3 isometric platform hubs */}
      <ellipse cx="200" cy="275" rx="90" ry="45" fill="#2b2118" fillOpacity="0.06" />
      <ellipse cx="400" cy="215" rx="120" ry="60" fill="#2b2118" fillOpacity="0.08" />
      <ellipse cx="600" cy="275" rx="90" ry="45" fill="#2b2118" fillOpacity="0.06" />

      {/* Isometric Inter-Hub Connecting Pipelines */}
      <path
        d="M 200 240 Q 300 200 360 190"
        stroke="#6b5d4f"
        strokeWidth="2.5"
        strokeLinecap="round"
        fill="none"
      />
      <path
        d="M 440 190 Q 500 200 600 240"
        stroke="#6b5d4f"
        strokeWidth="2.5"
        strokeLinecap="round"
        fill="none"
      />

      {/* Traveling Packets (Animated along the paths) */}
      <circle cx="200" cy="240" r="5" fill="#c8553d">
        <animateMotion
          path="M 0 0 Q 100 -40 160 -50"
          dur="2.4s"
          repeatCount="indefinite"
        />
      </circle>
      <circle cx="440" cy="190" r="5" fill="#2f6f6a">
        <animateMotion
          path="M 0 0 Q 60 10 160 50"
          dur="2.4s"
          repeatCount="indefinite"
        />
      </circle>

      {/* HUB 1 (Left): Customer Booking & Origin Intake */}
      <g transform="translate(130, 160)">
        {/* Base Block */}
        <path d="M 70 20 L 140 60 L 70 100 L 0 60 Z" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 0 60 L 70 100 L 70 140 L 0 100 Z" fill="#e0d2bf" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 140 60 L 70 100 L 70 140 L 140 100 Z" fill="#d4c3ad" stroke="#2b2118" strokeWidth="1.5" />

        {/* Consignment Package on Top */}
        <path d="M 70 5 L 95 20 L 70 35 L 45 20 Z" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 45 20 L 70 35 L 70 55 L 45 40 Z" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 95 20 L 70 35 L 70 55 L 95 40 Z" fill="#e0d2bf" stroke="#2b2118" strokeWidth="1.5" />
        {/* Ribbon Stripe */}
        <path d="M 65 8 L 75 14 L 75 55 L 65 49 Z" fill="#c8553d" />

        {/* Label */}
        <text x="70" y="165" textAnchor="middle" fill="#6b5d4f" fontFamily="JetBrains Mono" fontSize="11" fontWeight="600">
          ORIGIN HUB
        </text>
      </g>

      {/* HUB 2 (Center, Elevated): Central Smart Dispatch & Route Optimization Engine */}
      <g transform="translate(320, 75)" filter="url(#isometric-shadow)">
        {/* Main Central Tower Block */}
        <path d="M 80 20 L 160 65 L 80 110 L 0 65 Z" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 0 65 L 80 110 L 80 165 L 0 120 Z" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 160 65 L 80 110 L 80 165 L 160 120 Z" fill="#e0d2bf" stroke="#2b2118" strokeWidth="1.5" />

        {/* Upper Level / Sensor Deck */}
        <path d="M 80 5 L 130 33 L 80 62 L 30 33 Z" fill="#c8553d" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 30 33 L 80 62 L 80 82 L 30 53 Z" fill="#b04630" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 130 33 L 80 62 L 80 82 L 130 53 Z" fill="#993824" stroke="#2b2118" strokeWidth="1.5" />

        {/* Radar / Pulsing Beacon */}
        <circle cx="80" cy="22" r="6" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
        <circle cx="80" cy="22" r="14" stroke="#c8553d" strokeWidth="1" strokeDasharray="3 3" opacity="0.8">
          <animate attributeName="r" values="8;18;8" dur="2s" repeatCount="indefinite" />
          <animate attributeName="opacity" values="0.8;0.2;0.8" dur="2s" repeatCount="indefinite" />
        </circle>

        {/* Server Indicator Lights */}
        <circle cx="25" cy="85" r="2.5" fill="#2f6f6a" />
        <circle cx="35" cy="91" r="2.5" fill="#2f6f6a" />
        <circle cx="45" cy="97" r="2.5" fill="#c8553d" />

        {/* Label */}
        <text x="80" y="190" textAnchor="middle" fill="#2b2118" fontFamily="Fraunces" fontSize="13" fontWeight="600">
          ROUTING ENGINE
        </text>
        <text x="80" y="206" textAnchor="middle" fill="#6b5d4f" fontFamily="JetBrains Mono" fontSize="10">
          2-Opt & Custody Chain
        </text>
      </g>

      {/* HUB 3 (Right): Fleet Van & Final Delivery */}
      <g transform="translate(530, 160)">
        {/* Base Block */}
        <path d="M 70 20 L 140 60 L 70 100 L 0 60 Z" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 0 60 L 70 100 L 70 140 L 0 100 Z" fill="#e0d2bf" stroke="#2b2118" strokeWidth="1.5" />
        <path d="M 140 60 L 70 100 L 70 140 L 140 100 Z" fill="#d4c3ad" stroke="#2b2118" strokeWidth="1.5" />

        {/* Isometric Delivery Van */}
        <g transform="translate(30, 10)">
          {/* Van Body */}
          <path d="M 40 10 L 75 30 L 40 50 L 5 30 Z" fill="#2f6f6a" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 5 30 L 40 50 L 40 70 L 5 50 Z" fill="#265955" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 75 30 L 40 50 L 40 70 L 75 50 Z" fill="#1f4a46" stroke="#2b2118" strokeWidth="1.5" />
          {/* Windshield */}
          <path d="M 38 18 L 60 30 L 40 42 L 18 30 Z" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1" />
          {/* Wheels */}
          <ellipse cx="20" cy="54" rx="4" ry="7" fill="#2b2118" />
          <ellipse cx="60" cy="54" rx="4" ry="7" fill="#2b2118" />
        </g>

        {/* Label */}
        <text x="70" y="165" textAnchor="middle" fill="#6b5d4f" fontFamily="JetBrains Mono" fontSize="11" fontWeight="600">
          LAST-MILE FLEET
        </text>
      </g>
    </svg>
  );
};

export const IsometricNodeIcon: React.FC<{ type: 'hub' | 'truck' | 'parcel' | 'lock' | 'route' | 'user'; size?: number }> = ({
  type,
  size = 40,
}) => {
  switch (type) {
    case 'hub':
      return (
        <svg width={size} height={size} viewBox="0 0 40 40" fill="none">
          <path d="M 20 4 L 36 13 L 20 22 L 4 13 Z" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 4 13 L 20 22 L 20 34 L 4 25 Z" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 36 13 L 20 22 L 20 34 L 36 25 Z" fill="#e0d2bf" stroke="#2b2118" strokeWidth="1.5" />
          <circle cx="20" cy="13" r="3" fill="#c8553d" />
        </svg>
      );
    case 'truck':
      return (
        <svg width={size} height={size} viewBox="0 0 40 40" fill="none">
          <path d="M 20 6 L 36 15 L 20 24 L 4 15 Z" fill="#2f6f6a" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 4 15 L 20 24 L 20 33 L 4 24 Z" fill="#265955" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 36 15 L 20 24 L 20 33 L 36 24 Z" fill="#1f4a46" stroke="#2b2118" strokeWidth="1.5" />
          <ellipse cx="12" cy="27" rx="2.5" ry="4" fill="#2b2118" />
          <ellipse cx="28" cy="27" rx="2.5" ry="4" fill="#2b2118" />
        </svg>
      );
    case 'parcel':
      return (
        <svg width={size} height={size} viewBox="0 0 40 40" fill="none">
          <path d="M 20 5 L 34 13 L 20 21 L 6 13 Z" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 6 13 L 20 21 L 20 33 L 6 25 Z" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 34 13 L 20 21 L 20 33 L 34 25 Z" fill="#e0d2bf" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 18 7 L 22 9 L 22 33 L 18 31 Z" fill="#c8553d" />
        </svg>
      );
    case 'lock':
      return (
        <svg width={size} height={size} viewBox="0 0 40 40" fill="none">
          <rect x="10" y="16" width="20" height="18" rx="4" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 14 16 V 11 C 14 7.7 16.7 5 20 5 C 23.3 5 26 7.7 26 11 V 16" stroke="#2b2118" strokeWidth="1.5" strokeLinecap="round" />
          <circle cx="20" cy="24" r="2.5" fill="#c8553d" />
        </svg>
      );
    case 'route':
      return (
        <svg width={size} height={size} viewBox="0 0 40 40" fill="none">
          <circle cx="10" cy="12" r="4" fill="#c8553d" stroke="#2b2118" strokeWidth="1.5" />
          <circle cx="30" cy="28" r="4" fill="#2f6f6a" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 13 14 C 20 18, 18 24, 27 26" stroke="#6b5d4f" strokeWidth="2" strokeDasharray="3 3" />
        </svg>
      );
    default:
      return (
        <svg width={size} height={size} viewBox="0 0 40 40" fill="none">
          <circle cx="20" cy="14" r="6" fill="#fbf6ee" stroke="#2b2118" strokeWidth="1.5" />
          <path d="M 8 32 C 8 26 13 22 20 22 C 27 22 32 26 32 32" fill="#efe3d3" stroke="#2b2118" strokeWidth="1.5" />
        </svg>
      );
  }
};
