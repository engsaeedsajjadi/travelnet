/** Only same-site relative paths may be used as a post-login destination. */
export function safeNext(raw: string | null | undefined, fallback = "/account"): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\"))
    return fallback;
  if (/[\r\n]/.test(raw)) return fallback;
  return raw;
}

/** Login link that comes back to `path` afterwards. */
export function loginHref(path: string): string {
  return `/login?next=${encodeURIComponent(path)}`;
}
