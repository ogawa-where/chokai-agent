// ブナの樹形と落葉の物理。React・DOM に依存せず論理座標 160×100 で描く。
export type BeechStatus = "thinking" | "searching" | "organizing" | "generating" | "done";
export function statusFromTool(tool: string): BeechStatus {
  if (tool === "search_knowledge" || tool === "grep_knowledge") return "searching";
  if (tool === "plan_day") return "organizing";
  return "thinking";
}
export interface BeechPalette {
  trunkDark: string;
  trunkLight: string;
  crown: string;
  crownHighlight: string;
  leaves: string[];
}
export const DEFAULT_BEECH_PALETTE: BeechPalette = {
  trunkDark: "#8A7F72",
  trunkLight: "#A89C8C",
  crown: "#7FA486",
  crownHighlight: "#A3C2A6",
  leaves: ["#3E7656", "#B07A2E", "#9CB59F"],
};
// 夜の森では幹と葉を明るくして背景から浮かせる。
export const DARK_BEECH_PALETTE: BeechPalette = {
  trunkDark: "#A39886",
  trunkLight: "#BDB2A2",
  crown: "#6E9479",
  crownHighlight: "#8DB096",
  leaves: ["#9CCBA8", "#D9A85A", "#7FA486"],
};
export interface BeechDetail {
  stroke?: number;
  leaf?: number;
  crownLobes?: "full" | "simple";
  ground?: boolean;
  veins?: boolean;
  maxLeaves?: number;
}
export const BEECH_DETAILS = {
  xs: { stroke: 1.6, leaf: 1.8, crownLobes: "simple", ground: false, veins: false, maxLeaves: 3 },
  md: { stroke: 1.2, leaf: 1.3 },
} satisfies Record<"xs" | "md", BeechDetail>;
const TAU = Math.PI * 2;
// thinking は漂い、searching は散開、organizing は整流、generating は少数、done は着地へ。
const SETTINGS = {
  thinking: { spawn: 1, wind: 0.7, gust: 0.34, max: 5 },
  searching: { spawn: 2.2, wind: 1.15, gust: 0.86, max: 8 },
  organizing: { spawn: 0.42, wind: 0.7, gust: 0.34, max: 5 },
  generating: { spawn: 0.26, wind: 0.48, gust: 0.29, max: 2 },
  done: { spawn: 0, wind: 0.04, gust: 0, max: 8 },
};
interface Leaf {
  x: number;
  y: number;
  vx: number;
  vy: number;
  angle: number;
  spin: number;
  size: number;
  seed: number;
  age: number;
  tone: number;
}
export class BeechScene {
  private status: BeechStatus = "thinking";
  private leaves: Leaf[] = [];
  private wind = 0.3;
  private spawn = 1;
  private gust = 0.34;
  private timer = 0;
  private elapsed: number;
  constructor(
    private ctx: CanvasRenderingContext2D,
    private w: number,
    private h: number,
    private palette: BeechPalette,
    now: () => number = () => 0,
    private random: () => number = Math.random,
    private detail: BeechDetail = {},
  ) {
    this.elapsed = now() / 1000;
  }
  get leafCount() {
    return this.leaves.length;
  }
  setPalette(p: BeechPalette) {
    this.palette = p;
  }
  setStatus(s: BeechStatus) {
    // done は最後の一枚を着地させる。同じ状態の再適用では増やさない。
    if (s === "done" && this.status !== "done" && this.leaves.length === 0) this.spawnLeaf();
    this.status = s;
  }
  private rand(a: number, b: number) {
    return a + this.random() * (b - a);
  }
  private spawnLeaf() {
    const anchors = [
      [19, 36],
      [30, 19],
      [42, 15],
      [58, 17],
      [73, 24],
      [79, 39],
      [64, 45],
      [43, 47],
      [30, 48],
      [56, 31],
    ];
    const [x, y] = anchors[Math.floor(this.rand(0, anchors.length))]!;
    this.leaves.push({
      x: x! + this.rand(-5, 5),
      y: y! + this.rand(-4, 4),
      vx: this.rand(2, 12),
      vy: this.rand(-8, 7),
      angle: this.rand(0, TAU),
      spin: this.rand(-3.3, 3.3),
      size: this.rand(2.4, 4.2),
      seed: this.rand(0, TAU),
      age: 0,
      tone: Math.floor(this.rand(0, Math.max(1, this.palette.leaves.length))),
    });
  }
  step(dtMs: number) {
    if (!Number.isFinite(dtMs) || dtMs <= 0) return;
    // 大きな時間差も小刻みに積分し、境界判定を飛び越さない。
    let remaining = dtMs / 1000;
    while (remaining > 0) {
      const dt = Math.min(remaining, 0.04);
      remaining -= dt;
      this.elapsed += dt;
      const s = SETTINGS[this.status],
        blend = 1 - Math.exp(-dt * 1.15);
      this.wind += (s.wind - this.wind) * blend;
      this.spawn += (s.spawn - this.spawn) * blend;
      this.gust += (s.gust - this.gust) * blend;
      this.timer = Math.min(1, this.timer + dt * this.spawn);
      if (
        this.status !== "done" &&
        this.leaves.length < Math.min(s.max, this.detail.maxLeaves ?? s.max) &&
        this.timer >= 1
      ) {
        this.timer = 0;
        this.spawnLeaf();
      }
      const gust = this.gust * (0.55 * Math.sin(this.elapsed * 1.37) + 0.28 * Math.sin(this.elapsed * 2.71 + 1.2));
      for (const l of this.leaves) {
        l.age += dt;
        const eddy = Math.sin(this.elapsed * 2.1 + l.seed + l.y * 0.05);
        l.vx += (this.wind * (9.5 + gust * 5 + eddy * 3.7) - l.vx) * dt * (this.status === "organizing" ? 0.9 : 0.6);
        l.vy +=
          (10.5 +
            Math.sin(this.elapsed * 2.9 + l.seed) * 4.3 -
            (this.status === "searching" ? Math.max(0, gust) * 7 : 0)) *
          dt;
        l.vy = Math.min(27, Math.max(-13, l.vy));
        l.x += (l.vx + Math.sin(l.age * 3.1 + l.seed) * 2.4) * dt;
        l.y += l.vy * dt;
        l.angle += l.spin * dt * (0.75 + Math.sin(this.elapsed + l.seed) * 0.19);
      }
      this.leaves = this.leaves.filter(
        (l) => l.x > -8 && l.x < (this.w / (this.h / 100)) * 0.54 + 51 && l.y < 105 && l.y > -20 && l.age < 18,
      );
    }
  }
  draw() {
    this.paint(false);
  }
  drawStatic() {
    this.paint(true);
  }
  private paint(still: boolean) {
    const c = this.ctx,
      p = this.palette;
    c.clearRect(0, 0, this.w, this.h);
    c.save();
    c.scale(this.h / 100, this.h / 100);
    // 樹形の縦横比を保ち、幹を幅の約46%に置く。右へ舞う葉は端で消す。
    c.translate((this.w / (this.h / 100)) * 0.46 - 51, 0);
    const sway = still ? 0 : Math.sin(this.elapsed * 0.85) * Math.min(1.1, 0.45 + this.wind * 0.55);
    c.lineCap = "round";
    c.lineJoin = "round";
    this.paintTrunk(c, p, sway);
    this.paintCrown(c, p, sway);
    this.paintGround(c, p);
    this.paintLeaves(c, p, still);
    c.restore();
  }
  // 幹と太い枝を描く。
  private paintTrunk(c: CanvasRenderingContext2D, p: BeechPalette, sway: number) {
    // 上へ伸びる枝でブナの立ち上がる樹形を表す。
    const strokes: [string, number, number, number, number, number, number, number][] = [
      [p.trunkDark, 5.2, 51, 96, 55, 77, 51, 63],
      [p.trunkDark, 4.2, 51, 67, 39, 52, 28, 35],
      [p.trunkDark, 3.4, 52, 72, 61, 48, 67, 30],
      [p.trunkDark, 3.1, 52, 79, 66, 59, 82, 46],
      [p.trunkLight, 2.3, 51, 66, 48, 45, 52, 23],
    ];
    for (const [color, width, x, y, cx, cy, ex, ey] of strokes) {
      c.strokeStyle = color;
      c.lineWidth = width * (this.detail.stroke ?? 1);
      c.beginPath();
      c.moveTo(x, y);
      c.quadraticCurveTo(cx, cy, ex + sway * 0.32, ey);
      c.stroke();
    }
    c.fillStyle = p.trunkLight;
    c.beginPath();
    c.moveTo(46, 96);
    c.quadraticCurveTo(51, 79, 51, 69);
    c.quadraticCurveTo(54, 85, 61, 96);
    c.closePath();
    c.fill();
  }
  // 樹冠を風の揺れの分だけずらして描く。
  private paintCrown(c: CanvasRenderingContext2D, p: BeechPalette, sway: number) {
    c.save();
    c.translate(sway, 0);
    c.fillStyle = p.crown;
    // 樹冠は柔らかな濃淡に留め、舞う葉を主役にする。
    let lobe = 0;
    for (const [x, y, rx, ry] of [
      [27, 34, 16, 15],
      [41, 22, 18, 16],
      [59, 21, 17, 15],
      [74, 31, 17, 17],
      [78, 43, 12, 12],
      [61, 45, 17, 16],
      [42, 47, 16, 14],
      [26, 45, 13, 11],
    ]) {
      c.fillStyle = lobe % 2 ? p.crownHighlight : p.crown;
      c.globalAlpha = lobe++ % 2 ? 0.88 : 0.96;
      c.beginPath();
      c.ellipse(x!, y!, rx!, ry!, 0, 0, TAU);
      c.fill();
    }
    if (this.detail.crownLobes !== "simple") {
      c.globalAlpha = 0.45;
      c.fillStyle = p.crownHighlight;
      for (const [x, y, rx, ry] of [
        [27, 30, 8, 4],
        [43, 17, 8, 5],
        [68, 25, 8, 4],
        [79, 38, 8, 4],
        [39, 42, 8, 5],
        [58, 37, 10, 5],
      ]) {
        c.beginPath();
        c.ellipse(x!, y!, rx!, ry!, -0.4, 0, TAU);
        c.fill();
      }
    }
    c.restore();
  }
  // 足元の地面の線を描く。
  private paintGround(c: CanvasRenderingContext2D, p: BeechPalette) {
    if (this.detail.ground !== false) {
      c.strokeStyle = p.crown;
      c.globalAlpha = 0.36;
      c.lineWidth = 1.3;
      c.beginPath();
      c.moveTo(13, 96);
      c.quadraticCurveTo(50, 92, 91, 96);
      c.stroke();
    }
  }
  // 舞う葉（静止画では地面の 3 枚）を描く。
  private paintLeaves(c: CanvasRenderingContext2D, p: BeechPalette, still: boolean) {
    c.globalAlpha = 1;
    const leaves = still
      ? [
          { x: 102, y: 94, angle: 0.65, size: 3, tone: 0 },
          { x: 122, y: 95, angle: 1.1, size: 3.5, tone: 1 },
          { x: 140, y: 92, angle: -0.4, size: 2.8, tone: 2 },
        ]
      : this.leaves;
    for (const l of leaves) {
      c.save();
      c.translate(l.x, l.y);
      c.rotate(l.angle);
      c.fillStyle = p.leaves[l.tone % p.leaves.length] ?? p.crown;
      const z = l.size * (this.detail.leaf ?? 1);
      c.beginPath();
      c.moveTo(0, -z);
      c.bezierCurveTo(z * 1.15, -z * 0.75, z * 1.2, z * 0.25, 0, z * 1.35);
      c.bezierCurveTo(-z * 0.98, z * 0.65, -z * 1.3, -z * 0.55, 0, -z);
      c.fill();
      if (this.detail.veins !== false) {
        c.strokeStyle = "rgba(239,239,235,.65)";
        c.lineWidth = 0.45;
        c.beginPath();
        c.moveTo(0, -z * 0.7);
        c.lineTo(0, z * 0.85);
        c.stroke();
      }
      c.restore();
    }
  }
}
