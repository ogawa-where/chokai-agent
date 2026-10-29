"""自由文の聞き取りは、最初の1問だけにする。"""
import re

_ASK = re.compile(r'教えてください|お聞かせください|\blet me know\b|\btell me\b', re.I)
_BULLET = re.compile(r'^\s*(?:[-*・●]|\d+[.)、．]|[①-⑨])\s*(.+)$')


def keep_first_question(text: str, lang: str = "ja") -> str:
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        intro = _ASK.search(line) or re.search(r'次の点|以下の点|following (?:questions|details)', line, re.I)
        if intro:
            bullets = [_BULLET.match(v) for v in lines[i+1:] if v.strip()]
            if len(bullets) >= 2 and bullets[0] and bullets[1]:
                first = bullets[0].group(1).strip().rstrip('。.?？:：')
                question = f'First, tell me {first}.' if lang == 'en' else f'まず、{first}' + ('。' if _ASK.search(first) else 'を教えてください。')
                boundary = max(line.rfind(c, 0, intro.start()) for c in '。.!?？') + 1
                return keep_first_question(''.join(lines[:i]) + line[:boundary] + question, lang)
    # 句点・改行で区切る。返事の末尾に続けて並んだ問いだけを数え、最初の1問を残す
    # （途中の「◯◯とは？」の見出しや、答えの前の言い換えの問いは削らない。かぎ括弧の中の「？」は問いに数えない）。
    sentences = [m for m in re.finditer(r'.+?(?:[。！？?!]+|(?<!\d)\.(?=\s|$)|\n|$)', text) if m.group().strip()]
    def asks(m):
        body = re.sub(r'「[^」]*」|『[^』]*』|"[^"]*"|“[^”]*”', '', m.group())
        return bool(re.search(r'[?？]', body) or _ASK.search(body))
    tail = []
    for m in reversed(sentences):
        if not asks(m):
            break
        tail.insert(0, m)
    if len(tail) < 2:
        return text
    return text[:tail[0].end()].rstrip()
