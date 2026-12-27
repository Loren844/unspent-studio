import { describe, expect, it } from "vitest";

import { readScript, scriptRequest } from "@/lib/script";

const settings = {
  title: "Tide pools",
  topic: "",
  language: "es",
  preset: "cinematic",
  image_model: "recommended",
  captions: "clean",
} as const;

const SCENE = { narration: "One.", image_prompt: "A pool", motion_prompt: "Slow glide" };

describe("scriptRequest", () => {
  it("asks for the narration in the language of the project", () => {
    const request = scriptRequest(settings, "Film stills", 30);
    expect(request).toContain("Topic: Tide pools");
    expect(request).toContain("Look: Film stills");
    expect(request).toContain("Write 7 scenes");
    expect(request).toContain("in Spanish");
  });

  it("prefers the topic to the title", () => {
    expect(scriptRequest({ ...settings, topic: "Why crabs hide" }, "", 15)).toContain(
      "Topic: Why crabs hide",
    );
  });
});

describe("readScript", () => {
  const json = JSON.stringify([SCENE, { narration: " Two. ", image_prompt: "A wave" }], null, 2);

  it.each([
    ["alone", json],
    ["in a code block with a comment", `Here it is!\n\`\`\`json\n${json}\n\`\`\`\nEnjoy.`],
    ["in an object", `{"scenes": ${json}}`],
  ])("reads scenes %s", (_, answer) => {
    const scenes = readScript(answer);
    expect(scenes.map(({ narration }) => narration)).toEqual(["One.", "Two."]);
    expect(scenes[0]).toMatchObject(SCENE);
    expect(scenes[1]?.motion_prompt).toBe("");
    expect(scenes[0]?.id).not.toBe(scenes[1]?.id);
  });

  it.each([
    ["", "no scenes in this text"],
    ["[]", "no scene"],
    [json.slice(0, -20) + "]", "cut"],
    ['[{"narration": "One."}]', 'Scene 1 has no "image_prompt"'],
    ['["One."]', 'Scene 1 has no "narration"'],
    [JSON.stringify(Array(31).fill(SCENE)), "31 scenes"],
    [JSON.stringify([{ ...SCENE, narration: "a".repeat(2001) }]), "too long"],
  ])("explains what is wrong with %.20s", (answer, problem) => {
    expect(() => readScript(answer)).toThrow(problem);
  });
});
