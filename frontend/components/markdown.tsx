/* eslint-disable @typescript-eslint/no-unused-vars --
   each renderer drops react-markdown's `node` prop (the AST) so it is not spread onto the DOM */
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { cn } from "@/lib/utils";

// Model output is Markdown. react-markdown never renders raw HTML, so this is
// safe for untrusted text; streaming partial Markdown degrades to plain text.
const components: Components = {
  p: ({ node: _, ...props }) => <p className="[&:not(:first-child)]:mt-2" {...props} />,
  strong: ({ node: _, ...props }) => (
    <strong className="font-semibold text-foreground" {...props} />
  ),
  a: ({ node: _, ...props }) => (
    <a
      className="underline underline-offset-2 hover:opacity-80"
      target="_blank"
      rel="noopener noreferrer"
      {...props}
    />
  ),
  ul: ({ node: _, ...props }) => <ul className="mt-2 list-disc space-y-1 pl-5" {...props} />,
  ol: ({ node: _, ...props }) => <ol className="mt-2 list-decimal space-y-1 pl-5" {...props} />,
  h1: ({ node: _, ...props }) => <h3 className="mt-3 font-semibold first:mt-0" {...props} />,
  h2: ({ node: _, ...props }) => <h3 className="mt-3 font-semibold first:mt-0" {...props} />,
  h3: ({ node: _, ...props }) => <h4 className="mt-3 font-semibold first:mt-0" {...props} />,
  h4: ({ node: _, ...props }) => <h4 className="mt-3 font-medium first:mt-0" {...props} />,
  blockquote: ({ node: _, ...props }) => (
    <blockquote className="mt-2 border-l-2 border-hairline pl-3 italic" {...props} />
  ),
  hr: () => <hr className="my-3 border-hairline" />,
  code: ({ node: _, className, ...props }) => (
    <code
      className={cn("rounded bg-foreground/5 px-1 py-0.5 font-mono text-[0.85em]", className)}
      {...props}
    />
  ),
  pre: ({ node: _, ...props }) => (
    <pre
      className="mt-2 overflow-x-auto rounded-lg bg-foreground/5 p-3 text-xs [&_code]:bg-transparent [&_code]:p-0"
      {...props}
    />
  ),
  table: ({ node: _, ...props }) => (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full border-collapse text-left text-xs" {...props} />
    </div>
  ),
  th: ({ node: _, ...props }) => (
    <th className="border-b border-hairline px-2 py-1 font-semibold" {...props} />
  ),
  td: ({ node: _, ...props }) => <td className="border-b border-hairline px-2 py-1" {...props} />,
};

export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div className={cn("break-words", className)}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {children}
      </ReactMarkdown>
    </div>
  );
}
