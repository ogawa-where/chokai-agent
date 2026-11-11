import { API_BASE } from "./api";

// 記録の失敗で行程の操作を止めない。
export function logEvent(
  conversationId: number | null | undefined,
  data: {
    kind: "activity" | "leg" | "pin";
    no?: number;
    from_no?: number;
    to_no?: number;
  },
) {
  if (conversationId == null) return;
  void fetch(`${API_BASE}/events`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId, kind: "timeline_tap", data }),
  }).catch(() => {});
}
