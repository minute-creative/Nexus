import asyncio
import threading
from typing import Optional, Dict, List, Any


class MCPServer:
    def __init__(self, config: dict):
        self.name = config.get("name", "unnamed")
        self.config = config
        self._session = None
        self._tools: List[dict] = []
        self.connected = False

    async def connect(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.client.sse import sse_client

        transport = self.config.get("transport", "stdio")
        if transport == "stdio":
            params = StdioServerParameters(
                command=self.config["command"],
                args=self.config.get("args", []),
                env=self.config.get("env"),
            )
            read, write = await stdio_client(params).__aenter__()
        elif transport == "sse":
            url = self.config["url"]
            headers = self.config.get("headers", {})
            read, write = await sse_client(url, headers=headers).__aenter__()
        else:
            raise ValueError(f"Unknown transport: {transport}")

        self._session = ClientSession(read, write)
        await self._session.__aenter__()
        await self._session.initialize()
        result = await self._session.list_tools()
        self._tools = [
            {
                "name": t.name,
                "description": t.description or "",
                "input_schema": t.inputSchema if hasattr(t, "inputSchema") else {},
            }
            for t in result.tools
        ]
        self.connected = True

    async def disconnect(self):
        if self._session:
            try:
                await self._session.__aexit__(None, None, None)
            except Exception:
                pass
        self._session = None
        self.connected = False

    async def call_tool(self, tool_name: str, arguments: dict) -> Any:
        if not self._session:
            raise RuntimeError("Not connected")
        result = await self._session.call_tool(tool_name, arguments)
        if hasattr(result, "content"):
            parts = []
            for c in result.content:
                if hasattr(c, "text"):
                    parts.append(c.text)
                else:
                    parts.append(str(c))
            return "\n".join(parts)
        return str(result)

    def tools(self) -> List[dict]:
        return self._tools


class MCPManager:
    def __init__(self):
        self._servers: Dict[str, MCPServer] = {}
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run(self, coro):
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout=30)

    def connect_server(self, config: dict) -> bool:
        name = config.get("name", "unnamed")
        server = MCPServer(config)
        try:
            self._run(server.connect())
            self._servers[name] = server
            return True
        except Exception as e:
            print(f"MCP connect error ({name}): {e}")
            return False

    def disconnect_server(self, name: str):
        if name in self._servers:
            try:
                self._run(self._servers[name].disconnect())
            except Exception:
                pass
            del self._servers[name]

    def disconnect_all(self):
        for name in list(self._servers.keys()):
            self.disconnect_server(name)

    def get_all_tools(self) -> List[dict]:
        tools = []
        for server in self._servers.values():
            if server.connected:
                for t in server.tools():
                    tools.append({"server": server.name, **t})
        return tools

    def call_tool(self, server_name: str, tool_name: str, arguments: dict) -> Any:
        if server_name not in self._servers:
            raise RuntimeError(f"Server '{server_name}' not connected")
        return self._run(self._servers[server_name].call_tool(tool_name, arguments))

    def server_status(self) -> Dict[str, bool]:
        return {name: s.connected for name, s in self._servers.items()}
