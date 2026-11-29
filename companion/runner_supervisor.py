from __future__ import annotations
import json, os, re, subprocess, threading, time
from datetime import datetime
from pathlib import Path
from typing import Callable
import psutil

class RunnerSupervisor:
    """Tracks a Runner process tree, captures output, samples resources and detects early failure."""
    def __init__(self, data_dir: Path, on_failure: Callable | None = None):
        self.data_dir = Path(data_dir)
        self.logs_dir = self.data_dir / "runner-logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.data_dir / "runner_processes.json"
        self.lock = threading.RLock()
        self.processes: dict[int, subprocess.Popen] = {}
        self.on_failure = on_failure
        self.loaded_patterns = re.compile(r"(game\s+loaded|loaded\s+(game|content|rom)|content\s+loaded|\bready\s+to\s+play\b)", re.I)
        self.crash_patterns = re.compile(r"(fatal error|unhandled exception|access violation|failed to load (game|content|rom)|could not load (game|content|rom)|\bsegmentation fault\b|\bpanic\b)", re.I)

    def _read(self):
        try: return json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError): return []

    def _write(self, rows):
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows[-200:], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_file)

    def _append_log(self, path: Path, stream: str, line: str):
        stamp = datetime.now().astimezone().isoformat()
        with path.open("a", encoding="utf-8", errors="replace") as f:
            f.write(f"[{stamp}] [{stream}] {line}")

    def _pump(self, pipe, path: Path, stream: str, pid: int):
        try:
            for raw in iter(pipe.readline, b""):
                line = raw.decode("utf-8", errors="replace")
                self._append_log(path, stream, line)
                if self.crash_patterns.search(line):
                    self._update(pid, {"crash_signature": line.strip()[:500], "status": "failed", "failure_reason": "Assinatura de falha encontrada no log"})
                    self._trigger_failure(pid, "log_crash")
                elif self.loaded_patterns.search(line):
                    self._update(pid, {"game_loaded": True, "game_loaded_at": datetime.now().astimezone().isoformat(), "status": "game_loaded"})
        except (OSError, ValueError):
            pass
        finally:
            try: pipe.close()
            except Exception: pass

    def _update(self, pid, patch):
        with self.lock:
            rows = self._read()
            for row in rows:
                if row.get("pid") == pid:
                    row.update(patch)
                    break
            self._write(rows)

    def _descendants(self, pid: int):
        try:
            root = psutil.Process(pid)
            return [p for p in root.children(recursive=True) if p.is_running()]
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            return []

    def spawn(self, command, cwd, metadata, fallback_candidates=None):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        log_path = self.logs_dir / f"runner-{stamp}-{os.getpid()}-{time.time_ns() % 1000000}.log"
        proc = subprocess.Popen(command, cwd=str(cwd), shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, bufsize=0)
        now = time.time()
        row = {
            "pid": proc.pid, "started_at": datetime.now().astimezone().isoformat(),
            "metadata": metadata, "status": "starting", "exit_code": None,
            "log_file": str(log_path), "cpu_percent": 0.0, "memory_mb": 0.0,
            "descendants": [], "game_loaded": False, "health": "waiting_for_startup",
            "fallback_attempt": int(metadata.get("fallback_attempt", 0)),
            "monitor_started_epoch": now
        }
        with self.lock:
            self.processes[proc.pid] = proc
            rows = self._read()
            rows.append(row)
            self._write(rows)
        threading.Thread(target=self._pump, args=(proc.stdout, log_path, "STDOUT", proc.pid), daemon=True).start()
        threading.Thread(target=self._pump, args=(proc.stderr, log_path, "STDERR", proc.pid), daemon=True).start()
        threading.Thread(target=self._monitor, args=(proc, metadata, fallback_candidates or [], now), daemon=True).start()
        return proc

    def _trigger_failure(self, pid, reason):
        with self.lock:
            rows = self._read()
            row = next((x for x in rows if x.get("pid") == pid), None)
            if not row or row.get("fallback_triggered"): return
            row["fallback_triggered"] = True
            self._write(rows)
        if self.on_failure:
            try: self.on_failure(row, reason)
            except Exception as exc:
                self._update(pid, {"fallback_error": str(exc)[:500]})

    def _monitor(self, proc, metadata, fallback_candidates, started):
        pid = proc.pid
        psutil_proc = None
        try:
            psutil_proc = psutil.Process(pid)
            psutil_proc.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        tracked_children = {}
        while True:
            elapsed = time.time() - started
            rc = proc.poll()
            descendants = self._descendants(pid) if rc is None else []
            for child in descendants:
                tracked_children[child.pid] = child
            live_children = []
            for child_pid, child in list(tracked_children.items()):
                try:
                    if child.is_running():
                        live_children.append(child)
                    else:
                        tracked_children.pop(child_pid, None)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    tracked_children.pop(child_pid, None)
            alive = rc is None or bool(live_children)
            if not alive:
                status = "failed" if (rc not in (0, None) or elapsed < 15) else "exited"
                self._update(pid, {"status": status, "exit_code": rc, "ended_at": datetime.now().astimezone().isoformat(), "health": "process_tree_exited"})
                if status == "failed" and fallback_candidates: self._trigger_failure(pid, "early_exit")
                return
            try:
                root = psutil.Process(pid)
                procs = ([root] if root.is_running() else []) + live_children
                cpu = 0.0; mem = 0
                pids = []
                for p in procs:
                    try:
                        cpu += p.cpu_percent(interval=None)
                        mem += p.memory_info().rss
                        pids.append(p.pid)
                    except (psutil.NoSuchProcess, psutil.AccessDenied): pass
                self._update(pid, {"cpu_percent": round(cpu, 2), "memory_mb": round(mem / (1024*1024), 2), "descendants": pids[1:], "process_tree_pids": pids})
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                pass
            with self.lock:
                row = next((x for x in self._read() if x.get("pid") == pid), {})
            if row.get("status") == "failed":
                if fallback_candidates: self._trigger_failure(pid, "log_crash")
                return
            if elapsed >= 45 and not row.get("game_loaded") and row.get("status") == "starting":
                self._update(pid, {"status": "running_unverified", "health": "process_alive_no_load_signal"})
            elif elapsed >= 12 and row.get("status") == "starting":
                self._update(pid, {"status": "running_unverified", "health": "startup_stable_load_unconfirmed"})
            time.sleep(2)

    def snapshot(self):
        with self.lock:
            rows = self._read()
            for row in rows:
                pid = row.get("pid")
                if row.get("status") in ("starting", "running", "running_unverified", "game_loaded"):
                    try:
                        psutil.Process(pid).status()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        if pid not in self.processes:
                            row["status"] = "unknown"
            self._write(rows)
            return rows

    def stop(self, pid: int):
        with self.lock:
            proc = self.processes.get(pid)
            row = next((x for x in self._read() if x.get("pid") == pid), {})
        targets = set(row.get("process_tree_pids", [])) | set(row.get("descendants", [])) | {pid}
        stopped = False
        for target in targets:
            try:
                psutil.Process(int(target)).terminate()
                stopped = True
            except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError): pass
        if proc and proc.poll() is None:
            try: proc.terminate(); stopped = True
            except OSError: pass
        return stopped
