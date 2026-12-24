import { cn } from '../../lib/utils';

interface StatsCardProps {
  label: string;
  value: string;
  icon: React.ElementType;
  color?: string;
}

export const StatsCard = ({ label, value, icon: Icon, color = "text-white" }: StatsCardProps) => (
  <div
    className="glass-card flex items-center justify-between gap-3 p-5 md:p-6 border-white/5 bg-white/[0.02]"
    role="status"
    aria-label={`${label}: ${value}`}
  >
    <div className="min-w-0">
      <p className="text-luxury-mono mb-1.5 text-[9px] md:text-[11px] opacity-40 uppercase tracking-widest">{label}</p>
      <h3 className={cn("text-lg md:text-xl font-mono [overflow-wrap:anywhere]", color)} title={value}>{value}</h3>
    </div>
    <div className="shrink-0 w-10 h-10 md:w-12 md:h-12 rounded-xl md:rounded-2xl bg-white/[0.03] flex items-center justify-center">
      <Icon size={18} className="text-silver/30" />
    </div>
  </div>
);
