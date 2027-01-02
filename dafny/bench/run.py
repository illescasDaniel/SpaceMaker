"""Measures the Python and the Dafny server side by side and prints a Markdown table. See README.md."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

import wire
from rig import KINDS, MIB, NAMES, Api, Bench, BenchServer, Inputs, Metric
from scenarios import SCENARIOS


NOISY = 0.3  # (max - min) / median above this marks a figure with ~


def _ceiling(bench: Bench) -> list[tuple[str, str]]:
	"""What this client reaches against a server that does nothing."""
	source = bench.inputs.big()
	size = source.stat().st_size
	trivial = wire.TrivialServer(source)
	try:
		conn = wire.Conn("127.0.0.1", trivial.port)
		rate = wire.load("127.0.0.1", trivial.port, "/small", 8, 0.5)
		blob = os.urandom(50 * 1024)
		begun = time.perf_counter()
		wire.at_once(
			500, 4, "127.0.0.1", trivial.port, lambda c, _: c.request("POST", "/", *wire.multipart([("a.jpg", blob)]))
		)
		files = 500 / (time.perf_counter() - begun)
		begun = time.perf_counter()
		conn.request("POST", "/", *wire.multipart([("a.mp4", wire.FileSlice(source, size))]))
		up = size / 1e6 / (time.perf_counter() - begun)
		begun = time.perf_counter()
		conn.request("GET", "/big", keep=False)
		down = size / 1e6 / (time.perf_counter() - begun)
		begun = time.perf_counter()
		wire.at_once(8, 8, "127.0.0.1", trivial.port, lambda c, _: c.request("GET", "/big", keep=False))
		eight = 8 * size / 1e6 / (time.perf_counter() - begun)
		conn.close()
	finally:
		trivial.stop()
	return [
		("GET of 2 KB, 8 connections", f"{rate:,.0f} req/s"),
		("upload of 50 KB files, 4 connections", f"{files:,.0f} files/s"),
		("upload, one big body", f"{up:,.0f} MB/s"),
		("download, one big body", f"{down:,.0f} MB/s"),
		("download, 8 at once", f"{eight:,.0f} MB/s"),
	]


def _number(value: float) -> str:
	if value >= 100:
		return f"{value:,.0f}"
	if value >= 10:
		return f"{value:.1f}"
	return f"{value:.2f}"


def _noisy(values: list[float]) -> bool:
	median = statistics.median(values)
	return len(values) > 1 and median > 0 and (max(values) - min(values)) / median > NOISY


def _compare(metric: Metric) -> str:
	if not all(metric.samples.get(kind) for kind in KINDS):
		return ""
	python, dafny = (statistics.median(metric.samples[kind]) for kind in KINDS)
	if python <= 0 or dafny <= 0:
		return ""
	gain = dafny / python if metric.higher_is_better else python / dafny
	if 0.95 <= gain <= 1.05:
		return "same"
	return f"{_number(gain)}x better" if gain > 1 else f"{_number(1 / gain)}x worse"


def _table(bench: Bench) -> str:
	lines = ["| Measured | Python | Dafny | Dafny vs Python |", "|---|---:|---:|---:|"]
	for metric in bench.metrics.values():
		cells = []
		for kind in KINDS:
			values = metric.samples.get(kind)
			if values:
				cells.append(("~" if _noisy(values) else "") + _number(statistics.median(values)))
			else:
				cells.append("-")
		label = metric.label + (f" ({metric.unit})" if metric.unit else "")
		lines.append(f"| {label} | {cells[0]} | {cells[1]} | {_compare(metric)} |")
	return "\n".join(lines)


def _log_problems(server: BenchServer) -> list[str]:
	text = server.log.read_text(encoding="utf-8", errors="replace") if server.log.exists() else ""
	marks = ("Traceback", "ERROR", "Unhandled", "Exception", "error:")
	return [line[:300] for line in text.splitlines() if any(mark in line for mark in marks)]


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--server", choices=[*KINDS, "both"], default="both")
	parser.add_argument("--only", metavar="NAME", help=f"scenarios with NAME in their name: {', '.join(SCENARIOS)}")
	parser.add_argument("--json", metavar="FILE", type=Path, help="write every sample here")
	parser.add_argument("--quick", action="store_true", help="smaller files and fewer runs")
	parser.add_argument("--big", metavar="MIB", type=int, help="size of the big file (512, or 128 with --quick)")
	options = parser.parse_args()
	chosen = [name for name in SCENARIOS if options.only is None or options.only in name]
	if not chosen:
		parser.error(f"no scenario has {options.only!r} in its name")
	kinds = KINDS if options.server == "both" else (options.server,)
	big = (options.big or (128 if options.quick else 512)) * MIB

	work = Path(tempfile.mkdtemp(prefix="spacemaker-bench-"))
	servers: dict[str, BenchServer] = {}
	begun = time.monotonic()
	load_before = os.getloadavg()
	try:
		if shutil.disk_usage(work).free < 8 * big:
			print(f"needs {8 * big >> 30} GiB of free disk in {work}", file=sys.stderr)
			return 2
		for kind in kinds:
			servers[kind] = BenchServer(kind, work / f"server-{kind}")
			servers[kind].start()
		apis = {kind: Api(server) for kind, server in servers.items()}
		inputs = Inputs(work / "inputs", big)
		bench = Bench(kinds, options.quick, work, inputs, apis)
		ceiling = _ceiling(bench)
		for name in chosen:
			before = time.monotonic()
			bench.group = name
			os.sync()
			SCENARIOS[name](bench)
			load = os.getloadavg()[0]
			print(f"{name}: {time.monotonic() - before:.0f} s, load {load:.1f}", file=sys.stderr, flush=True)
		bench.group = "memory"
		bench.warming = False
		for kind in kinds:
			bench.settle(kind)
			bench.add("Memory after the whole run, RSS", "MB", kind, servers[kind].rss() * 1.048576)
			bench.add("Memory after the whole run, highest peak RSS", "MB", kind, bench.peaks[kind] * 1.048576)
		problems = {kind: _log_problems(server) for kind, server in servers.items()}
		for kind, server in servers.items():
			if server.process is None or server.process.poll() is not None:
				bench.failures.append(f"{NAMES[kind]}: the server was no longer running at the end")

		meta = {
			"date": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
			"quick": options.quick,
			"big_file_bytes": big,
			"cores": os.cpu_count(),
			"load_before": load_before,
			"load_after": os.getloadavg(),
			"seconds": round(time.monotonic() - begun),
			"scenarios": chosen,
		}
		print(_table(bench))
		print(
			f"\nBig file: {big // MIB} MiB. MB is 10^6 bytes. Medians; ~ marks a figure whose runs differ by more than "
			f"{NOISY:.0%} of the median. {'Quick mode. ' if options.quick else ''}"
			f"Load average {load_before[0]:.1f} before, {meta['load_after'][0]:.1f} after, {meta['cores']} cores; "
			f"{meta['seconds']} s."
		)
		print(
			"\nThis client against a server that does nothing: "
			+ "; ".join(f"{what} {value}" for what, value in ceiling)
			+ "."
		)
		print(
			"\nFailures: " + ("none" if not bench.failures else "".join(f"\n- {failure}" for failure in bench.failures))
		)
		for kind, lines in problems.items():
			if lines:
				print(
					f"\n{NAMES[kind]} server log: {len(lines)} lines with errors, first ones:\n" + "\n".join(lines[:8])
				)
		if options.json:
			options.json.write_text(
				json.dumps(
					{
						"meta": meta,
						"metrics": [asdict(metric) for metric in bench.metrics.values()],
						"client_ceiling": dict(ceiling),
						"failures": bench.failures,
						"server_log_problems": problems,
					},
					indent="\t",
				),
				encoding="utf-8",
			)
		return 1 if bench.failures else 0
	finally:
		for server in servers.values():
			server.stop()
		shutil.rmtree(work, ignore_errors=True)
		os.sync()


if __name__ == "__main__":
	sys.exit(main())
