import { t, useLang } from "../lib/i18n";
import { splitInlineSources } from "../lib/sources";
import { Md } from "./Md";

export function AssistantAnswer({ children }: { children: string }) {
  useLang();
  const { body, sources } = splitInlineSources(children);
  return <>
    <Md>{body}</Md>
    {sources.length > 0 && (
      <div data-testid="chat-end-sources" className="mt-2 text-muted-foreground" style={{ fontSize: "13px", lineHeight: 1.6 }}>
        <div>{t("cite.end_title")}</div>
        <ul>
          {sources.map((source) => <li key={source} className="break-words">
            {source.replace(/^(\d+)編 ([^>]*)(.*)$/, (_, no: string, name: string, rest: string) =>
              t("cite.doc", { no, name: name.trimEnd() }) + (rest ? ` ${rest}` : ""))}
          </li>)}
        </ul>
      </div>
    )}
  </>;
}
