import { Suspense } from "react";
import Link from "next/link";
import { IconArrowLeft } from "@tabler/icons-react";
import { getChat } from "../../data-actions";
import { ChatTranscript } from "./chat-transcript";

type Params = Promise<{ id: string }>;

async function ChatContent({ params }: { params: Params }) {
  const { id } = await params;
  const res = await getChat(id);

  if (!res.ok) {
    return (
      <div className="flex flex-col gap-4">
        <h1 className="text-display text-3xl font-semibold md:text-4xl">Chat</h1>
        <div className="flex flex-col items-start gap-3 rounded-2xl bg-card p-6 shadow-sm ring-1 ring-hairline">
          <p role="alert" className="text-sm text-red-500">
            {res.error}
          </p>
          <BackLink />
        </div>
      </div>
    );
  }

  const chat = res.data;
  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <p className="flow-gradient-text text-xs font-semibold">Chat</p>
        <h1 className="text-display break-words text-2xl font-semibold md:text-3xl">
          {chat.title}
        </h1>
      </header>
      <ChatTranscript key={chat.id} chatId={chat.id} messages={chat.messages} />
    </article>
  );
}

function BackLink() {
  return (
    <Link
      href="/dashboard"
      className="inline-flex h-8 items-center gap-1 rounded-full border border-hairline px-3 text-xs font-medium transition-[background-color,transform] duration-100 hover:bg-foreground/5 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <IconArrowLeft size={14} aria-hidden="true" />
      Volver al inicio
    </Link>
  );
}

function ChatSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true">
      <div className="flex flex-col gap-2">
        <div className="h-3 w-12 rounded bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
        <div className="h-7 w-64 max-w-full rounded bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
      </div>
      <div className="flex flex-col gap-3">
        <div className="ml-auto h-9 w-48 max-w-[85%] rounded-2xl bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
        <div className="h-5 w-72 max-w-full rounded bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
        <div className="ml-9 h-20 rounded-xl bg-black/10 motion-safe:animate-pulse dark:bg-white/10" />
      </div>
    </div>
  );
}

export default function ChatPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<ChatSkeleton />}>
      <ChatContent params={params} />
    </Suspense>
  );
}
