// Writes the licenses of everything the committed build contains next to it: the build is
// redistributed without node_modules, where these texts normally are.
import { existsSync, readdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

const OUTPUT = "out/third-party-licenses.txt";
// The copies that reach the browser. Those in node_modules only serve the type checker.
const INSIDE_NEXT = ["react", "react-dom", "scheduler", "react-server-dom-turbopack"];
// Added apart: the dependencies of Next.js are mostly tools for the build.
const ADDED_APART = new Set(["next", "react", "react-dom"]);
const CORE_JS = `Copyright (c) 2014-2024 Denis Pushkarev

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.`;

const readJson = (path) => JSON.parse(readFileSync(path, "utf8"));

/** Looks upwards for a package, as Node.js does, without needing it to export package.json. */
function find(name, from) {
  for (let folder = from; folder !== dirname(folder); folder = dirname(folder)) {
    const candidate = join(folder, "node_modules", name);
    if (existsSync(join(candidate, "package.json"))) return realpathSync(candidate);
  }
  throw new Error(`${name}, needed by ${from}, is not installed.`);
}

function licenseText(folder) {
  const file = readdirSync(folder).find((name) => /^licen[cs]e(\.(md|txt))?$/i.test(name));
  return file && readFileSync(join(folder, file), "utf8").replaceAll("\r\n", "\n").trim();
}

const found = new Map();

function add(folder, label) {
  const { name, version, license, author } = readJson(join(folder, "package.json"));
  const by = typeof author === "string" ? author : author?.name;
  // A few packages only name their license.
  const text = licenseText(folder) ?? `License: ${license}${by ? `. Author: ${by}` : ""}`;
  found.set(label ?? `${name} ${version}`, text);
}

function addWithDependencies(name, from) {
  if (ADDED_APART.has(name)) return;
  const folder = find(name, from);
  const { version, dependencies = {} } = readJson(join(folder, "package.json"));
  if (found.has(`${name} ${version}`)) return;
  add(folder);
  for (const dependency of Object.keys(dependencies)) addWithDependencies(dependency, folder);
}

const root = process.cwd();
for (const name of Object.keys(readJson("package.json").dependencies)) {
  addWithDependencies(name, root);
}
const next = find("next", root);
add(next);
for (const name of INSIDE_NEXT) {
  add(join(next, "dist/compiled", name), `${name} (inside Next.js)`);
}
found.set("core-js (inside Next.js)", CORE_JS);
addWithDependencies("@swc/helpers", next);
add(find("tailwindcss", root));

// Many packages share the same text, down to the copyright line.
const byText = Map.groupBy([...found.keys()].sort(), (label) => found.get(label));
const sections = [...byText].map(([text, labels]) => `${labels.join("\n")}\n\n${text}\n`);
const rule = `\n${"-".repeat(80)}\n\n`;
const title = "This web interface contains the following software and font.\n";
writeFileSync(OUTPUT, [title, ...sections].join(rule));
