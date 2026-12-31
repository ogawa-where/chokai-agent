import { afterEach, describe, expect, it, vi } from "vitest";
import { listConversations } from "../src/app/lib/conversations";
import { AuthError } from "../src/app/lib/auth";

afterEach(() => vi.unstubAllGlobals());

describe("listConversations", () => {
  it.each([
    { name: "empty", items: [] },
    {
      name: "populated",
      items: [
        { id: 7, title: "相談", started_at: "2026-10-22T01:00:00Z", last_at: "2026-10-22T02:00:00Z", has_plan: true },
      ],
    },
  ])("returns the $name server list with cookie authentication", async ({ items }) => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(items), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await listConversations()).toEqual(items);
    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/conversations$/), {
      method: "GET",
      credentials: "include",
    });
  });

  it("raises AuthError on 401", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 401 })));
    await expect(listConversations()).rejects.toBeInstanceOf(AuthError);
  });
});
