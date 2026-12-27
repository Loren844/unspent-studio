"use client";

import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { CopyBlock } from "@/components/ui/copy-block";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/notice";
import { api } from "@/lib/api";
import type { AssistantServer } from "@/lib/api-types";
import {
  claudeCommand,
  codexCommand,
  cursorLink,
  jsonConfiguration,
  vscodeLink,
} from "@/lib/assistants";
import { useResource } from "@/state/resource";

const EXAMPLE = "Make a 30 second video about why tide pools are worth a second look.";

/** Lets an assistant make the videos, through the MCP server of the studio. */
export function ConnectAssistant() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="ml-auto h-10 px-1 text-sm whitespace-nowrap underline-offset-4 hover:underline lg:h-full"
      >
        Connect an AI
      </button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Connect an AI"
        description="Ask for a video in Claude Code, Codex, Cursor or VS Code. It writes the script and runs every step here. You approve the cost first, and the pictures too if you ask to see them."
        className="max-w-xl"
      >
        <Instructions />
      </Dialog>
    </>
  );
}

function Instructions() {
  const { data: server, error } = useResource(api.assistant);
  if (error) return <Notice tone="problem" title={error.message} detail={error.hint} />;
  if (!server) return <p className="text-muted-foreground">Loading.</p>;
  return <Clients server={server} />;
}

function Clients({ server }: { server: AssistantServer }) {
  return (
    <div className="grid gap-6">
      <Client title="Claude Code" detail="Paste this in a terminal.">
        <CopyBlock label="the command for Claude Code">{claudeCommand(server)}</CopyBlock>
      </Client>
      <Client title="Codex" detail="Paste this in a terminal.">
        <CopyBlock label="the command for Codex">{codexCommand(server)}</CopyBlock>
      </Client>
      <Client title="Cursor and VS Code" detail="The editor opens and asks before adding it.">
        <div className="flex flex-wrap gap-3">
          <Button asChild variant="secondary">
            <a href={cursorLink(server)}>Add to Cursor</a>
          </Button>
          <Button asChild variant="secondary">
            <a href={vscodeLink(server)}>Add to VS Code</a>
          </Button>
        </div>
      </Client>
      <Client title="Another MCP client" detail="Add this to its configuration file.">
        <CopyBlock label="the configuration">{jsonConfiguration(server)}</CopyBlock>
      </Client>
      <Client title="Then ask it" detail="Its videos also appear here, on the home page.">
        <CopyBlock label="the example">{EXAMPLE}</CopyBlock>
      </Client>
      <p className="text-sm text-muted-foreground">
        Keep the approval of tools on in your assistant: some cannot show the questions of the
        studio, and approve costs on your word.
      </p>
    </div>
  );
}

interface ClientProps {
  title: string;
  detail: string;
  children: ReactNode;
}

function Client({ title, detail, children }: ClientProps) {
  return (
    <section className="grid gap-2">
      <h3 className="font-medium">{title}</h3>
      <p className="text-sm text-muted-foreground">{detail}</p>
      {children}
    </section>
  );
}
