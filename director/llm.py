"""Talk to Claude through the Claude Code CLI (`claude -p`), which uses the user's subscription."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .util import log


class LLMUnavailable(Exception):
    pass


def ask(prompt: str, schema: dict, cwd: Path, model: str = "opus", effort: str | None = "high", read_dirs: list[Path] = (),
        budget_usd: float | None = None, label: str = "claude") -> dict:
    """One headless call with the Read tool (for images) and structured JSON output."""
    if os.environ.get("REEL_LLM_DIR"):
        return _relay(prompt, schema, Path(os.environ["REEL_LLM_DIR"]), label)
    if not shutil.which("claude"):
        raise LLMUnavailable("claude CLI not found on PATH")
    cmd = ["claude", "-p", "--output-format", "json", "--json-schema", json.dumps(schema), "--tools", "Read",
           "--allowedTools", "Read", "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands",
           "--model", model, "--max-turns", "40"]
    if effort:
        cmd += ["--effort", effort]
    for d in read_dirs:
        cmd += ["--add-dir", str(d)]
    if budget_usd:
        cmd += ["--max-budget-usd", str(budget_usd)]
    log(f"{label}: asking Claude ({model})")
    p = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        res = json.loads(p.stdout)
    except Exception:
        raise LLMUnavailable(f"no JSON from claude: {(p.stderr or p.stdout)[-400:]}")
    if res.get("is_error"):
        msg = str(res.get("result"))
        if "auth" in msg.lower() or "login" in msg.lower() or "oauth" in msg.lower():
            raise LLMUnavailable(f"{msg} (run `claude` and /login)")
        raise LLMUnavailable(msg)
    out = res.get("structured_output")
    if out is None:
        text = res.get("result", "")
        try:
            out = json.loads(text[text.find("{"): text.rfind("}") + 1])
        except Exception:
            raise LLMUnavailable("Claude did not return the structured plan")
    log(f"{label}: done (${res.get('total_cost_usd', 0):.2f}, {res.get('num_turns')} turns)")
    return out


def _relay(prompt: str, schema: dict, d: Path, label: str, timeout_s: float = 3600) -> dict:
    """File relay instead of `claude -p`: write <name>.prompt.md + <name>.schema.json and wait for <name>.json.
    Lets any agent (another Claude session, a subagent, a person) be the director or critic."""
    d.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"\W+", "_", label).strip("_")
    ans = d / f"{name}.json"
    if ans.exists():
        ans.unlink()
    (d / f"{name}.schema.json").write_text(json.dumps(schema, indent=1), encoding="utf-8")
    (d / f"{name}.prompt.md").write_text(prompt, encoding="utf-8")
    log(f"{label}: waiting for {ans}")
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if ans.exists():
            time.sleep(0.5)  # let the writer finish
            try:
                out = json.loads(ans.read_text(encoding="utf-8"))
                log(f"{label}: answer received after {time.time() - t0:.0f}s")
                return out
            except json.JSONDecodeError:
                pass
        time.sleep(2)
    raise LLMUnavailable(f"no answer at {ans} after {timeout_s:.0f}s")
