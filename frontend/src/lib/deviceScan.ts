export interface DeviceScan {
  device: string;
  gpu: string | null;
  cpuThreads: number | null;
  memoryGb: number | null;
  screen: string;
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

/** Reads what this browser shares. Nothing is sent to the server. */
export function scanDevice(): DeviceScan {
  const ratio = window.devicePixelRatio || 1;
  return {
    device: deviceName(),
    gpu: readGpu(),
    cpuThreads: navigator.hardwareConcurrency || null,
    // Missing in Safari and Firefox, and in every browser over plain HTTP.
    memoryGb: (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? null,
    screen: `${Math.round(window.screen.width * ratio)} × ${Math.round(window.screen.height * ratio)}`,
  };
}
