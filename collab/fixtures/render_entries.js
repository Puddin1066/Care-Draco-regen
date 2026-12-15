// Renders thread entries with the viewer's own render block; prints [{n, author, text}] of the visible prose.
const fs = require("fs");
const html = fs.readFileSync("collab/view/index.html", "utf8");
const src = html.split("// BEGIN render")[1].split("// END render")[0];
const { renderEntry } = new Function(src + "; return {renderEntry};")();
const entries = fs.readFileSync(process.argv[2], "utf8").trim().split("\n").map(JSON.parse);
const visible = h => h
  .replace(/<details class="tech">.*?<\/details>/gs, "")
  .replace(/<span class="chip"[^>]*>(.*?)<\/span>/g, "$1")
  .replace(/<\/(p|li|h\d)>/g, "\n")
  .replace(/<[^>]+>/g, "")
  .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"');
console.log(JSON.stringify(entries.map(e => ({ n: e.n, author: e.author, text: visible(renderEntry(e)) }))));
