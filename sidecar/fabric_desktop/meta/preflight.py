"""Before reading a Delta source: how much of it a run will read, and whether that fits in memory.

The estimate comes from the Delta log alone (each data file's size, row count and min/max
statistics), so it costs one log read, not a scan. With a watermark, files whose largest
watermark value is not after it are left out, as the scan itself leaves them out. Memory is
estimated from the rows and the column types read: 8 bytes for a number or timestamp, 4 for a
date, 1 for a flag, and ``STRING_BYTES`` for each text value. It is an estimate, shown as "about".
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
from deltalake import DeltaTable

from .. import free_memory

STRING_BYTES = 32  # average for a text value in memory: Arrow's offsets plus typical short text
HEADROOM = 3.0  # the read plus the copies later steps make: a 5M-row first load peaked at 2.5x the estimate


@dataclass
class Estimate:
    files: int
    files_total: int
    rows: int
    bytes_on_disk: int
    memory_bytes: int
    exact_rows: bool = True  # False when some files have no row count in the log

    def text(self) -> str:
        rows = f"{self.rows:,}" if self.exact_rows else f"at least {self.rows:,}"
        return (f"about {rows} rows in {self.files} of {self.files_total} file{'s' if self.files_total != 1 else ''} "
                f"({mb(self.bytes_on_disk)} on disk, {mb(self.memory_bytes)} in memory)")

    def part(self, rows: int) -> "Estimate":
        """The same read, limited to ``rows`` of its rows (one batch of a batched load)."""
        share = rows / self.rows if self.rows else 1.0
        return Estimate(files=self.files, files_total=self.files_total, rows=rows,
                        bytes_on_disk=int(self.bytes_on_disk * share), memory_bytes=int(self.memory_bytes * share))

    def to_dict(self) -> dict[str, Any]:
        return {"files": self.files, "files_total": self.files_total, "rows": self.rows, "exact_rows": self.exact_rows,
                "bytes_on_disk": self.bytes_on_disk, "memory_bytes": self.memory_bytes}


def mb(n: int) -> str:
    return f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{max(n / 1024 ** 2, 0.1):.1f} MB"


def _width(dtype: pl.DataType) -> int:
    if dtype == pl.Boolean:
        return 1
    if dtype in (pl.String, pl.Binary) or isinstance(dtype, (pl.List, pl.Struct, pl.Categorical)):
        return STRING_BYTES
    if dtype in (pl.Int8, pl.UInt8):
        return 1
    if dtype in (pl.Int16, pl.UInt16):
        return 2
    if dtype in (pl.Int32, pl.UInt32, pl.Float32, pl.Date):
        return 4
    if isinstance(dtype, pl.Decimal) or dtype in (pl.Int128,):
        return 16
    return 8  # 64-bit numbers, timestamps, durations and anything else


def estimate(table: DeltaTable, columns: list[str], schema: dict[str, pl.DataType],
             watermark: tuple[str, Any] | None = None) -> Estimate:
    """What reading ``columns`` of ``table`` (after ``watermark``: column and value) takes."""
    actions = pl.from_arrow(pa.table(table.get_add_actions(flatten=True)))
    assert isinstance(actions, pl.DataFrame)
    total = actions.height
    if watermark and f"max.{watermark[0]}" in actions.columns:
        col = f"max.{watermark[0]}"
        # A file without statistics for the column might hold anything, so it is counted.
        actions = actions.filter(pl.col(col).is_null() | (pl.col(col) > watermark[1]))
    counts = actions["num_records"] if "num_records" in actions.columns else pl.Series([None] * actions.height)
    rows = int(counts.fill_null(0).sum())
    names = [c for c in columns if c in schema]
    fraction = len(names) / max(len(schema), 1)
    width = sum(_width(schema[c]) for c in names)
    return Estimate(files=actions.height, files_total=total, rows=rows,
                    bytes_on_disk=int(int(actions["size_bytes"].sum() or 0) * fraction),
                    memory_bytes=rows * width, exact_rows=counts.null_count() == 0)


def available_memory() -> int | None:
    """Bytes of memory free for a new allocation on this machine, or None when it can't be told."""
    return free_memory.available()


def too_big(est: Estimate, available: int | None) -> str:
    """Why the read shouldn't start (empty when it should): the rows, plus the copies the steps
    after the read make, need more memory than the machine has free."""
    if available is None or est.memory_bytes * HEADROOM <= available:
        return ""
    return (f"this run would read {est.text()}, and with the steps after the read that needs about "
            f"{mb(int(est.memory_bytes * HEADROOM))}, but this machine has {mb(available)} free. "
            f"Load it in smaller pieces (batch_by under [load], an incremental load with a watermark, or fewer columns), run it in Fabric, "
            f"or set memory_guard = false under [load] to try anyway")


def parquet_estimate(paths: list[Path]) -> Estimate | None:
    """What reading the Parquet files among ``paths`` into one frame takes, from each file's footer: its
    rows and the uncompressed size of its row groups, which is about what the decoded columns hold (less
    for dictionary-encoded text, so it errs low). None when there are no Parquet files: what a CSV or JSON
    file takes in memory can't be told from its size on disk, so those aren't estimated."""
    files = [p for p in paths if p.suffix.lower() == ".parquet"]
    if not files:
        return None
    rows = memory = disk = 0
    for path in files:
        meta = pq.read_metadata(path)
        rows += meta.num_rows
        memory += sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups))
        disk += path.stat().st_size
    return Estimate(files=len(files), files_total=len(paths), rows=rows, bytes_on_disk=disk, memory_bytes=memory)


def files_too_big(est: Estimate, available: int | None) -> str:
    """Why reading landing files shouldn't start (empty when it should): the Parquet files alone, plus the
    copies the steps after the read make, need more memory than the machine has free. Polars reads them
    whole and can't spill to disk, so past that the run would fail or page the PC partway through."""
    if available is None or est.memory_bytes * HEADROOM <= available:
        return ""
    return (f"this run would read {est.rows:,} rows from {est.files} Parquet file{'s' if est.files != 1 else ''} "
            f"({mb(est.bytes_on_disk)} on disk, {mb(est.memory_bytes)} in memory), and with the steps after the read "
            f"that needs about {mb(int(est.memory_bytes * HEADROOM))}, but this machine has {mb(available)} free. "
            "Polars reads files whole and can't spill to disk. Load fewer files at a time (new_files_only under "
            "[source]), run it in Fabric, or set memory_guard = false under [load] to try anyway")
