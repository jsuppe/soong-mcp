# soong-mcp

MCP server for AOSP Android.bp (Blueprint) queries. Text-level parser — finds modules, lists deps, reverse-deps, follows `defaults:` chains. Not a full Soong semantic query.

## Limitations

- No `select()` / conditional branch resolution
- No variant awareness (host/device/vendor/arch splits)
- No defaults *inheritance* merge — shows chain, not merged attrs
- Reverse-deps miss modules that only reference target inside `select()`

For 80% of daily questions ("where is libfoo?", "what does libvcam depend on?", "who depends on libcamera_metadata?"), this is enough. Full accuracy requires running soong itself.

## Tools

| Tool | Purpose |
|---|---|
| `find_module(name)` | Locate module, return full Blueprint block |
| `list_modules(path)` | All modules under directory |
| `module_deps(name)` | srcs, static_libs, shared_libs, defaults, etc. |
| `reverse_deps(name)` | Who lists this in their *_libs |
| `resolve_defaults(name)` | Follow defaults chain |
| `list_trees` | Show configured trees |

## Setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install fastmcp
pytest tests/
```

`.mcp.json`:
```json
{
  "mcpServers": {
    "soong-aosp": {
      "command": "ssh",
      "args": [
        "melchior",
        "AOSP_TREE_A15=/mnt/micron/aosp",
        "AOSP_TREE_A13=/mnt/micron/aosp-a13",
        "AOSP_DEFAULT_TREE=a15",
        "/home/jsuppe/soong-mcp/venv/bin/python3",
        "/home/jsuppe/soong-mcp/soong_mcp/server.py"
      ]
    }
  }
}
```

## License

MIT
