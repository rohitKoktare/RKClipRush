import * as tus from "tus-js-client";

/**
 * Resumable uploads to Supabase Storage over the TUS protocol.
 *
 * The file is sent in 6 MB pieces (the chunk size Supabase requires). If the connection
 * drops, tus retries with back-off and continues from the last piece the server confirmed.
 * If the tab is closed or reloaded, choosing the same file again continues where it
 * stopped: tus remembers unfinished uploads in localStorage, keyed by file name, size and
 * modification time.
 */

export const CHUNK_BYTES = 6 * 1024 * 1024; // required by Supabase Storage
/** Back-off between retries after a dropped connection: about 5 minutes in total. */
export const RETRY_DELAYS_MS = [0, 1000, 3000, 5000, 10000, 15000, 20000, 30000, 30000, 30000, 30000, 30000, 30000, 30000, 30000];
/** No bytes confirmed for this long means the connection is hanging: reconnect and continue. */
export const STALL_MS = 30_000;

/**
 * Retry anything except a definite refusal (4xx other than 409/423). Unlike tus's default, this
 * also retries while the browser says it is offline, so the upload carries on by itself once
 * the network is back instead of waiting for a click.
 */
export function shouldRetryUpload(status: number | undefined): boolean {
  if (status === undefined || status === 0) return true;
  if (status === 409 || status === 423) return true;
  return status < 400 || status >= 500;
}

export interface ResumableUploadOptions {
  file: File;
  supabaseUrl: string;
  apiKey: string;
  bucket: string;
  /** Path inside the bucket for a new upload. Ignored when an earlier upload is resumed. */
  objectName: string;
  /** Only earlier uploads whose path starts with this are resumed (e.g. "{org}/{project}/"). */
  resumePrefix: string;
  contentType: string;
  /** Returns a current access token; called before every request so long uploads survive token refresh. */
  getAccessToken: () => Promise<string | null>;
  onProgress: (sent: number, total: number) => void;
}

export interface ResumableUpload {
  /** The storage path actually used (the earlier one when resuming). */
  objectName: string;
  /** True when this continues an earlier, unfinished upload of the same file. */
  resumed: boolean;
  /** Resolves when the whole file is stored; rejects when retries are exhausted or it was cancelled. */
  done: Promise<void>;
  /** Stops sending. `start()` continues from the last confirmed piece. */
  pause: () => Promise<void>;
  start: () => void;
}

interface PreviousLike {
  metadata: Record<string, string>;
  size: number | null;
  creationTime: string;
}

/** The most recent unfinished upload of this file that belongs to `prefix`, if any. */
export function pickResumable<T extends PreviousLike>(previous: T[], prefix: string, size: number): T | null {
  const matches = previous
    .filter((p) => (p.metadata.objectName ?? "").startsWith(prefix) && (p.size === null || p.size === size))
    .sort((a, b) => b.creationTime.localeCompare(a.creationTime));
  return matches[0] ?? null;
}

/** "2 min left", "45 s left", or "" while the speed is unknown. */
export function formatEta(bytesLeft: number, bytesPerSecond: number): string {
  if (!(bytesPerSecond > 0) || bytesLeft <= 0) return "";
  const seconds = Math.ceil(bytesLeft / bytesPerSecond);
  if (seconds < 60) return `${seconds} s left`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min left`;
  return `${(seconds / 3600).toFixed(1)} h left`;
}

/** Upload speed over a sliding window of recent progress events, in bytes per second. */
export class SpeedMeter {
  private samples: Array<{ t: number; bytes: number }> = [];

  constructor(private readonly windowMs = 8000) {}

  add(bytes: number, now = Date.now()): number {
    this.samples.push({ t: now, bytes });
    while (this.samples.length > 2 && now - this.samples[0]!.t > this.windowMs) this.samples.shift();
    const first = this.samples[0]!;
    const elapsed = (now - first.t) / 1000;
    return elapsed > 0.5 ? Math.max(0, (bytes - first.bytes) / elapsed) : 0;
  }

  reset(): void {
    this.samples = [];
  }
}

/** Human message for a failed tus upload. */
export function uploadErrorMessage(error: Error): string {
  const status = (error as tus.DetailedError).originalResponse?.getStatus?.();
  if (status === 413) return "That file is larger than the storage limit for this plan.";
  if (status === 401 || status === 403) return "Your session expired or you can't upload here. Sign in again, then resume.";
  if (status === 409) return "A file with this name already exists. Choose the file again to start a fresh upload.";
  return "The connection dropped and could not be restored. Click Resume to continue where it stopped.";
}

export async function startResumableUpload(options: ResumableUploadOptions): Promise<ResumableUpload> {
  const { file } = options;
  let objectName = options.objectName;
  let resolveDone: () => void = () => undefined;
  let rejectDone: (error: Error) => void = () => undefined;
  const done = new Promise<void>((resolve, reject) => {
    resolveDone = resolve;
    rejectDone = reject;
  });

  const upload = new tus.Upload(file, {
    endpoint: `${options.supabaseUrl}/storage/v1/upload/resumable`,
    retryDelays: RETRY_DELAYS_MS,
    chunkSize: CHUNK_BYTES,
    uploadDataDuringCreation: true,
    removeFingerprintOnSuccess: true,
    headers: { apikey: options.apiKey, "x-upsert": "false" },
    metadata: { bucketName: options.bucket, objectName, contentType: options.contentType, cacheControl: "3600" },
    onBeforeRequest: async (req) => {
      const token = await options.getAccessToken();
      if (token) req.setHeader("authorization", `Bearer ${token}`);
    },
    onShouldRetry: (err) => shouldRetryUpload((err as tus.DetailedError).originalResponse?.getStatus?.()),
    onProgress: (sent, total) => {
      lastProgress = Date.now();
      options.onProgress(sent, total);
    },
    onSuccess: () => {
      finished = true;
      resolveDone();
    },
    onError: (error) => {
      finished = true;
      rejectDone(error);
    },
  });

  // Stall guard: a request can hang forever on a dead connection without failing, and tus only
  // retries on failures. If nothing moves for STALL_MS, reconnect; tus asks the server how much
  // it already has and continues from there. Coming back online also reconnects at once.
  let lastProgress = Date.now();
  let paused = false;
  let finished = false;
  const reconnect = async () => {
    if (paused || finished) return;
    lastProgress = Date.now();
    await upload.abort();
    if (!paused && !finished) upload.start();
  };
  const watchdog = setInterval(() => {
    if (Date.now() - lastProgress > STALL_MS) void reconnect();
  }, 5000);
  const onOnline = () => void reconnect();
  window.addEventListener("online", onOnline);
  const cleanup = () => {
    clearInterval(watchdog);
    window.removeEventListener("online", onOnline);
  };
  done.then(cleanup, cleanup);

  const previous = pickResumable(await upload.findPreviousUploads(), options.resumePrefix, file.size);
  if (previous) {
    objectName = previous.metadata.objectName ?? objectName;
    upload.options.metadata = { ...upload.options.metadata, objectName };
    upload.resumeFromPreviousUpload(previous);
  }
  upload.start();

  return {
    objectName,
    resumed: previous !== null,
    done,
    pause: async () => {
      paused = true;
      await upload.abort();
    },
    start: () => {
      paused = false;
      lastProgress = Date.now();
      upload.start();
    },
  };
}

/**
 * Whether an earlier upload of this same file (same name, size and modification time) can be
 * continued, and how far it got. Used to tell the user before they press Upload.
 */
export async function findResumable(
  file: File,
  supabaseUrl: string,
  resumePrefix: string,
): Promise<{ objectName: string } | null> {
  const probe = new tus.Upload(file, { endpoint: `${supabaseUrl}/storage/v1/upload/resumable` });
  const previous = pickResumable(await probe.findPreviousUploads(), resumePrefix, file.size);
  return previous ? { objectName: previous.metadata.objectName ?? "" } : null;
}
