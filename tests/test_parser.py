import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from soong_mcp.server import parse_blocks, parse_attrs, parse_string_list

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "sample.bp")


def test_parse_blocks():
    with open(FIXTURE) as f:
        text = f.read()
    blocks = parse_blocks(text)
    types = [b["type"] for b in blocks]
    assert "package" in types
    assert "cc_defaults" in types
    assert "cc_library" in types
    assert "cc_binary" in types
    assert len(blocks) == 4


def test_parse_attrs_simple():
    with open(FIXTURE) as f:
        text = f.read()
    blocks = parse_blocks(text)
    lib = next(b for b in blocks if b["type"] == "cc_library")
    attrs = parse_attrs(lib["body"])
    assert attrs["name"] == '"libvcam"'
    assert "static_libs" in attrs
    assert "shared_libs" in attrs


def test_parse_string_list():
    assert parse_string_list('["a", "b", "c"]') == ["a", "b", "c"]
    assert parse_string_list('"single"') == ["single"]
    assert parse_string_list("") == []
    assert parse_string_list('[\n    "multi",\n    "line",\n]') == ["multi", "line"]


def test_nested_arrays_and_strings():
    body = 'name: "libvcam", srcs: ["a, with comma.cpp", "b.cpp"], flags: ["-DFOO=\\"x\\""]'
    attrs = parse_attrs(body)
    assert attrs["name"] == '"libvcam"'
    assert "comma" in attrs["srcs"]


def test_block_comments_stripped():
    text = 'cc_library { /* comment { with { braces } */ name: "x", }'
    blocks = parse_blocks(text)
    assert len(blocks) == 1
    attrs = parse_attrs(blocks[0]["body"])
    assert attrs["name"] == '"x"'


if __name__ == "__main__":
    test_parse_blocks()
    test_parse_attrs_simple()
    test_parse_string_list()
    test_nested_arrays_and_strings()
    test_block_comments_stripped()
    print("OK")
