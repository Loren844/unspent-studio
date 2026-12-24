import type { Metadata } from "next";

import { RenderRoom } from "@/components/render/render-room";
import { ProjectGate } from "@/components/shell/project-gate";

export const metadata: Metadata = { title: "Render" };

export default function RenderPage() {
  return (
    <ProjectGate>
      <RenderRoom />
    </ProjectGate>
  );
}
