import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { JalaliDatePicker } from "./jalali-date-picker";

function Harness({ onPick }: { onPick: (iso: string) => void }) {
  const [v, setV] = useState<string | null>("2025-03-21");
  return (
    <JalaliDatePicker
      label="تاریخ رفت"
      value={v}
      onChange={(iso) => {
        setV(iso);
        onPick(iso);
      }}
    />
  );
}

describe("JalaliDatePicker", () => {
  it("shows the Jalali date and emits Gregorian ISO", () => {
    const picks: string[] = [];
    render(<Harness onPick={(i) => picks.push(i)} />);
    expect(screen.getByRole("button", { name: "تاریخ رفت" })).toHaveTextContent("۱ فروردین ۱۴۰۴");
    fireEvent.click(screen.getByRole("button", { name: "تاریخ رفت" }));
    fireEvent.click(screen.getByRole("gridcell", { name: "۱۳ فروردین" }));
    expect(picks).toEqual(["2025-04-02"]);
  });
});
