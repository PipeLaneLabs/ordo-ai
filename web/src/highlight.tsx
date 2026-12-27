import { Highlight, type PrismTheme } from "prism-react-renderer";
import { Fragment } from "react";

export const THEME: PrismTheme = {
  plain: { color: "#dedad0" },
  styles: [
    { types: ["comment"], style: { color: "#7f7b72" } },
    { types: ["string", "triple-quoted-string", "attr-value"], style: { color: "#c9e265" } },
    { types: ["keyword", "boolean", "important"], style: { color: "#ff9478" } },
    { types: ["function", "class-name", "decorator", "title"], style: { color: "#7db4ff" } },
    { types: ["number", "builtin", "constant"], style: { color: "#ffc145" } },
    { types: ["operator", "punctuation"], style: { color: "#a8a49a" } },
  ],
};

const LANGUAGES: Record<string, string> = {
  py: "python",
  md: "markdown",
  json: "json",
  yml: "yaml",
  yaml: "yaml",
};
/** The name that the highlighter has for the language of a file. */
export const languageOf = (path: string) => LANGUAGES[path.split(".").at(-1) ?? ""] ?? "text";

/** A piece of code in colour, without line numbers. */
export const Coloured = ({ text, language }: { text: string; language: string }) => (
  <Highlight code={text} language={language} theme={THEME}>
    {({ tokens, getTokenProps }) => (
      <code>
        {tokens.map((line, i) => (
          <Fragment key={i}>
            {line.map((token, k) => (
              <span key={k} {...getTokenProps({ token })} />
            ))}
            {"\n"}
          </Fragment>
        ))}
      </code>
    )}
  </Highlight>
);
