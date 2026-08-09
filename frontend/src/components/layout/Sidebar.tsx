"use client";

import { Activity, LayoutDashboard, Settings, History, Wallet, TrendingUp, Bell, FileText, LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

export default function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();

  const navItems = [
    { name: "Dashboard", href: "/", icon: LayoutDashboard },
    { name: "Positions", href: "/positions", icon: Activity },
    { name: "History", href: "/history", icon: History },
    { name: "Performance", href: "/performance", icon: TrendingUp },
    { name: "Alerts", href: "/alerts", icon: Bell },
    { name: "Wallet", href: "/wallet", icon: Wallet },
    { name: "Reports", href: "/reports", icon: FileText },
    { name: "Settings", href: "/settings", icon: Settings },
  ];

  return (
    <aside className="hidden md:flex flex-col w-[220px] border-r border-border bg-surface z-20 sticky top-0 h-screen">
      <div className="p-6">
        <h1 className="text-xl font-semibold tracking-tight flex items-center gap-2">
          <div className="w-8 h-8 flex items-center justify-center">
            <Activity className="w-5 h-5 text-black dark:text-white" />
          </div>
          TradingBot
        </h1>
      </div>
      
      <nav className="flex-1 px-4 space-y-2 mt-4">
        {navItems.map((item) => {
          const isActive = pathname === item.href || (pathname === '/' && item.href === '/');
          const Icon = item.icon;
          return (
            <Link
              key={item.name}
              href={item.href}
              className={`flex items-center gap-3 px-4 py-3 rounded-none transition-colors ${
                isActive 
                  ? "bg-black text-white font-medium dark:bg-white dark:text-black" 
                  : "text-neutral-500 hover:bg-surface-secondary dark:text-neutral-400"
              }`}
            >
              <Icon className="w-5 h-5" />
              {item.name}
            </Link>
          );
        })}
      </nav>

      <div className="p-4 mt-auto space-y-4">
        <button 
          onClick={() => {
            document.cookie = "token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT";
            router.push('/login');
          }}
          className="w-full flex items-center gap-3 px-4 py-3 rounded-none transition-colors hover:bg-red-500/10 text-red-500 font-medium"
        >
          <LogOut className="w-5 h-5" />
          Log Out
        </button>
        <div className="p-4 border-t border-border text-sm">
          <p className="font-medium text-neutral-900 dark:text-white">System Status</p>
          <div className="flex items-center gap-2 mt-2 text-green-600 dark:text-green-400">
            <div className="w-2 h-2 bg-green-500" />
            Connected
          </div>
        </div>
      </div>
    </aside>
  );
}
