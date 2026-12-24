import type { Metadata } from "next";

import { ProjectGate } from "@/components/shell/project-gate";
import { Storyboard } from "@/components/storyboard/storyboard";

export const metadata: Metadata = { title: "Storyboard" };

export default function StoryboardPage() {
  return (
    <ProjectGate>
      <Storyboard />
    </ProjectGate>
  );
}
