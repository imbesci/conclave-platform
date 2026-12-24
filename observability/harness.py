"""Pi Durable harness JSONL parser and cached LLM spend/token analytics."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .config import HARNESS_DIR, safe_resolve_under, scrub_obj, scrub_text

# Cache per-task lightweight summary keyed by (task_id, mtime_ns, size)
_SUMMARY_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}
_GLOBAL_CACHE: tuple[float, dict[str, Any]] | None = None


def _summarize_harness_file(task_id: str, path: Path) -> dict[str, Any]:
    st = path.stat()
    cached = _SUMMARY_CACHE.get(task_id)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]

    turns = 0
    tool_calls = 0
    tool_errors = 0
    input_tokens = 0
    output_tokens = 0
    cache_read = 0
    cache_write = 0
    total_tokens = 0
    total_cost = 0.0
    llm_duration_ms = 0
    tool_duration_ms = 0
    models: dict[str, int] = {}
    providers: dict[str, int] = {}
    conversations: set[int] = set()
    first_prompt = ""
    first_ts: int | None = None
    last_ts: int | None = None
    terminal_status: str | None = None
    terminal_reason: str | None = None

    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for w in rec.get("writes", []):
                    wt = w.get("type")
                    val = w.get("value") or {}
                    if wt == "entry":
                        cid = val.get("conversationId")
                        if isinstance(cid, int):
                            conversations.add(cid)
                        kind = val.get("kind")
                        m = (val.get("model") or [{}])[0]
                        if not isinstance(m, dict):
                            continue
                        ts = m.get("timestamp")
                        if isinstance(ts, (int, float)):
                            tsi = int(ts)
                            if first_ts is None or tsi < first_ts:
                                first_ts = tsi
                            if last_ts is None or tsi > last_ts:
                                last_ts = tsi
                        if kind == "pi.user" and not first_prompt:
                            c = m.get("content")
                            if isinstance(c, str):
                                first_prompt = scrub_text(c[:240])
                            elif isinstance(c, list):
                                txt = " ".join(
                                    x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text"
                                )
                                first_prompt = scrub_text(txt[:240])
                        elif kind == "pi.assistant":
                            turns += 1
                            model_id = str(m.get("model") or "unknown")
                            provider = str(m.get("provider") or "unknown")
                            models[model_id] = models.get(model_id, 0) + 1
                            providers[provider] = providers.get(provider, 0) + 1
                            dur = m.get("durationMs")
                            if isinstance(dur, (int, float)):
                                llm_duration_ms += int(dur)
                            usage = m.get("usage") or {}
                            if isinstance(usage, dict):
                                input_tokens += int(usage.get("input") or 0)
                                output_tokens += int(usage.get("output") or 0)
                                cache_read += int(usage.get("cacheRead") or 0)
                                cache_write += int(usage.get("cacheWrite") or 0)
                                total_tokens += int(usage.get("totalTokens") or 0)
                                cost = usage.get("cost") or {}
                                if isinstance(cost, dict):
                                    total_cost += float(cost.get("total") or 0.0)
                        elif kind == "pi.tool-result":
                            tool_calls += 1
                            if m.get("isError"):
                                tool_errors += 1
                            dur = m.get("durationMs")
                            if isinstance(dur, (int, float)):
                                tool_duration_ms += int(dur)
                    elif wt == "submission" and val.get("conversationId") == 1:
                        st_val = val.get("status")
                        if st_val:
                            terminal_status = str(st_val)
                        if val.get("reason"):
                            terminal_reason = str(val.get("reason"))
    except OSError:
        pass

    primary_model = max(models.items(), key=lambda kv: kv[1])[0] if models else None
    primary_provider = max(providers.items(), key=lambda kv: kv[1])[0] if providers else None

    summary = {
        "task_id": task_id,
        "has_harness": True,
        "size_bytes": st.st_size,
        "mtime": st.st_mtime,
        "conversations": len(conversations),
        "turns": turns,
        "tool_calls": tool_calls,
        "tool_errors": tool_errors,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read": cache_read,
        "cache_write": cache_write,
        "total_tokens": total_tokens,
        "total_cost": round(total_cost, 6),
        "llm_duration_ms": llm_duration_ms,
        "tool_duration_ms": tool_duration_ms,
        "primary_model": primary_model,
        "primary_provider": primary_provider,
        "models": models,
        "providers": providers,
        "first_prompt": first_prompt,
        "first_ts": first_ts,
        "last_ts": last_ts,
        "terminal_status": terminal_status,
        "terminal_reason": terminal_reason,
    }
    _SUMMARY_CACHE[task_id] = (st.st_mtime_ns, st.st_size, summary)
    return summary


def get_task_harness_summary(root_task_id: str) -> dict[str, Any] | None:
    if not HARNESS_DIR.exists():
        return None
    try:
        p = safe_resolve_under(HARNESS_DIR, f"{root_task_id}/main.jsonl")
    except ValueError:
        return None
    if not p.is_file():
        return None
    return _summarize_harness_file(root_task_id, p)


def get_global_llm_analytics(force: bool = False) -> dict[str, Any]:
    """Aggregate token usage, cache hit ratio, latency, and spend across all Pi Durable runs."""
    global _GLOBAL_CACHE
    now = time.time()
    if not force and _GLOBAL_CACHE and (now - _GLOBAL_CACHE[0]) < 15.0:
        return _GLOBAL_CACHE[1]

    totals = {
        "harness_tasks": 0,
        "turns": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read": 0,
        "cache_write": 0,
        "total_tokens": 0,
        "total_cost": 0.0,
        "llm_duration_ms": 0,
        "tool_duration_ms": 0,
    }
    by_model: dict[str, dict[str, Any]] = {}
    by_provider: dict[str, dict[str, Any]] = {}
    recent_costly: list[dict[str, Any]] = []

    if HARNESS_DIR.exists():
        entries = []
        for d in HARNESS_DIR.iterdir():
            if not d.is_dir():
                continue
            main = d / "main.jsonl"
            if main.is_file():
                entries.append((d.name, main))
        for tid, main in entries:
            s = _summarize_harness_file(tid, main)
            totals["harness_tasks"] += 1
            for k in (
                "turns",
                "tool_calls",
                "tool_errors",
                "input_tokens",
                "output_tokens",
                "cache_read",
                "cache_write",
                "total_tokens",
                "llm_duration_ms",
                "tool_duration_ms",
            ):
                totals[k] += s[k]
            totals["total_cost"] += s["total_cost"]
            m = s["primary_model"] or "unknown"
            prov = s["primary_provider"] or "unknown"
            bm = by_model.setdefault(
                m, {"model": m, "provider": prov, "tasks": 0, "turns": 0, "tokens": 0, "cost": 0.0}
            )
            bm["tasks"] += 1
            bm["turns"] += s["turns"]
            bm["tokens"] += s["total_tokens"]
            bm["cost"] = round(bm["cost"] + s["total_cost"], 6)
            bp = by_provider.setdefault(prov, {"provider": prov, "tasks": 0, "turns": 0, "tokens": 0, "cost": 0.0})
            bp["tasks"] += 1
            bp["turns"] += s["turns"]
            bp["tokens"] += s["total_tokens"]
            bp["cost"] = round(bp["cost"] + s["total_cost"], 6)
            if s["total_cost"] > 0 or s["turns"] > 0:
                recent_costly.append(s)

    totals["total_cost"] = round(totals["total_cost"], 6)
    denom = totals["input_tokens"] + totals["cache_read"] + totals["cache_write"]
    totals["cache_hit_pct"] = round((totals["cache_read"] / denom) * 100, 1) if denom > 0 else 0.0

    top_costly = sorted(recent_costly, key=lambda x: x["total_cost"], reverse=True)[:15]
    most_recent = sorted(recent_costly, key=lambda x: x["mtime"], reverse=True)[:15]

    res = {
        "totals": totals,
        "by_model": sorted(by_model.values(), key=lambda x: (x["cost"], x["turns"]), reverse=True),
        "by_provider": sorted(by_provider.values(), key=lambda x: (x["cost"], x["turns"]), reverse=True),
        "top_costly_tasks": top_costly,
        "recent_harness_tasks": most_recent,
    }
    _GLOBAL_CACHE = (now, res)
    return res


def parse_harness_transcript(root_task_id: str) -> dict[str, Any]:
    """Parse complete Pi Durable main.jsonl + doc-*.jsonl into structured conversations & timeline events."""
    if not HARNESS_DIR.exists():
        return {"found": False, "root_task_id": root_task_id, "conversations": [], "events": [], "docs": []}
    try:
        task_dir = safe_resolve_under(HARNESS_DIR, root_task_id)
    except ValueError as exc:
        raise ValueError("invalid task_id") from exc
    main = task_dir / "main.jsonl"
    if not main.is_file():
        return {"found": False, "root_task_id": root_task_id, "conversations": [], "events": [], "docs": []}

    convs: dict[int, dict[str, Any]] = {}
    events: list[dict[str, Any]] = []
    submissions: list[dict[str, Any]] = []
    pi_tasks: dict[int, dict[str, Any]] = {}
    doc_kinds: dict[int, dict[str, Any]] = {}

    def get_conv(cid: int) -> dict[str, Any]:
        if cid not in convs:
            convs[cid] = {
                "conversation_id": cid,
                "role": "lead" if cid == 1 else "delegate",
                "task_id": root_task_id if cid == 1 else None,
                "entries": [],
                "turns": 0,
                "tool_calls": 0,
                "tool_errors": 0,
                "total_tokens": 0,
                "total_cost": 0.0,
                "llm_duration_ms": 0,
                "tool_duration_ms": 0,
            }
        return convs[cid]

    with main.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            seq = rec.get("seq")
            for w in rec.get("writes", []):
                wt = w.get("type")
                val = w.get("value") or {}
                if wt == "document.create":
                    drec = w.get("record") or {}
                    did = drec.get("id")
                    if isinstance(did, int):
                        doc_kinds[did] = drec
                elif wt == "conversation":
                    cid = val.get("id")
                    if isinstance(cid, int):
                        c = get_conv(cid)
                        if val.get("ownership"):
                            c["ownership"] = val["ownership"]
                elif wt == "submission":
                    submissions.append({"seq": seq, **scrub_obj(val)})
                elif wt == "task":
                    tid = val.get("id")
                    if isinstance(tid, int):
                        pi_tasks[tid] = {"seq": seq, **scrub_obj(val)}
                elif wt == "entry":
                    cid = int(val.get("conversationId") or 1)
                    c = get_conv(cid)
                    kind = val.get("kind", "unknown")
                    m = (val.get("model") or [{}])[0]
                    if not isinstance(m, dict):
                        m = {}
                    entry_id = val.get("id")
                    ts = m.get("timestamp")

                    parsed: dict[str, Any] = {
                        "seq": seq,
                        "entry_id": entry_id,
                        "conversation_id": cid,
                        "kind": kind,
                        "role": m.get("role"),
                        "timestamp": ts,
                    }

                    if kind == "pi.system":
                        parsed["content"] = scrub_text(str(m.get("content") or ""))
                        sections = m.get("sections") or {}
                        parsed["sections"] = scrub_obj(sections)
                        # Extract role hint from <conclave-context>
                        ctx_sec = str(sections.get("conclave-context") or "")
                        if "Your role: " in ctx_sec:
                            role_guess = ctx_sec.split("Your role: ", 1)[1].split(".", 1)[0].strip()
                            if role_guess:
                                c["role"] = role_guess
                    elif kind == "pi.user":
                        parsed["content"] = scrub_obj(m.get("content"))
                    elif kind == "pi.assistant":
                        c["turns"] += 1
                        usage = m.get("usage") or {}
                        cost = (usage.get("cost") or {}) if isinstance(usage, dict) else {}
                        dur = int(m.get("durationMs") or 0)
                        c["llm_duration_ms"] += dur
                        c["total_tokens"] += int(usage.get("totalTokens") or 0)
                        c["total_cost"] = round(c["total_cost"] + float(cost.get("total") or 0.0), 6)

                        blocks = []
                        raw_content = m.get("content")
                        if isinstance(raw_content, str):
                            blocks.append({"type": "text", "text": scrub_text(raw_content)})
                        elif isinstance(raw_content, list):
                            for blk in raw_content:
                                if isinstance(blk, dict):
                                    btype = blk.get("type")
                                    if btype in ("text", "thinking"):
                                        blocks.append(
                                            {"type": btype, "text": scrub_text(str(blk.get("text") or blk.get("thinking") or ""))}
                                        )
                                    elif btype == "toolCall":
                                        blocks.append(
                                            {
                                                "type": "toolCall",
                                                "id": blk.get("id"),
                                                "name": blk.get("name"),
                                                "arguments": scrub_obj(blk.get("arguments")),
                                            }
                                        )
                                    else:
                                        blocks.append(scrub_obj(blk))

                        parsed.update(
                            {
                                "provider": m.get("provider"),
                                "model": m.get("model"),
                                "api": m.get("api"),
                                "stop_reason": m.get("stopReason"),
                                "duration_ms": dur,
                                "thinking_level": m.get("thinkingLevel"),
                                "usage": usage,
                                "blocks": blocks,
                            }
                        )
                    elif kind == "pi.tool-result":
                        c["tool_calls"] += 1
                        dur = int(m.get("durationMs") or 0)
                        c["tool_duration_ms"] += dur
                        is_err = bool(m.get("isError"))
                        if is_err:
                            c["tool_errors"] += 1
                        details = scrub_obj(m.get("details") or {})
                        # Link delegate child conversation to its childTaskId
                        if isinstance(details, dict) and details.get("childTaskId") and details.get("conversationId"):
                            try:
                                child_cid = int(details["conversationId"])
                                child_c = get_conv(child_cid)
                                child_c["task_id"] = details["childTaskId"]
                            except (ValueError, TypeError):
                                pass
                        raw_out = m.get("content")
                        out_text = ""
                        if isinstance(raw_out, str):
                            out_text = scrub_text(raw_out)
                        elif isinstance(raw_out, list):
                            out_text = "\n".join(
                                scrub_text(str(x.get("text", ""))) if isinstance(x, dict) else str(x)
                                for x in raw_out
                            )
                        parsed.update(
                            {
                                "tool_call_id": m.get("toolCallId"),
                                "tool_name": m.get("toolName"),
                                "duration_ms": dur,
                                "is_error": is_err,
                                "details": details,
                                "output": out_text[:12000],
                                "output_truncated": len(out_text) > 12000,
                                "output_chars": len(out_text),
                            }
                        )
                    else:
                        parsed["raw"] = scrub_obj(m)

                    c["entries"].append(parsed)
                    events.append(parsed)

    # Read doc-*.jsonl sidecars (latest state of conclave.task, conclave.seen, pi.live, etc.)
    docs_out = []
    for doc_file in sorted(task_dir.glob("doc-*.jsonl")):
        try:
            lines = doc_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if not lines:
                continue
            last = json.loads(lines[-1])
            did = last.get("payload", {}).get("id")
            meta = doc_kinds.get(did, {}) if isinstance(did, int) else {}
            content = scrub_obj(last.get("payload", {}).get("content", {}))
            if meta.get("kind") == "conclave.task":
                val = content.get("value") if isinstance(content, dict) else None
                if isinstance(val, dict):
                    cid = meta.get("scope", {}).get("conversationId")
                    if isinstance(cid, int) and cid in convs:
                        if val.get("role"):
                            convs[cid]["role"] = val["role"]
                        if val.get("taskId"):
                            convs[cid]["task_id"] = val["taskId"]
            docs_out.append(
                {
                    "file": doc_file.name,
                    "doc_id": did,
                    "kind": meta.get("kind", "unknown"),
                    "scope": meta.get("scope"),
                    "seq": last.get("seq"),
                    "content": content,
                }
            )
        except (OSError, json.JSONDecodeError, ValueError, KeyError, TypeError):
            pass

    summary = _summarize_harness_file(root_task_id, main)
    return {
        "found": True,
        "root_task_id": root_task_id,
        "summary": summary,
        "conversations": [convs[k] for k in sorted(convs)],
        "submissions": submissions,
        "docs": docs_out,
        "pi_task_count": len(pi_tasks),
    }
