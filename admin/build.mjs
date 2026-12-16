import {build} from "esbuild";
import {copyFile, mkdir} from "node:fs/promises";
import {resolve} from "node:path";

await mkdir("dist/assets",{recursive:true});
await build({
  entryPoints:["src/console.tsx"],
  outdir:"dist/assets",
  platform:"browser",
  format:"esm",
  target:"es2022",
  jsx:"automatic",
  alias:{react:resolve("node_modules/react")},
  bundle:true,
  minify:true,
  legalComments:"linked",
  define:{"process.env.NODE_ENV":'"production"'}
});
await copyFile("index.html","dist/index.html");
await copyFile("../web/app/icon.svg","dist/assets/logo.svg");
