import { api, WS_URL, getWsUrl } from "./api";

type WsCallback = (data: any) => void;

class WebSocketManager {
  private ws: WebSocket | null = null;
  private isConnecting: boolean = false;
  private ticketPromise: Promise<string> | null = null;
  private reconnectAttempts: number = 0;
  private maxReconnectAttempts: number = 5;
  private subscribers: Set<WsCallback> = new Set();
  private initialMessages: Set<string> = new Set();

  public subscribe(callback: WsCallback) {
    this.subscribers.add(callback);
    if (!this.ws && !this.isConnecting) {
      this.connect();
    }
    return () => {
      this.subscribers.delete(callback);
      if (this.subscribers.size === 0) {
        this.disconnect();
      }
    };
  }

  public sendMessage(msg: any) {
    const msgStr = JSON.stringify(msg);
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(msgStr);
    } else {
      this.initialMessages.add(msgStr);
      if (!this.ws && !this.isConnecting) {
        this.connect();
      }
    }
  }

  private async connect() {
    if (this.isConnecting || this.ws) return;
    this.isConnecting = true;

    try {
      const ticketRes = await api.getWsTicket();
      const ticket = ticketRes.ticket;
      this.ticketPromise = null;
      
      const wsUrl = typeof getWsUrl === "function" ? getWsUrl() : WS_URL;
      const currentWs = new WebSocket(`${wsUrl}?ticket=${ticket}`);
      this.ws = currentWs;
      
      currentWs.onopen = () => {
        if (this.ws !== currentWs) return;
        this.isConnecting = false;
        this.reconnectAttempts = 0;
        this.initialMessages.forEach(msg => {
          if (currentWs.readyState === WebSocket.OPEN) {
            currentWs.send(msg);
          }
        });
      };

      currentWs.onmessage = (event) => {
        if (this.ws !== currentWs) return;
        try {
          const data = JSON.parse(event.data);
          this.subscribers.forEach(cb => cb(data));
        } catch (e) {
          console.error("Failed to parse websocket message", e);
        }
      };

      currentWs.onclose = () => {
        if (this.ws === currentWs) {
          this.ws = null;
          this.isConnecting = false;
          this.ticketPromise = null;
          if (this.subscribers.size > 0 && this.reconnectAttempts < this.maxReconnectAttempts) {
            this.reconnectAttempts++;
            setTimeout(() => this.connect(), 1000 * Math.pow(2, this.reconnectAttempts));
          }
        }
      };

      currentWs.onerror = (error) => {
        console.warn(`[WebSocket] Connection issue on ${wsUrl}`);
      };
      
    } catch (error: any) {
      this.isConnecting = false;
      this.ticketPromise = null;
      
      if (error?.message === 'Not authenticated' || error?.message?.includes('401')) {
        console.warn("WebSocket not authenticated. Will not retry until subscriber remounts.");
        return;
      }
      
      console.warn("Failed to connect WebSocket (retrying in 5s):", error);
      setTimeout(() => this.connect(), 5000);
    }
  }

  public disconnect() {
    this.subscribers.clear();
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.isConnecting = false;
    this.ticketPromise = null;
    this.initialMessages.clear();
    this.reconnectAttempts = 0;
  }
}

export const wsManager = new WebSocketManager();
