import type { Question } from "./plan";

// 生成中の表示も復元した表示も、保存した同じ問いから作る
export function questionBody(question: Question): string {
  const body =
    question.lead && question.text.startsWith(question.lead)
      ? question.text.slice(question.lead.length).trim()
      : question.text;
  const match = body.match(/[^。！？.!?]*[？?](?:.*)$/s);
  return match ? match[0].trim() : body;
}

export function intakeBubble(text: string, question: Question): string {
  const body = questionBody(question);
  if (body && text.trim().endsWith(body)) return text.trim().slice(0, -body.length).trim();
  return text;
}
