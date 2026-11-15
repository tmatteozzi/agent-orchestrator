"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  IconBrain,
  IconLogout,
  IconMessage,
  IconSmartHome,
  IconUser,
  IconWand,
} from "@tabler/icons-react";
import { isTempChatId, useChats, type Chat } from "./chats-context";
import {
  Sidebar,
  SidebarBody,
  SidebarLabel,
  SidebarLink,
} from "@/components/ui/sidebar";
import { cn } from "@/lib/utils";
import { signOut } from "./actions";

const links = [
  { label: "Inicio", href: "/dashboard", icon: <IconSmartHome size={20} stroke={1.75} /> },
  { label: "Crear con IA", href: "/dashboard/crear", icon: <IconWand size={20} stroke={1.75} /> },
  { label: "Contexto", href: "/dashboard/contexto", icon: <IconBrain size={20} stroke={1.75} /> },
  { label: "Perfil", href: "/dashboard/perfil", icon: <IconUser size={20} stroke={1.75} /> },
];

const CHAT_PREFIX = "/dashboard/chats/";

const CHAT_ITEM_CLASS =
  "flex h-10 w-full items-center gap-3 rounded-xl px-[10px] text-left text-sm transition-[background-color,transform] duration-100";

function ChatItemContent({ chat }: { chat: Chat }) {
  return (
    <>
      <span className="flex size-5 shrink-0 items-center justify-center text-muted">
        <IconMessage size={18} stroke={1.75} />
      </span>
      <SidebarLabel className="flex min-w-0 flex-1 items-center gap-2">
        <span className="min-w-0 flex-1 truncate">{chat.title}</span>
        <span className="shrink-0 text-xs text-muted">{chat.time}</span>
      </SidebarLabel>
      <span className="sr-only">
        {chat.title}, {chat.time}
      </span>
    </>
  );
}

function Brand() {
  return (
    <div className="flex h-10 items-center gap-3 px-[10px]">
      <span className="flex size-5 shrink-0 items-center justify-center rounded-md bg-accent text-[11px] font-semibold text-accent-foreground">
        P
      </span>
      <SidebarLabel className="text-sm font-semibold">Playground</SidebarLabel>
    </div>
  );
}

export function DashboardSidebar({ email }: { email?: string }) {
  const pathname = usePathname();
  const initial = (email?.[0] ?? "?").toUpperCase();
  const { chats, error } = useChats();
  const active = pathname.startsWith(CHAT_PREFIX)
    ? decodeURIComponent(pathname.slice(CHAT_PREFIX.length))
    : null;
  const reduce = useReducedMotion();

  return (
    <Sidebar>
      <SidebarBody title={<span className="text-sm font-semibold">Playground</span>}>
        <Brand />
        <nav aria-label="Principal" className="mt-4 flex flex-col gap-1">
          {links.map((l) => (
            <SidebarLink key={l.href} {...l} active={pathname === l.href} />
          ))}
        </nav>
        <section
          aria-labelledby="sidebar-chats-heading"
          className="mt-6 flex min-h-0 flex-1 flex-col"
        >
          <h2
            id="sidebar-chats-heading"
            className="flex h-8 shrink-0 items-center px-[10px] text-xs font-medium text-muted"
          >
            <span className="sr-only">Chats</span>
            <SidebarLabel>Chats</SidebarLabel>
          </h2>
          {error && (
            <p role="alert" className="px-[10px] pb-1 text-xs text-red-500">
              {error}
            </p>
          )}
          <ul className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden overscroll-contain">
            <AnimatePresence initial={false}>
              {chats.map((chat) => (
                <motion.li
                  key={chat.id}
                  layout={!reduce}
                  title={chat.title}
                  initial={reduce ? { opacity: 0 } : { opacity: 0, y: -8 }}
                  animate={reduce ? { opacity: 1 } : { opacity: 1, y: 0 }}
                  exit={reduce ? { opacity: 0 } : { opacity: 0, y: -8 }}
                  transition={
                    reduce
                      ? { duration: 0.15 }
                      : { type: "spring", bounce: 0, duration: 0.35 }
                  }
                  className="list-none"
                >
                  {isTempChatId(chat.id) ? (
                    // Still being created: not navigable yet.
                    <span aria-disabled="true" className={CHAT_ITEM_CLASS}>
                      <ChatItemContent chat={chat} />
                    </span>
                  ) : (
                    <Link
                      href={`/dashboard/chats/${chat.id}`}
                      aria-current={active === chat.id ? "page" : undefined}
                      className={cn(
                        CHAT_ITEM_CLASS,
                        "active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                        active === chat.id
                          ? "bg-black/5 font-medium dark:bg-white/10"
                          : "hover:bg-black/[0.03] dark:hover:bg-white/5",
                      )}
                    >
                      <ChatItemContent chat={chat} />
                    </Link>
                  )}
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        </section>
        <div className="flex flex-col gap-1">
          <div className="flex h-10 items-center gap-3 px-[10px]" title={email}>
            <span
              aria-hidden
              className="flex size-5 shrink-0 items-center justify-center rounded-full bg-black/10 text-[11px] font-medium dark:bg-white/15"
            >
              {initial}
            </span>
            <SidebarLabel className="text-sm text-muted">{email ?? ""}</SidebarLabel>
          </div>
          <form action={signOut}>
            <button
              type="submit"
              aria-label="Cerrar sesión"
              className="flex h-10 w-full items-center gap-3 rounded-xl px-[10px] text-sm text-foreground transition-[background-color,transform] duration-100 hover:bg-black/[0.03] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:hover:bg-white/5"
            >
              <span className="flex size-5 shrink-0 items-center justify-center text-muted">
                <IconLogout size={20} stroke={1.75} />
              </span>
              <SidebarLabel>Cerrar sesión</SidebarLabel>
            </button>
          </form>
        </div>
      </SidebarBody>
    </Sidebar>
  );
}
