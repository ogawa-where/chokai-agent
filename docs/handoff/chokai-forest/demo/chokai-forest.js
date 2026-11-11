/**
 * Chokai Forest — a dependency-free Canvas reference animation.
 * NOT a production-ready component for any particular framework.
 * Designed in logical coordinates 160×100; CSS controls its layout size.
 */
const VALID = new Set(['idle','searching','organizing','generating','done']);
const TAU = Math.PI * 2;
const rand = (min, max) => min + Math.random() * (max - min);
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const SETTINGS = {
  idle: { spawn: 0.10, targetWind: 0.12, gust: 0.16, max: 2 },
  searching: { spawn: 1.25, targetWind: 1.15, gust: 0.86, max: 8 },
  organizing: { spawn: 0.42, targetWind: 0.70, gust: 0.34, max: 5 },
  generating: { spawn: 0.26, targetWind: 0.48, gust: 0.29, max: 4 },
  done: { spawn: 0, targetWind: 0.04, gust: 0, max: 8 },
};

export class ChokaiForest {
  constructor(canvas, { status = 'idle' } = {}) {
    if (!(canvas instanceof HTMLCanvasElement)) throw new Error('canvas required');
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d', { alpha: true });
    this.status = VALID.has(status) ? status : 'idle';
    this.leaves = [];
    this.wind = 0.3;
    this.spawnTimer = 0;
    this.elapsed = 0;
    this.lastTime = 0;
    this.frame = null;
    this.visible = true;
    this.destroyed = false;
    this.mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    this.reduced = this.mq.matches;
    this.handleMotion = () => { this.reduced = this.mq.matches; this.requestDraw(); };
    this.handleVisibility = () => { this.requestDraw(); };
    this.mq.addEventListener?.('change', this.handleMotion);
    document.addEventListener('visibilitychange', this.handleVisibility);
    this.observer = typeof IntersectionObserver === 'function' ? new IntersectionObserver(entries => {
      this.visible = entries[0]?.isIntersecting ?? true;
      this.requestDraw();
    }) : null;
    this.observer?.observe(canvas);
    this.resizeObserver = typeof ResizeObserver === 'function' ? new ResizeObserver(() => this.resize()) : null;
    this.resizeObserver?.observe(canvas);
    this.handleResize = () => this.resize();
    if (!this.resizeObserver) window.addEventListener('resize', this.handleResize);
    this.resize();
    this.requestDraw();
  }
  resize() {
    if (this.destroyed) return;
    const box = this.canvas.getBoundingClientRect();
    const width = Math.max(1, box.width || 160), height = Math.max(1, box.height || 100);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(width * dpr);
    this.canvas.height = Math.round(height * dpr);
    this.ctx.setTransform(this.canvas.width / 160, 0, 0, this.canvas.height / 100, 0, 0);
    this.draw();
  }
  setStatus(next) {
    if (!VALID.has(next) || this.destroyed) return;
    if (next !== this.status && next === 'done' && !this.reduced) {
      if (this.leaves.length < 1) this.spawnLeaf(true);
    }
    this.status = next;
    this.requestDraw();
  }
  requestDraw() {
    if (this.destroyed) return;
    if (this.reduced || document.hidden || !this.visible) {
      if (this.frame !== null) cancelAnimationFrame(this.frame);
      this.frame = null;
      this.draw();
      return;
    }
    if (this.frame === null) {
      this.lastTime = 0;
      this.frame = requestAnimationFrame(t => this.tick(t));
    }
  }
  spawnLeaf(final = false) {
    const anchors = [
      [19,36],[30,19],[42,15],[58,17],[73,24],
      [79,39],[64,45],[43,47],[30,48],[56,31]
    ];
    const [ax, ay] = anchors[Math.floor(rand(0, anchors.length))];
    this.leaves.push({
      x: ax + rand(-5,5), y: ay + rand(-4,4),
      vx: rand(2,12), vy: rand(-8,7),
      angle: rand(0,TAU), spin: rand(-3.3,3.3),
      size: rand(2.4,4.2), seed: rand(0,TAU), age: 0,
      tone: Math.floor(rand(0,4)), final
    });
  }
  tick(time) {
    this.frame = null;
    const dt = this.lastTime ? Math.min((time-this.lastTime)/1000, .04) : 0;
    this.lastTime = time;
    this.elapsed += dt;
    const settings = SETTINGS[this.status];
    this.wind += (settings.targetWind - this.wind) * Math.min(1, dt * 1.15);
    this.spawnTimer += dt;
    if (this.status !== 'done' && this.leaves.length < settings.max) {
      const interval = settings.spawn ? 1 / settings.spawn : Infinity;
      if (this.spawnTimer >= interval) {
        this.spawnTimer -= interval;
        this.spawnLeaf();
      }
    }
    const gust = settings.gust * (0.55 * Math.sin(this.elapsed * 1.37) + 0.28 * Math.sin(this.elapsed * 2.71+1.2));
    for (const leaf of this.leaves) {
      leaf.age += dt;
      const eddy = Math.sin(this.elapsed*2.1 + leaf.seed + leaf.y*.05);
      const breeze = this.wind * (9.5 + gust*5 + eddy*3.7);
      leaf.vx += (breeze - leaf.vx) * dt * (this.status === 'organizing' ? 0.9 : 0.6);
      leaf.vy += (10.5 + Math.sin(this.elapsed*2.9 + leaf.seed)*4.3 - (this.status === 'searching' ? Math.max(0, gust)*7 : 0)) * dt;
      leaf.vy = clamp(leaf.vy, -13, 27);
      leaf.x += (leaf.vx + Math.sin(leaf.age*3.1+leaf.seed)*2.4) * dt;
      leaf.y += leaf.vy * dt;
      leaf.angle += leaf.spin * dt * (0.75 + Math.sin(this.elapsed+leaf.seed)*.19);
    }
    this.leaves = this.leaves.filter(l => l.x < 168 && l.y < 105 && l.y > -20 && l.age < 18);
    this.draw();
    if (!this.destroyed && !document.hidden && this.visible && !this.reduced &&
        (this.status !== 'done' || this.leaves.length > 0 || this.wind > .07)) {
      this.frame = requestAnimationFrame(t => this.tick(t));
    }
  }
  draw() {
    const c = this.ctx;
    c.clearRect(0,0,160,100);
    const sway = this.reduced ? 0 : Math.sin(this.elapsed*0.85) * Math.min(1.1, 0.45 + this.wind*.55);
    c.save();
    // Trunk and upward branches evoke beech tree structure without drawing a full landscape.
    c.lineCap = 'round'; c.lineJoin = 'round';
    const strokes = [
      ['#817865', 5.2, [51,96,55,77,51,63,46,52]],
      ['#817865', 4.2, [51,67,39,52,28,35]],
      ['#817865', 3.4, [52,72,61,48,67,30]],
      ['#817865', 3.1, [52,79,66,59,82,46]],
      ['#968e79', 2.3, [51,66,48,45,52,23]],
    ];
    for(const [color,width,p] of strokes){
      c.strokeStyle=color; c.lineWidth=width; c.beginPath(); c.moveTo(p[0],p[1]); c.quadraticCurveTo(p[2],p[3],p[4]+sway*.32,p[5]); c.stroke();
    }
    c.fillStyle='#918874';c.beginPath();c.moveTo(46,96);c.quadraticCurveTo(51,79,51,69);c.quadraticCurveTo(54,85,61,96);c.closePath();c.fill();
    c.save();c.translate(sway,0);
    // Overlapping organic lobes; kept soft and simple so the dancing leaves stay dominant.
    const lobes = [
      [27,34,16,15,'#789575'],[41,22,18,16,'#7b9675'],
      [59,21,17,15,'#7f9979'],[74,31,17,17,'#719171'],
      [78,43,12,12,'#729271'],[61,45,17,16,'#789575'],
      [42,47,16,14,'#789575'],[26,45,13,11,'#7b9976'],
    ];
    for(const [x,y,rx,ry,col] of lobes){c.fillStyle=col;c.beginPath();c.ellipse(x,y,rx,ry,0,0,TAU);c.fill();}
    const accents = [[27,30,8,4],[43,17,8,5],[68,25,8,4],[79,38,8,4],[39,42,8,5],[58,37,10,5]];
    for(const [x,y,rx,ry] of accents){c.globalAlpha=.45;c.fillStyle='#aac095';c.beginPath();c.ellipse(x,y,rx,ry,-.4,0,TAU);c.fill();}
    c.globalAlpha=1;c.restore();
    c.strokeStyle='rgba(135,145,119,.36)';c.lineWidth=1.3;c.beginPath();c.moveTo(13,96);c.quadraticCurveTo(50,92,94,96);c.stroke();
    const palette=['#77916D','#B68B56','#C1A16F','#91A37A'];
    for (const leaf of this.leaves) {
      c.save();c.translate(leaf.x,leaf.y);c.rotate(leaf.angle);
      c.fillStyle=palette[leaf.tone];c.beginPath();
      const z=leaf.size;
      c.moveTo(0,-z);c.bezierCurveTo(z*1.15,-z*.75,z*1.2,z*.25,0,z*1.35);
      c.bezierCurveTo(-z*.98,z*.65,-z*1.3,-z*.55,0,-z);c.fill();
      c.strokeStyle='rgba(239,242,223,.65)';c.lineWidth=.45;c.beginPath();c.moveTo(0,-z*.7);c.lineTo(0,z*.85);c.stroke();c.restore();
    }
    if(this.reduced && this.leaves.length===0){
      // A single resting leaf makes the static reduced-motion state informative.
      c.save();c.translate(121,84);c.rotate(.65);c.fillStyle='#B68B56';c.beginPath();
      c.moveTo(0,-4);c.quadraticCurveTo(6,-2,0,6);c.quadraticCurveTo(-6,1,0,-4);c.fill();c.restore();
    }
    c.restore();
  }
  destroy() {
    if(this.destroyed) return;
    if(this.frame!==null) cancelAnimationFrame(this.frame);
    this.frame=null;
    this.mq.removeEventListener?.('change',this.handleMotion);
    document.removeEventListener('visibilitychange',this.handleVisibility);
    this.observer?.disconnect();
    this.resizeObserver?.disconnect();
    if(!this.resizeObserver) window.removeEventListener('resize',this.handleResize);
    this.leaves=[];
    this.destroyed=true;
  }
}
