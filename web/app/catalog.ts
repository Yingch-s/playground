export type Game = {
  id: string;
  site_origin?: string;
  access?: string;
  featured_rank: number|null;
  title: string;
  author: string;
  tags: string[];
  description: string;
  controls: string;
  published_at: string;
  cover: string;
  version: string;
  manifest: string;
};

export async function published(id?: string): Promise<Game[] | null> {
  const url = (process.env.INTERNAL_API ?? "http://127.0.0.1:3410") + "/games";
  try {
    const response = await fetch(id ? url + "/" + encodeURIComponent(id) : url,
      { cache: "no-store", signal: AbortSignal.timeout(6000) });
    if (response.status === 404) return [];
    if (!response.ok) throw Error("HTTP " + response.status);
    const data = await response.json();
    const origin = data.content_origin;
    return (id ? [data.game] : data.games).map((g: Game) => ({
      ...g, cover: origin + g.cover, manifest: origin + g.manifest,
    }));
  } catch (error) {
    console.error("Catalog unavailable", error instanceof Error ? error.message : "");
    return null;
  }
}
