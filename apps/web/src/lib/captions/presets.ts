import {
  CAPTION_ANIMATIONS,
  CAPTION_POSITIONS,
  type CaptionAnimation,
  type CaptionPosition,
  type CaptionStyle,
} from "@cliprush/api-contracts";

/**
 * Caption style presets (Module F). The same presets are seeded as system rows in
 * caption_templates (supabase/migrations/*_caption_presets.sql); keep keys and styles in sync.
 * Sizes are pixels at the 1080x1920 output resolution.
 */

export { CAPTION_ANIMATIONS, CAPTION_POSITIONS };
export type { CaptionAnimation, CaptionPosition, CaptionStyle };

export interface CaptionPreset {
  key: string;
  name: string;
  description: string;
  style: CaptionStyle;
}

export const CAPTION_PRESETS: readonly CaptionPreset[] = [
  {
    key: "bold-pop",
    name: "Bold Pop",
    description: "Heavy uppercase words that pop in one at a time. The classic gaming Shorts look.",
    style: {
      fontFamily: "Inter",
      fontSize: 84,
      fontWeight: 900,
      textColor: "#FFFFFF",
      highlightColor: "#FACC15",
      outlineColor: "#000000",
      outlineWidth: 8,
      position: "middle",
      uppercase: true,
      animation: "pop",
      maxWordsPerLine: 3,
    },
  },
  {
    key: "clean-subtitle",
    name: "Clean Subtitle",
    description: "Understated sentence-case subtitles near the bottom. Works for commentary.",
    style: {
      fontFamily: "Inter",
      fontSize: 56,
      fontWeight: 600,
      textColor: "#FFFFFF",
      highlightColor: "#FFFFFF",
      outlineColor: "#000000",
      outlineWidth: 4,
      position: "bottom",
      uppercase: false,
      animation: "none",
      maxWordsPerLine: 6,
    },
  },
  {
    key: "neon-karaoke",
    name: "Neon Karaoke",
    description: "Violet karaoke highlight that follows each spoken word.",
    style: {
      fontFamily: "Inter",
      fontSize: 72,
      fontWeight: 800,
      textColor: "#F5F3FF",
      highlightColor: "#A78BFA",
      outlineColor: "#1E1036",
      outlineWidth: 6,
      position: "top",
      uppercase: true,
      animation: "karaoke",
      maxWordsPerLine: 4,
    },
  },
];

export function getCaptionPreset(key: string): CaptionPreset | undefined {
  return CAPTION_PRESETS.find((p) => p.key === key);
}
