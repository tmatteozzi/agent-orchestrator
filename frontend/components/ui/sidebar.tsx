"use client";
import { cn } from "@/lib/utils";
import Link from "next/link";
import React, { useState, useEffect, createContext, useContext } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconMenu2,
  IconX,
} from "@tabler/icons-react";

const SPRING = { type: "spring", bounce: 0, duration: 0.35 } as const;

interface SidebarContextProps {
  /** Whether labels are shown (desktop expanded, or mobile panel). */
  expanded: boolean;
  /** Mobile panel state. */
  mobileOpen: boolean;
  setMobileOpen: React.Dispatch<React.SetStateAction<boolean>>;
}

const SidebarContext = createContext<SidebarContextProps | undefined>(
  undefined
);

export const useSidebar = () => {
  const context = useContext(SidebarContext);
  if (!context) {
    throw new Error("useSidebar must be used within a Sidebar");
  }
  return context;
};

export const Sidebar = ({ children }: { children: React.ReactNode }) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  return (
    <SidebarContext.Provider
      value={{ expanded: false, mobileOpen, setMobileOpen }}
    >
      {children}
    </SidebarContext.Provider>
  );
};

export const SidebarBody = ({
  className,
  children,
  title,
}: {
  className?: string;
  children: React.ReactNode;
  /** Shown in the mobile top bar. */
  title?: React.ReactNode;
}) => (
  <>
    <DesktopSidebar className={className}>{children}</DesktopSidebar>
    <MobileSidebar className={className} title={title}>
      {children}
    </MobileSidebar>
  </>
);

export const DesktopSidebar = ({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) => {
  const ctx = useSidebar();
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [pinned, setPinned] = useState(false);
  const expanded = pinned || hovered || focused;

  return (
    <SidebarContext.Provider value={{ ...ctx, expanded }}>
      {/* Reserves the collapsed width so content never shifts. */}
      <div className="relative hidden w-[68px] shrink-0 md:block">
        <motion.aside
          initial={false}
          animate={{ width: expanded ? 240 : 68 }}
          transition={SPRING}
          onMouseEnter={() => setHovered(true)}
          onMouseLeave={() => setHovered(false)}
          onFocus={(e) => {
            if (e.target.matches(":focus-visible")) setFocused(true);
          }}
          onBlur={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false);
          }}
          className={cn(
            "material-thick absolute inset-y-0 left-0 z-30 flex flex-col gap-4 overflow-hidden p-3",
            "shadow-[1px_0_0_0_rgba(0,0,0,0.05),8px_0_24px_-12px_rgba(0,0,0,0.12)]",
            "dark:shadow-[1px_0_0_0_rgba(255,255,255,0.06),8px_0_24px_-12px_rgba(0,0,0,0.5)]",
            className
          )}
        >
          <div className="flex min-h-0 flex-1 flex-col">{children}</div>
          <button
            type="button"
            onClick={() => setPinned((p) => !p)}
            aria-expanded={expanded}
            aria-label={
              expanded ? "Contraer barra lateral" : "Expandir barra lateral"
            }
            className="flex h-10 w-11 shrink-0 items-center justify-center rounded-xl text-muted transition-[background-color,transform] duration-100 hover:bg-black/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:hover:bg-white/10"
          >
            {expanded ? (
              <IconLayoutSidebarLeftCollapse size={20} stroke={1.75} />
            ) : (
              <IconLayoutSidebarLeftExpand size={20} stroke={1.75} />
            )}
          </button>
        </motion.aside>
      </div>
    </SidebarContext.Provider>
  );
};

export const MobileSidebar = ({
  className,
  children,
  title,
}: {
  className?: string;
  children: React.ReactNode;
  title?: React.ReactNode;
}) => {
  const ctx = useSidebar();
  const { mobileOpen, setMobileOpen } = ctx;

  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [mobileOpen, setMobileOpen]);

  return (
    <SidebarContext.Provider value={{ ...ctx, expanded: true }}>
      <div className="material-thick sticky top-0 z-20 flex h-14 shrink-0 items-center gap-3 px-4 md:hidden">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          aria-label="Abrir menú"
          aria-expanded={mobileOpen}
          className="-ml-2 flex h-10 w-10 items-center justify-center rounded-xl transition-[background-color,transform] duration-100 hover:bg-black/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:hover:bg-white/10"
        >
          <IconMenu2 size={22} stroke={1.75} />
        </button>
        {title}
      </div>
      <AnimatePresence>
        {mobileOpen && (
          <motion.div
            initial={{ x: "-100%" }}
            animate={{ x: 0 }}
            exit={{ x: "-100%" }}
            transition={SPRING}
            role="dialog"
            aria-label="Menú"
            className={cn(
              "fixed inset-y-0 left-0 z-[100] flex w-[min(20rem,85vw)] flex-col bg-background p-4 shadow-[8px_0_32px_-8px_rgba(0,0,0,0.25)] md:hidden",
              className
            )}
          >
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Cerrar menú"
              className="absolute right-4 top-4 flex h-10 w-10 items-center justify-center rounded-xl transition-[background-color,transform] duration-100 hover:bg-black/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:hover:bg-white/10"
            >
              <IconX size={22} stroke={1.75} />
            </button>
            <div
              className="flex min-h-0 flex-1 flex-col"
              onClick={(e) => {
                if ((e.target as HTMLElement).closest("a"))
                  setMobileOpen(false);
              }}
            >
              {children}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </SidebarContext.Provider>
  );
};

/** Label that fades with opacity; layout stays stable. */
export const SidebarLabel = ({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) => {
  const { expanded } = useSidebar();
  return (
    <motion.span
      initial={false}
      animate={{ opacity: expanded ? 1 : 0 }}
      transition={SPRING}
      aria-hidden
      className={cn("overflow-hidden whitespace-nowrap", className)}
    >
      {children}
    </motion.span>
  );
};

export const SidebarLink = ({
  label,
  href,
  icon,
  active = false,
  className,
}: {
  label: string;
  href: string;
  icon: React.ReactNode;
  active?: boolean;
  className?: string;
}) => {
  const { expanded } = useSidebar();
  return (
    <Link
      href={href}
      aria-label={label}
      aria-current={active ? "page" : undefined}
      title={expanded ? undefined : label}
      className={cn(
        "flex h-10 items-center gap-3 rounded-xl px-[10px] text-sm text-foreground transition-[background-color,transform] duration-100 active:scale-[0.97]",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
        active
          ? "bg-black/5 font-medium dark:bg-white/10"
          : "hover:bg-black/[0.03] dark:hover:bg-white/5",
        className
      )}
    >
      <span
        className={cn(
          "flex size-5 shrink-0 items-center justify-center",
          active ? "text-foreground" : "text-muted"
        )}
      >
        {icon}
      </span>
      <SidebarLabel>{label}</SidebarLabel>
    </Link>
  );
};
