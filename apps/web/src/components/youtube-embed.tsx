import { youtubeEmbedUrl } from "@cliprush/api-contracts";

/**
 * Official YouTube embed (privacy-enhanced domain). Playback happens inside
 * YouTube's player; we never fetch or store the media stream.
 */
export function YouTubeEmbed({ videoId, title }: { videoId: string; title: string }) {
  return (
    <div className="relative aspect-video w-full overflow-hidden rounded-lg bg-black ring-1 ring-border">
      <iframe
        className="absolute inset-0 size-full"
        src={youtubeEmbedUrl(videoId)}
        title={title}
        loading="lazy"
        referrerPolicy="strict-origin-when-cross-origin"
        allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; web-share"
        allowFullScreen
      />
    </div>
  );
}
