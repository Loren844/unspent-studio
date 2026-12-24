"use client";

import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  MouseSensor,
  TouchSensor,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
  type UniqueIdentifier,
} from "@dnd-kit/core";
import {
  arrayMove,
  horizontalListSortingStrategy,
  SortableContext,
  sortableKeyboardCoordinates,
} from "@dnd-kit/sortable";
import { Plus } from "lucide-react";

import { ReelFrame } from "@/components/storyboard/reel-frame";
import { useProject } from "@/state/project";

interface ReelProps {
  selectedId: string | null;
  onSelect: (sceneId: string) => void;
  /** Null once the storyboard is full. */
  onAdd: (() => void) | null;
}

/** Every scene in order, on one strip. Scenes are selected and moved here. */
export function Reel({ selectedId, onSelect, onAdd }: ReelProps) {
  const { draft, edit } = useProject();
  const { scenes } = draft;
  const sensors = useSensors(
    // Without these thresholds, a click would be a drag and a swipe could not scroll the strip.
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const indexOf = (id: UniqueIdentifier) => scenes.findIndex((scene) => scene.id === id);
  const position = (id: UniqueIdentifier) => indexOf(id) + 1;

  const announcements: Announcements = {
    onDragStart: ({ active }) => `Picked up scene ${position(active.id)}.`,
    onDragOver: ({ over }) =>
      over ? `Now at position ${position(over.id)} of ${scenes.length}.` : undefined,
    onDragEnd: ({ over }) => (over ? `Dropped at position ${position(over.id)}.` : "Dropped."),
    onDragCancel: () => "Move cancelled.",
  };

  function drop({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    edit((current) => ({
      ...current,
      scenes: arrayMove(current.scenes, indexOf(active.id), indexOf(over.id)),
    }));
  }

  return (
    <DndContext
      id="reel"
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragEnd={drop}
      accessibility={{ announcements }}
    >
      <SortableContext items={scenes} strategy={horizontalListSortingStrategy}>
        <ol
          aria-label="Scenes"
          className="flex scrollbar-slim gap-3 overflow-x-auto bg-rebate px-4 pt-1.5 pb-3 lg:gap-4 lg:px-6"
        >
          {scenes.map((scene, index) => (
            <ReelFrame
              key={scene.id}
              scene={scene}
              number={index + 1}
              isSelected={scene.id === selectedId}
              onSelect={() => onSelect(scene.id)}
            />
          ))}
          {onAdd && (
            <li className="grid grid-rows-[1.75rem_auto]">
              <button
                type="button"
                onClick={onAdd}
                className="row-start-2 grid h-24 w-[3.375rem] place-content-center justify-items-center gap-1 self-start rounded-sm border border-dashed border-input text-sm text-muted-foreground hover:border-foreground hover:text-foreground lg:h-36 lg:w-[5.0625rem]"
              >
                <Plus aria-hidden className="size-5" />
                <span className="max-lg:sr-only">Add</span>
                <span className="sr-only">a scene</span>
              </button>
            </li>
          )}
        </ol>
      </SortableContext>
    </DndContext>
  );
}
