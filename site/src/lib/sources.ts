// Every source the site cites. Pages reference these by key so each figure links back to where it came from.
import datasets from "../../../output/sources.json";

export interface Source { label: string; url: string; detail?: string }

const fmtDate = (iso: string) =>
  new Date(iso + "T12:00:00").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });

const ds = (d: { title: string; publisher: string; url: string; downloaded: string }): Source => ({
  label: `${d.publisher}, ${d.title}`,
  url: d.url,
  detail: `downloaded ${fmtDate(d.downloaded)}`,
});

export const SOURCES = {
  sentencing: ds(datasets.sentencing),
  dispositions: ds(datasets.dispositions),
  courtLocations: {
    label: "Circuit Court of Cook County, court locations",
    url: "https://www.cookcountycourtil.gov/location-list",
  },
} satisfies Record<string, Source>;

export type SourceKey = keyof typeof SOURCES;

/** Illinois sentencing statute for each felony class (Unified Code of Corrections, 730 ILCS 5/5-4.5). */
const STATUTE_SECTION: Record<string, string> = { X: "25", "1": "30", "2": "35", "3": "40", "4": "45" };
export function statuteFor(cls: string): Source {
  const sec = STATUTE_SECTION[cls];
  return {
    label: `730 ILCS 5/5-4.5-${sec}`,
    url: `https://ftp.ilga.gov/ILCS/Ch%200730/Act%200005/073000050K5-4.5-${sec}.html`,
  };
}
