"""Actual SDK2 wire clients for historical SDK1 test assertions."""
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client as native_streamable_http_client


@asynccontextmanager
async def create_connected_server_and_client_session(server):
    async with Client(server, mode="legacy") as client:
        yield client.session


@asynccontextmanager
async def streamable_http_client(url, *, http_client):
    sessions = []
    async def capture(response):
        sessions.append(response.headers.get("mcp-session-id"))
    def session_id():
        assert sessions, "No HTTP response observed"
        return next((value for value in sessions if value is not None), None)
    async with httpx2.AsyncClient(headers=dict(http_client.headers), trust_env=False,
                                 event_hooks={"response": [capture]}) as actual:
        async with native_streamable_http_client(url, http_client=actual) as (read, write):
            yield read, write, session_id
