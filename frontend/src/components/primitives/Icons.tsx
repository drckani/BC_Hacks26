interface IconProps {
  className?: string;
}

const base = "size-4";

export function PlayIcon({ className = base }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={className} aria-hidden>
      <path d="M4.5 2.6a.8.8 0 0 1 1.2-.7l7.1 5.4a.8.8 0 0 1 0 1.4L5.7 14.1a.8.8 0 0 1-1.2-.7V2.6Z" />
    </svg>
  );
}

export function PauseIcon({ className = base }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={className} aria-hidden>
      <rect x="3.6" y="2.6" width="3.2" height="10.8" rx="0.8" />
      <rect x="9.2" y="2.6" width="3.2" height="10.8" rx="0.8" />
    </svg>
  );
}

export function StepBackIcon({ className = base }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={className} aria-hidden>
      <path d="M3 3.2h1.6v9.6H3z" />
      <path d="M13 3.9a.8.8 0 0 0-1.2-.7L5.9 7.3a.8.8 0 0 0 0 1.4l5.9 4.1a.8.8 0 0 0 1.2-.7V3.9Z" />
    </svg>
  );
}

export function StepForwardIcon({ className = base }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={className} aria-hidden>
      <path d="M11.4 3.2H13v9.6h-1.6z" />
      <path d="M3 3.9a.8.8 0 0 1 1.2-.7l5.9 4.1a.8.8 0 0 1 0 1.4l-5.9 4.1A.8.8 0 0 1 3 12.1V3.9Z" />
    </svg>
  );
}

export function ResetIcon({ className = base }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" className={className} fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
      <path d="M3.2 8a4.8 4.8 0 1 0 1.5-3.5" strokeLinecap="round" />
      <path d="M3 2.4v3h3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function ChevronIcon({ className = base }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" className={className} fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
      <path d="m4 6 4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
