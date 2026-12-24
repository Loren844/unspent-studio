import type { Metadata } from "next";

import { VoiceLab } from "@/components/voice/voice-lab";

export const metadata: Metadata = { title: "Voice" };

export default function VoicePage() {
  return <VoiceLab />;
}
