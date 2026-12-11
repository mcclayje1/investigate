import type { APIRoute } from "astro";
import { publishedJudges, judgeCases, courthouse } from "../../../lib/data";

export function getStaticPaths() {
  return publishedJudges().map((j) => ({ params: { slug: j.slug } }));
}

// Individual sentences for one judge, fetched by the case explorer on the judge page.
export const GET: APIRoute = ({ params }) => {
  const data = judgeCases(params.slug!);
  const ci = data.columns.indexOf("courthouse");
  for (const r of data.rows) r[ci] = courthouse(r[ci])?.short ?? r[ci];
  return new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } });
};
