import type { Language } from "@/lib/api-types";

export const LANGUAGES: Record<Language, string> = {
  en: "English",
  es: "Spanish",
  fr: "French",
  hi: "Hindi",
  it: "Italian",
  pt: "Portuguese",
};

export const isLanguage = (value: string): value is Language => value in LANGUAGES;

/** The voice cloning model does not speak Hindi. */
export const canClone = (language: Language) => language !== "hi";
