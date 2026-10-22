// ブナの樹形と落葉の物理。React・DOM に依存せず論理座標 160×100 で描く。
export type BeechStatus = "thinking" | "searching" | "organizing" | "generating" | "done";
export interface BeechPalette {
  trunkDark: string; trunkLight: string; crown: string; crownHighlight: string; leaves: string[];
}
export const DEFAULT_BEECH_PALETTE: BeechPalette = {
  trunkDark: "#756E5C", trunkLight: "#A59B83", crown: "#779276", crownHighlight: "#9AAE88",
  leaves: ["#3F6E46", "#D99A2B", "#B68B56"],
};
const TAU = Math.PI * 2;
const rand = (a: number, b: number) => a + Math.random() * (b - a);
const SETTINGS = {
  thinking: { spawn: 1, wind: .7, gust: .34, max: 5 },
  searching: { spawn: 2.2, wind: 1.15, gust: .86, max: 8 },
  organizing: { spawn: .42, wind: .7, gust: .34, max: 5 },
  generating: { spawn: .26, wind: .48, gust: .29, max: 2 },
  done: { spawn: 0, wind: .04, gust: 0, max: 8 },
};
interface Leaf {
  x: number; y: number; vx: number; vy: number; angle: number; spin: number;
  size: number; seed: number; age: number; tone: number;
}
export class BeechScene {
  private status: BeechStatus = "thinking";
  private leaves: Leaf[] = [];
  private wind = .3;
  private spawn = 1;
  private gust = .34;
  private timer = 0;
  private elapsed: number;
  constructor(private ctx: CanvasRenderingContext2D, private w: number, private h: number,
    private palette: BeechPalette, now: () => number = () => 0) { this.elapsed = now() / 1000; }
  get leafCount() { return this.leaves.length; }
  setStatus(s: BeechStatus) { this.status = s; }
  private spawnLeaf() {
    const anchors = [[19,36],[30,19],[42,15],[58,17],[73,24],[79,39],[64,45],[43,47],[30,48],[56,31]];
    const [x, y] = anchors[Math.floor(rand(0, anchors.length))];
    this.leaves.push({ x: x + rand(-5,5), y: y + rand(-4,4), vx: rand(2,12), vy: rand(-8,7),
      angle: rand(0,TAU), spin: rand(-3.3,3.3), size: rand(2.4,4.2), seed: rand(0,TAU), age: 0,
      tone: Math.floor(rand(0, Math.max(1, this.palette.leaves.length))) });
  }
  step(dtMs: number) {
    if (!Number.isFinite(dtMs) || dtMs <= 0) return;
    // 大きな時間差も小刻みに積分し、境界判定を飛び越さない。
    let remaining = dtMs / 1000;
    while (remaining > 0) {
      const dt = Math.min(remaining, .04); remaining -= dt; this.elapsed += dt;
      const s = SETTINGS[this.status], blend = 1 - Math.exp(-dt * 1.15);
      this.wind += (s.wind - this.wind) * blend;
      this.spawn += (s.spawn - this.spawn) * blend;
      this.gust += (s.gust - this.gust) * blend;
      this.timer = Math.min(1, this.timer + dt * this.spawn);
      if (this.status !== "done" && this.leaves.length < s.max && this.timer >= 1) {
        this.timer = 0; this.spawnLeaf();
      }
      const gust = this.gust * (.55 * Math.sin(this.elapsed * 1.37) + .28 * Math.sin(this.elapsed * 2.71 + 1.2));
      for (const l of this.leaves) {
        l.age += dt;
        const eddy = Math.sin(this.elapsed * 2.1 + l.seed + l.y * .05);
        l.vx += (this.wind * (9.5 + gust * 5 + eddy * 3.7) - l.vx) * dt * (this.status === "organizing" ? .9 : .6);
        l.vy += (10.5 + Math.sin(this.elapsed * 2.9 + l.seed) * 4.3 - Math.max(0, gust) * 7) * dt;
        l.vy = Math.min(27, Math.max(-13, l.vy));
        l.x += (l.vx + Math.sin(l.age * 3.1 + l.seed) * 2.4) * dt; l.y += l.vy * dt;
        l.angle += l.spin * dt * (.75 + Math.sin(this.elapsed + l.seed) * .19);
      }
      this.leaves = this.leaves.filter(l => l.x > -8 && l.x < 168 && l.y < 105 && l.y > -20 && l.age < 18);
    }
  }
  draw() { this.paint(false); }
  drawStatic() { this.paint(true); }
  private paint(still: boolean) {
    const c = this.ctx, p = this.palette;
    c.clearRect(0, 0, this.w, this.h); c.save(); c.scale(this.w / 160, this.h / 100);
    const sway = still ? 0 : Math.sin(this.elapsed * .85) * Math.min(1.1, .45 + this.wind * .55);
    c.lineCap = "round"; c.lineJoin = "round";
    const strokes = [[5.2,51,96,55,77,51,63],[4.2,51,67,39,52,28,35],
      [3.4,52,72,61,48,67,30],[3.1,52,79,66,59,82,46],[2.3,51,66,48,45,52,23]];
    for (const [width,x,y,cx,cy,ex,ey] of strokes) {
      c.strokeStyle = width === 2.3 ? p.trunkLight : p.trunkDark; c.lineWidth = width;
      c.beginPath(); c.moveTo(x,y); c.quadraticCurveTo(cx,cy,ex + sway * .32,ey); c.stroke();
    }
    c.fillStyle = p.trunkLight; c.beginPath(); c.moveTo(46,96);
    c.quadraticCurveTo(51,79,51,69); c.quadraticCurveTo(54,85,61,96); c.closePath(); c.fill();
    c.save(); c.translate(sway,0); c.fillStyle = p.crown;
    for (const [x,y,rx,ry] of [[27,34,16,15],[41,22,18,16],[59,21,17,15],[74,31,17,17],
      [78,43,12,12],[61,45,17,16],[42,47,16,14],[26,45,13,11]]) {
      c.beginPath(); c.ellipse(x,y,rx,ry,0,0,TAU); c.fill();
    }
    c.globalAlpha = .45; c.fillStyle = p.crownHighlight;
    for (const [x,y,rx,ry] of [[27,30,8,4],[43,17,8,5],[68,25,8,4],[79,38,8,4],[39,42,8,5],[58,37,10,5]]) {
      c.beginPath(); c.ellipse(x,y,rx,ry,-.4,0,TAU); c.fill();
    }
    c.restore(); c.strokeStyle = p.crown; c.globalAlpha = .36; c.lineWidth = 1.3;
    c.beginPath(); c.moveTo(13,96); c.quadraticCurveTo(50,92,94,96); c.stroke(); c.globalAlpha = 1;
    const leaves = still ? [
      { x: 102, y: 94, angle: .65, size: 3, tone: 0 },
      { x: 122, y: 95, angle: 1.1, size: 3.5, tone: 1 },
      { x: 140, y: 92, angle: -.4, size: 2.8, tone: 2 },
    ] : this.leaves;
    for (const l of leaves) {
      c.save(); c.translate(l.x,l.y); c.rotate(l.angle);
      c.fillStyle = p.leaves[l.tone % p.leaves.length] ?? p.crown; const z = l.size;
      c.beginPath(); c.moveTo(0,-z); c.bezierCurveTo(z*1.15,-z*.75,z*1.2,z*.25,0,z*1.35);
      c.bezierCurveTo(-z*.98,z*.65,-z*1.3,-z*.55,0,-z); c.fill();
      c.strokeStyle = p.trunkLight; c.lineWidth = .45; c.beginPath();
      c.moveTo(0,-z*.7); c.lineTo(0,z*.85); c.stroke(); c.restore();
    }
    c.restore();
  }
}
