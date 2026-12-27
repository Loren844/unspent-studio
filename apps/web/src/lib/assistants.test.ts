import { expect, test } from "vitest";

import { claudeCommand, codexCommand, cursorLink, vscodeLink } from "@/lib/assistants";

const server = {
  command: "/home/zo\u00e9/bin/uv",
  args: ["run", "--directory", "/my videos/it's"],
};

test("the options of Claude Code come before the name, and folders are quoted", () => {
  expect(claudeCommand({ command: "uv", args: ["run", "--directory", "/my videos/it's"] })).toBe(
    `claude mcp add --scope user unspent-studio -- uv run --directory '/my videos/it'\\''s'`,
  );
  expect(codexCommand({ command: "uv", args: ["run"] })).toBe(
    "codex mcp add unspent-studio -- uv run",
  );
});

test("the Cursor link carries the configuration, accents included", () => {
  const config = new URL(cursorLink(server)).searchParams.get("config") ?? "";
  const bytes = Uint8Array.from(atob(config), (character) => character.charCodeAt(0));
  expect(JSON.parse(new TextDecoder().decode(bytes))).toEqual(server);
});

test("the VS Code link carries the name and the configuration", () => {
  const [, config = ""] = vscodeLink(server).split("?");
  expect(JSON.parse(decodeURIComponent(config))).toEqual({ name: "unspent-studio", ...server });
});
