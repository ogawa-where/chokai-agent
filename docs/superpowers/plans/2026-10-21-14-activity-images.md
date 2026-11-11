# 計画14: 体験のイメージ画像 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 76 体験に 1 枚ずつ AI 生成のイメージ画像を前もって用意し、行程のカード・詳細・要約に「イメージ（AI 生成）」の印つきで出す。

**Architecture:** 生成と変換はスクリプト（Codex の `image_gen` → docker の Pillow で JPEG）。画像は `frontend/public/images/activities/` の静的ファイルと `manifest.json`。frontend は manifest を 1 回読み、`activityImage(id)` で引く。backend は不変。

**Tech Stack:** Codex CLI（gpt-image-2）、docker python:3.12-slim + Pillow（変換）、React 19、nginx。新しい npm 依存は入れない。

**Spec:** docs/superpowers/specs/2026-10-21-activity-images-design.md

## Global Constraints

- backend・API・計画エンジンは不変。画像は静的ファイル
- 印「イメージ（AI 生成）」を詳細に必ず出す。alt も同じ
- 1 枚 300KB 以下、合計 20MB 以下。カードの高さは画像で増やさない（サムネイル 64px）
- 日英

## Review Focus

1. 画像の無い体験・manifest の取得失敗で壊れない → Task 2
2. 印が詳細に無い／サムネイルの alt が無い → Task 2
3. 画像が大きすぎる → Task 1 の変換で検査
4. 登録したプランの画面に影響しない（同じ部品を使うなら印も一緒に出る） → Task 2
5. nginx の `/images/` が backend に中継されない → Task 3

---

### Task 1: 生成と変換（統括）

**Files:** Create `scripts/gen_activity_images.py`、`scripts/convert_activity_images.sh`；Output `frontend/public/images/activities/*.jpg`・`manifest.json`
- [ ] **Step 1** — 76 件を生成（失敗は再実行）。manifest に prompt・generated_at・model
- [ ] **Step 2** — JPEG 幅 1280・品質 82 に変換。1 枚 ≤300KB・合計 ≤20MB を検査
- [ ] **Step 3: Commit** — `feat(images): 体験のイメージ画像（AI 生成）76 件と生成・変換のスクリプト`

---

### Task 2: frontend の表示（Codex）

**Files:** Create `frontend/src/app/lib/images.ts`（`loadImageManifest()`、`activityImage(id): {url, alt} | null`）；Modify `PlanItinerary.tsx`（カードのサムネイル）、`ActivitySheet.tsx`（先頭の画像と印）、`PlanPanel.tsx`（`PlanSummaryCard` のサムネイル）、`lib/i18n.ts`（印）；Test `frontend/test/images.test.tsx`（新）
- [ ] **Step 1 (RED)** — manifest あり：カードに `img`（alt「イメージ（AI 生成）」）、詳細に画像と印、要約にサムネイル；manifest 無し・取得失敗：画像なしで今までどおり；日英
- [ ] **Step 2** — 実装（`loading="lazy"`、角丸、既存の色）
- [ ] **Step 3** — `cd frontend && npm run typecheck && npm run lint && npm test -s && npm run build`
- [ ] **Step 4: Commit**（統括）

---

### Task 3: 配信・実機・文書（統括）

- [ ] **Step 1** — `frontend/nginx.conf` に `location /images/ { expires 1d; add_header Cache-Control "public"; }`；build・up
- [ ] **Step 2: Playwright**（390×844、日英）— 要約カード → プランを見る → カード → 詳細の画像と印。スクリーンショット
- [ ] **Step 3: 回帰** — frontend 全体（backend は不変）
- [ ] **Step 4: 文書** — docs/21 §21.17、CHANGELOG、docs/06（画像の節）
- [ ] **Step 5: Commit・push**
