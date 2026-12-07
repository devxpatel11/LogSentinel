"""Split a raw log line into its message and its session keys, exactly as offline (I2).

Offline (Weeks 4-7) the parser only ever saw the MESSAGE part of a line: ``hdfs_split`` and
``bgl_split`` drop the date, time, thread, level and component header. The worker stores the full
raw line, so before parsing or scoring it must strip the same header. Otherwise the header tokens
change the templates (Drain then merges unrelated events into ``<NUM> <NUM> <NUM> INFO <*> ...``)
and the served models would see inputs they were never trained on (offline/online skew).

The offline functions themselves are reused, so the two paths cannot drift apart. BGL is only
recognised with a strict header check (``bgl_split`` alone accepts any line whose second word is a
number). Anything else is kept whole (``generic``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ml.sessions import BLOCK_ID, bgl_split, hdfs_split

_BGL_HEAD = re.compile(r"^\S+ \d{9,10} \d{4}\.\d{2}\.\d{2} ")


@dataclass(frozen=True)
class Message:
    fmt: str  # "hdfs", "bgl" or "generic"
    content: str  # the text the parser and the models see
    session_keys: tuple[str, ...]  # HDFS block IDs (a line can name several); empty otherwise


def _blocks(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(BLOCK_ID.findall(text)))


def split_line(line: str) -> Message:
    line = line.rstrip("\r\n")
    hdfs = hdfs_split(line)
    if hdfs is not None:
        return Message("hdfs", hdfs[1], _blocks(hdfs[1]))
    if _BGL_HEAD.match(line):
        bgl = bgl_split(line)
        if bgl is not None:
            return Message("bgl", bgl[2], ())
    return Message("generic", line, _blocks(line))
