export interface DeviceScan {
  device: string;
  gpu: string | null;
  cpuThreads: number | null;
  memoryGb: number | null;
  screen: string | null;
  /** Brave replaced the real values to prevent tracking. */
  hiddenByBrave: boolean;
}

export function deviceName(): string {
  const agent = navigator.userAgent;
  // Safari on iPad says it is a Mac, but no Mac has a touch screen.
  if (agent.includes('Macintosh') && navigator.maxTouchPoints > 1) return 'iPad';
  return ['iPhone', 'iPad', 'Android', 'Windows', 'Macintosh', 'Linux'].find(name => agent.includes(name))?.replace('Macintosh', 'Mac') ?? 'Device';
}

/** Chrome reports e.g. "ANGLE (Qualcomm, Adreno (TM) 740, OpenGL ES 3.2)"; keep only the chip. */
export function gpuName(renderer: string): string {
  const chip = renderer.match(/^ANGLE \([^,]+, (.+), [^,]+\)$/)?.[1] ?? renderer;
  return chip
    .replace(/^ANGLE Metal Renderer: /, '')
    .replace(/^Vulkan [\d.]+ \((.+)\)$/, '$1')
    .replace(/ \(0x[\da-f]+\)/i, '')
    .replace(/ \(TM\)/g, '')
    .trim();
}

function readGpu(): string | null {
  const gl = document.createElement('canvas').getContext('webgl');
  if (!gl) return null;
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  const renderer = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
  gl.getExtension('WEBGL_lose_context')?.loseContext();
  return renderer ? gpuName(String(renderer)) : null;
}

/** Chromium rounds memory, and never reports more than 8 GB on Android or 32 GB elsewhere. */
export function memoryLabel({ device, memoryGb }: Pick<DeviceScan, 'device' | 'memoryGb'>): string | null {
  if (!memoryGb) return null;
  return memoryGb >= (device === 'Android' ? 8 : 32) ? `${memoryGb} GB or more` : `About ${memoryGb} GB`;
}

/** Reads what this browser shares. Nothing is sent to the server. */
export function scanDevice(): DeviceScan {
  const ratio = window.devicePixelRatio || 1;
  const device = deviceName();
  const gpu = readGpu();
  // With Shields on, Brave names itself as the GPU and randomises threads, memory and, on computers, screen size.
  const hiddenByBrave = gpu === 'Brave';
  return {
    device,
    hiddenByBrave,
    gpu: hiddenByBrave ? null : gpu,
    cpuThreads: hiddenByBrave ? null : navigator.hardwareConcurrency || null,
    // Missing in Safari and Firefox, and in every browser over plain HTTP.
    memoryGb: hiddenByBrave ? null : (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? null,
    screen: hiddenByBrave && device !== 'Android'
      ? null
      : `${Math.round(window.screen.width * ratio)} × ${Math.round(window.screen.height * ratio)}`,
  };
}
