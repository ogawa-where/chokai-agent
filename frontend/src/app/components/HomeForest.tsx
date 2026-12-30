import { useEffect, useMemo, useState, type ReactNode } from "react";
import { BeechThinking } from "./BeechThinking";
import { useLang } from "../lib/i18n";
import { COUNT_MAX, KEY, readForest } from "../lib/forest";

// 隠し機能：ホームのブナの木を押すたびに稜線に小さな木が植わる。
// 12 本で稜線の奥に鳥海山が浮かび、30 本で山頂に雪が積もる。数は端末に残る（localStorage）。
// 文字は出さない。見つけた人だけが気づく、静かな仕掛け。

export const FOREST_MAX = 60; // 稜線に描く木の上限
export const MOUNTAIN_AT = 12; // 山が浮かぶ本数
export const SNOW_AT = 30; // 雪が積もる本数

const RIDGE: [number, number][] = [
  [1, 31],
  [35, 29],
  [60, 26],
  [82, 23],
  [103, 18],
  [121, 15],
  [138, 8],
  [148, 10],
  [158, 3],
  [166, 7],
  [175, 6],
  [188, 15],
  [207, 19],
  [227, 24],
  [251, 27],
  [278, 29],
  [299, 31],
];
export const RIDGE_PATH = "M" + RIDGE.map(([x, y]) => `${x} ${y}`).join(" L");

function ridgeY(x: number): number {
  for (let i = 1; i < RIDGE.length; i++) {
    const [x0, y0] = RIDGE[i - 1]!,
      [x1, y1] = RIDGE[i]!;
    if (x <= x1) return y0 + ((y1 - y0) * (x - x0)) / (x1 - x0);
  }
  return RIDGE[RIDGE.length - 1]![1];
}

// 同じ番号の木は同じ場所に（並べ直しても動かない）
function noise(i: number): number {
  const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
  return s - Math.floor(s);
}

export function HomeForest({ showRidge, children }: { showRidge: boolean; children: ReactNode }) {
  const { t } = useLang();
  const [count, setCount] = useState(0);
  useEffect(() => {
    setCount(readForest());
  }, []);
  const plant = () =>
    setCount((c) => {
      const n = Math.min(c + 1, COUNT_MAX);
      try {
        localStorage.setItem(KEY, String(n));
      } catch {
        /* 保存できなくても木は増える */
      }
      return n;
    });
  const trees = useMemo(
    () =>
      Array.from({ length: Math.min(count, FOREST_MAX) }, (_, i) => {
        const x = 6 + noise(i) * 288;
        const y = ridgeY(x);
        const h = 3.5 + noise(i + 100) * 3.5;
        return { i, x, y, h };
      }),
    [count],
  );
  const mountain = count >= MOUNTAIN_AT;
  const snow = count >= SNOW_AT;
  return (
    <>
      <div className="empty-tree">
        <button
          type="button"
          className="forest-plant"
          aria-label={t("home.tree")}
          data-testid="home-tree"
          data-count={count}
          onClick={plant}
        >
          <BeechThinking status="done" size="md" />
        </button>
      </div>
      {children}
      {showRidge && (
        <svg
          data-testid="empty-ridge"
          aria-hidden="true"
          viewBox="0 0 300 34"
          className={`empty-ridge${mountain ? " is-mountain" : ""}`}
          fill="none"
        >
          {/* 稜線の奥の鳥海山（新山と七高山の二つの峰）。12 本からふわっと */}
          <path
            className="forest-mountain"
            d="M52 32 L112 11 L138 7 L158 2 L176 5 L198 13 L246 32 Z"
            fill="var(--primary)"
            opacity={mountain ? 0.12 : 0}
          />
          {snow && (
            <path
              className="forest-snow"
              d="M149 6 L158 2 L167 6 L164 7.5 L158 5 L152 7.5 Z"
              fill="var(--card)"
              opacity={0.9}
            />
          )}
          <path d={RIDGE_PATH} stroke="var(--primary)" strokeWidth="1.2" />
          {trees.map((tree) => (
            <g
              key={tree.i}
              className="forest-tree"
              data-testid="forest-tree"
              style={{ transformOrigin: `${tree.x}px ${tree.y}px` }}
            >
              <line
                x1={tree.x}
                y1={tree.y}
                x2={tree.x}
                y2={tree.y - tree.h * 0.55}
                stroke="var(--primary)"
                strokeWidth="0.8"
              />
              <circle cx={tree.x} cy={tree.y - tree.h} r={tree.h * 0.55} fill="var(--primary)" opacity="0.85" />
            </g>
          ))}
        </svg>
      )}
    </>
  );
}
