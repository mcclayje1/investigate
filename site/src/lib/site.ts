// Site-wide settings.

// TODO: replace with a real inbox before the site goes public (e.g. corrections@yourdomain.com).
export const CORRECTIONS_EMAIL = "corrections@example.com";
export const CORRECTIONS_EMAIL_IS_PLACEHOLDER = CORRECTIONS_EMAIL.endsWith("@example.com");

/** How quickly we commit to reviewing a correction request, stated on the corrections page. */
export const REVIEW_DAYS = 7;

export function reportErrorHref(subject: string, pageUrl?: string): string {
  const body = [
    "What is wrong (quote the number or text):",
    "",
    "What it should say, and how you know (a link or document helps):",
    "",
    pageUrl ? `Page: ${pageUrl}` : "",
  ].join("\n");
  return `mailto:${CORRECTIONS_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}
