import { cn } from '../../lib/utils';

/** Placeholder block for content that is still loading. */
export const Skeleton = ({ className }: { className?: string }) => (
  <div aria-hidden="true" className={cn('animate-pulse motion-reduce:animate-none rounded-lg bg-white/[0.07]', className)} />
);

/** A stack of equal placeholders, announced once to screen readers. */
export const SkeletonList = ({ label, count = 3, className, itemClassName }: {
  label: string;
  count?: number;
  className?: string;
  itemClassName: string;
}) => (
  <div role="status" aria-label={label} className={className}>
    {Array.from({ length: count }, (_, index) => <Skeleton key={index} className={itemClassName} />)}
  </div>
);

/** Lines of text that have not arrived yet. */
export const TextSkeleton = ({ label }: { label: string }) => (
  <div role="status" aria-label={label} className="space-y-3 py-1 w-full max-w-md">
    <Skeleton className="h-3 w-full" />
    <Skeleton className="h-3 w-5/6" />
    <Skeleton className="h-3 w-2/3" />
  </div>
);
