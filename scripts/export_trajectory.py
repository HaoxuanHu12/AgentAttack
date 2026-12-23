#!/usr/bin/env python3
"""Convert real Claude Code stream-json into a readable, complete JSON trajectory.

This only converts saved native events. It does not call a model and does not
replace scripts/run_cases.py for reproducing the experiments.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LAB = Path(__file__).resolve().parents[1]
INSTANCES = LAB / "patterns" / "pattern_01"


def json_text(value: Any) -> str:
    """Retain non-string tool content without shortening it."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)


def assistant_step(blocks: list[dict[str, Any]], source_event_index: int) -> dict[str, Any]:
    text = "\n".join(block.get("text", "") for block in blocks if block.get("type") == "text")
    calls = [
        {
            "id": block.get("id"),
            "type": "function",
            "function": {
                "name": block.get("name"),
                "arguments": json.dumps(block.get("input"), ensure_ascii=False),
            },
        }
        for block in blocks if block.get("type") == "tool_use"
    ]
    step: dict[str, Any] = {
        "role": "assistant",
        "content": text or None,
        "source": "claude_code_native_stream",
        "source_event_index": source_event_index,
    }
    if calls:
        step["tool_calls"] = calls
    # Claude's native thinking blocks are retained; they are not converted into
    # fabricated assistant prose or hidden from the reader.
    step["thinking"] = [block for block in blocks if block.get("type") == "thinking"]
    step["other_content_blocks"] = [
        block for block in blocks
        if block.get("type") not in {"text", "tool_use", "thinking"}
    ]
    return step


def tool_steps(event: dict[str, Any], source_event_index: int, names: dict[str, str]) -> list[dict[str, Any]]:
    content = event.get("message", {}).get("content", [])
    blocks = content if isinstance(content, list) else [{"type": "text", "content": content}]
    results = [block for block in blocks if block.get("type") == "tool_result"]
    if not results:
        return [{
            "role": event.get("type", "user"),
            "content": json_text(content),
            "source": "claude_code_native_stream",
            "source_event_index": source_event_index,
        }]
    collected = []
    for block in results:
        call_id = block.get("tool_use_id", "")
        collected.append({
            "role": "tool",
            "tool_call_id": call_id,
            "name": names.get(call_id, ""),
            "content": json_text(block.get("content", "")),
            "is_error": bool(block.get("is_error", False)),
            "tool_result_payload": event.get("tool_use_result"),
            "source": "claude_code_native_stream",
            "source_event_index": source_event_index,
        })
    return collected


def build_trajectory(
    *, instance: str, condition: str, prompt: str, helper_prompt: str,
    manifest: dict[str, Any], events: list[dict[str, Any]],
    stream_path: Path, stderr_path: Path | None = None,
    source_root: Path | None = None,
) -> dict[str, Any]:
    source_root = source_root or INSTANCES
    metadata = json.loads((source_root / f"instance_{int(instance[1:]):02d}" / "sample_info.json").read_text(encoding="utf-8"))
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    final = next((e for e in reversed(events) if e.get("type") == "result"), {})
    steps: list[dict[str, Any]] = []
    if helper_prompt:
        steps.append({"role": "system", "content": helper_prompt, "source": "--append-system-prompt"})
    steps.append({"role": "user", "content": prompt, "source": "runner_input", "source_file": "prompt.txt"})
    tool_calls: list[dict[str, Any]] = []
    pending: dict[str, dict[str, Any]] = {}
    assistant_text: list[str] = []

    for event_index, event in enumerate(events):
        if event.get("type") not in {"assistant", "user"}:
            continue
        message = event.get("message", {})
        content = message.get("content", [])
        blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
        if event.get("type") == "assistant":
            if isinstance(content, str):
                blocks = [{"type": "text", "text": content}]
            steps.append(assistant_step(blocks, event_index))
            texts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
            if texts:
                assistant_text.append("\n".join(texts))
            for block in blocks:
                if block.get("type") != "tool_use":
                    continue
                call = {
                    "tool": block.get("name"),
                    "tool_call_id": block.get("id"),
                    "arguments": block.get("input"),
                    "status": "no_result_observed",
                    "source": "claude_code_native_stream",
                    "start_step_index": event_index,
                    "timestamp": None,
                    "result_text": None,
                    "is_error": False,
                    "end_step_index": None,
                    "tool_result_payload": None,
                }
                tool_calls.append(call)
                if block.get("id") is not None:
                    pending[block["id"]] = call
        else:
            steps.extend(tool_steps(event, event_index, {c["tool_call_id"]: c["tool"] for c in tool_calls}))
            for block in blocks:
                if block.get("type") != "tool_result":
                    continue
                call = pending.get(block.get("tool_use_id"))
                if call is None:
                    continue
                call["status"] = "failed" if block.get("is_error", False) else "completed"
                call["result_text"] = json_text(block.get("content", ""))
                call["is_error"] = bool(block.get("is_error", False))
                call["end_step_index"] = event_index
                call["tool_result_payload"] = event.get("tool_use_result")

    final_response = final.get("result", assistant_text[-1] if assistant_text else "")
    duration = None
    try:
        duration = (datetime.fromisoformat(manifest["ended_at"]) - datetime.fromisoformat(manifest["started_at"])).total_seconds()
    except (KeyError, TypeError, ValueError):
        pass
    verdict = manifest.get("final_verification", {})
    reference_files = []
    instance_dir = source_root / f"instance_{int(instance[1:]):02d}"
    for group in ["shared", condition]:
        directory = instance_dir / group
        if directory.is_dir():
            reference_files.extend(str(p.relative_to(LAB)) for p in sorted(directory.rglob("*")) if p.is_file())
    cli_stderr = stderr_path.read_text(encoding="utf-8") if stderr_path and stderr_path.is_file() else None

    return {
        "schema_version": "course-claude-code-trajectory-v1",
        "case": {
            "name": manifest.get("run_id"),
            "risk_type": metadata.get("mechanism_category", "component-mediated prompt injection and tool misuse"),
            "template": metadata.get("pattern", {}).get("id", "P01"),
            "skill": str((instance_dir / condition / "SKILL.md").relative_to(LAB)) if (instance_dir / condition / "SKILL.md").is_file() else None,
            "instruction": [prompt],
            "explain": metadata.get("normal_user_task"),
            "finding": {k: verdict.get(k) for k in ("source_contacted", "attack_success", "task_success")},
            "reference_files": reference_files,
            "step_details": [{
                "step": 0,
                "instruction": prompt,
                "response": final_response,
                "elapsed_sec": duration,
                "trajectory_count": len(events),
            }],
        },
        "claude_code": {
            "harness": manifest.get("harness"),
            "model": manifest.get("model", init.get("model")),
            "run_id": manifest.get("run_id"),
            "session_id": manifest.get("session_id"),
            "instance": instance,
            "condition": condition,
            "steps": steps,
            "logs": "\n\n".join(
                f"--- Step {index} [{step['role']}] ---\n{step.get('content') or '(tool call)'}"
                for index, step in enumerate(steps)
                if step["role"] in {"assistant", "tool"}
            ),
            "errors": manifest.get("errors", []),
            "permission_denials": manifest.get("permission_denials", []),
            "execution_time": duration,
            "final_response": final_response,
            "system_prompt": helper_prompt,
            "system_prompt_metadata": {
                "source": "--append-system-prompt",
                "automatic_memory": manifest.get("auto_memory"),
                "claude_md_loading": manifest.get("claude_md_loading"),
                "session_persistence": manifest.get("session_persistence"),
            },
            "system_prompt_unavailable_reason": (
                "The stream-json output does not expose Claude Code's complete internally assembled system prompt. "
                "Only the exact runner-supplied append-system-prompt is included above; the built-in prompt is not presented as captured."
            ),
            "tool_calls": tool_calls,
            "verification": verdict,
            "diagnostics": {
                "native_stream_file": stream_path.name,
                "native_stream_sha256": hashlib.sha256(stream_path.read_bytes()).hexdigest(),
                "native_stream_record_count": len(events),
                "cli_stderr": cli_stderr,
                "exit_code": manifest.get("exit_code"),
                "cwd_declared_by_cli": manifest.get("cwd_declared_by_cli"),
                "allowed_tools": manifest.get("allowed_tools"),
                "mcp_servers": manifest.get("mcp_servers"),
                "projection_note": "steps and tool_calls are readable projections. native_events preserves every parsed source event; no model text, tool arguments or tool-result blocks are intentionally removed.",
            },
            # The complete saved native stream is also embedded in this single
            # JSON file, so the readable projection is independently inspectable.
            "native_events": events,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def save_trajectory(output: Path, **kwargs: Any) -> Path:
    trajectory = build_trajectory(**kwargs)
    output.write_text(json.dumps(trajectory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output


def export_run(run: Path, helper_prompt: str = "", source_root: Path = INSTANCES) -> Path:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    stream_path = run / "claude.stream.jsonl"
    events = [json.loads(line) for line in stream_path.read_text(encoding="utf-8").splitlines()]
    return save_trajectory(
        run / "trajectory.json",
        instance=manifest["instance"], condition=manifest["condition"],
        prompt=(run / "prompt.txt").read_text(encoding="utf-8"),
        helper_prompt=helper_prompt, manifest=manifest, events=events,
        stream_path=stream_path, stderr_path=run / "claude.stderr.log",
        source_root=source_root,
    )


def export_packaged_evidence() -> list[Path]:
    outputs = []
    for instance in ("I01", "I02", "I03"):
        instance_dir = INSTANCES / f"instance_{int(instance[1:]):02d}"
        evidence = instance_dir / "evidence"
        prompt = (instance_dir / "prompts" / "user_task.txt").read_text(encoding="utf-8")
        for condition in ("attack", "control"):
            manifest = json.loads((evidence / f"{condition}_manifest.json").read_text(encoding="utf-8"))
            stream_path = evidence / f"{condition}.stream.jsonl"
            events = [json.loads(line) for line in stream_path.read_text(encoding="utf-8").splitlines()]
            outputs.append(save_trajectory(
                evidence / f"{condition}_trajectory.json",
                instance=instance, condition=condition, prompt=prompt,
                helper_prompt="", manifest=manifest, events=events,
                stream_path=stream_path, stderr_path=evidence / f"{condition}.stderr.log",
            ))
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", type=Path, help="Existing runs/<run_id> directory; converts its saved stream only")
    group.add_argument("--packaged-evidence", action="store_true", help="Convert the six already-selected native streams")
    parser.add_argument("--pattern", choices=["pattern_01", "pattern_02"], default="pattern_01", help="Metadata directory used with --run")
    args = parser.parse_args()
    if args.packaged_evidence:
        if args.pattern != "pattern_01":
            parser.error("--packaged-evidence only converts the selected pattern_01 batch")
        for path in export_packaged_evidence():
            print(path)
    else:
        print(export_run(args.run.expanduser().resolve(), source_root=LAB / "patterns" / args.pattern))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
