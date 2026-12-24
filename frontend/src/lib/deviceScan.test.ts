import { afterEach, expect, it, vi } from 'vitest';
import { deviceName, gpuName, memoryLabel, scanDevice } from './deviceScan';

afterEach(() => vi.unstubAllGlobals());

it.each([
  ['ANGLE (Qualcomm, Adreno (TM) 740, OpenGL ES 3.2)', 'Adreno 740'],
  ['ANGLE (ARM, Vulkan 1.3.278 (Mali-G715 (0xB8A21010)), Mali-32.1.0)', 'Mali-G715'],
  ['ANGLE (Apple, ANGLE Metal Renderer: Apple M5 Pro, Unspecified Version)', 'Apple M5 Pro'],
  ['Mali-G78', 'Mali-G78'],
  ['Apple GPU', 'Apple GPU'],
])('shortens the graphics name %s', (renderer, chip) => {
  expect(gpuName(renderer)).toBe(chip);
});

it('tells an iPad from a Mac', () => {
  const userAgent = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15';
  vi.stubGlobal('navigator', { userAgent, maxTouchPoints: 5 });
  expect(deviceName()).toBe('iPad');
  vi.stubGlobal('navigator', { userAgent, maxTouchPoints: 0 });
  expect(deviceName()).toBe('Mac');
});

it('leaves out what the browser does not share', () => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
  vi.stubGlobal('navigator', { userAgent: 'Mozilla/5.0 (Linux; Android 10; K)', maxTouchPoints: 5, hardwareConcurrency: 8 });
  expect(scanDevice()).toMatchObject({ device: 'Android', gpu: null, cpuThreads: 8, memoryGb: null });
});

it.each([['Android', '(Linux; Android 10; K)', false], ['Mac', '(Macintosh; Intel Mac OS X 10_15_7)', true]])(
  'does not show the values Brave makes up on %s', (device, platform, screenHidden) => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      getExtension: () => null, getParameter: () => 'Brave',
    } as unknown as RenderingContext);
    vi.stubGlobal('navigator', { userAgent: `Mozilla/5.0 ${platform}`, maxTouchPoints: 0, hardwareConcurrency: 4, deviceMemory: 2 });
    const scan = scanDevice();
    expect(scan).toMatchObject({ device, hiddenByBrave: true, gpu: null, cpuThreads: null, memoryGb: null });
    expect(scan.screen === null).toBe(screenHidden);
  });

it.each([['Android', 8, '8 GB or more'], ['Android', 4, 'About 4 GB'], ['Windows', 8, 'About 8 GB'], ['Mac', 32, '32 GB or more'], ['iPhone', null, null]])(
  'labels memory on %s reporting %s', (device, memoryGb, label) => {
    expect(memoryLabel({ device, memoryGb })).toBe(label);
  });
