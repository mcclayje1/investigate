import type { APIRoute } from "astro";
import { publishedJudges, judgeCasesForDisplay } from "../../../lib/data";

export function getStaticPaths() {
  return publishedJudges().map((j) => ({ params: { slug: j.slug } }));
}

// Individual sentences for one judge, fetched by the case explorer on the judge's sentences page.
export const GET: APIRoute = ({ params }) =>
  new Response(JSON.stringify(judgeCasesForDisplay(params.slug!)), { headers: { "Content-Type": "application/json" } });
