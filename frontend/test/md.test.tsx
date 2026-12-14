// Md（アシスタント本文用の制限付き Markdown レンダラ）の単体テスト。
// 「もっとリッチに」対応: 太字・箇条書きは実際に対応する要素で描画され、
// リンク・見出しは外部誘導や装飾の余地を残さずプレーン文字へ剥がれることを
// 固定する。
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Md } from "../src/app/components/Md";

describe("Md", () => {
  it("**強調**は <strong> で描画される", () => {
    render(<Md>{"これは**大事**な話です"}</Md>);
    const strong = screen.getByText("大事");
    expect(strong.tagName).toBe("STRONG");
  });

  it("箇条書きは <li> で描画される", () => {
    render(<Md>{"- ひとつめ\n- ふたつめ"}</Md>);
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("ひとつめ");
    expect(items[1]).toHaveTextContent("ふたつめ");
  });

  it("番号付き箇条書きは <ol><li> で描画される", () => {
    const { container } = render(<Md>{"1. ひとつめ\n2. ふたつめ"}</Md>);
    expect(container.querySelector("ol")).not.toBeNull();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });

  it("リンクは無害化され、テキストだけが残り <a> は出ない", () => {
    const { container } = render(
      <Md>{"[こちら](https://example.com/evil)を見てください"}</Md>,
    );
    expect(container.querySelector("a")).toBeNull();
    expect(container.textContent).toContain("こちら");
    expect(container.textContent).not.toContain("example.com");
  });

  it("見出し記号はプレーン文字化され、見出し要素にはならない", () => {
    const { container } = render(<Md>{"# 大見出し\n本文です"}</Md>);
    expect(container.querySelector("h1")).toBeNull();
    expect(container.textContent).toContain("大見出し");
  });

  it("画像・コード・表は要素として残らずテキストへ剥がれる", () => {
    const { container } = render(
      <Md>
        {
          "![alt](https://example.com/x.png) と `code` と\n\n| a | b |\n|---|---|\n| 1 | 2 |"
        }
      </Md>,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("code")).toBeNull();
    expect(container.querySelector("table")).toBeNull();
    expect(container.textContent).toContain("code");
  });
});

describe("全角の約物に接した強調（実機 2026-10-21）", () => {
  it("「…）**です」のように閉じが約物の直後でも太字になり、** は残らない", () => {
    render(<Md>{"正しくは**遊佐町指定天然記念物「丸池神社の池・社叢」（昭和56年8月1日指定）**です。"}</Md>);
    expect(screen.getByText(/遊佐町指定天然記念物/).tagName).toBe("STRONG");
    expect(document.body.textContent).not.toContain("**");
  });
  it("開きが約物の直前でも太字になる", () => {
    render(<Md>{"指定は**「丸池様」**ではありません。"}</Md>);
    expect(screen.getByText(/丸池様/).tagName).toBe("STRONG");
    expect(document.body.textContent).not.toContain("**");
  });
});

describe("Md の「・」行", () => {
  it("「・」で始まる行は、前後の文と混ざらず箇条書きになる", () => {
    render(<Md>{"雨の日は屋内の候補があります。\n・猛禽類保護センター\n・眺海の湯\n開館状況は各施設にご確認ください。"}</Md>);
    const items = screen.getAllByRole("listitem");
    expect(items.map(x => x.textContent)).toEqual(["猛禽類保護センター", "眺海の湯"]);
    expect(screen.getByText("開館状況は各施設にご確認ください。").tagName).toBe("P");
  });
  it("文中の「・」は触らない", () => {
    render(<Md>{"開館・実施状況は各施設に\nご確認ください"}</Md>);
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  });
  it("コードの囲みの中と、ふつうの「- 」の箇条書き・文中の「滝・湧水・海」を壊さない", async () => {
    const { dotBullets } = await import("../src/app/lib/dotBullets");
    expect(dotBullets("```\n・a\n・b\n```")).toBe("```\n・a\n・b\n```");
    expect(dotBullets("- a\n- b")).toBe("- a\n- b");
    expect(dotBullets("関心は滝・湧水・海です。\n・A")).toBe("関心は滝・湧水・海です。\n\n- A");
  });
});
