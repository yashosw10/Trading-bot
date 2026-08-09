"use client";

import { useLivePrice } from "@/hooks/useLivePrice";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { TrendingUp, TrendingDown, Activity } from "lucide-react";
import { LineChart, Line, ResponsiveContainer, YAxis } from "recharts";
import GlassCard from "@/components/ui/GlassCard";
import CryptoIcon from "@/components/ui/CryptoIcon";

interface CoinRowProps {
  symbol: string;
  isActive: boolean;
  onClick: () => void;
}

function CoinRow({ symbol, isActive, onClick }: CoinRowProps) {
  const liveData = useLivePrice(symbol);

  const price = liveData?.price_usd || 0;
  const change = liveData?.change_24h || 0;
  const isPositive = change >= 0;
  
  const sparklineData = liveData?.sparkline?.map((val, i) => ({ val, index: i })) || [];
  const minSpark = sparklineData.length ? Math.min(...sparklineData.map(d => d.val)) : 0;
  const maxSpark = sparklineData.length ? Math.max(...sparklineData.map(d => d.val)) : 0;

  return (
    <button
      onClick={onClick}
      className={`w-full flex items-center justify-between p-3 rounded-none transition-colors border-b border-border last:border-b-0 ${
        isActive 
          ? 'bg-surface-secondary' 
          : 'bg-surface hover:bg-surface-secondary'
      }`}
    >
      <div className="flex items-center gap-3">
        <CryptoIcon symbol={symbol} size={32} />
        <div className="text-left">
          <p className={`font-bold text-sm ${isActive ? 'text-black dark:text-white' : 'text-neutral-900 dark:text-white'}`}>
            {symbol.split('/')[0]}
          </p>
          <p className="text-xs text-neutral-500">USDT</p>
        </div>
      </div>

      <div className="w-20 h-8 opacity-60">
        {sparklineData.length > 0 ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={sparklineData}>
              <YAxis domain={[minSpark, maxSpark]} hide />
              <Line 
                type="monotone" 
                dataKey="val" 
                stroke={isPositive ? 'var(--chart-green)' : 'var(--chart-red)'} 
                strokeWidth={1.5} 
                dot={false} 
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="w-full h-full flex items-center justify-center">
            <div className="h-[1.5px] w-full bg-neutral-300 dark:bg-neutral-700 rounded" />
          </div>
        )}
      </div>

      <div className="text-right">
        <p className="font-mono font-bold text-sm text-neutral-900 dark:text-white">
          {price > 0 ? `$${price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 6 })}` : '---'}
        </p>
        <p className={`text-xs font-semibold flex items-center justify-end gap-0.5 ${isPositive ? 'text-[var(--chart-green)]' : 'text-[var(--chart-red)]'}`}>
          {isPositive ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
          {Math.abs(change).toFixed(2)}%
        </p>
      </div>
    </button>
  );
}

export default function MarketOverview({ activeCoin, onSelect }: { activeCoin: string, onSelect: (coin: string) => void }) {
  const { data: config } = useQuery({
    queryKey: ['config'],
    queryFn: api.getConfig
  });
  const coins = config?.symbols || [];

  return (
    <GlassCard className="overflow-hidden border border-border bg-surface rounded-none">
      <div className="p-4 border-b border-border flex items-center justify-between">
        <h3 className="text-sm font-semibold flex items-center gap-2 text-black dark:text-white">
          <Activity className="w-4 h-4" />
          Markets
        </h3>
      </div>
      <div className="flex flex-col">
        {coins.map((coin: string) => (
          <CoinRow 
            key={coin} 
            symbol={coin} 
            isActive={activeCoin === coin} 
            onClick={() => onSelect(coin)} 
          />
        ))}
      </div>
    </GlassCard>
  );
}
