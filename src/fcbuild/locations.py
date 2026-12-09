"""Turn a problem's config location ("builds.enclosure.outputs[0].objects") into a line number."""

from __future__ import annotations

import re

import yaml

_INDEX = re.compile(r"\[(\d+)\]\.?")


def line_of(config_text: str, location: str) -> int | None:
    """The 1-based line of the deepest part of `location` that exists in the YAML, or None.

    Keys may contain dots (a parameter path like `Spreadsheet.Width` is one key), so each step
    takes the longest key that the rest of the location starts with.
    """
    try:
        node = yaml.compose(config_text)
    except yaml.YAMLError:
        return None
    line: int | None = None
    rest = location
    while rest and node is not None:
        if isinstance(node, yaml.MappingNode):
            matches = [
                (str(key.value), key, value) for key, value in node.value
                if rest == key.value or rest.startswith((f"{key.value}.", f"{key.value}["))
            ]
            if not matches:
                break
            name, key_node, node = max(matches, key=lambda match: len(match[0]))
            line = key_node.start_mark.line + 1
            rest = rest[len(name):].removeprefix(".")
        elif isinstance(node, yaml.SequenceNode):
            index = _INDEX.match(rest)
            if index is None or int(index.group(1)) >= len(node.value):
                break
            node = node.value[int(index.group(1))]
            line = node.start_mark.line + 1
            rest = rest[index.end():]
        else:
            break
    return line
