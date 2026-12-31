import asyncio
import json
from typing import AsyncGenerator, Optional

_subscribers = {}  # queue -> vendor_id or None (admin/all)
_loop = None


def set_loop(loop):
    global _loop
    _loop = loop


async def event_stream(vendor_id: Optional[str] = None) -> AsyncGenerator[str, None]:
    queue = asyncio.Queue()
    _subscribers[queue] = vendor_id
    try:
        yield "event: connected\ndata: {}\n\n"
        while True:
            event = await queue.get()
            ev_vendor = event.get("vendor_id")
            # vendor subscribers receive only their vendor's events; admin receives all
            if vendor_id is not None and ev_vendor != vendor_id:
                continue
            yield f"data: {json.dumps(event)}\n\n"
    finally:
        _subscribers.pop(queue, None)


async def broadcast(event: dict):
    target = event.get("vendor_id")
    for queue, sub_vendor in list(_subscribers.items()):
        # admin subscribers (None) receive all; vendor subscribers only their own vendor
        if sub_vendor is not None and target != sub_vendor:
            continue
        await queue.put(event)