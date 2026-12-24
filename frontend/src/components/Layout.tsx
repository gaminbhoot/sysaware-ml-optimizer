import { Suspense, useEffect } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { UNAUTHORIZED_EVENT } from '../lib/api';
import { Sidebar } from './Sidebar';
import { Skeleton, SkeletonList } from './ui/Skeleton';

const PageSkeleton = () => (
  <div className="pt-10 md:pt-14 px-6 md:px-12 max-w-[1600px] mx-auto w-full">
    <Skeleton className="h-12 w-56 mb-12" />
    <SkeletonList label="Loading page" count={6} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 md:gap-6" itemClassName="h-40 rounded-3xl" />
  </div>
);

export const Layout = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const isHome = location.pathname === '/';

  useEffect(() => {
    const askForKey = () => {
      if (location.pathname !== '/settings') navigate('/settings', { state: { returnTo: location.pathname } });
    };
    window.addEventListener(UNAUTHORIZED_EVENT, askForKey);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, askForKey);
  }, [location.pathname, navigate]);

  return (
    <div className="min-h-screen bg-[#050505] text-[#E0E0E0] font-sans overflow-x-hidden flex flex-col md:flex-row">
      {/* Dynamic Radial Gradient Background */}
      <div className="fixed inset-0 pointer-events-none z-0">
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[80vw] h-[80vw] max-w-[1000px] max-h-[1000px] bg-radial-fade opacity-80" />
      </div>

      <Sidebar />

      <main className={isHome ? "flex-1 w-full relative z-10" : "flex-1 w-full md:pl-24 pb-20 md:pb-0 relative z-10"}>
        <div className="w-full min-h-screen">
          <Suspense fallback={<PageSkeleton />}>
            <Outlet />
          </Suspense>
        </div>
      </main>
    </div>
  );
};
