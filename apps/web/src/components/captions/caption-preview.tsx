import type { CSSProperties } from "react";
import { cn } from "cn";
import type { CaptionStyle } from "@/lib/captions/presets";

const OUTPUT_HEIGHT = 1920;

const POSITION_CLASSES: Record<CaptionStyle["position"], string> = {
  top: "top-[14%]",
  middle: "top-1/2 -translate-y-1/2",
  bottom: "bottom-[16%]",
};

/**
 * 9:16 frame with captions drawn at the same proportions as a 1080×1920
 * render. `heightPx` sets the on-screen size; fonts scale accordingly.
 * The highlighted word demonstrates the word-level timing style.
 */
export function CaptionPreview({
  text,
  style,
  heightPx,
  highlightIndex = 1,
  className,
  children,
}: {
  text: string;
  style: CaptionStyle;
  heightPx: number;
  highlightIndex?: number;
  className?: string;
  children?: React.ReactNode;
}) {
  const scale = heightPx / OUTPUT_HEIGHT;
  const words = text.split(/\s+/).filter(Boolean);
  const lines: string[][] = [];
  for (let i = 0; i < words.length; i += style.maxWordsPerLine) {
    lines.push(words.slice(i, i + style.maxWordsPerLine));
  }

  const textStyle: CSSProperties = {
    fontFamily: `${style.fontFamily}, var(--font-geist-sans), sans-serif`,
    fontSize: style.fontSize * scale,
    fontWeight: style.fontWeight,
    color: style.textColor,
    lineHeight: 1.15,
    textTransform: style.uppercase ? "uppercase" : "none",
    WebkitTextStroke: style.outlineWidth > 0 ? `${style.outlineWidth * scale * 2}px ${style.outlineColor}` : undefined,
    paintOrder: "stroke fill",
  };

  let wordIndex = 0;
  return (
    <div
      className={cn(
        "relative mx-auto overflow-hidden rounded-2xl bg-gradient-to-b from-zinc-800 via-zinc-900 to-black ring-1 ring-border",
        className,
      )}
      style={{ height: heightPx, width: (heightPx * 9) / 16 }}
    >
      {children}
      <div className={cn("absolute inset-x-[6%] text-center", POSITION_CLASSES[style.position])} style={textStyle}>
        {lines.map((line, li) => (
          <div key={li}>
            {line.map((word, wi) => {
              const isHighlighted = wordIndex++ === highlightIndex && style.animation !== "none";
              return (
                <span key={wi} style={isHighlighted ? { color: style.highlightColor } : undefined}>
                  {word}
                  {wi < line.length - 1 ? " " : ""}
                </span>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
