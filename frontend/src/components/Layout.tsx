import { useEffect } from 'react';
import { useLocation, useNavigate, useOutlet } from 'react-router-dom';
import { UNAUTHORIZED_EVENT } from '../lib/api';
import { Sidebar } from './Sidebar';
import { AnimatePresence, motion } from 'framer-motion';

export const Layout = () => {
  const location = useLocation();
  const outlet = useOutlet();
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
        <AnimatePresence mode="wait">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
            className="w-full h-full min-h-screen will-change-[opacity,transform]"
          >
            {outlet}
          </motion.div>
        </AnimatePresence>
      </main>
    </div>
  );
};
