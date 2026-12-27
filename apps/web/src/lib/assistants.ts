import type { AssistantServer } from "@/lib/api-types";

/** The name assistants show for this studio. */
const NAME = "unspent-studio";

/** Safe to paste in a POSIX shell, even when a folder has a space in its name. */
const quote = (word: string) =>
  /^[\w@%+=:,./-]+$/.test(word) ? word : `'${word.replaceAll("'", `'\\''`)}'`;

const commandLine = ({ command, args }: AssistantServer) => [command, ...args].map(quote).join(" ");

export const claudeCommand = (server: AssistantServer) =>
  `claude mcp add --scope user ${NAME} -- ${commandLine(server)}`;

export const codexCommand = (server: AssistantServer) =>
  `codex mcp add ${NAME} -- ${commandLine(server)}`;

export const jsonConfiguration = ({ command, args }: AssistantServer) =>
  JSON.stringify({ mcpServers: { [NAME]: { command, args } } }, null, 2);

/** Opens Cursor, which shows the server and asks before adding it. */
export function cursorLink({ command, args }: AssistantServer): string {
  const bytes = new TextEncoder().encode(JSON.stringify({ command, args }));
  const config = encodeURIComponent(btoa(String.fromCharCode(...bytes)));
  return `cursor://anysphere.cursor-deeplink/mcp/install?name=${NAME}&config=${config}`;
}

/** Opens VS Code, which shows the server and asks before adding it. */
export const vscodeLink = ({ command, args }: AssistantServer) =>
  `vscode:mcp/install?${encodeURIComponent(JSON.stringify({ name: NAME, command, args }))}`;
