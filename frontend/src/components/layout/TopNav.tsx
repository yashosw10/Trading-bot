"use client";

import { Bell, Search, Menu, RefreshCw, Sun, Moon, LogOut, Settings, Loader2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState, useEffect, useRef } from "react";
import { useTheme } from "next-themes";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import KillSwitchButton from "./KillSwitchButton";
import BotControls from "./BotControls";
import NotificationDropdown from "./NotificationDropdown";
import { api } from "@/lib/api";
import { wsManager } from "@/lib/ws";

export default function TopNav() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isRefreshing, setIsRefreshing] = useState(false);
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleManualRefresh = async () => {
    setIsRefreshing(true);
    await queryClient.invalidateQueries();
    setTimeout(() => setIsRefreshing(false), 500); // UI visual feedback
  };

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      await api.logout();
    } catch (e) {
      console.error("Logout error:", e);
    } finally {
      wsManager.disconnect();
      queryClient.clear();
      router.push('/login');
      router.refresh();
    }
  };

  return (
    <header className="relative sticky top-0 left-0 right-0 h-16 md:h-20 z-50 px-4 md:px-8 flex items-center justify-between border-b border-border bg-surface">
      
      {/* Mobile Menu Button */}
      <div className="md:hidden">
        <button 
          onClick={() => setUserMenuOpen(!userMenuOpen)}
          className="p-2 border border-border bg-surface hover:bg-surface-secondary text-neutral-600 dark:text-neutral-300"
          title="Toggle Menu"
        >
          <Menu className="w-5 h-5" />
        </button>
      </div>

      {/* Search Bar removed to keep UI clean and avoid non-functional elements */}
      <div className="hidden md:flex flex-1 max-w-md">
        {/* Spacer */}
      </div>

      {/* Right Actions */}
      <div className="flex items-center gap-3 ml-auto">
        
        <BotControls />
        <KillSwitchButton />

        <button 
          onClick={handleManualRefresh}
          className="p-2 border border-border bg-surface hover:bg-surface-secondary text-neutral-600 dark:text-neutral-300"
          title="Manual Refresh"
        >
          <RefreshCw className={`w-5 h-5 ${isRefreshing ? "animate-spin" : ""}`} />
        </button>

        {mounted && (
          <button 
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            className="p-2 border border-border bg-surface hover:bg-surface-secondary text-neutral-600 dark:text-neutral-300"
            title="Toggle Theme"
          >
            {theme === "dark" ? <Sun className="w-5 h-5" /> : <Moon className="w-5 h-5" />}
          </button>
        )}
        
        <NotificationDropdown />

        <div className="relative" ref={userMenuRef}>
          <button 
            onClick={() => setUserMenuOpen(!userMenuOpen)}
            className="w-10 h-10 border border-border bg-black dark:bg-white text-white dark:text-black flex items-center justify-center font-medium cursor-pointer transition-transform active:scale-95"
            title="User Profile & Account"
            aria-label="User Menu"
          >
            TB
          </button>

          <AnimatePresence>
            {userMenuOpen && (
              <motion.div 
                initial={{ opacity: 0, y: 8, scale: 0.95 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 8, scale: 0.95 }}
                transition={{ duration: 0.15 }}
                className="absolute right-0 mt-2 w-48 border border-border bg-surface shadow-2xl z-50 flex flex-col py-1"
              >
                <div className="px-4 py-2 border-b border-border text-xs text-neutral-500 font-medium">
                  TradingBot Account
                </div>
                <Link
                  href="/settings"
                  onClick={() => setUserMenuOpen(false)}
                  className="flex items-center gap-2 px-4 py-2 text-sm text-neutral-700 dark:text-neutral-300 hover:bg-surface-secondary transition-colors"
                >
                  <Settings className="w-4 h-4" />
                  Settings
                </Link>
                <button
                  onClick={handleLogout}
                  disabled={loggingOut}
                  className="w-full flex items-center gap-2 px-4 py-2 text-sm text-red-500 hover:bg-red-500/10 transition-colors text-left disabled:opacity-50 cursor-pointer"
                >
                  {loggingOut ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogOut className="w-4 h-4" />}
                  {loggingOut ? "Logging Out..." : "Log Out"}
                </button>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </header>
  );
}
