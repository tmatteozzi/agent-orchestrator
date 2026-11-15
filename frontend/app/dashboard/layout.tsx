import { Suspense } from "react";
import { redirect } from "next/navigation";
import { getSession } from "@/lib/session";
import { DashboardSidebar } from "./dashboard-sidebar";
import { ChatsProvider } from "./chats-context";

async function AuthGuard({ children }: { children: React.ReactNode }) {
  // Request-time data; kept inside a Suspense boundary.
  const { user, unavailable } = await getSession();
  if (!user) {
    const error = unavailable
      ? "?error=" + encodeURIComponent("No se pudo conectar con el servidor")
      : "";
    redirect("/auth/signout" + error);
  }
  return <>{children}</>;
}

async function SidebarWithUser() {
  const { user } = await getSession();
  return <DashboardSidebar email={user?.email} />;
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <ChatsProvider>
      <div className="flex h-dvh min-h-0 flex-col overflow-hidden md:flex-row">
        {/* The fallback reads usePathname(), so it needs its own boundary on dynamic routes (/dashboard/chats/[id]). */}
        <Suspense fallback={<Suspense><DashboardSidebar /></Suspense>}>
          <SidebarWithUser />
        </Suspense>
        <main className="relative isolate min-h-0 flex-1 overflow-y-auto overscroll-none p-6 md:p-10">
          <div className="mx-auto w-full max-w-4xl">
            <Suspense>
              <AuthGuard>{children}</AuthGuard>
            </Suspense>
          </div>
        </main>
      </div>
    </ChatsProvider>
  );
}
