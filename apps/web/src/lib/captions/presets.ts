/**
 * Caption style model and the three initial presets (Module F).
 *
 * The same presets are seeded as system rows in caption_templates
 * (supabase/seed.sql). Keep the `key` values in sync.
 */

export const CAPTION_POSITIONS = ["top", "middle", "bottom"] as const;
export type CaptionPosition = (typeof CAPTION_POSITIONS)[number];

export const CAPTION_ANIMATIONS = ["none", "pop", "karaoke"] as const;
export type CaptionAnimation = (typeof CAPTION_ANIMATIONS)[number];

export interface CaptionStyle {
  fontFamily: string;
  /** Font size in px at 1080x1920 output resolution. */
  fontSize: number;
  fontWeight: 400 | 600 | 700 | 800 | 900;
  textColor: string;
  /** Colour of the currently spoken word (word-level timestamps). */
  highlightColor: string;
  outlineColor: string;
  /** Outline width in px at output resolution. 0 disables the outline. */
  outlineWidth: number;
  position: CaptionPosition;
  uppercase: boolean;
  animation: CaptionAnimation;
  maxWordsPerLine: number;
}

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
