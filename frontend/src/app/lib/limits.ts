// backend の Settings.max_request_chars（1 発話の文字数の上限。超えると 413 too_long）に合わせる。
export const MAX_MESSAGE_CHARS = 2000;
// 上限に近づいたら残り字数を出す
export const COUNT_SHOWN_FROM = 1800;
