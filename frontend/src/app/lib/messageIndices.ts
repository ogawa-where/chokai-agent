/** 会話の表示位置を一度の走査で求める。 */
export function messageIndices(messages: Iterable<{ role: string; note?: boolean; hasPlan?: boolean }>) {
  let latestUser = -1;
  let latestReply = -1;
  let lastPlanReply = -1;
  let index = 0;
  for (const message of messages) {
    if (message.role === "user") latestUser = index;
    if (message.role === "assistant" || message.note || message.hasPlan) latestReply = index;
    if (message.hasPlan || message.note) lastPlanReply = index;
    index++;
  }
  return { latestUser, latestReply, lastPlanReply };
}
