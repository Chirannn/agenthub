"""WebSocket monitoring and task-specific event stream endpoints backed by LocalEventBus."""

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.local_runtime import local_event_bus
from app.core.logging import get_logger
from app.services.health_service import get_health_summary

logger = get_logger("agenthub.ws")
router = APIRouter(tags=["WebSocket"])


class ConnectionManager:
    """Tracks active WebSocket monitoring clients."""

    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_json(self, payload: dict) -> None:
        for connection in list(self.active_connections):
            try:
                await connection.send_json(payload)
            except Exception:
                self.disconnect(connection)


ws_manager = ConnectionManager()


@router.websocket("/ws/monitor")
async def monitor_websocket(websocket: WebSocket) -> None:
    """Real-time monitoring channel for agent execution and system telemetry."""
    await ws_manager.connect(websocket)
    try:
        health = await get_health_summary()
        await websocket.send_json(
            {
                "event": "connection.established",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "status": health["status"],
                    "active_clients": len(ws_manager.active_connections),
                },
            }
        )
        while True:
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await websocket.send_json(
                    {
                        "event": "pong",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )
            else:
                await websocket.send_json(
                    {
                        "event": "ack",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "received": message,
                    }
                )
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
        logger.debug("WebSocket monitor client disconnected.")


@router.websocket("/ws/tasks/{task_id}")
async def task_events_websocket(websocket: WebSocket, task_id: str) -> None:
    """Task-specific WebSocket stream subscribing to LocalEventBus channel task:<task_id>."""
    await websocket.accept()
    try:
        async with local_event_bus.subscribe(f"task:{task_id}") as queue:
            await websocket.send_json(
                {
                    "event": "task.subscribed",
                    "task_id": task_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            while True:
                recv_task = asyncio.create_task(websocket.receive_text())
                bus_task = asyncio.create_task(queue.get())
                done, pending = await asyncio.wait(
                    {recv_task, bus_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for p in pending:
                    p.cancel()
                if bus_task in done:
                    payload = bus_task.result()
                    await websocket.send_json(payload)
                if recv_task in done:
                    msg = recv_task.result().strip().lower()
                    if msg == "ping":
                        await websocket.send_json(
                            {
                                "event": "pong",
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            }
                        )
    except WebSocketDisconnect:
        logger.debug("WebSocket task subscriber disconnected for task=%s", task_id)
