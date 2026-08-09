"use client";

import { useState, useEffect } from "react";
import DashboardLayout from "@/components/layout/DashboardLayout";
import PortfolioSummary from "@/components/dashboard/PortfolioSummary";
import ActivePositions from "@/components/dashboard/ActivePositions";
import RecentTrades from "@/components/dashboard/RecentTrades";
import FundManagement from "@/components/dashboard/FundManagement";
import OhlcvChart from "@/components/dashboard/OhlcvChart";
import OrderBookDepth from "@/components/dashboard/OrderBookDepth";
import MarketOverview from "@/components/dashboard/MarketOverview";
import FeedHealthPanel from "@/components/dashboard/FeedHealthPanel";
import ManualOrder from "@/components/dashboard/ManualOrder";
import type { Currency } from "@/types/api";
import { api } from "@/lib/api";

export default function Home() {
  const [currencyPref, setCurrencyPref] = useState<Currency>("USD");
  const [activeCoin, setActiveCoin] = useState("BTC/USDT");

  const [coins, setCoins] = useState<string[]>([]);

  useEffect(() => {
    const saved = sessionStorage.getItem("activeCoin");
    if (saved) setActiveCoin(saved);
    api.getConfig().then(cfg => {
        if (cfg.symbols && cfg.symbols.length > 0) {
            setCoins(cfg.symbols);
            if (!saved) setActiveCoin(cfg.symbols[0]);
        }
    }).catch(console.error);
  }, []);

  const handleSetCoin = (coin: string) => {
    setActiveCoin(coin);
    sessionStorage.setItem("activeCoin", coin);
  };

  return (
    <DashboardLayout>
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 mb-8">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Portfolio</h1>
          <p className="text-neutral-500 dark:text-neutral-400 mt-1">
            
          </p>
        </div>
        
        {/* Currency Preference Selector */}
        <div className="flex border border-border bg-surface">
          {(["USD", "INR", "EUR"] as Currency[]).map((cur) => (
            <button
              key={cur}
              onClick={() => setCurrencyPref(cur)}
              className={`px-4 py-2 text-sm font-medium transition-colors ${
                currencyPref === cur
                  ? "bg-black text-white dark:bg-white dark:text-black"
                  : "text-neutral-500 hover:bg-surface-secondary dark:text-neutral-400"
              }`}
            >
              {cur}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
        {/* Left Sidebar: Markets & Health */}
        <div className="space-y-6 xl:sticky xl:top-6 self-start">
          <MarketOverview activeCoin={activeCoin} onSelect={handleSetCoin} />
          <FeedHealthPanel />
        </div>

        {/* Main Column: Charts & Data */}
        <div className="xl:col-span-2 space-y-6">
          <PortfolioSummary currency={currencyPref} />
          
          <div>
            <div className="flex gap-0 border-b border-border mb-4 overflow-x-auto no-scrollbar">
              {coins.map(coin => (
                <button
                  key={coin}
                  onClick={() => handleSetCoin(coin)}
                  className={`px-4 py-2 text-sm font-medium transition-colors whitespace-nowrap border-b-2
                    ${activeCoin === coin 
                      ? 'border-black text-black dark:border-white dark:text-white' 
                      : 'border-transparent text-neutral-500 hover:text-neutral-900 dark:hover:text-neutral-300'}`}
                >
                  {coin.replace("/USDT", "")}
                </button>
              ))}
            </div>
            
            <OhlcvChart activeCoin={activeCoin} />
          </div>

          <OrderBookDepth symbol={activeCoin} />

          <ActivePositions />
          
          <RecentTrades />
        </div>

        <div className="space-y-6 lg:sticky lg:top-4 self-start flex-shrink-0 w-full xl:w-[330px]">
          <ManualOrder />
          <FundManagement defaultCurrency={currencyPref} />
        </div>
      </div>
    </DashboardLayout>
  );
}
