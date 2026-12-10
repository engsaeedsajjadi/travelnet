import { readFileSync } from "node:fs";
import { join } from "node:path";

describe("admin navigation", () => {
  it("links only to implemented pages", () => {
    const src = readFileSync(join(process.cwd(), "app/(dash)/layout.tsx"), "utf8");
    const hrefs = [...src.matchAll(/href: "([^"]+)"/g)].map((m) => m[1]);
    expect(hrefs).toEqual([
      "/",
      "/agencies",
      "/suppliers",
      "/catalog",
      "/marketplace",
      "/bookings",
      "/finance",
      "/plans",
      "/support",
      "/disputes",
      "/integrations",
      "/users",
      "/audit",
    ]);
  });
});
