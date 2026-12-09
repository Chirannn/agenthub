"""Custom asyncio loop factory ensuring psycopg3 async compatibility on Windows."""

import asyncio


def selector_loop_factory() -> asyncio.AbstractEventLoop:
    """Create a SelectorEventLoop instance required by psycopg3 async on Windows."""
    return asyncio.SelectorEventLoop()
