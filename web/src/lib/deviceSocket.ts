import { config } from "./config";
import type { ServerMessage } from "./types";

export type ConnectionState =
  | "idle"
  | "connecting"
  | "live"
  | "reconnecting"
  | "closed"
  | "error";

export type DeviceSocketHandlers = {
  onState?: (state: ConnectionState) => void;
  /** Fired whenever the laptop's online/offline status is reported. */
  onOnline?: (online: boolean) => void;
  /** Any message that is not status/pong/error (e.g. task output). */
  onMessage?: (message: ServerMessage) => void;
  onError?: (message: string) => void;
};

const PING_INTERVAL_MS = 10_000;
const SILENCE_LIMIT_MS = 30_000;
const MAX_RECONNECT_MS = 15_000;

/**
 * Keeps one authenticated phone WebSocket open for a single device:
 * auth handshake, heartbeat, 30 s dead-connection watchdog and
 * exponential-backoff reconnect. Refuses to reconnect after a 1008
 * (device not owned / unpaired) because retrying cannot help.
 */
export class DeviceSocket {
  private ws: WebSocket | null = null;
  private heartbeat: ReturnType<typeof setInterval> | null = null;
  private watchdog: ReturnType<typeof setTimeout> | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private manuallyClosed = false;
  private deviceId = "";
  private token = "";
  private readonly handlers: DeviceSocketHandlers;

  constructor(handlers: DeviceSocketHandlers = {}) {
    this.handlers = handlers;
  }

  connect(deviceId: string, token: string): void {
    this.teardown();
    this.manuallyClosed = false;
    this.deviceId = deviceId;
    this.token = token;
    this.attempt = 0;
    this.open();
  }

  send(message: ServerMessage): boolean {
    if (this.ws?.readyState !== WebSocket.OPEN) {
      return false;
    }
    this.ws.send(JSON.stringify(message));
    return true;
  }

  close(): void {
    this.manuallyClosed = true;
    this.teardown();
    this.setState("closed");
  }

  private open(): void {
    this.setState(this.attempt === 0 ? "connecting" : "reconnecting");
    let ws: WebSocket;
    try {
      ws = new WebSocket(`${config.wsUrl}/ws/phone/${this.deviceId}`);
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;

    ws.onopen = () => {
      this.armWatchdog();
      this.startHeartbeat();
      ws.send(JSON.stringify({ type: "auth", jwt: this.token }));
    };

    ws.onmessage = (event: MessageEvent<string>) => {
      this.armWatchdog();
      let message: ServerMessage;
      try {
        message = JSON.parse(event.data) as ServerMessage;
      } catch {
        return;
      }

      if (message.type === "device.status") {
        this.attempt = 0;
        this.setState("live");
        this.handlers.onOnline?.(Boolean(message.online));
        return;
      }
      if (message.type === "pong") {
        return;
      }
      if (message.type === "error") {
        this.handlers.onError?.(String(message.message ?? "Unknown error"));
        return;
      }
      this.handlers.onMessage?.(message);
    };

    ws.onerror = () => {
      // `onclose` runs afterwards and decides whether to reconnect.
    };

    ws.onclose = (event: CloseEvent) => {
      this.clearTimers();
      this.ws = null;
      if (this.manuallyClosed) {
        this.setState("closed");
        return;
      }
      if (event.code === 1008) {
        this.setState("error");
        this.handlers.onError?.(
          "This device was not accepted. It may have been unpaired.",
        );
        return;
      }
      this.scheduleReconnect();
    };
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    this.heartbeat = setInterval(() => {
      this.send({ type: "ping", jwt: this.token });
    }, PING_INTERVAL_MS);
  }

  /** Any inbound traffic resets the silence timer; a quiet socket is dead. */
  private armWatchdog(): void {
    if (this.watchdog) {
      clearTimeout(this.watchdog);
    }
    this.watchdog = setTimeout(() => {
      this.ws?.close();
    }, SILENCE_LIMIT_MS);
  }

  private scheduleReconnect(): void {
    if (this.manuallyClosed || this.reconnectTimer) {
      return;
    }
    this.setState("reconnecting");
    const delay = Math.min(1000 * 2 ** this.attempt, MAX_RECONNECT_MS);
    this.attempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.manuallyClosed) {
        this.open();
      }
    }, delay);
  }

  private stopHeartbeat(): void {
    if (this.heartbeat) {
      clearInterval(this.heartbeat);
      this.heartbeat = null;
    }
  }

  private clearTimers(): void {
    this.stopHeartbeat();
    if (this.watchdog) {
      clearTimeout(this.watchdog);
      this.watchdog = null;
    }
  }

  private teardown(): void {
    this.clearTimers();
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.onopen = null;
      this.ws.onmessage = null;
      this.ws.onerror = null;
      this.ws.onclose = null;
      try {
        this.ws.close(1000);
      } catch {
        // Already closing/closed.
      }
      this.ws = null;
    }
  }

  private setState(state: ConnectionState): void {
    this.handlers.onState?.(state);
  }
}
