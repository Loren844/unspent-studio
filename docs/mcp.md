# Drive it from an assistant

`unspent mcp` serves the studio over MCP on standard input and output. The assistant writes the script with the plan you already have, so no model API key is needed.

Run `./start.sh` once first, to connect your account.

**From the studio**: choose **Connect an AI** at the top of any page. It gives the command for Claude Code and Codex, a link that adds the studio to Cursor or VS Code, and the configuration for other clients, with the right folder already filled in. On Windows, the assistant must run inside WSL2 too.

**Claude Code, without any command**: open the repository folder and accept the `unspent-studio` server. It is declared in [`.mcp.json`](../.mcp.json).

**Antigravity**, or any client with a JSON configuration:

```json
{
  "mcpServers": {
    "unspent-studio": {
      "command": "uv",
      "args": ["run", "--quiet", "--no-dev", "--directory", "/path/to/unspent-studio", "unspent", "mcp"]
    }
  }
}
```

To try it without spending anything, set `UNSPENT_PROVIDER=simulated` in the server's environment. Its placeholder pictures and clips never count as real ones: once on Colab, those scenes are pending again.

Then ask for something like: *Make a 35 second video about why tide pools are worth a second look.*

## Tools

| Tool | What it does | Spends units |
|---|---|---|
| `create_project`, `list_projects`, `get_project` | Create and read projects. `get_project` names the next step | |
| `set_storyboard`, `update_settings` | Write scenes; choose the look, picture model, voice, language and captions | |
| `generate_voice` | Record the narration on your machine | |
| `estimate_cost` | GPU, minutes and units for the missing keyframes or clips | |
| `render_keyframes`, `render_videos` | Render on Colab | yes |
| `view_keyframes`, `approve_keyframes` | Show pictures, record your decision on exactly those | |
| `get_status`, `cancel` | Follow or stop a job | |
| `assemble_short` | Build the final MP4 on your machine | |

## Who decides

A paid tool needs the id of a current estimate and a unit limit. If your client supports MCP elicitation, the studio asks **you** directly before spending and before approving keyframes, whatever the assistant claims. Other clients cannot show that question, and some applications answer it by themselves without showing it. The studio notices both: the assistant must then ask you in the conversation and state that you agreed. Keep manual tool approval on for the paid tools in that case.

Jobs run inside the server. Closing the client stops them and releases the VM; run the step again to resume.
