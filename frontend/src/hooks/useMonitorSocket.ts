import { useCallback, useEffect, useRef, useState } from "react";
import type { WebSocketMonitorEvent } from "@/types/system";
import { env } from "@/utils/env";

export type SocketState = "connecting" | "connected" | "disconnected" | "error";

export function useMonitorSocket(enabled = true) {
  const [state, setState] = useState<SocketState>("disconnected");
  const [events, setEvents] = useState<WebSocketMonitorEvent[]>([]);
  const socketRef = useRef<WebSocket | null>(null);

  const connect = useCallback(() => {
    if (!enabled || typeof WebSocket === "undefined") return;
    if (socketRef.current?.readyState === WebSocket.OPEN) return;

    setState("connecting");
    try {
      const ws = new WebSocket(`${env.wsBaseUrl}/ws/monitor`);
      socketRef.current = ws;

      ws.onopen = () => {
        setState("connected");
      };

      ws.onmessage = (evt) => {
        try {
          const parsed = JSON.parse(evt.data as string) as WebSocketMonitorEvent;
          setEvents((prev) => [parsed, ...prev].slice(0, 20));
        } catch {
          // Ignore non-JSON frames
        }
      };

      ws.onerror = () => {
        setState("error");
      };

      ws.onclose = () => {
        setState("disconnected");
        socketRef.current = null;
      };
    } catch {
      setState("error");
    }
  }, [enabled]);

  const sendPing = useCallback(() => {
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send("ping");
    }
  }, []);

  useEffect(() => {
    connect();
    return () => {
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [connect]);

  return { state, events, sendPing, reconnect: connect };
}
