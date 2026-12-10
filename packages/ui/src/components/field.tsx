import { forwardRef, useId, type InputHTMLAttributes } from "react";
import { cn } from "../cn";

export interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
  hint?: string;
  /** Render value left-to-right (mobile numbers, codes, emails) inside the RTL layout. */
  ltr?: boolean;
}

export const Field = forwardRef<HTMLInputElement, FieldProps>(function Field(
  { label, error, hint, ltr, className, id, ...rest },
  ref,
) {
  const auto = useId();
  const inputId = id ?? auto;
  const describedBy = error ? `${inputId}-err` : hint ? `${inputId}-hint` : undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-fg text-sm font-medium">
        {label}
      </label>
      <input
        ref={ref}
        id={inputId}
        dir={ltr ? "ltr" : undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "border-border bg-surface text-fg placeholder:text-fg-muted focus:border-ring h-11 rounded-md border px-3 text-sm transition-colors focus:outline-none",
          ltr && "text-left",
          error && "border-danger",
          className,
        )}
        {...rest}
      />
      {error ? (
        <p id={`${inputId}-err`} role="alert" className="text-danger text-xs">
          {error}
        </p>
      ) : hint ? (
        <p id={`${inputId}-hint`} className="text-fg-muted text-xs">
          {hint}
        </p>
      ) : null}
    </div>
  );
});
