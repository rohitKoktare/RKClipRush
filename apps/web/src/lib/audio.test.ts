import { describe, expect, it } from "vitest";
import { detectAudioMime, maxMusicStart, musicTimeFor, titleFromFilename } from "./audio";

describe("detectAudioMime", () => {
  it.each([
    ["song.mp3", "", "audio/mpeg"],
    ["loop.WAV", "audio/x-wav", "audio/wav"],
    ["beat.m4a", "audio/x-m4a", "audio/mp4"],
    ["x.ogg", "", "audio/ogg"],
    ["noext", "audio/mpeg", "audio/mpeg"],
  ])("%s (%s) -> %s", (name, type, expected) => {
    expect(detectAudioMime(name, type)).toBe(expected);
  });

  it("rejects video and unknown files", () => {
    expect(detectAudioMime("clip.mp4", "video/mp4")).toBeNull();
    expect(detectAudioMime("notes.txt", "text/plain")).toBeNull();
  });
});

describe("titleFromFilename", () => {
  it("drops the extension and separators", () => {
    expect(titleFromFilename("my_track-final.mp3")).toBe("my track final");
    expect(titleFromFilename(".mp3")).toBe("Untitled track");
  });
});

describe("maxMusicStart", () => {
  it("leaves room for the whole short", () => {
    expect(maxMusicStart(180, 30)).toBe(150);
  });

  it("allows starting near the end of a song shorter than the short", () => {
    expect(maxMusicStart(10, 30)).toBe(1);
  });
});

describe("musicTimeFor", () => {
  it("follows the video from the chosen point of the song", () => {
    expect(musicTimeFor(105, 100, 42)).toBe(47);
    expect(musicTimeFor(99, 100, 0)).toBe(0);
  });
});
