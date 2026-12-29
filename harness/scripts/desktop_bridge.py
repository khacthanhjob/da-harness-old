"""Apply on-disk PBIP changes to the open Power BI Desktop, without the "Apply external changes" and "Refresh now" clicks.

Talks to the Desktop Bridge of Power BI Desktop directly: Windows only, nothing to install.
Scripts that write a report call `apply_changes()` themselves.

Usage: python harness/scripts/desktop_bridge.py status
       python harness/scripts/desktop_bridge.py open <Name.pbip | Name.Report>
       python harness/scripts/desktop_bridge.py reload <Name.Report | Name.pbip> [--model] [--discard-unsaved]
       python harness/scripts/desktop_bridge.py refresh <Name.Report | Name.pbip>
       python harness/scripts/desktop_bridge.py watch <Name.Report | Name.pbip> [--discard-unsaved]
       python harness/scripts/desktop_bridge.py screenshot <Name.Report | Name.pbip> <output folder> [--page <page>]

No command takes the screen: Desktop stays behind the other windows, and the mouse and the focus stay where they are.

open:   open the report behind the other windows and wait until it is ready.
reload: apply what is on disk now. --model also reloads the semantic model.
        Does not refresh data, unless the setting `autoRefresh` is on.
refresh: only when new data or new calculated values are needed. Presses "Refresh now" if Desktop shows it, and wait until it is done. The result is not saved: press Ctrl+S.
watch:  apply every later edit, whatever program makes it. Stop with Ctrl+C.
A reload drops unsaved work in Desktop, so nothing is reloaded while there is any, unless --discard-unsaved.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, BinaryIO, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from background_window import Guard, Windows, start  # noqa: E402
from project_config import DEFAULTS, ConfigError, load_config  # noqa: E402

PIPE_DIR = "\\\\.\\pipe\\"
PIPE_PREFIX = "pbi-desktop-bridge-"
STATE, RELOAD, SNAPSHOT = "application.state.get/v1", "file.reload/v1", "report.snapshot.capture/v1"
TIMEOUT_S = 60
INTERVAL_S = 1
SAME_TWICE = 6  # a page is drawn when two pictures in a row are the same
BAR_WAIT_S = 10  # the "Refresh now" bar shows up a moment after a reload
REFRESH_TIMEOUT_S = 900
OPEN_TIMEOUT_S = 300
SETTLE_S = 10  # Desktop can still come to the front a moment after the report is ready
NO_REFRESH = ("Data was not refreshed. Run the refresh command only when new data is needed, "
              "or after a change to a calculated column, a calculated table or a source query.")

UNSAVED = (
    "Power BI Desktop has unsaved changes that a reload would lose, so nothing was applied. "
    "To keep them: do not press Save (it overwrites the files just edited), note those changes down first. "
    "If they are not needed: run again with --discard-unsaved.")


class BridgeError(RuntimeError):
    def __init__(self, message: str, retry_after: Optional[float] = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after  # seconds; None = trying again does not help


class ConnectionLost(BridgeError):
    """The connection cannot be used any more."""


# --- Protocol: JSON-RPC 2.0 with Content-Length headers, over a named pipe ---

def write_message(stream: BinaryIO, message: Dict[str, Any]) -> None:
    body = json.dumps(message).encode("utf-8")
    stream.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)


def read_exactly(stream: BinaryIO, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            raise ConnectionLost("lost the connection to Power BI Desktop")
        data += chunk
    return bytes(data)


def read_message(stream: BinaryIO) -> Dict[str, Any]:
    header = b""
    while not header.endswith(b"\r\n\r\n"):
        header += read_exactly(stream, 1)
    length = re.search(rb"content-length:\s*(\d+)", header, re.IGNORECASE)
    if not length:
        raise BridgeError("Power BI Desktop answered in an unknown format")
    return json.loads(read_exactly(stream, int(length.group(1))))


class Desktop:
    """One open Power BI Desktop window."""

    def __init__(self, pid: int, stream: Optional[BinaryIO] = None) -> None:
        self.pid = pid
        self.stream = stream or open(f"{PIPE_DIR}{PIPE_PREFIX}{pid}", "r+b", buffering=0)

    def __enter__(self) -> "Desktop":
        return self

    def __exit__(self, *_: Any) -> None:
        self.stream.close()

    def _exchange(self, method: str, args: Dict[str, Any]) -> Dict[str, Any]:
        request = str(uuid.uuid4())
        write_message(self.stream, {"jsonrpc": "2.0", "id": request, "method": method, "params": {
            "client": "pbi-harness", "clientActivityId": request, "args": args}})
        while True:
            answer = read_message(self.stream)
            if answer.get("id") == request and "method" not in answer:
                break
        if "error" in answer:
            data = answer["error"].get("data") or {}
            retry = (data.get("retryAfterMs") or 500) / 1000 if data.get("retryable") is True else None
            raise BridgeError(data.get("message") or answer["error"].get("message", "unknown error"), retry)
        return answer.get("result") or {}

    def call(self, method: str, args: Optional[Dict[str, Any]] = None, timeout: float = TIMEOUT_S) -> Dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            outcome: Dict[str, Any] = {}

            def run() -> None:
                try:
                    outcome["result"] = self._exchange(method, args or {})
                except Exception as error:  # handed to the caller below
                    outcome["error"] = error

            # Reading a pipe cannot be interrupted, so it runs aside.
            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            worker.join(max(0.0, deadline - time.monotonic()))
            if worker.is_alive():
                raise ConnectionLost(f"Power BI Desktop did not answer within {timeout:g} seconds")
            error = outcome.get("error")
            if error is None:
                return outcome["result"]
            retry = getattr(error, "retry_after", None)
            if retry is None or time.monotonic() + retry > deadline:
                raise error
            time.sleep(retry)

    def state(self, timeout: float = TIMEOUT_S) -> Dict[str, Any]:
        return self.call(STATE, timeout=timeout)

    def reload(self, model: bool = False) -> None:
        if not self.call(RELOAD, {"reloadModelDefinition": model}).get("success"):
            raise BridgeError("Power BI Desktop refused to reload the report")

    def screenshot(self, page_id: str, scale: int = 1) -> bytes:
        payload = self.call(SNAPSHOT, {"pageId": page_id, "scale": scale}).get("payload")
        if not payload:
            raise BridgeError(f"could not take a screenshot of page {page_id}")
        return base64.b64decode(payload)


# --- Finding the window that shows a report ----------------------------------

def report_folder(path: Path) -> Path:
    """The .Report folder of a .Report or .pbip path."""
    return path.with_suffix(".Report") if path.suffix.lower() == ".pbip" else path


def opened_report(current_file: str) -> Optional[Path]:
    """The .Report folder of the file open in Desktop; None for a .pbix or an unsaved report."""
    path = Path(current_file) if current_file else None
    if path is None:
        return None
    if path.suffix.lower() == ".pbip":
        try:
            artifacts = json.loads(path.read_text(encoding="utf-8-sig")).get("artifacts", [])
            return path.parent / next(a["report"]["path"] for a in artifacts if "report" in a)
        except (OSError, ValueError, KeyError, StopIteration):
            return path.with_suffix(".Report")
    return next((p for p in (path, *path.parents) if p.suffix.lower() == ".report"), None)


def desktop_pids() -> List[int]:
    if sys.platform != "win32":
        return []
    names = (name[len(PIPE_PREFIX):] for name in os.listdir(PIPE_DIR) if name.startswith(PIPE_PREFIX))
    return sorted(int(name) for name in names if name.isdigit())


def find_desktops(report: Path) -> List[int]:
    """Process ids of the windows that show this report."""
    wanted = os.path.normcase(report_folder(report).resolve())
    found = []
    for pid in desktop_pids():
        try:
            with Desktop(pid) as desktop:
                folder = opened_report(desktop.state(timeout=10).get("currentFilePath", ""))
        except (OSError, BridgeError):
            continue
        if folder and os.path.normcase(folder.resolve()) == wanted:
            found.append(pid)
    return found


def connect(report: Path) -> Desktop:
    pids = find_desktops(report)
    if not pids:
        raise BridgeError("this report is not open in Power BI Desktop, or this version of Desktop has no Desktop Bridge")
    if len(pids) > 1:
        raise BridgeError("this report is open in several Power BI Desktop windows; close all but one")
    return Desktop(pids[0])


def open_report(report: Path) -> str:
    """Open a report without taking the screen. Returns what to tell."""
    if find_desktops(report):
        return "The report is already open in Power BI Desktop."
    names = [p for p in report.parent.glob("*.pbip") if opened_report(str(p)) and
             os.path.normcase(opened_report(str(p)).resolve()) == os.path.normcase(report.resolve())]
    if not names:
        raise BridgeError(f"no .pbip file found for {report.name}")
    guard = Guard(Windows())
    start(names[0])
    begin, ready, looked = time.monotonic(), None, 0.0
    checking: Optional[threading.Thread] = None
    found: List[int] = []
    while time.monotonic() - begin < OPEN_TIMEOUT_S:
        now = time.monotonic()
        if ready and now - ready > SETTLE_S:
            return "The report is open, behind the other windows."
        if now - looked > (0.3 if not guard.started else 2):
            looked = now
            if not guard.started:
                guard.look_for_programs()
            elif found:
                ready = ready or now
            elif checking is None or not checking.is_alive():
                # Aside, because Desktop answers slowly while it starts and the guard may not wait.
                checking = threading.Thread(target=lambda: found.extend(find_desktops(report)), daemon=True)
                checking.start()
        guard.tick()
        time.sleep(0.02)
    raise BridgeError(f"the report is still not open after {OPEN_TIMEOUT_S} seconds; see whether Power BI Desktop is asking something")


# --- "Refresh now" -----------------------------------------------------------

# Desktop Bridge has no refresh command, so the button is pressed through Windows UI Automation. That moves neither the
# mouse nor the focus. Desktop can show several bars, each with its own message, and every view has its own copy of them:
# one press per message, then wait until that message is gone.
PRESS_REFRESH = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$type = [System.Windows.Automation.ControlType]
$walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
$process = New-Object System.Windows.Automation.PropertyCondition($element::ProcessIdProperty, __PID__)
$button = New-Object System.Windows.Automation.AndCondition(
    (New-Object System.Windows.Automation.PropertyCondition($element::NameProperty, '__TEXT__')),
    (New-Object System.Windows.Automation.PropertyCondition($element::ControlTypeProperty, $type::Button)))
$text = New-Object System.Windows.Automation.PropertyCondition($element::ControlTypeProperty, $type::Text)
function Get-Bars {
    $bars = [ordered]@{}
    foreach ($window in $element::RootElement.FindAll('Children', $process)) {
        foreach ($found in $window.FindAll('Descendants', $button)) {
            try {
                $box = $walker.GetParent($found)
                $label = $null
                for ($up = 0; $up -lt 3 -and $box -and -not $label; $up++) {
                    $label = $box.FindFirst('Descendants', $text)
                    $box = $walker.GetParent($box)
                }
                $message = if ($label) { $label.Current.Name.Trim() } else { '' }
                if (-not $bars.Contains($message)) { $bars[$message] = $found }
            } catch [System.Windows.Automation.ElementNotAvailableException] { }
        }
    }
    return $bars
}
$pressed = @{}
$until = (Get-Date).AddSeconds(__WAIT__)
do {
    $bars = Get-Bars
    if ($bars.Count) { break }
    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $until)
if (-not $bars.Count) { 'none'; exit }
$until = (Get-Date).AddSeconds(__TIMEOUT__)
$quiet = 0
while ((Get-Date) -lt $until) {
    if ($bars.Count) {
        $quiet = 0
        $waiting = @($bars.Keys | Where-Object { $pressed[$_] })
        if (-not $waiting) {
            $message = @($bars.Keys)[0]
            $pressed[$message] = $true
            $bars[$message].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        }
    } else {
        # The next bar can show up a moment after the last one is gone.
        $quiet++
        if ($quiet -ge 4) { 'done'; exit }
    }
    Start-Sleep -Seconds 2
    $bars = Get-Bars
}
'timeout'
"""


def press_refresh(pid: int, wait: float, timeout: float, text: str) -> str:
    """Press the button in one Desktop window. Returns none (no button), done or timeout."""
    script = PRESS_REFRESH
    for key, value in (("PID", pid), ("WAIT", f"{wait:g}"), ("TIMEOUT", f"{timeout:g}"), ("TEXT", text.replace("'", "''"))):
        script = script.replace(f"__{key}__", str(value))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True, text=True, errors="replace", timeout=wait + timeout + 60)
    except subprocess.TimeoutExpired:
        return "timeout"
    answer = result.stdout.strip().splitlines()[-1:] or [""]
    if answer[0] not in ("none", "done", "timeout"):
        raise BridgeError("could not read the Power BI Desktop window")
    return answer[0]


def refresh_now(pid: int, wait: float = BAR_WAIT_S, timeout: float = REFRESH_TIMEOUT_S,
                text: str = DEFAULTS["refreshButton"]) -> Tuple[bool, str]:
    """Press "Refresh now" if Desktop asks for it. Returns (nothing left to refresh, message)."""
    try:
        answer = press_refresh(pid, wait, timeout, text)
    except (OSError, BridgeError) as error:
        return False, f"Could not press {text}: {error}."
    if answer == "none":
        return True, ""
    if answer == "done":
        return True, f"Pressed {text}, and the calculation is done. Press Ctrl+S to keep the result."
    return False, f"Pressed {text}, but it is not done after {timeout:g} seconds; see whether Power BI Desktop shows an error."


# --- Reloading ---------------------------------------------------------------

def apply_changes(report: Path, model: bool = False, discard_unsaved: bool = False,
                  refresh_button: str = "") -> Tuple[bool, str]:
    """Show the files on disk in the open report. Returns (applied, message); never raises, as the files are written.

    After a model reload, also presses `refresh_button` if Desktop shows it.
    """
    try:
        with connect(report) as desktop:
            if desktop.state().get("hasUnsavedChanges") is True and not discard_unsaved:
                return False, UNSAVED
            desktop.reload(model)
            pid = desktop.pid
    except (OSError, BridgeError) as error:
        return False, f"Not applied to Power BI Desktop: {error}."
    message = "Applied to the open Power BI Desktop."
    if not model:
        return True, message
    if not refresh_button:
        return True, f"{message}\n{NO_REFRESH}"
    refreshed, note = refresh_now(pid, text=refresh_button)
    return refreshed, f"{message}\n{note}".rstrip()


def snapshot(*folders: Path) -> Dict[Path, Tuple[int, int]]:
    """Files with their time and size. `.pbi` holds Desktop's own cache and settings."""
    files = {}
    for folder in folders:
        for path in folder.rglob("*"):
            if ".pbi" in path.relative_to(folder).parts:
                continue
            try:
                stat = path.stat()
            except FileNotFoundError:  # deleted meanwhile
                continue
            if path.is_file():
                files[path] = (stat.st_mtime_ns, stat.st_size)
    return files


def invalid_json(files: List[Path]) -> Optional[Path]:
    for path in files:
        if path.suffix.lower() in {".json", ".pbir", ".pbism"} and path.exists():
            try:
                json.loads(path.read_text(encoding="utf-8-sig"))
            except ValueError:
                return path
    return None


class Watcher:
    """Reloads Desktop when project files change. Call `tick()` repeatedly.

    A change is applied once the files are the same in two ticks, so a multi-file edit causes one reload.
    """

    def __init__(self, desktop: Any, report: Path, model: Path, discard_unsaved: bool = False,
                 log: Callable[[str], None] = print, refresh: Optional[Callable[[], str]] = None) -> None:
        self.desktop, self.folders, self.model = desktop, (report, model), model
        self.discard_unsaved, self.log = discard_unsaved, log
        self.refresh = refresh  # called after a model reload, returns what to tell
        self.applied = self.previous = snapshot(*self.folders)
        self.was_unsaved = False
        self.last_notice = ""

    def notice(self, message: str) -> None:
        if message != self.last_notice:
            self.log(message)
        self.last_notice = message

    def tick(self) -> str:
        unsaved = self.desktop.state().get("hasUnsavedChanges") is True
        saved_in_desktop = self.was_unsaved and not unsaved
        self.was_unsaved = unsaved
        current = snapshot(*self.folders)
        if saved_in_desktop:
            # Desktop wrote these files itself, so it already shows them.
            self.applied = self.previous = current
            self.last_notice = ""
            return "saved-in-desktop"
        settled = current == self.previous
        self.previous = current
        changed = [p for p in {*self.applied, *current} if self.applied.get(p) != current.get(p)]
        if not changed:
            return "idle"
        if not settled:
            return "settling"
        broken = invalid_json(changed)
        if broken:
            self.notice(f"Not applied: invalid JSON in {broken}")
            return "invalid-json"
        if unsaved and not self.discard_unsaved:
            self.notice(UNSAVED)
            return "unsaved"
        # Marked first: a rejected reload is reported once, then waits for the next edit.
        self.applied = current
        self.last_notice = ""
        with_model = any(self.model in path.parents for path in changed)
        self.desktop.reload(with_model)
        self.log(f"Applied {len(changed)} files{' (with the semantic model)' if with_model else ''}")
        note = self.refresh() if with_model and self.refresh else ""
        if note:
            self.log(note)
        return "reloaded"


def watch(report: Path, discard_unsaved: bool, refresh_button: str = "") -> None:
    with connect(report) as desktop:
        model = desktop.state().get("semanticModelDir") or report.with_suffix(".SemanticModel")
        refresh = (lambda: refresh_now(desktop.pid, text=refresh_button)[1]) if refresh_button else None
        watcher = Watcher(desktop, report, Path(model), discard_unsaved, refresh=refresh)
        print(f"Watching {report}\nPress Ctrl+C to stop.")
        while True:
            try:
                watcher.tick()
            except ConnectionLost:
                raise
            except BridgeError as error:
                print(f"Error: {error}", file=sys.stderr)
            time.sleep(INTERVAL_S)


def picture(desktop: Any, page_id: str) -> bytes:
    """A picture of the finished page: right after a reload the first ones are half drawn."""
    before = b""
    for _ in range(SAME_TWICE):
        now = desktop.screenshot(page_id)
        if now == before:
            break
        before = now
        time.sleep(1)
    return now


def take_screenshots(report: Path, output: Path, only: Optional[str]) -> None:
    pages = [json.loads(p.read_text(encoding="utf-8-sig")) for p in sorted(report.glob("definition/pages/*/page.json"))]
    pages = [p for p in pages if only is None or only.casefold() in (p["displayName"].casefold(), p["name"].casefold())]
    if not pages:
        raise BridgeError("no page found")
    output.mkdir(parents=True, exist_ok=True)
    with connect(report) as desktop:
        for page in pages:
            # The page name may repeat, its id may not.
            title = re.sub(r"[^\w-]+", "_", page["displayName"])
            path = output / f"{title}_{page['name'][:8]}.png"
            try:
                path.write_bytes(picture(desktop, page["name"]))
            except ConnectionLost as error:
                raise ConnectionLost(f"{error}. A minimized window cannot be captured; ask the user to restore it, it does not have to be in front") from error
            print(f"Captured {path}")


def print_status() -> None:
    pids = desktop_pids()
    if not pids:
        print("No Power BI Desktop window has a Desktop Bridge.")
    for pid in pids:
        try:
            with Desktop(pid) as desktop:
                state = desktop.state(timeout=10)
            unsaved = "unsaved changes" if state.get("hasUnsavedChanges") is True else "saved"
            print(f"{pid}  {unsaved}  {state.get('currentFilePath') or '(not saved to a file yet)'}")
        except (OSError, BridgeError) as error:
            print(f"{pid}  could not be read: {error}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    for name in ("open", "reload", "refresh", "watch", "screenshot"):
        command = commands.add_parser(name)
        command.add_argument("report", type=Path)
        if name == "screenshot":
            command.add_argument("output", type=Path)
            command.add_argument("--page")
        elif name not in ("open", "refresh"):
            command.add_argument("--discard-unsaved", action="store_true")
        if name == "reload":
            command.add_argument("--model", action="store_true")
    args = parser.parse_args()
    if args.command == "status":
        print_status()
        return 0
    report = report_folder(args.report).resolve()
    if not (report / "definition").is_dir():
        print(f"Not a .Report folder in PBIR format: {report}", file=sys.stderr)
        return 2
    try:
        config = load_config()
        button = config["refreshButton"] if config["autoRefresh"] else ""
        if args.command == "open":
            print(open_report(report))
            return 0
        if args.command == "refresh":
            with connect(report) as desktop:
                pid = desktop.pid
            finished, message = refresh_now(pid, wait=0, text=config["refreshButton"])
            print(message or "Power BI Desktop does not ask for a refresh.", file=sys.stdout if finished else sys.stderr)
            return 0 if finished else 1
        if args.command == "reload":
            broken = invalid_json(list(snapshot(report)))
            if broken:
                raise BridgeError(f"invalid JSON in {broken}")
            applied, message = apply_changes(report, args.model, args.discard_unsaved, button)
            print(message, file=sys.stdout if applied else sys.stderr)
            return 0 if applied else 1
        if args.command == "watch":
            watch(report, args.discard_unsaved, button)
        take_screenshots(report, args.output, args.page)
    except KeyboardInterrupt:
        return 0
    except (OSError, BridgeError, ConfigError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
