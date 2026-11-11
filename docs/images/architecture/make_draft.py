import re, pathlib
S = pathlib.Path('/home/haruka/apps/chokai-agent/.agents/skills/stack-diagram')
t = (S/'assets/template.html').read_text(encoding='utf-8')
W, H = 1410, 580

t = t.replace('<html lang="en">', '<html lang="ja">')
t = t.replace('<title><!-- TITLE --></title>', '<title>鳥海国定公園 体験ガイドAI — システム構成</title>')
t = t.replace('<!-- KICKER: e.g. stack-diagram / author / 2026-08 -->', 'chokai-agent / system architecture / 2026-11')
t = t.replace('<h1><!-- TITLE --></h1>', '<h1>鳥海国定公園 体験ガイドAI — システム構成</h1>')
t = t.replace('<p class="lede"><!-- LEDE: 1-2 short sentences, or delete this <p> --></p>',
  '<p class="lede">利用者の端末から研究室プロキシを経て mafu のホスト nginx に届き、Docker Compose 上の FastAPI が 2 台の vLLM、鳥海ナレッジ、経路・音声・天気の各サービスを呼び出す。</p>')
# canvas size (three places)
t = t.replace('.canvas { position: relative; width: 1000px; height: 540px;', f'.canvas {{ position: relative; width: {W}px; height: {H}px;')
t = t.replace('svg.edges { position:absolute; inset:0; width:1000px; height:540px;', f'svg.edges {{ position:absolute; inset:0; width:{W}px; height:{H}px;')
# group palette: warm → mountain green for the GPU servers; add a neutral gc group for external services
t = t.replace('--color-g1:      oklch(68% 0.15 55);',  '--color-g1:      oklch(62% 0.13 150);')
t = t.replace('--color-g1-soft: oklch(78% 0.12 55);',  '--color-g1-soft: oklch(74% 0.11 150);')
t = t.replace('--color-g1-ink:  oklch(52% 0.14 50);',  '--color-g1-ink:  oklch(46% 0.12 150);')
t = t.replace('--color-g1-tint: oklch(96.5% 0.015 60 / .5);', '--color-g1-tint: oklch(96.5% 0.018 150 / .5);')
t = t.replace('--color-g1:      oklch(70% 0.14 55);',  '--color-g1:      oklch(70% 0.13 150);')
t = t.replace('--color-g1-soft: oklch(58% 0.11 55);',  '--color-g1-soft: oklch(58% 0.11 150);')
t = t.replace('--color-g1-ink:  oklch(78% 0.12 55);',  '--color-g1-ink:  oklch(78% 0.12 150);')
t = t.replace('--color-g1-tint: oklch(26% 0.030 60 / .40);', '--color-g1-tint: oklch(26% 0.030 150 / .40);')
t = t.replace('.group.gb > .g-label { color: var(--color-accent); }',
  '.group.gb > .g-label { color: var(--color-accent); }\n.group.gc { border:1.5px dashed var(--color-rule-2); background: var(--color-paper-2); }\n.group.gc > .g-label { color: var(--color-muted); }')

def node(cx, top, icon, name, role, tile=''):
    cls = ('tile ' + tile).strip()
    return (f'    <div class="node" style="left:{cx-66}px;top:{top}px">\n'
            f'      <div class="{cls}"><img src="%%ICON_{icon}%%" alt=""></div>\n'
            f'      <div class="name"><span>{name}</span></div><div class="role"><span>{role}</span></div>\n'
            f'    </div>\n')

R1, R2 = 150, 370
groups = f'''    <div class="group gc" style="left:10px; top:310px; width:360px; height:210px;">
      <div class="g-label"><img class="plate" src="%%ICON_ext%%" alt="">外部サービス</div>
    </div>
    <div class="group ga" style="left:380px; top:42px; width:804px; height:502px;">
      <div class="g-label"><img src="%%ICON_ubuntu%%" alt="">mafu — GPU サーバー</div>
    </div>
    <div class="group gb" style="left:530px; top:90px; width:630px; height:430px;">
      <div class="g-label"><img src="%%ICON_docker%%" alt="">Docker Compose</div>
    </div>
    <div class="group ga" style="left:1210px; top:310px; width:180px; height:210px;">
      <div class="g-label"><img src="%%ICON_ubuntu%%" alt="">qilin — GPU サーバー</div>
    </div>
'''
edges = f'''    <svg class="edges" viewBox="0 0 {W} {H}" aria-hidden="true">
      <defs>
        <marker id="ar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/>
        </marker>
      </defs>
      <!-- request path (row 1, tile mid y=180) -->
      <path class="e" d="M166 180 H244" marker-end="url(#ar)"/>
      <text class="el a" x="205" y="172" text-anchor="middle">https</text>
      <path class="e" d="M316 180 H434" marker-end="url(#ar)"/>
      <text class="el a" x="375" y="172" text-anchor="middle">http :80</text>
      <path class="e" d="M506 180 H584" marker-end="url(#ar)"/>
      <text class="el a" x="545" y="172" text-anchor="middle">api :5173</text>
      <path class="e" d="M656 180 H734" marker-end="url(#ar)"/>
      <text class="el a" x="695" y="172" text-anchor="middle">:8100</text>
      <path class="e" d="M806 180 H884" marker-end="url(#ar)"/>
      <text class="el a" x="845" y="172" text-anchor="middle">openai api</text>
      <!-- browser → map tiles -->
      <path class="n" d="M130 250 V366" marker-end="url(#ar)"/>
      <text class="el" x="140" y="286">map tiles</text>
      <!-- backend bus (y=300) → services -->
      <path class="n" d="M770 250 V366" marker-end="url(#ar)"/>
      <text class="el" x="780" y="348">retrieval</text>
      <path class="n" d="M770 250 V300 H280 V366" marker-end="url(#ar)"/>
      <text class="el" x="290" y="348">forecast</text>
      <path class="n" d="M770 250 V300 H620 V366" marker-end="url(#ar)"/>
      <text class="el" x="630" y="348">sql</text>
      <path class="n" d="M770 250 V300 H920 V366" marker-end="url(#ar)"/>
      <text class="el" x="930" y="348">routes</text>
      <path class="n" d="M770 250 V300 H1070 V366" marker-end="url(#ar)"/>
      <text class="el" x="1080" y="348">audio</text>
      <path class="e" d="M770 250 V300 H1197 V400 H1264" marker-end="url(#ar)"/>
      <text class="el a" x="1230" y="392" text-anchor="middle">openai api</text>
    </svg>
'''
nodes = ''.join([
  node(130, R1, 'browser', '利用者', 'browser · react spa'),
  node(280, R1, 'proxy', '研究室プロキシ', 'tls reverse proxy'),
  node(470, R1, 'nginx', 'nginx', 'static + api proxy'),
  node(620, R1, 'nginx', 'nginx (frontend)', 'api proxy · spa'),
  node(770, R1, 'fastapi', 'FastAPI', 'planning · llm pool'),
  node(920, R1, 'vllm', 'vLLM', 'qwen3.8-27b-awq'),
  node(130, R2, 'map', '地理院タイル', 'map tiles'),
  node(280, R2, 'weather', '気象庁', 'forecast json'),
  node(620, R2, 'postgresql', 'PostgreSQL', 'sessions · plans'),
  node(770, R2, 'knowledge', '鳥海ナレッジ', 'ruri-v3 · bge-m3'),
  node(920, R2, 'route', 'OSRM', 'car / foot routing'),
  node(1070, R2, 'mic', 'faster-whisper', 'speech to text'),
  node(1300, R2, 'vllm', 'vLLM', 'qwen3.8-27b-awq'),
])

# replace GROUPS..NODES block
start = t.index('    <!-- GROUPS ====')
end = t.index('  </div>\n  </div>\n\n  <div class="legend">')
t = t[:start] + '    <!-- GROUPS -->\n' + groups + '\n    <!-- EDGES -->\n' + edges + '\n    <!-- NODES -->\n' + nodes + '\n' + t[end:]
t = t.replace('    <span><span class="sw n dash"></span>dev / deploy</span>\n', '')
t = t.replace('<span><!-- FOOT-LEFT: author / one-liner --></span>', '<span>秋田県立大学 CPS研 / chokai-agent</span>')
t = t.replace('<!-- FOOT-RIGHT: icon sources actually used, from manifest.json, e.g. "icons: svgl / devicon / Lucide" -->', 'icons: svgl / gilbarbara/logos / Lucide / vLLM')
pathlib.Path('draft.html').write_text(t, encoding='utf-8')
print('ok', len(t))
