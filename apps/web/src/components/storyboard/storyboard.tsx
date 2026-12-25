"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { JobStrip } from "@/components/shell/job-strip";
import { Monitor } from "@/components/storyboard/monitor";
import { ProjectPanel } from "@/components/storyboard/project-panel";
import { Reel } from "@/components/storyboard/reel";
import { SaveBar } from "@/components/storyboard/save-bar";
import { SceneInspector } from "@/components/storyboard/scene-inspector";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { newScene } from "@/lib/draft";
import { useProject } from "@/state/project";

/** The API accepts this many scenes in a project. */
const MAX_SCENES = 30;

/** Monitor and inspector for one scene, above the reel with all of them. */
export function Storyboard() {
  const { draft, view, edit, save } = useProject();
  const linkedScene = useSearchParams().get("scene");
  const [selectedId, setSelectedId] = useState(linkedScene);
  const [isReviewing, setIsReviewing] = useState(false);
  const { scenes } = draft;
  const selected = scenes.find(({ id }) => id === selectedId) ?? scenes[0];

  useEffect(() => {
    const saveOnShortcut = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "s") {
        event.preventDefault();
        void save();
      }
    };
    window.addEventListener("keydown", saveOnShortcut);
    return () => window.removeEventListener("keydown", saveOnShortcut);
  }, [save]);

  function select(id: string | null) {
    setSelectedId(id);
    setIsReviewing(false);
  }

  function goOnReviewing(nextId: string) {
    setSelectedId(nextId);
    setIsReviewing(true);
  }

  function addScene() {
    const scene = newScene(scenes.at(-1)?.video_model ?? "wan2.2-i2v-14b");
    edit((current) => ({ ...current, scenes: [...current.scenes, scene] }));
    select(scene.id);
  }

  function removeScene(id: string) {
    const index = scenes.findIndex((scene) => scene.id === id);
    const neighbour = scenes[index + 1] ?? scenes[index - 1];
    select(neighbour?.id ?? null);
    edit((current) => ({
      ...current,
      scenes: current.scenes.filter((scene) => scene.id !== id),
    }));
  }

  return (
    <>
      <JobStrip />
      <main className="flex flex-1 flex-col lg:h-[calc(100dvh-3.5rem)] lg:min-h-[44rem] lg:flex-none">
        <h1 className="sr-only">Storyboard of {view.project.title}</h1>
        {view.warnings.map((warning) => (
          <Notice key={warning} title={warning} className="m-4 mb-0" />
        ))}
        <div className="grid min-h-0 flex-1 lg:grid-cols-[17rem_minmax(18rem,1fr)_minmax(22rem,34rem)] 2xl:grid-cols-[20rem_minmax(0,1fr)_38rem]">
          <ProjectPanel />
          {selected ? (
            <>
              <Monitor
                key={`monitor-${selected.id}`}
                sceneId={selected.id}
                isReviewing={isReviewing}
                onDecided={goOnReviewing}
              />
              <SceneInspector
                key={selected.id}
                scene={selected}
                number={scenes.indexOf(selected) + 1}
                onRemove={() => removeScene(selected.id)}
              />
            </>
          ) : (
            <EmptyStoryboard onAdd={addScene} />
          )}
        </div>
        <div className="sticky bottom-0 z-20 border-t bg-background lg:static">
          <SaveBar />
          {scenes.length > 0 && (
            <Reel
              selectedId={selected?.id ?? null}
              onSelect={select}
              onAdd={scenes.length < MAX_SCENES ? addScene : null}
            />
          )}
        </div>
      </main>
    </>
  );
}

function EmptyStoryboard({ onAdd }: { onAdd: () => void }) {
  return (
    <div className="grid place-content-center gap-4 px-4 py-16 lg:col-span-2">
      <h2 className="text-3xl font-slate">Write the first scene</h2>
      <p className="max-w-prose text-muted-foreground">
        A scene is one line of narration and one picture that comes to life. Four to eight scenes of
        a sentence each make a short of about 30 seconds.
      </p>
      <Button onClick={onAdd} className="justify-self-start">
        Add a scene
      </Button>
    </div>
  );
}
