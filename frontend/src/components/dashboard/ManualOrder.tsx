"use client";

import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Send, AlertTriangle } from "lucide-react";
import toast from "react-hot-toast";
import CryptoIcon from "@/components/ui/CryptoIcon";

export default function ManualOrder() {
  const queryClient = useQueryClient();
  const [symbol, setSymbol] = useState("BTC/USDT");
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [amount, setAmount] = useState("");

  const { data: config } = useQuery({
    queryKey: ['config'],
    queryFn: api.getConfig
  });

  const orderMutation = useMutation({
    mutationFn: () => api.placeOrder({ symbol, side, amount: parseFloat(amount) }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['positions'] });
      queryClient.invalidateQueries({ queryKey: ['balances'] });
      queryClient.invalidateQueries({ queryKey: ['invested'] });
      queryClient.invalidateQueries({ queryKey: ['trades'] });
      toast.success(res.message || "Manual order executed successfully!");
      setAmount("");
    },
    onError: (err: any) => {
      toast.error(err.message || "Failed to execute manual order.");
    }
  });

  const isLive = config?.mode === 'live';
  const isValid = parseFloat(amount) > 0 && symbol.length > 0;

  return (
    <div className="border border-border bg-surface p-6 flex flex-col h-full relative overflow-hidden group rounded-none">
      <div className="flex items-center gap-3 mb-6 relative z-10">
        <div className="w-10 h-10 bg-surface-secondary flex items-center justify-center">
          <Send className="w-5 h-5 text-black dark:text-white" />
        </div>
        <div>
          <h2 className="text-xl font-bold tracking-tight text-black dark:text-white">Manual Order</h2>
          <p className="text-sm text-neutral-500"></p>
        </div>
      </div>

      <div className="flex-1 space-y-4 relative z-10">

        <div className="grid grid-cols-2 gap-0 border border-border bg-surface">
          <button
            onClick={() => setSide("buy")}
            className={`py-2 text-sm font-bold transition-all ${
              side === "buy" ? "bg-[var(--success)] text-white" : "text-neutral-500 hover:bg-surface-secondary"
            }`}
          >
            BUY
          </button>
          <button
            onClick={() => setSide("sell")}
            className={`py-2 text-sm font-bold transition-all ${
              side === "sell" ? "bg-[var(--danger)] text-white" : "text-neutral-500 hover:bg-surface-secondary"
            }`}
          >
            SELL
          </button>
        </div>

        <div className="space-y-1">
          <label className="text-xs font-semibold text-neutral-500 uppercase tracking-wider pl-1">Symbol</label>
          <div className="relative">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
              <CryptoIcon symbol={symbol} size={20} />
            </div>
            <input
              type="text"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              className="w-full bg-background border border-border rounded-none pl-10 pr-4 py-3 text-sm focus:outline-none focus:border-black dark:focus:border-white uppercase text-black dark:text-white"
              placeholder="BTC/USDT"
            />
          </div>
        </div>

        <div className="space-y-1">
          <label className="text-xs font-semibold text-neutral-500 uppercase tracking-wider pl-1">Amount (Crypto)</label>
          <input
            type="number"
            step="0.0001"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className="w-full bg-background border border-border rounded-none px-4 py-3 text-sm focus:outline-none focus:border-black dark:focus:border-white text-black dark:text-white"
            placeholder="0.01"
          />
        </div>
      </div>

      <div className="mt-6 relative z-10">

        <button
          onClick={() => orderMutation.mutate()}
          disabled={!isValid || orderMutation.isPending}
          className={`w-full py-3 rounded-none font-bold text-sm transition-all flex items-center justify-center gap-2
            ${!isValid || orderMutation.isPending 
              ? 'bg-surface-secondary text-neutral-400 cursor-not-allowed border border-border' 
              : side === 'buy' ? 'bg-[var(--success)] text-white hover:opacity-90' : 'bg-[var(--danger)] text-white hover:opacity-90'
            }`}
        >
          {orderMutation.isPending ? "Executing..." : `EXECUTE ${side.toUpperCase()}`}
        </button>
      </div>
    </div>
  );
}
