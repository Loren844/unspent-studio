import type { ReactNode } from "react";

import { Frame } from "@/components/ui/frame";
import { WaxMark } from "@/components/ui/wax-mark";

/** The same scene at each step, from its text to the finished video. */
export function StepFrames() {
  return (
    <ol className="-mx-4 flex scrollbar-slim gap-3 overflow-x-auto px-4 pt-2 pb-3 sm:grid sm:grid-cols-6 sm:gap-5 lg:mx-0 lg:px-0">
      <StepFrame title="Write" text="Narration and prompts, scene by scene">
        <Lines />
      </StepFrame>
      <StepFrame title="Narrate" text="Recorded on this computer">
        <Waveform />
      </StepFrame>
      <StepFrame title="Picture" text="One keyframe per scene, on the GPU">
        <Picture />
      </StepFrame>
      <StepFrame title="Approve" text="You keep the good ones" mark>
        <Picture />
      </StepFrame>
      <StepFrame title="Move" text="Approved keyframes become clips">
        <Picture />
        <Trails />
      </StepFrame>
      <StepFrame title="Export" text="Captioned MP4, 1080 × 1920">
        <Picture />
        <Caption />
      </StepFrame>
    </ol>
  );
}

interface StepFrameProps {
  title: string;
  text: string;
  mark?: boolean;
  children: ReactNode;
}

function StepFrame({ title, text, mark, children }: StepFrameProps) {
  return (
    <li className="grid w-32 shrink-0 content-start gap-2.5 sm:w-auto">
      <Frame>
        <svg viewBox="0 0 90 160" aria-hidden className="absolute inset-0 size-full">
          {children}
        </svg>
        {mark && <WaxMark shape="circle" />}
      </Frame>
      <div>
        <h2 className="text-lg font-slate">{title}</h2>
        <p className="text-sm text-muted-foreground">{text}</p>
      </div>
    </li>
  );
}

function Lines() {
  return (
    <g className="fill-muted-foreground">
      {[62, 54, 66, 38].map((width, index) => (
        <rect key={width} x="12" y={58 + index * 12} width={width} height="4" rx="1" />
      ))}
    </g>
  );
}

function Waveform() {
  const heights = [8, 18, 30, 16, 44, 58, 36, 22, 48, 28, 12, 24, 10];
  return (
    <g className="fill-foreground">
      {heights.map((height, index) => (
        <rect
          key={index}
          x={13 + index * 5}
          y={80 - height / 2}
          width="2.4"
          height={height}
          rx="1"
        />
      ))}
    </g>
  );
}

function Picture() {
  return (
    <>
      <rect width="90" height="160" fill="#6f6f6f" />
      <circle cx="58" cy="52" r="13" fill="#edece7" />
      <path d="M0 92 C20 74 34 82 48 90 S76 78 90 86 V160 H0Z" fill="#4c4c4c" />
      <path d="M0 118 C24 100 44 116 62 108 S84 104 90 108 V160 H0Z" fill="#2e2e2e" />
      <path d="M0 140 C22 128 50 142 90 130 V160 H0Z" fill="#1a1a1a" />
    </>
  );
}

function Trails() {
  return (
    <g fill="none" stroke="#edece7" strokeWidth="1.4">
      {[19, 25, 31].map((radius, index) => (
        <path
          key={radius}
          d={`M${58 - radius} 52 A${radius} ${radius} 0 0 1 58 ${52 - radius}`}
          opacity={0.75 - index * 0.22}
        />
      ))}
    </g>
  );
}

function Caption() {
  return (
    <>
      <path d="M38 68 V90 L57 79Z" fill="#edece7" />
      <rect x="16" y="120" width="26" height="6" rx="1" fill="#edece7" />
      <rect x="46" y="120" width="28" height="6" rx="1" className="fill-primary" />
    </>
  );
}
