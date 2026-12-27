"use client";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { fieldValue, type Conflict, type Draft } from "@/lib/draft";
import { LANGUAGES } from "@/lib/languages";
import { useProject } from "@/state/project";
import { useStudio } from "@/state/studio";

const FIELD_NAMES: Record<Conflict["field"], string> = {
  title: "Title",
  topic: "Topic",
  language: "Language",
  preset: "Look",
  image_model: "Picture model",
  captions: "Captions",
  narration: "Narration",
  image_prompt: "Picture",
  motion_prompt: "Motion",
  duration_seconds: "Shortest length",
  video_model: "Video model",
};

interface ConflictDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** Both versions of every text changed in two places. Nothing is saved until all are settled. */
export function ConflictDialog({ open, onOpenChange }: ConflictDialogProps) {
  const { base, draft, conflicts, settle } = useProject();

  function choose(conflict: Conflict, keep: "mine" | "theirs") {
    settle(conflict, keep);
    if (conflicts.length === 1) onOpenChange(false);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Two versions of the same text"
      description="It was changed somewhere else while you were writing: another tab, the command line or an assistant. Everything else was combined."
      className="max-w-3xl"
    >
      <ul className="grid gap-6">
        {conflicts.map((conflict) => (
          <li key={`${conflict.scene ?? "project"}-${conflict.field}`} className="grid gap-3">
            <h3 className="font-medium">{describe(conflict, draft)}</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <Version
                name="Yours"
                value={<FieldText draft={draft} conflict={conflict} />}
                action="Keep yours"
                onChoose={() => choose(conflict, "mine")}
              />
              <Version
                name="The other one"
                value={<FieldText draft={base} conflict={conflict} />}
                action="Use the other one"
                onChoose={() => choose(conflict, "theirs")}
              />
            </div>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

function describe({ scene, field }: Conflict, draft: Draft): string {
  if (scene === null) return FIELD_NAMES[field];
  return `Scene ${draft.scenes.findIndex(({ id }) => id === scene) + 1}, ${FIELD_NAMES[field].toLowerCase()}`;
}

function FieldText({ draft, conflict }: { draft: Draft; conflict: Conflict }) {
  const { catalogue } = useStudio();
  const value = fieldValue(draft, conflict);
  if (value === null || value === "") return <em className="text-muted-foreground">Empty</em>;
  if (conflict.field === "language") return LANGUAGES[draft.settings.language];
  const named = [...(catalogue.data?.presets ?? [])].find(({ id }) => id === value)?.name;
  if (value === "recommended") return "Recommended for the look";
  const models = [...(catalogue.data?.image_models ?? []), ...(catalogue.data?.video_models ?? [])];
  const model = models.find(({ id }) => id === value)?.label;
  return named ?? model ?? String(value);
}

interface VersionProps {
  name: string;
  value: React.ReactNode;
  action: string;
  onChoose: () => void;
}

function Version({ name, value, action, onChoose }: VersionProps) {
  return (
    <div className="grid grid-rows-[auto_1fr_auto] gap-2 rounded-md bg-background p-4">
      <h4 className="text-sm text-muted-foreground">{name}</h4>
      <p className="wrap-anywhere whitespace-pre-wrap">{value}</p>
      <Button variant="outline" size="sm" onClick={onChoose} className="mt-2 justify-self-start">
        {action}
      </Button>
    </div>
  );
}
