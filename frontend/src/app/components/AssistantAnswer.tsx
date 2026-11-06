// 問答の本文と、その回答に付いた出典。
import { useCallback, useEffect, useState } from "react";
import { splitInlineSources } from "../lib/sources";
import { API_BASE } from "../lib/api";
import { Md } from "./Md";
import { BottomSheet } from "./BottomSheet";

export function AssistantAnswer({ children, highlights }: { children: string; highlights?: readonly string[] }) {
  const { body, sources } = splitInlineSources(children);
  const [source, setSource] = useState<string | null>(null);
  const [section, setSection] = useState<{ heading: string; text: string } | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const close = useCallback(() => setSource(null), []);
  useEffect(() => {
    if (!source) return;
    const controller = new AbortController();
    setSection(null);
    setError(false);
    const [path, ...headings] = source.split(" > ");
    const query = new URLSearchParams({ path, heading: headings.join(" > ") });
    fetch(`${API_BASE}/knowledge/section?${query}`, { credentials: "include", signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error(); return response.json(); })
      .then(value => setSection(value))
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [source, attempt]);
  return <>
    <Md highlights={highlights}>{body}</Md>
    {sources.length > 0 && <div className="mt-2 flex flex-col items-start">
      {sources.map(label => <button type="button" key={label}
        className="min-h-11 max-w-full py-2 text-left text-[14px] text-primary underline underline-offset-4 break-words"
        onClick={() => setSource(label)}>{label}</button>)}
    </div>}
    <BottomSheet open={source !== null} title={source ?? "出典"} onClose={close}>
      {error ? <div role="alert"><p>資料を読み込めませんでした。</p>
        <button type="button" className="min-h-11 py-2 text-primary underline" onClick={() => setAttempt(n => n + 1)}>もう一度</button></div>
        : section ? <div className="text-[16px] break-words"><h3 className="mb-3 font-bold">{section.heading}</h3><Md>{section.text}</Md></div>
        : <p role="status">読み込み中…</p>}
    </BottomSheet>
  </>;
}
