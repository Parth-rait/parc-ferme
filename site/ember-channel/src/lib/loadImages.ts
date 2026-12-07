export const LOG_URLS = {
  bare: "https://assets.uberdesigner.ai/easylog-ember/log-bare.webp",
  reveal: "https://assets.uberdesigner.ai/easylog-ember/log-reveal.webp",
} as const;

export type LogImages = { bare: ImageBitmap | null; reveal: ImageBitmap | null };

async function fetchBitmap(url: string, signal: AbortSignal, onProgress: (fraction: number) => void): Promise<ImageBitmap | null> {
  try {
    const response = await fetch(url, { signal, mode: "cors" });
    if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
    const length = Number(response.headers.get("content-length"));
    if (response.body && length > 0) {
      const reader = response.body.getReader();
      const chunks: Uint8Array[] = [];
      let loaded = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value); loaded += value.byteLength; onProgress(Math.min(.99, loaded / length));
      }
      const bytes = new Uint8Array(loaded); let offset = 0;
      for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
      const bitmap = await createImageBitmap(new Blob([bytes], { type: "image/webp" }));
      onProgress(1); return bitmap;
    }
    const bitmap = await createImageBitmap(await response.blob());
    onProgress(1); return bitmap;
  } catch (error) {
    if (signal.aborted) return null;
    console.error(`Could not load Parc Fermé hero image: ${url}`, error);
    onProgress(1);
    return null;
  }
}

export async function loadImages(signal: AbortSignal, onProgress: (fraction: number) => void): Promise<LogImages> {
  const values = [0, 0];
  const report = (index: number, fraction: number) => {
    values[index] = fraction; onProgress((values[0] + values[1]) / 2);
  };
  const [bare, reveal] = await Promise.all([
    fetchBitmap(LOG_URLS.bare, signal, (value) => report(0, value)),
    fetchBitmap(LOG_URLS.reveal, signal, (value) => report(1, value)),
  ]);
  return { bare, reveal };
}
