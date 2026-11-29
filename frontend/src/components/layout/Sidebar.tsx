import { NavLink } from "react-router-dom";
import { PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { useCase } from "@/context/CaseContext";
import { Button } from "@/components/ui/Button";
import { NAV_GROUPS, SETTINGS_NAV, type NavItem } from "./navigation";
import { BrandMark } from "./BrandMark";

interface SidebarProps {
  isOpen?: boolean;
  onClose?: () => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
}

function formatCount(n: number): string {
  return n > 999 ? `${(n / 1000).toFixed(n > 9999 ? 0 : 1)}k` : String(n);
}

function NavEntry({
  item,
  collapsed,
  onNavigate,
}: {
  item: NavItem;
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  const { currentCase } = useCase();
  const Icon = item.icon;
  const count = item.count?.(currentCase);

  if (item.availability === "planned" || !item.to) {
    return (
      <li>
        <span
          className={cn(
            "flex h-8 cursor-not-allowed items-center rounded text-sm text-text-disabled",
            collapsed ? "justify-center px-0" : "justify-between gap-2 px-2.5"
          )}
          aria-disabled="true"
          title={item.description ? `${item.label} — ${item.description}` : item.label}
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {!collapsed && <span className="truncate">{item.label}</span>}
          </span>
          {!collapsed && (
            <span className="rounded-sm border border-border px-1 text-[10px] font-medium uppercase tracking-wide">
              Planned
            </span>
          )}
        </span>
      </li>
    );
  }

  return (
    <li>
      <NavLink
        to={item.to}
        onClick={onNavigate}
        title={collapsed ? item.label : item.description}
        aria-label={collapsed ? item.label : undefined}
        className={({ isActive }) =>
          cn(
            "group relative flex h-8 items-center rounded text-sm transition-colors duration-150",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
            collapsed ? "justify-center px-0" : "justify-between gap-2 px-2.5",
            isActive
              ? "bg-surface-muted font-medium text-text-primary"
              : "text-text-secondary hover:bg-surface-subtle hover:text-text-primary"
          )
        }
      >
        {({ isActive }) => (
          <>
            {isActive && (
              <span
                className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-accent transition-opacity duration-150"
                aria-hidden="true"
              />
            )}
            <span className={cn("flex min-w-0 items-center", collapsed ? "justify-center" : "gap-2.5")}>
              <Icon
                className={cn(
                  "h-4 w-4 shrink-0 transition-colors duration-150",
                  isActive ? "text-accent" : "text-text-muted group-hover:text-text-secondary"
                )}
                aria-hidden="true"
              />
              {!collapsed && <span className="truncate">{item.label}</span>}
            </span>
            {!collapsed &&
              (item.availability === "preview" ? (
                <span className="rounded-sm border border-status-warning/30 bg-status-warning-bg/50 px-1 text-[10px] font-medium uppercase tracking-wide text-status-warning">
                  Preview
                </span>
              ) : typeof count === "number" ? (
                <span className="font-mono text-2xs tabular-nums text-text-muted">{formatCount(count)}</span>
              ) : null)}
          </>
        )}
      </NavLink>
    </li>
  );
}

export function Sidebar({ isOpen, onClose, collapsed = false, onToggleCollapse }: SidebarProps) {
  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-[39] animate-fade-in bg-black/60 backdrop-blur-[1px] md:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        id="app-sidebar"
        className={cn(
          "z-sidebar flex shrink-0 select-none flex-col border-r border-border bg-surface transition-[width,transform] duration-150",
          "fixed inset-y-0 left-0 md:static md:translate-x-0",
          collapsed ? "w-sidebar md:w-sidebar-collapsed" : "w-sidebar",
          isOpen ? "translate-x-0" : "-translate-x-full"
        )}
        aria-label="Primary"
      >
        {/* Brand */}
        <div
          className={cn(
            "flex h-topbar shrink-0 items-center border-b border-border",
            collapsed ? "justify-between px-3.5 md:justify-center md:px-0" : "justify-between px-3.5"
          )}
        >
          <NavLink
            to="/"
            onClick={onClose}
            title="ForensicLens — Back to homepage"
            className="flex items-center gap-2.5 rounded transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <BrandMark />
            <span className={cn("leading-tight", collapsed && "md:hidden")}>
              <span className="block text-sm font-semibold tracking-tight text-text-primary">ForensicLens</span>
              <span className="block font-mono text-[10px] uppercase tracking-[0.08em] text-text-muted">
                Intelligence Lab
              </span>
            </span>
          </NavLink>
          <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label="Close navigation" className="md:hidden">
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label="Main navigation">
          {NAV_GROUPS.map((group, idx) => (
            <div key={group.id} className={cn("mb-4 last:mb-0", idx > 0 && collapsed && "md:border-t md:border-border-subtle md:pt-3")}>
              <h2
                className={cn(
                  "mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-text-disabled",
                  collapsed && "md:sr-only"
                )}
              >
                {group.label}
              </h2>
              <ul className="space-y-0.5">
                {group.items.map((item) => (
                  <NavEntry
                    key={item.label}
                    item={item}
                    collapsed={collapsed}
                    onNavigate={onClose}
                  />
                ))}
              </ul>
            </div>
          ))}
        </nav>

        {/* Footer */}
        <div className="shrink-0 border-t border-border px-2 py-2">
          <ul className="space-y-0.5">
            <NavEntry item={SETTINGS_NAV} collapsed={collapsed} onNavigate={onClose} />
            {onToggleCollapse && (
              <li className="hidden md:block">
                <button
                  type="button"
                  onClick={onToggleCollapse}
                  aria-expanded={!collapsed}
                  aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                  title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                  className={cn(
                    "flex h-8 w-full items-center rounded text-xs text-text-muted transition-colors duration-150",
                    "hover:bg-surface-subtle hover:text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
                    collapsed ? "justify-center px-0" : "gap-2.5 px-2.5"
                  )}
                >
                  {collapsed ? (
                    <PanelLeftOpen className="h-4 w-4 shrink-0" aria-hidden="true" />
                  ) : (
                    <>
                      <PanelLeftClose className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>Collapse sidebar</span>
                    </>
                  )}
                </button>
              </li>
            )}
          </ul>
        </div>
      </aside>
    </>
  );
}
