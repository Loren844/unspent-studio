"use client";

import { useState } from "react";

import { JobStrip } from "@/components/shell/job-strip";
import { ProjectGate } from "@/components/shell/project-gate";
import { CloneForm } from "@/components/voice/clone-form";
import { VoicePicker } from "@/components/voice/voice-picker";
import { Field, NativeSelect } from "@/components/ui/field";
import { api } from "@/lib/api";
import type { Language, VoiceConfig } from "@/lib/api-types";
import { isLanguage, LANGUAGES } from "@/lib/languages";
import { useProject, useProjectContext } from "@/state/project";
import { useResource } from "@/state/resource";

/** Works on its own to try voices, and for an open project to choose the one it uses. */
export function VoiceLab() {
  if (!useProjectContext()) return <StandaloneLab />;
  return (
    <ProjectGate>
      <ProjectLab />
    </ProjectGate>
  );
}

function StandaloneLab() {
  const [language, setLanguage] = useState<Language>("en");
  return (
    <Lab language={language} current={null}>
      <Field id="lab-language" label="Language" className="max-w-60">
        <NativeSelect
          id="lab-language"
          value={language}
          onChange={({ target }) => isLanguage(target.value) && setLanguage(target.value)}
        >
          {Object.entries(LANGUAGES).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </NativeSelect>
      </Field>
    </Lab>
  );
}

function ProjectLab() {
  const { language, voice } = useProject().view.project;
  return (
    <>
      <JobStrip />
      <Lab language={language} current={voice} />
    </>
  );
}

interface LabProps {
  language: Language;
  /** The voice of the open project. */
  current: VoiceConfig | null;
  children?: React.ReactNode;
}

function Lab({ language, current, children }: LabProps) {
  const clones = useResource(api.clones);
  return (
    <main className="mx-auto grid w-full max-w-[96rem] gap-x-14 gap-y-12 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_minmax(20rem,28rem)] lg:px-8 lg:py-10">
      <div className="grid min-w-0 content-start gap-6">
        <h1 className="text-3xl font-slate">{current ? "Voice of the video" : "Voices"}</h1>
        {children}
        <VoicePicker key={language} language={language} current={current} clones={clones} />
      </div>
      <CloneForm language={language} onAdded={clones.reload} />
    </main>
  );
}
