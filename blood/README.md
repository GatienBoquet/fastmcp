# FastMCP for Blood

Build MCP servers in [Blood](https://github.com/anomalyco/blood). Declare a service, and FastMCP writes the schemas, the validation and the protocol. This is an unofficial port of the server side of [FastMCP](https://github.com/PrefectHQ/fastmcp), and it passes FastMCP's own conformance suite for the features it has.

```blood
namespace demo

@derive(fastmcp.Server)
pub service Demo {
    /// Add two numbers
    @fastmcp.tool
    fn add(a: i64, b: i64) -> i64

    /// A user profile
    @fastmcp.resource(uri: "users://{user_id}/profile")
    fn profile(user_id: str) -> str

    /// Ask for a code review
    @fastmcp.prompt
    fn review(code: str) -> str
}

pub layer Demo.Live: Demo {
    fn add(a: i64, b: i64) -> i64 { a.wrapping_add(b) }
    fn profile(user_id: str) -> str { "Profile of $user_id" }
    fn review(code: str) -> str { "Please review this code:\n$code" }
}

pub fn main() -> u8 {
    provide { std.sys.Host, Demo.Live, Demo.Mcp } {
        fastmcp.run(fastmcp.Config { name: "Demo", version: "1.0.0" })
    }
}
```

The program speaks stdio by default. `demo http 8000` serves Streamable HTTP at `http://127.0.0.1:8000/mcp`.

## Build

You need Blood 0.0.25 and Clang 16 or later.

```sh
./build.sh          # builds bin/demo and bin/conformance-agent
blood test
```

## Speed

The same demo server in Blood and in Python FastMCP 4.2.11, each on one core of an Intel Xeon at 2.1 GHz. Medians of three alternating rounds. Python runs stateless, with JSON replies, uvloop and httptools, and logging off.

| | Blood | Python | Ratio |
|---|---:|---:|---:|
| Tool calls per second, 32 connections | 159,902 | 1,203 | 133x |
| Tool calls per second, 1 connection | 26,945 | 978 | 28x |
| `tools/list` per second, 32 connections | 170,862 | 1,654 | 103x |
| Tool calls per second over stdio | 35,869 | 950 | 38x |
| Median latency, 1 connection | 0.034 ms | 1.0 ms | 29x |
| Start to first answer | 6.5 ms | 851 ms | 130x |
| Memory under load | 3.1 MB | 105 MB | 34x |
| One call from FastMCP's Python client | 1.16 ms | 2.62 ms | 2.3x |

**What this doesn't say.** These tools do almost nothing, so the numbers measure the framework. A tool that waits 200 ms on an API takes 200 ms in both. The last row shows the same thing from the other side: with a Python client, most of the time left is the client's.

Raw numbers are in `bench/results.json`. To run it yourself: `python bench/run.py --blood bin/demo --python python`.

## Attributes

| Attribute | On | Meaning |
|---|---|---|
| `@fastmcp.tool(name:, title:, read_only:, destructive:, idempotent:, open_world:)` | op | A tool |
| `@fastmcp.resource(uri:, name:, title:, mime_type:)` | op | A resource, or a template when the URI has `{variables}`. `{path*}` also matches slashes |
| `@fastmcp.prompt(name:, title:)` | op | A prompt, returning `str` or `Vec<fastmcp.Message>` |
| `@fastmcp.describe(query: "Text to look for.")` | parameters | Descriptions |
| `@fastmcp.defaults(ratio: "0.5")` | parameters | Defaults, written as JSON |
| `@fastmcp.range(limit: "1..=100")` | integers | Limits, in the schema and enforced |
| `@fastmcp.choices(language: "python,typescript")` | prompt arguments | Completion |

`Option<T>` parameters are optional. A struct needs `@derive(std.Json, std.JsonSchema)`. An op fails with `fastmcp.ToolError`, which the model sees as a message. Return `fastmcp.ToolResult` for images, links or several blocks.

## Not here yet

- **One request at a time.** Tools run on the server's only thread, so a tool that waits blocks every other caller. Python's async tools don't. Use this for quick tools until that changes.
- **A trap stops the server.** An overflow or an out-of-bounds index exits the process, where Python would answer with an error. Use `checked_add`, `get_view` and `ToolError` on data from callers.
- **Missing features:** the client, authentication, progress and logs, elicitation, mounting, proxies, middleware, tasks, events, apps, skills and SSE.
- **Local only.** It listens on 127.0.0.1, with no authentication and no TLS. Blood itself is pre-alpha.

## License

Apache 2.0, like FastMCP.
