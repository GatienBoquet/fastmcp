"""The demo server of examples/demo, in Python FastMCP, set up for speed."""

import asyncio
import sys

import uvloop

from fastmcp import FastMCP
mcp = FastMCP("Demo", version="1.0.0")

@mcp.tool
def add(a: int, b: int) -> int:
    """Add two numbers"""
    return a + b

@mcp.tool
def greet(name: str) -> str:
    """Greet someone"""
    return f"Hello, {name}!"

@mcp.resource("config://version")
def version() -> str:
    """Server version"""
    return "1.0.0"

@mcp.resource("users://{user_id}/profile")
def profile(user_id: str) -> str:
    """A user profile"""
    return f"Profile of {user_id}"

@mcp.prompt
def review(code: str) -> str:
    """Ask for a code review"""
    return f"Please review this code:\n{code}"

if __name__ == "__main__":
    # FastMCP starts its own loop, so uvicorn never gets to pick uvloop by itself.
    asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
    if sys.argv[1] == "http":
        mcp.run(
            transport="http",
            host="127.0.0.1",
            port=int(sys.argv[2]),
            stateless_http=True,
            json_response=True,
            show_banner=False,
            log_level="ERROR",
        )
    else:
        mcp.run(show_banner=False, log_level="ERROR")
