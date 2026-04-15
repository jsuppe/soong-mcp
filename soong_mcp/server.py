#!/usr/bin/env python3
"""
Soong MCP Server — Android.bp (Blueprint) module queries for AOSP.

Text-level parser: extracts top-level module blocks, parses key=value attrs
including string lists. Skips select()/expressions inside values (returns
raw text). Good for ~80% of "find module / list deps / who depends on X"
questions; not a substitute for a full Soong semantic query.

Config:
    AOSP_TREE_<NAME>     Source root per tree (e.g. AOSP_TREE_A15=/mnt/micron/aosp)
    AOSP_DEFAULT_TREE    Default tree name
"""

from __future__ import annotations
import os
import re
from functools import lru_cache

try:
    from fastmcp import FastMCP
    mcp = FastMCP("soong-mcp")
except ImportError:
    class _Stub:
        def tool(self):
            return lambda f: f
        def run(self, **kw):
            raise RuntimeError("fastmcp not installed")
    mcp = _Stub()

TREES = {}
for k, v in os.environ.items():
    if k.startswith("AOSP_TREE_"):
        TREES[k[len("AOSP_TREE_"):].lower()] = v
DEFAULT_TREE = os.environ.get("AOSP_DEFAULT_TREE", next(iter(TREES), ""))


# --- Blueprint block parser ---

# Strip // line comments and /* block */ comments
def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


# Match top-level module: TYPE { ... } at column 0
MODULE_HEAD_RE = re.compile(r"^(\w+)\s*\{", re.MULTILINE)


def parse_blocks(text: str) -> list:
    """Return list of {type, body, start, end} for each top-level module."""
    text = _strip_comments(text)
    blocks = []
    for m in MODULE_HEAD_RE.finditer(text):
        mtype = m.group(1)
        # Skip non-module top-level constructs (e.g. variable assignments)
        if mtype in {"package", "license", "license_kind", "soong_namespace",
                     "android_app_certificate"}:
            # Still useful to capture; keep them
            pass
        i = m.end() - 1  # position of '{'
        depth = 0
        in_string = False
        escape = False
        start = m.start()
        while i < len(text):
            c = text[i]
            if escape:
                escape = False
            elif c == "\\":
                escape = True
            elif c == '"' and not escape:
                in_string = not in_string
            elif not in_string:
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        body = text[m.end():i]
                        blocks.append({
                            "type": mtype,
                            "body": body,
                            "start": start,
                            "end": i + 1,
                        })
                        break
            i += 1
    return blocks


# Parse "key: value," entries from block body (top-level only)
KEY_RE = re.compile(r"(\w+)\s*:\s*", re.MULTILINE)


def parse_attrs(body: str) -> dict:
    """Extract top-level key->raw-value-string. Lists kept as raw text [..]."""
    body = _strip_comments(body)
    attrs = {}
    i = 0
    while i < len(body):
        m = KEY_RE.match(body, i)
        if not m:
            i += 1
            continue
        key = m.group(1)
        j = m.end()
        # Determine value extent: until matching close at depth 0 + comma/end
        depth = 0
        in_string = False
        escape = False
        start = j
        while j < len(body):
            c = body[j]
            if escape:
                escape = False
            elif c == "\\":
                escape = True
            elif c == '"' and not escape:
                in_string = not in_string
            elif not in_string:
                if c in "[{(":
                    depth += 1
                elif c in "]})":
                    depth -= 1
                elif c == "," and depth == 0:
                    break
                elif c == "\n" and depth == 0 and body[start:j].strip():
                    # Allow trailing entries without comma at end
                    pass
            j += 1
        value = body[start:j].strip()
        if value and key not in attrs:
            attrs[key] = value
        i = j + 1
    return attrs


def parse_string_list(raw: str) -> list:
    """Parse '["a", "b", "c"]' into ['a','b','c']. Skip non-literal entries."""
    if not raw:
        return []
    if raw.startswith('"') and raw.endswith('"'):
        return [raw[1:-1]]
    if not (raw.startswith("[") and raw.endswith("]")):
        return []
    inner = raw[1:-1]
    items = []
    for m in re.finditer(r'"([^"\\]*(?:\\.[^"\\]*)*)"', inner):
        items.append(m.group(1))
    return items


# --- Tree walking + cache ---

@lru_cache(maxsize=8)
def _all_bp_files(tree: str) -> tuple:
    if tree not in TREES:
        return tuple()
    root = TREES[tree]
    files = []
    skip = {".git", ".repo", "out", "prebuilts", ".cache"}
    for dp, dirs, fns in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip]
        for fn in fns:
            if fn == "Android.bp":
                files.append(os.path.join(dp, fn))
    return tuple(files)


def _read(path: str) -> str:
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _module_name(block: dict) -> str:
    attrs = parse_attrs(block["body"])
    raw = attrs.get("name", "")
    if raw.startswith('"') and raw.endswith('"'):
        return raw[1:-1]
    return ""


# --- Tools ---

@mcp.tool()
def find_module(name: str, tree: str = DEFAULT_TREE) -> str:
    """Find a module by exact name. Returns file path + full Blueprint block.

    Args:
        name: Module name (e.g. "libcamera_metadata").
        tree: Source tree.
    """
    if tree not in TREES:
        return f"Error: tree '{tree}' not configured"
    needle = f'"{name}"'
    matches = []
    for path in _all_bp_files(tree):
        text = _read(path)
        if needle not in text:
            continue
        for blk in parse_blocks(text):
            if _module_name(blk) == name:
                rel = os.path.relpath(path, TREES[tree])
                # Line number of block start
                line = text.count("\n", 0, blk["start"]) + 1
                matches.append(f"=== {rel}:{line} ({blk['type']}) ===\n"
                               f"{blk['type']} {{{blk['body']}}}")
        if matches:
            break
    if not matches:
        return f"No module named '{name}' found."
    return "\n\n".join(matches)


@mcp.tool()
def list_modules(path: str, tree: str = DEFAULT_TREE) -> str:
    """List modules defined under a directory path.

    Args:
        path: Directory relative to tree root (e.g. "hardware/interfaces/camera").
        tree: Source tree.
    """
    if tree not in TREES:
        return f"Error: tree '{tree}' not configured"
    root = os.path.join(TREES[tree], path.strip("/"))
    if not os.path.isdir(root):
        return f"Error: not a directory: {path}"
    out = []
    for dp, dirs, fns in os.walk(root):
        dirs[:] = [d for d in dirs if d not in {".git", "out"}]
        for fn in fns:
            if fn != "Android.bp":
                continue
            fp = os.path.join(dp, fn)
            text = _read(fp)
            rel = os.path.relpath(fp, TREES[tree])
            for blk in parse_blocks(text):
                name = _module_name(blk)
                if name:
                    out.append(f"{blk['type']:30s} {name:50s} {rel}")
    if not out:
        return "No modules found."
    return "\n".join(sorted(out))


@mcp.tool()
def module_deps(name: str, tree: str = DEFAULT_TREE) -> str:
    """Show direct deps of a module: srcs, static_libs, shared_libs, defaults, etc.

    Args:
        name: Module name.
        tree: Source tree.
    """
    if tree not in TREES:
        return f"Error: tree '{tree}' not configured"
    needle = f'"{name}"'
    for path in _all_bp_files(tree):
        text = _read(path)
        if needle not in text:
            continue
        for blk in parse_blocks(text):
            if _module_name(blk) != name:
                continue
            attrs = parse_attrs(blk["body"])
            rel = os.path.relpath(path, TREES[tree])
            out = [f"=== {name} ({blk['type']}) at {rel} ===\n"]
            for key in ("defaults", "srcs", "static_libs", "shared_libs",
                        "header_libs", "whole_static_libs", "include_dirs",
                        "local_include_dirs", "cflags", "required",
                        "init_rc", "vintf_fragments"):
                if key not in attrs:
                    continue
                items = parse_string_list(attrs[key])
                if items:
                    out.append(f"{key}: ({len(items)})")
                    out.extend(f"  - {it}" for it in items)
                else:
                    out.append(f"{key}: {attrs[key][:200]}")
            return "\n".join(out)
    return f"Module '{name}' not found."


@mcp.tool()
def reverse_deps(name: str, tree: str = DEFAULT_TREE, max_results: int = 50) -> str:
    """Find modules that list `name` in their *_libs/defaults arrays.
    Text-level match; misses select()/conditional branches.

    Args:
        name: Target module name.
        tree: Source tree.
        max_results: Max hits to return (default 50).
    """
    if tree not in TREES:
        return f"Error: tree '{tree}' not configured"
    needle = f'"{name}"'
    hits = []
    for path in _all_bp_files(tree):
        text = _read(path)
        if needle not in text:
            continue
        for blk in parse_blocks(text):
            attrs = parse_attrs(blk["body"])
            for key in ("static_libs", "shared_libs", "header_libs",
                        "whole_static_libs", "defaults", "required"):
                if key in attrs and name in parse_string_list(attrs[key]):
                    consumer = _module_name(blk) or "(unnamed)"
                    rel = os.path.relpath(path, TREES[tree])
                    hits.append(f"{consumer:50s} via {key:18s} {rel}")
        if len(hits) >= max_results:
            break
    if not hits:
        return f"No modules depend on '{name}' (text-level match)."
    truncated = ""
    if len(hits) > max_results:
        truncated = f"\n[... {len(hits) - max_results} more]"
        hits = hits[:max_results]
    return "\n".join(hits) + truncated


@mcp.tool()
def resolve_defaults(name: str, tree: str = DEFAULT_TREE) -> str:
    """Follow `defaults:` chain for a module, showing inherited cc_defaults blocks.

    Args:
        name: Module name.
        tree: Source tree.
    """
    if tree not in TREES:
        return f"Error: tree '{tree}' not configured"
    chain = []
    seen = set()
    current = name
    while current and current not in seen:
        seen.add(current)
        # Look up current
        found = False
        needle = f'"{current}"'
        for path in _all_bp_files(tree):
            text = _read(path)
            if needle not in text:
                continue
            for blk in parse_blocks(text):
                if _module_name(blk) != current:
                    continue
                attrs = parse_attrs(blk["body"])
                rel = os.path.relpath(path, TREES[tree])
                chain.append(f"{current} ({blk['type']}) @ {rel}")
                defaults = parse_string_list(attrs.get("defaults", ""))
                if defaults:
                    chain.append(f"  -> defaults: {defaults}")
                    current = defaults[0]  # follow first
                else:
                    current = None
                found = True
                break
            if found:
                break
        if not found:
            chain.append(f"{current} NOT FOUND")
            break
    return "\n".join(chain)


@mcp.tool()
def list_trees() -> str:
    """List configured AOSP trees."""
    if not TREES:
        return "No trees. Set AOSP_TREE_<NAME> env vars."
    return "\n".join(f"{k}: {v}" for k, v in TREES.items())


if __name__ == "__main__":
    mcp.run(transport="stdio")
