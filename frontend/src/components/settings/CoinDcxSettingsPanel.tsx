"use client";

import { useState } from "react";
import { Key } from "lucide-react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export default function CoinDcxSettingsPanel() {
  const queryClient = useQueryClient();
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");

  const { data: config, isLoading } = useQuery({
    queryKey: ['config'],
    queryFn: api.getConfig
  });

  const mutation = useMutation({
    mutationFn: api.updateConfig,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['config'] });
      setApiSecret("");
    }
  });

  const defaultKey = config?.coindcx_api_key || "";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload: any = {};
    if (apiKey) payload.coindcx_api_key = apiKey;
    if (apiSecret) payload.coindcx_api_secret = apiSecret;
    
    mutation.mutate(payload);
  };

  if (isLoading) return null;

  return (
    <div className="border border-border bg-surface rounded-none p-6 relative overflow-hidden">
      <h3 className="text-lg font-semibold mb-6 flex items-center gap-2 text-neutral-900 dark:text-white">
        <Key className="w-5 h-5 text-blue-500" />
        CoinDCX Exchange API
      </h3>
      {mutation.isError && <div className="text-red-500 text-sm mb-4">Failed to update keys.</div>}
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="text-sm font-medium text-neutral-600 dark:text-neutral-300">CoinDCX API Key</label>
          <input
            type="text"
            placeholder={defaultKey || "Enter your CoinDCX API Key"}
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="w-full mt-1 bg-black/5 dark:bg-white/5 border border-black/10 dark:border-white/10 rounded-xl px-4 py-2.5 outline-none focus:border-blue-500 transition-colors"
          />
        </div>
        <div>
          <label className="text-sm font-medium text-neutral-600 dark:text-neutral-300">CoinDCX Secret Key</label>
          <input
            type="password"
            placeholder={config?.coindcx_api_secret === "***" ? "•••••••••••••••••••••••• (Saved)" : "Enter your CoinDCX Secret Key"}
            value={apiSecret}
            onChange={(e) => setApiSecret(e.target.value)}
            className="w-full mt-1 bg-black/5 dark:bg-white/5 border border-black/10 dark:border-white/10 rounded-xl px-4 py-2.5 outline-none focus:border-blue-500 transition-colors"
          />
          <p className="text-xs text-neutral-500 mt-2">
            Your secret key is encrypted before saving and is never exposed to the frontend after configuration.
          </p>
        </div>
        <button 
          type="submit" 
          disabled={mutation.isPending || (!apiKey && !apiSecret)}
          className="w-full border border-border bg-blue-500 hover:bg-blue-600 text-white rounded-none py-3 font-semibold mt-4 transition-colors disabled:opacity-50"
        >
          {mutation.isPending ? "Saving..." : "Update Exchange Keys"}
        </button>
      </form>
    </div>
  );
}
