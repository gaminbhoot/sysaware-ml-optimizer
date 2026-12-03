import { type ClassValue, clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import type { SystemProfile } from '../types';

/**
 * Utility function to merge tailwind classes safely.
 * Combines clsx for conditional classes and tailwind-merge to handle conflicts.
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function getHardwareLabel(profile?: Partial<SystemProfile> | null) {
  const gpu = [profile?.dgpu_name, profile?.gpu_name, profile?.igpu_name].find(
    name => name && name !== 'None',
  );
  return gpu || profile?.cpu || profile?.cpu_name || 'Unknown hardware';
}
