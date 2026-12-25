export const API_BASE_URL = '/api/proxy';

export const getWsUrl = (): string => {
  if (process.env.NEXT_PUBLIC_WS_URL) {
    return process.env.NEXT_PUBLIC_WS_URL;
  }
  if (typeof window !== 'undefined') {
    // In local development on Next.js dev server (port 3000), connect directly to FastAPI on port 8000
    if (window.location.port === '3000') {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      return `${proto}//${window.location.hostname}:8000/ws`;
    }
    // Behind reverse proxy (e.g. Nginx on port 80/443), connect through /ws on current host
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${window.location.host}/ws`;
  }
  return 'ws://127.0.0.1:8000/ws';
};

export const WS_URL = getWsUrl();

export const ENDPOINTS = {
  BALANCES: `${API_BASE_URL}/balances`,
  POSITIONS: `${API_BASE_URL}/positions`,
  TOTAL_PROFIT: (currency: string) => `${API_BASE_URL}/total-profit?currency=${currency}`,
  INVESTED: `${API_BASE_URL}/invested`,
  TRADES: `${API_BASE_URL}/trades`,
  ADD_FUNDS: `${API_BASE_URL}/add-funds`,
};
