import type { ReactNode } from "react";

interface PanelProps {
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  dense?: boolean;
}

/** The single container style used across both interfaces. */
export function Panel({ title, action, children, className = "", bodyClassName = "", dense = false }: PanelProps) {
  return (
    <section className={`flex min-h-0 flex-col border border-line bg-panel ${className}`}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-3.5 py-2">
          <h2 className="eyebrow">{title}</h2>
          {action}
        </header>
      )}
      <div className={`${dense ? "" : "p-3.5"} min-h-0 flex-1 ${bodyClassName}`}>{children}</div>
    </section>
  );
}
