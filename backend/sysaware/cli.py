import argparse
import json
import sqlite3
import sys
import select
import time
import requests
import platform
import threading
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

# Ensure the backend directory is in sys.path and package context is set for direct execution
if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "sysaware"
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

# --- Load .env if present ---
import os
_project_root = Path(__file__).resolve().parent.parent.parent
_env_path = _project_root / ".env"
if _env_path.exists():
    with open(_env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                if line.startswith("export "):
                    line = line[7:].strip()
                if "=" in line:
                    key, val = line.split("=", 1)
                    val = val.strip()
                    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                        val = val[1:-1]
                    os.environ.setdefault(key.strip(), val)

from .core.contracts import GOALS, SystemProfile
from .core.estimator import estimate_performance
from .infrastructure.logging_utils import get_logger
from .core.model_analyzer import analyze_model
from .core.optimizer import optimize_model
from .core.prompt_optimizer import optimize_prompt
from .core.strategy_engine import get_strategy
from .infrastructure.system_profiler import get_system_profile
from .core.autotuner import autotune
from .core.validation import ValidationError, set_global_seed, validate_goal
from .core.utils import calculate_model_hash
from .infrastructure.memoization import get_cached_strategy, save_strategy_to_cache
from .infrastructure.fleet_outbox import flush_reports, queue_report
from .core.autodiscovery import discover_server
from .core.tui import SysAwareTUI, render_final_table, Live, box
from .core.exporter import export_deployment_artifacts
from .core.simulator import simulate_performance, VIRTUAL_HARDWARE


logger = get_logger("sysaware.cli")

def _get_headers() -> dict[str, str]:
	"""Helper to build API headers including X-API-Key and X-Machine-ID."""
	import os
	import platform
	headers = {
		"X-Machine-ID": f"{platform.node()}_{platform.system()}"
	}
	api_key = os.getenv("SYSAWARE_API_KEY")
	if api_key:
		headers["X-API-Key"] = api_key
	return headers

def check_approval(server_url: str, machine_id: str):
	"""Deprecated: auto-approval is now handled by /api/fleet/join/request.

    Retained as a no-op so any external caller doesn't break; the pipeline no
    longer waits for admin approval — nodes join the fleet immediately.
    """
	return True

def send_heartbeat(server_url: str, machine_id: str, profile: SystemProfile, status: str | None) -> bool:
	try:
		response = requests.post(
			f"{server_url.rstrip('/')}/api/telemetry/heartbeat",
			json={"machine_id": machine_id, "hardware_profile": profile, "status": status},
			headers=_get_headers(), timeout=5, allow_redirects=False,
		)
		if response.status_code == 200:
			return True
		logger.warning("Fleet heartbeat failed with HTTP %s", response.status_code)
	except requests.RequestException as exc:
		logger.warning("Fleet heartbeat failed: %s", exc)
	return False


def join_fleet(server_url: str, machine_id: str) -> Literal["approved", "unavailable", "rejected"]:
	try:
		response = requests.post(
			f"{server_url.rstrip('/')}/api/fleet/join/request",
			json={"machine_id": machine_id}, headers=_get_headers(), timeout=5, allow_redirects=False,
		)
		if response.status_code == 401:
			logger.error("API key mismatch with Fleet hub at %s (401). Set SYSAWARE_API_KEY to match the hub.", server_url)
			return "rejected"
		if response.status_code != 200:
			logger.warning("Fleet join at %s returned HTTP %s", server_url, response.status_code)
			return "unavailable" if response.status_code >= 500 or response.status_code == 429 else "rejected"
		join = response.json()
		if isinstance(join, dict) and join.get("status") == "approved":
			logger.info("Joined Fleet at %s", server_url)
			return "approved"
		logger.warning("Fleet hub at %s did not approve the join.", server_url)
		return "rejected"
	except ValueError:
		logger.warning("Fleet hub at %s did not return a valid join response.", server_url)
		return "rejected"
	except requests.RequestException as exc:
		logger.warning("Could not reach Fleet hub at %s: %s", server_url, exc)
		return "unavailable"


def start_heartbeat(server_url: str, machine_id: str, profile: SystemProfile) -> Callable[[], None]:
	"""Send run-scoped heartbeats and return the callback that marks the run finished."""
	stop = threading.Event()

	def heartbeat_loop() -> None:
		while not stop.wait(30):
			send_heartbeat(server_url, machine_id, profile, "benchmarking")

	send_heartbeat(server_url, machine_id, profile, "benchmarking")
	thread = threading.Thread(target=heartbeat_loop, daemon=True)
	thread.start()

	def finish() -> None:
		stop.set()
		thread.join()
		send_heartbeat(server_url, machine_id, profile, "idle")

	return finish


def fetch_blacklist(server_url: str) -> list[str]:
	"""Fetches the global blacklist from the server."""
	import requests
	import platform
	
	machine_id = f"{platform.node()}_{platform.system()}"
	try:
		blacklist_url = f"{server_url.rstrip('/')}/api/telemetry/blacklist"
		response = requests.get(blacklist_url, headers=_get_headers(), timeout=5)
		if response.status_code == 200:
			data = response.json()
			# Filter blacklist to only include entries relevant to THIS machine
			return [entry["backend"] for entry in data.get("blacklist", []) if entry["machine_id"] == machine_id]
	except Exception as e:
		logger.warning(f"Could not fetch blacklist from {server_url}: {e}")
	return []


def report_blacklist(server_url: str, backend: str, reason: str):
	"""Reports a crashing backend to the server's blacklist."""
	import requests
	import platform
	
	machine_id = f"{platform.node()}_{platform.system()}"
	try:
		blacklist_url = f"{server_url.rstrip('/')}/api/telemetry/blacklist"
		payload = {
			"machine_id": machine_id,
			"backend": backend,
			"reason": reason
		}
		response = requests.post(blacklist_url, json=payload, headers=_get_headers(), timeout=5)
		response.raise_for_status()
		logger.info(f"Reported crashing backend '{backend}' to global blacklist")
	except Exception as e:
		logger.warning(f"Could not report blacklist entry to {server_url}: {e}")


def parse_args(argv: list[str]) -> argparse.Namespace:
	parser = argparse.ArgumentParser(
		description="SysAware ML Optimizer CLI",
	)
	mode = parser.add_mutually_exclusive_group(required=True)
	mode.add_argument(
		"--model-path",
		help="Path to a local checkpoint or model directory",
	)
	mode.add_argument(
		"--fleet-monitor",
		action="store_true",
		help="Keep this node visible and send queued benchmarks while the process runs",
	)
	parser.add_argument(
		"--goal",
		default="balanced",
		choices=GOALS,
		help="Optimization goal",
	)
	parser.add_argument(
		"--seed",
		type=int,
		default=42,
		help="Global seed for deterministic behavior where possible",
	)
	parser.add_argument(
		"--json",
		action="store_true",
		help="Print the result as JSON instead of a human-readable summary",
	)
	parser.add_argument(
		"--optimize-prompt",
		action="store_true",
		help="Enable the optional prompt optimizer",
	)
	parser.add_argument(
		"--prompt-text",
		default="",
		help="Prompt text to optimize when --optimize-prompt is enabled",
	)
	parser.add_argument(
		"--prompt-type",
		default="general",
		choices=["general", "coding", "analysis", "creative"],
		help="Prompt intent used by the optional prompt optimizer",
	)
	parser.add_argument(
		"--unsafe-load",
		action="store_true",
		help="Allow arbitrary code execution by bypassing weights_only during model load",
	)
	parser.add_argument(
		"--server",
		help="URL of the central SysAware server for fleet telemetry (e.g. http://192.168.1.10:8000)",
	)
	parser.add_argument(
		"--export-deploy",
		action="store_true",
		help="Generate production-ready deployment artifacts (Dockerfile, runner, systemd) in the deploy/ directory",
	)
	parser.add_argument(
		"--simulate",
		choices=list(VIRTUAL_HARDWARE.keys()),
		help="Simulate performance on virtual target hardware",
	)
	args = parser.parse_args(argv)
	if args.server:
		try:
			url = urlsplit(args.server)
			valid = (
				url.scheme in {"http", "https"} and url.hostname and url.port != 0
				and not (url.username or url.password or url.query or url.fragment)
			)
		except ValueError:
			valid = False
		if not valid:
			parser.error("--server must be an HTTP(S) hub URL without credentials, a query, or a fragment")
	return args


def report_telemetry(server_url: str, report: dict[str, Any]) -> None:
	"""Persist the completed report before attempting delivery."""
	# Clean up report for transmission
	payload = {
		"machine_id": f"{platform.node()}_{platform.system()}",
		"model_hash": report.get("model_hash", "unknown"),
		"hardware_profile": report["system_profile"],
		"goal": report["goal"],
		"latency_range": report["best_result"]["latency_range_ms"],
		"memory_mb": report["best_result"]["memory_mb"],
		"decode_tokens_per_sec": report["best_result"].get("decode_tokens_per_sec"),
		"prefill_latency_ms": report["best_result"].get("prefill_latency_ms")
	}

	try:
		report_id = queue_report(server_url, payload)
		if report_id in flush_reports(server_url, _get_headers()):
			logger.info("Delivered Fleet benchmark to %s", server_url)
		else:
			logger.info("Fleet report %s is saved locally for %s.", report_id, server_url)
	except (OSError, sqlite3.Error, ValueError) as exc:
		logger.error("Could not save or deliver Fleet telemetry: %s", exc)


def monitor_fleet(server_url: str | None) -> int:
	profile = get_system_profile()
	machine_id = _get_headers()["X-Machine-ID"]
	joined = False
	try:
		while True:
			if not server_url:
				server_url = discover_server()
			if server_url and not joined:
				result = join_fleet(server_url, machine_id)
				if result == "rejected":
					return 2
				joined = result == "approved"
			if server_url and joined:
				# Renew presence without replacing an active benchmark's status.
				joined = send_heartbeat(server_url, machine_id, profile, None)
				if joined:
					try:
						flush_reports(server_url, _get_headers())
					except (OSError, sqlite3.Error) as exc:
						logger.error("Could not read the local Fleet queue: %s", exc)
			time.sleep(30)
	except KeyboardInterrupt:
		return 0


from .infrastructure.model_loader import load_model_from_path


def build_report(
	model_path: str,
	goal: str,
	system_profile: dict[str, Any],
	model_analysis: dict[str, Any],
	baseline: dict[str, Any],
	strategy: dict[str, Any],
	best_config: dict[str, Any],
	best_result: dict[str, Any],
	model_hash: str = "unknown",
	prompt_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
	return {
		"model_path": model_path,
		"model_hash": model_hash,
		"goal": goal,
		"system_profile": system_profile,
		"model_analysis": model_analysis,
		"baseline": baseline,
		"strategy": strategy,
		"best_config": best_config,
		"best_result": best_result,
		"prompt_optimizer": prompt_result,
	}


def print_human_report(report: dict[str, Any]) -> None:
	render_final_table(report)


def run_pipeline(args: argparse.Namespace) -> dict[str, Any]:
	goal = validate_goal(args.goal)
	set_global_seed(args.seed)
	# Validate prompt args early — before cache or fleet — so missing prompt_text always errors
	if getattr(args, "optimize_prompt", False):
		if not getattr(args, "prompt_text", "").strip():
			raise ValueError("--prompt-text is required when --optimize-prompt is enabled")

	system_profile = get_system_profile()
	machine_id = f"{platform.node()}_{platform.system()}"
	
	# Initialize TUI
	tui = SysAwareTUI(goal, args.model_path)
	tui.update_header(machine_id)
	tui.update_system_panel(system_profile)
	
	server_url = args.server
	
	# Start TUI Live View
	from .core.tui import Console
	live_console = Console(file=sys.stderr) if getattr(args, "json", False) else None
	with Live(tui.layout, refresh_per_second=4, screen=not args.json, console=live_console), ExitStack() as fleet:
		# Server discovery: explicit --server always wins; UDP is opportunistic only.
		# Never silently fall back to localhost on a remote client.
		if not server_url:
			discovered = discover_server()
			if discovered:
				server_url = discovered
				logger.info(f"Discovery found {server_url} via UDP")
			else:
				logger.info("No Fleet server discovered via UDP. Running in standalone mode. Use --server http://<SERVER-LAN-IP>:8000 to join a Fleet.")

		joined = False
		if server_url:
			result = join_fleet(server_url, machine_id)
			joined = result == "approved"
			if joined:
				fleet.callback(start_heartbeat(server_url, machine_id, system_profile))
			elif result == "rejected":
				logger.warning("Continuing standalone.")
				server_url = None
			else:
				logger.warning("Running locally. The completed report will be queued for %s.", server_url)

		# 1. Strategy Memoization: Check Cache First
		model_hash = calculate_model_hash(args.model_path)
		cached_report = None if getattr(args, "export_deploy", False) else get_cached_strategy(model_hash, goal, system_profile)
		if cached_report:
			cached_report["model_path"] = args.model_path
			cached_report["prompt_optimizer"] = (
				optimize_prompt(args.prompt_text, args.prompt_type) if args.optimize_prompt else None
			)
			if server_url:
				report_telemetry(server_url, cached_report)
			return cached_report

		# 2. Blacklist: Fetch known-crashing backends
		blacklist = []
		if server_url and joined:
			blacklist = fetch_blacklist(server_url)

		model = load_model_from_path(args.model_path, args.unsafe_load)
		model_analysis = analyze_model(model)
		baseline = estimate_performance(model, system_profile)
		strategy = get_strategy(system_profile, goal, model_analysis)
		
		# 3. Autotune with TUI updates
		tui.update_progress()
		best_config, best_model, best_result = None, None, None
		try:
			from .core.autotuner import autotune_generator
			gen = autotune_generator(model, system_profile, goal, blacklist=blacklist)
			while True:
				try:
					update = next(gen)
					status = update.get("status")
					
					if status == "evaluating":
						tui.start_candidate(update["candidate"])
					elif status == "candidate_complete":
						tui.complete_candidate(update["candidate"])
					elif status == "candidate_failed":
						tui.fail_candidate(update["candidate"], update["error"])
						if server_url and joined:
							report_blacklist(server_url, update["candidate"], update["error"])
					elif status == "complete":
						best_config = update["best_config"]
						best_result = update["best_result"]
				except StopIteration as e:
					best_config, best_model, best_result = e.value
					break
		except Exception as exc:
			logger.error(f"Autotune failed: {exc}")
			raise

		prompt_result = None
		if args.optimize_prompt:
			if not args.prompt_text.strip():
				raise ValueError("--prompt-text is required when --optimize-prompt is enabled")
			prompt_result = optimize_prompt(args.prompt_text, args.prompt_type)

		report = build_report(
			model_path=args.model_path,
			goal=goal,
			system_profile=system_profile,
			model_analysis=model_analysis,
			baseline=baseline,
			strategy=strategy,
			best_config=best_config,
			best_result=best_result,
			model_hash=model_hash,
			prompt_result=prompt_result,
		)

		# 4. Save to cache for future runs
		save_strategy_to_cache(model_hash, goal, system_profile, {**report, "prompt_optimizer": None})
		
		# 5. Final report to server if approved
		if server_url:
			report_telemetry(server_url, report)
		if getattr(args, "export_deploy", False):
			report["deployment_path"] = export_deployment_artifacts({**report, "model_obj": best_model})

		return report


def main(argv: list[str] | None = None) -> int:
	try:
		args = parse_args(argv or sys.argv[1:])
	except SystemExit as exc:
		return int(exc.code) if isinstance(exc.code, int) else 2

	if args.fleet_monitor:
		return monitor_fleet(args.server)

	try:
		report = run_pipeline(args)
	except (ValidationError, FileNotFoundError, RuntimeError, ValueError) as exc:
		logger.error(str(exc))
		if getattr(args, "json", False):
			print(json.dumps({"status": "error", "message": str(exc), "code": 500}))
		return 2

	sim_report = simulate_performance(report, args.simulate) if args.simulate else None
	if args.json:
		if sim_report is not None:
			report["simulation"] = sim_report
		print(json.dumps(report, indent=2, default=str))
	else:
		print_human_report(report)
		
	if deploy_path := report.get("deployment_path"):
		logger.info(f"Deployment artifacts generated at: {deploy_path}")
		if not args.json:
			from .core.tui import Panel
			from .core.tui import console
			console.print(Panel(f"[bold green]✓ Deployment Artifacts Exported[/]\nLocation: [cyan]{deploy_path}[/]", title="Export-to-Deploy", border_style="green"))

	if sim_report and not args.json:
		from .core.tui import Table
		from .core.tui import Panel
		from .core.tui import console

		table = Table(title=f"[bold yellow]Virtual Simulation: {sim_report['target_hardware']}[/]", box=box.ROUNDED)
		table.add_column("Metric", style="dim")
		table.add_column("Predicted Value", justify="right", style="bold yellow")

		if sim_report["is_oom_predicted"]:
			table.add_row("Status", "[bold red]OUT OF MEMORY PREDICTED[/]")
		else:
			table.add_row("Status", "[bold green]Compatible[/]")

		l_min, l_max = sim_report["simulated_latency_range_ms"]
		table.add_row("Simulated Latency", f"{l_max:.2f}ms")

		if sim_report["simulated_tokens_per_sec"]:
			table.add_row("Simulated Throughput", f"{sim_report['simulated_tokens_per_sec']:.2f} t/s")

		if sim_report["simulated_ttft_ms"]:
			table.add_row("Simulated TTFT", f"{sim_report['simulated_ttft_ms']:.2f} ms")

		table.add_row("Compute Gain", f"{sim_report['ratios']['compute_gain']:.2fx}")
		table.add_row("Bandwidth Gain", f"{sim_report['ratios']['bandwidth_gain']:.2fx}")

		console.print(table)

	return 0


if __name__ == "__main__":
	raise SystemExit(main())
