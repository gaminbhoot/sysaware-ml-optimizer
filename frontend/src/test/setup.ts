// fallow-ignore-file unused-file
import '@testing-library/jest-dom';
import { afterEach, vi } from 'vitest';
import { cleanup } from '@testing-library/react';

// Run cleanup after each test case
afterEach(() => {
  cleanup();
});

// Mock EventSource since it's not available in jsdom
const MockEventSource = vi.fn().mockImplementation(function(this: any, url: string) {
  this.url = url;
  this.onopen = null;
  this.onmessage = null;
  this.onerror = null;
  this.close = vi.fn();
});

vi.stubGlobal('EventSource', MockEventSource);

// Newer Node versions define an empty localStorage global that hides the one from jsdom.
if (!globalThis.localStorage) {
  Object.defineProperty(globalThis, 'localStorage', { value: window.sessionStorage, configurable: true });
}
