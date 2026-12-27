import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { Coloured } from "./highlight";

const PARTS: Components = {
  // The text comes from a model: it may not load anything from another site.
  img: ({ alt }) => <em>[Picture: {alt}]</em>,
  a: ({ href, children }) =>
    /^https?:/.test(href ?? "") ? (
      <a href={href} target="_blank" rel="noreferrer noopener">
        {children}
      </a>
    ) : (
      <span>{children}</span>
    ),
  code: ({ className, children }) => {
    const language = /language-(\w+)/.exec(className ?? "")?.[1];
    return language ? (
      <Coloured text={String(children).trimEnd()} language={language} />
    ) : (
      <code>{children}</code>
    );
  },
};

/** A document, as a page to read. */
export const Page = ({ text }: { text: string }) => (
  <div className="page">
    <Markdown remarkPlugins={[remarkGfm]} components={PARTS}>
      {text}
    </Markdown>
  </div>
);
