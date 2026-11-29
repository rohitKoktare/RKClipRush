import { describe, expect, it } from "vitest";
import { parseYouTubeVideoId, youtubeEmbedUrl, youtubeVideoUrlSchema } from "./youtube";

const ID = "dQw4w9WgXcQ";

describe("parseYouTubeVideoId", () => {
  it.each([
    `https://www.youtube.com/watch?v=${ID}`,
    `https://youtube.com/watch?v=${ID}&t=42s`,
    `https://m.youtube.com/watch?feature=share&v=${ID}`,
    `https://music.youtube.com/watch?v=${ID}`,
    `https://youtu.be/${ID}`,
    `https://youtu.be/${ID}?si=abc123`,
    `https://www.youtube.com/shorts/${ID}`,
    `https://www.youtube.com/live/${ID}?feature=shared`,
    `https://www.youtube.com/embed/${ID}`,
    `https://www.youtube-nocookie.com/embed/${ID}`,
    `www.youtube.com/watch?v=${ID}`,
    `youtu.be/${ID}`,
    `  https://www.youtube.com/watch?v=${ID}  `,
    `http://www.youtube.com/watch?v=${ID}`,
    ID,
  ])("extracts the ID from %s", (url) => {
    expect(parseYouTubeVideoId(url)).toBe(ID);
  });

  it.each([
    "",
    "not a url",
    "https://www.youtube.com/",
    "https://www.youtube.com/@somechannel",
    "https://www.youtube.com/playlist?list=PL1234567890",
    "https://www.youtube.com/results?search_query=gta",
    `https://www.youtube.com/watch?v=${ID}x`,
    "https://www.youtube.com/watch?v=short",
    `https://evil.example.com/watch?v=${ID}`,
    `https://youtube.com.evil.example/watch?v=${ID}`,
    `https://vimeo.com/${ID}`,
    `ftp://youtube.com/watch?v=${ID}`,
    `javascript:alert(1)//youtu.be/${ID}`,
  ])("rejects %s", (url) => {
    expect(parseYouTubeVideoId(url)).toBeNull();
  });
});

describe("youtubeVideoUrlSchema", () => {
  it("transforms a URL into a video ID", () => {
    expect(youtubeVideoUrlSchema.parse(`https://youtu.be/${ID}`)).toBe(ID);
  });

  it("reports a friendly error for non-video links", () => {
    const result = youtubeVideoUrlSchema.safeParse("https://www.youtube.com/@channel");
    expect(result.success).toBe(false);
    expect(result.error?.issues[0]?.message).toMatch(/single YouTube video/);
  });
});

describe("youtubeEmbedUrl", () => {
  it("builds a privacy-enhanced embed URL", () => {
    expect(youtubeEmbedUrl(ID)).toBe(`https://www.youtube-nocookie.com/embed/${ID}`);
  });

  it("refuses to build a URL from an invalid ID", () => {
    expect(() => youtubeEmbedUrl("../../etc")).toThrow();
  });
});
