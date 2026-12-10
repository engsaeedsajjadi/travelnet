import { fireEvent, render, screen } from "@testing-library/react";
import { Home } from "lucide-react";
import { vi } from "vitest";
import { DashboardShell } from "./shell";

vi.mock("next/navigation", () => ({ usePathname: () => "/bookings/1" }));

const NAV = [
  { href: "/", label: "خانه", icon: Home },
  { href: "/bookings", label: "رزروها", icon: Home },
];

describe("DashboardShell", () => {
  it("offers a skip link and marks the current section", () => {
    render(
      <DashboardShell nav={NAV} title="پنل">
        <p>محتوا</p>
      </DashboardShell>,
    );
    expect(screen.getByRole("link", { name: "پرش به محتوای اصلی" })).toHaveAttribute(
      "href",
      "#main",
    );
    const current = screen.getAllByRole("link", { name: "رزروها" })[0];
    expect(current).toHaveAttribute("aria-current", "page");
    expect(screen.getAllByRole("link", { name: "خانه" })[0]).not.toHaveAttribute("aria-current");
  });

  it("opens the mobile menu with focus inside and closes it with Escape", () => {
    render(
      <DashboardShell nav={NAV} title="پنل">
        <p>محتوا</p>
      </DashboardShell>,
    );
    fireEvent.click(screen.getByRole("button", { name: "باز کردن منو" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "بستن منو" })).toHaveFocus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
