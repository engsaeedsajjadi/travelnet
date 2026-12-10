import { render, screen } from "@testing-library/react";
import { Badge, Button, Field } from "./index";

describe("Button", () => {
  it("is disabled and busy while loading", () => {
    render(<Button loading>ارسال</Button>);
    const btn = screen.getByRole("button", { name: "ارسال" });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
  });
});

describe("Field", () => {
  it("links the label and exposes errors accessibly", () => {
    render(<Field label="شماره موبایل" error="شماره معتبر نیست" ltr />);
    const input = screen.getByLabelText("شماره موبایل");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAttribute("dir", "ltr");
    expect(screen.getByRole("alert")).toHaveTextContent("شماره معتبر نیست");
  });
});

describe("Badge", () => {
  it("renders Persian content", () => {
    render(<Badge tone="success">احراز شده</Badge>);
    expect(screen.getByText("احراز شده")).toBeInTheDocument();
  });
});
