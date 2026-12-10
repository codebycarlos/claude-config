"""Where the author's private voice files are: the write-in-my-voice plugin of the private marketplace.

slopcheck.py, slop_voice.py and slopmodels.py read the verbatim samples and the samples index.
They live in the private plugin, so the installed copy's folder comes from the plugin registry.
An installed copy updates only when the plugin's version changes, so bump that version after
editing a sample. Without the plugin the old ~/.claude locations are the fallback, and the
WRITING_VOICE_DIR environment variable overrides both (a folder holding writing-samples/,
WRITING-SAMPLES.md and WRITING-AS-ME.md).
"""

import json
import os

PLUGIN = "write-in-my-voice@claude-config-private"


def _config():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def voice_dir():
    override = os.environ.get("WRITING_VOICE_DIR")
    if override:
        return override
    try:
        with open(os.path.join(_config(), "plugins", "installed_plugins.json"), encoding="utf-8") as handle:
            installed = json.load(handle)["plugins"][PLUGIN][0]["installPath"]
        if os.path.isdir(os.path.join(installed, "writing-samples")):
            return installed
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        pass
    return _config()


def samples_dir():
    return os.path.join(voice_dir(), "writing-samples")


def samples_index():
    return os.path.join(voice_dir(), "WRITING-SAMPLES.md")


def voice_guide():
    return os.path.join(voice_dir(), "WRITING-AS-ME.md")
