import { api, WS_URL } from "./api";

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
      if (!this.ticketPromise) {
        this.ticketPromise = api.getWsTicket().then(res => res.ticket);
      }
      const ticket = await this.ticketPromise;
      
      const currentWs = new WebSocket(`${WS_URL}?ticket=${ticket}`);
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
        console.error("WebSocket error:", error);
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

  private disconnect() {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.isConnecting = false;
    this.ticketPromise = null;
    this.initialMessages.clear();
  }
}

export const wsManager = new WebSocketManager();
