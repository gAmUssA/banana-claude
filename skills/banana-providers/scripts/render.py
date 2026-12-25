#!/usr/bin/env python3
"""Plan or run one paid image request through OpenRouter.

Without --plan or --unattended this sends nothing: it prints the price and a plan,
and exits 3. With --plan the request is sent only after a person approved exactly
that plan in Banana's approval gate. With --unattended it is sent only if it fits
the budget that a person approved with budget.py. OPENROUTER_API_KEY is read from
the environment only.

Exit codes: 0 done, 1 error, 2 usage, 3 needs approval, 4 plan unknown, expired,
used or changed. The result is JSON on stdout, errors are JSON on stderr.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import calendar
import contextlib
import hashlib
import http.client
import json
import os
import re
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from decimal import ROUND_UP, Decimal
from pathlib import Path
from typing import Any, NoReturn

SKILL = Path(__file__).resolve().parents[1]
# The hook accepts only the gate copy in the banana skill, so there is no second one.
sys.path[:0] = [str(SKILL.parent / "banana/scripts"), str(SKILL / "scripts")]

import approval_gate  # noqa: E402
import budget  # noqa: E402

HOST = "openrouter.ai"
IMAGES_URL = f"https://{HOST}/api/v1/images"
KEY_ENV = "OPENROUTER_API_KEY"
TIMEOUT_SECONDS = 300
MAX_PROMPT_CHARS = 32_000
MAX_REFERENCE_BYTES = 20_000_000
MAX_RESPONSE_BYTES = 128_000_000
# An estimate can be too low, so the approval asks for this many times the estimate.
ESTIMATE_MARGIN = 2
SIGNATURES = (
    ("image/png", ".png", re.compile(rb"\x89PNG\r\n\x1a\n")),
    ("image/jpeg", ".jpg", re.compile(rb"\xff\xd8\xff")),
    ("image/webp", ".webp", re.compile(rb"RIFF.{4}WEBP", re.S)),
)
MAYBE_BILLED = (
    "It is not known whether this request was billed. Look at "
    "https://openrouter.ai/activity before you make a new plan."
)
NOT_BILLED = "OpenRouter says that it does not bill failed generations."


class RenderError(Exception):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could carry the key and the pictures to another host."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirects())


def open_url(request: urllib.request.Request) -> Any:
    return _OPENER.open(request, timeout=TIMEOUT_SECONDS)


def load_models() -> tuple[dict[str, Any], str]:
    data = json.loads((SKILL / "references/providers.json").read_text("utf-8"))
    return data["models"], data["checked"]


def model_name(text: str) -> str:
    """Resolve an alias, so that one model has one name in budgets and files."""
    for name, model in load_models()[0].items():
        if text.lower() in (name, model["id"], *model["aliases"]):
            return str(name)
    raise argparse.ArgumentTypeError(
        f"{text} is unknown. Use one of: {', '.join(load_models()[0])}"
    )


def image_type(raw: bytes) -> tuple[str, str] | None:
    for mime, extension, signature in SIGNATURES:
        if signature.match(raw):
            return mime, extension
    return None


def read_reference(name: str) -> dict[str, Any]:
    path = Path(name).expanduser().resolve()
    try:
        if not path.is_file():
            raise RenderError("invalid_reference", f"{name} is not a file.")
        with path.open("rb") as stream:
            raw = stream.read(MAX_REFERENCE_BYTES + 1)
    except OSError as exc:
        raise RenderError(
            "invalid_reference", f"Cannot read {name}: {exc.strerror}."
        ) from exc
    kind = image_type(raw)
    if kind is None:
        raise RenderError("invalid_reference", f"{name} is not PNG, JPEG or WebP.")
    if len(raw) > MAX_REFERENCE_BYTES:
        raise RenderError("invalid_reference", f"{name} is larger than 20 MB.")
    return {"path": path, "raw": raw, "mime": kind[0]}


def choose(label: str, value: str, allowed: Sequence[str]) -> str:
    if value not in allowed:
        raise RenderError(
            "unsupported_option",
            f"{label} {value} is not available for this model. Use {', '.join(allowed)}.",
        )
    return value


def price(
    model: dict[str, Any], quality: str, size: str, prompt: str, references: int
) -> tuple[Decimal, Decimal]:
    """Return the usual price and the limit for the approval, in dollars."""
    if model["pricing"] == "per_image":
        exact = Decimal(model["price_usd"][quality][size])
        return exact, exact
    rate = {name: Decimal(value) for name, value in model["token_price_usd"].items()}
    if "sizes" in model:
        # Published counts end at 1536x1024, which costs less than 1024x1024.
        # Larger sizes are scaled by area, which is this fork's own estimate.
        width, height = map(int, size.split("x"))
        scale = Decimal(1)
        if size not in model["sizes"]["1K"].values():
            scale = Decimal(width * height) / (1024 * 1024)
        tokens = model["output_tokens_1024"][quality] * scale
    else:
        tokens = Decimal(model["output_tokens"][quality][size])
    usual = (
        rate["output_image"] * tokens
        + Decimal(model.get("thinking_allowance_usd", "0"))
        # A text token is never shorter than one byte.
        + rate.get("input_text", Decimal(0)) * len(prompt.encode("utf-8"))
        + rate.get("input_image", Decimal(0))
        * model["reference_token_allowance"]
        * references
    )
    limit = (usual * ESTIMATE_MARGIN).quantize(Decimal("0.0001"), ROUND_UP)
    return usual, limit


def build(args: argparse.Namespace) -> dict[str, Any]:
    """Return the payload and the gate request. Reads files, sends nothing."""
    models, checked = load_models()
    model = models[args.model]
    prompt = args.prompt.strip()
    if not prompt or len(prompt) > MAX_PROMPT_CHARS:
        raise RenderError(
            "invalid_prompt", f"The prompt needs 1 to {MAX_PROMPT_CHARS} characters."
        )
    if len(args.reference) > model["max_references"]:
        raise RenderError(
            "too_many_references",
            f"{model['name']} takes at most {model['max_references']} references.",
        )
    references = [read_reference(name) for name in args.reference]

    payload: dict[str, Any] = {"model": model["id"], "prompt": prompt, "n": 1}
    if model["pricing"] == "per_image":
        prices = model["price_usd"]
        quality = choose(
            "quality", args.quality or model["default_quality"], list(prices)
        )
        ratio = choose("aspect ratio", args.aspect_ratio, model["aspect_ratios"])
        size = choose("resolution", args.resolution, list(prices[quality]))
        payload |= {"resolution": size, "aspect_ratio": ratio}
        shown = f"{size}, ratio {ratio}"
    elif "sizes" in model:
        quality = choose(
            "quality",
            args.quality or model["default_quality"],
            list(model["output_tokens_1024"]),
        )
        tier = choose("resolution", args.resolution, list(model["sizes"]))
        by_ratio = model["sizes"][tier]
        size = by_ratio[choose("aspect ratio", args.aspect_ratio, list(by_ratio))]
        payload["size"] = size
        shown = f"{size} pixels"
    else:
        if args.format:
            raise RenderError(
                "unsupported_option", f"{model['name']} takes no --format."
            )
        tokens = model["output_tokens"]
        quality = choose(
            "quality", args.quality or model["default_quality"], list(tokens)
        )
        ratio = choose("aspect ratio", args.aspect_ratio, model["aspect_ratios"])
        size = choose("resolution", args.resolution, list(tokens[quality]))
        payload |= {"resolution": size, "aspect_ratio": ratio}
        shown = f"{size}, ratio {ratio}"
    file_format = "the vendor's file type"
    if model["pricing"] == "per_image" or "sizes" in model:
        file_format = args.format or "png"
        payload["output_format"] = file_format
        if quality != "standard":  # The name for models without a quality setting.
            payload["quality"] = quality
    payload["provider"] = {
        "only": [model["provider_slug"]],
        "allow_fallbacks": False,
    }
    if args.data_policy == "zdr":
        payload["provider"]["zdr"] = True
    elif args.data_policy == "deny":
        payload["provider"]["data_collection"] = "deny"

    usual, limit = price(model, quality, size, prompt, len(references))
    estimated = model["pricing"] != "per_image"
    verb = "edit" if references else "generate"
    output = Path(args.output_dir).expanduser().resolve()
    base = Path.cwd().resolve()
    policy = {
        "deny": "only a provider that does not train on the data; it may keep the data",
        "zdr": "only a provider that keeps no data",
        "allow": "the provider may keep the data and train on it",
    }[args.data_policy]
    details = [
        f"model: {model['name']} ({model['id']})",
        f"sends to: OpenRouter, which passes it to {model['provider_name']}",
        f"size: {shown}, quality {quality}, {file_format}",
        f"saves to: {output}",
        f"prompt: {prompt}",
    ]
    for number, reference in enumerate(references, start=1):
        path = reference["path"]
        outside = (
            "" if path.is_relative_to(base) else " from OUTSIDE the working folder"
        )
        name = str(path).replace("'", "\\'")
        details.append(
            f"sends reference {number}{outside}: '{name}' "
            f"({len(reference['raw'])} bytes)"
        )
    details.append(f"data: {policy}")
    if estimated:
        details.append(
            "cost: an ESTIMATE. The provider bills by tokens and gives no maximum. "
            "Only the credit limit of your OpenRouter key is a hard stop"
        )
        action = f"{verb} 1 picture, usually about ${usual:.4f}, limit is an ESTIMATE"
    else:
        action = f"{verb} 1 picture, list price ${usual}"
    details.append(f"prices checked: {checked}")

    # Pictures go in as hashes, so the plan holds none of their content.
    hashes = [hashlib.sha256(item["raw"]).hexdigest() for item in references]
    gate = {
        "app": "banana-providers",
        "action": action,
        "target": HOST,
        "items": 1,
        "max_cost_usd": str(limit),
        "details": details,
        "params": {
            "request": {key: payload[key] for key in payload if key != "prompt"},
            "references": hashes,
            "output": str(output),
        },
        "inputs": {"prompt": prompt},
    }
    if references:
        payload["input_references"] = [
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{item['mime']};base64,"
                    + base64.b64encode(item["raw"]).decode("ascii")
                },
            }
            for item in references
        ]
    return {
        "payload": payload,
        "gate": gate,
        "alias": args.model,
        "model": model,
        "output": output,
        "usual": usual,
        "limit": limit,
        "estimated": estimated,
        "reference_sha256": hashes,
    }


def read_key() -> str:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise RenderError("missing_key", f"{KEY_ENV} is not set. Nothing was sent.")
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise RenderError("invalid_key", f"{KEY_ENV} holds characters no key has.")
    return key


def prepare_output(folder: Path) -> None:
    """Find out before the paid call that the picture can be saved."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError as exc:
        raise RenderError(
            "output_unavailable",
            f"Cannot write to {folder}: {exc.strerror}. Nothing was sent.",
        ) from exc


def http_failure(exc: urllib.error.HTTPError, key: str) -> RenderError:
    try:
        body = exc.read(64_000)
    except (OSError, http.client.HTTPException):
        body = b""
    finally:
        exc.close()
    message, source = "", ""
    try:
        error = json.loads(body)["error"]
        message = str(error.get("message") or "")
        source = str((error.get("metadata") or {}).get("limit_source") or "")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    hints = {
        400: "The request was refused as invalid.",
        401: f"OpenRouter refused the key in {KEY_ENV}.",
        402: "The OpenRouter balance does not cover this request.",
        403: "OpenRouter refused: the key limit is used up or access is blocked.",
        404: "No provider matches the model and the data policy.",
        429: "Too many requests. Wait before you make a new plan.",
    }
    if 300 <= exc.code < 400:
        hint = "OpenRouter answered with a redirect, which is never followed."
    else:
        hint = hints.get(exc.code, "The generation failed.")
    safe = approval_gate.clean(message.replace(key, "[key]"), 300)
    return RenderError(
        "provider_error",
        f"{hint} {NOT_BILLED}",
        http_status=exc.code,
        limit_source=approval_gate.clean(source.replace(key, "[key]"), 60) or None,
        untrusted_provider_message=safe or None,
    )


def send(payload: dict[str, Any], key: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Send one request, once. Return the answer and the two useful headers."""
    request = urllib.request.Request(
        IMAGES_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "banana-providers",
        },
        method="POST",
    )
    try:
        with open_url(request) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            headers = {
                "generation_id": response.headers.get("X-Generation-Id"),
                "provider_name": response.headers.get("X-Provider-Name"),
            }
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("answer too large")
        answer = json.loads(raw)
        if not isinstance(answer, dict):
            raise ValueError("not an object")
    except urllib.error.HTTPError as exc:
        raise http_failure(exc, key) from exc
    except KeyboardInterrupt as exc:
        raise RenderError("interrupted", f"Stopped. {MAYBE_BILLED}") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise RenderError(
            "network_error", f"No complete answer arrived. {MAYBE_BILLED}"
        ) from exc
    except (ValueError, RecursionError) as exc:
        raise RenderError(
            "malformed_response", f"The answer was not usable. {MAYBE_BILLED}"
        ) from exc
    return answer, headers


def write_new(folder: Path, name: str, data: bytes) -> Path:
    """Write a new file. A paid picture that does not fit there goes to a temp folder."""
    for place in (folder, None):
        try:
            target = (
                place or Path(tempfile.mkdtemp(prefix="banana-providers-"))
            ) / name
            with target.open("xb") as stream:
                stream.write(data)
            return target
        except OSError as exc:
            problem = exc
    raise RenderError(
        "save_failed",
        f"The picture was generated and billed, but not saved: {problem.strerror}.",
    )


def save(
    job: dict[str, Any], answer: dict[str, Any], headers: dict[str, Any]
) -> dict[str, Any]:
    try:
        raw = base64.b64decode(answer["data"][0]["b64_json"], validate=True)
    except (KeyError, IndexError, TypeError, ValueError, binascii.Error) as exc:
        raise RenderError(
            "no_image",
            f"The answer holds no picture. {MAYBE_BILLED}",
            generation_id=headers["generation_id"],
        ) from exc
    kind = image_type(raw)
    digest = hashlib.sha256(raw).hexdigest()
    stem = f"{job['alias']}-{time.strftime('%Y%m%d-%H%M%S')}-{digest[:8]}"
    image = write_new(job["output"], stem + (kind[1] if kind else ".bin"), raw)

    usage = answer.get("usage")
    cost = usage.get("cost") if isinstance(usage, dict) else None
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        cost = None
    elif not 0 <= cost < 1000:  # Also false for NaN.
        cost = None
    approved = job["model"]["provider_name"]
    warnings = []
    if kind is None:
        warnings.append(
            "The file is not PNG, JPEG or WebP. Do not open it as a picture."
        )
    if image.parent != job["output"]:
        warnings.append("The output folder failed, so the file is in a temp folder.")
    if headers["provider_name"] != approved:
        warnings.append(f"The answer does not confirm that {approved} served it.")
    if cost is None:
        warnings.append("The answer names no cost. See https://openrouter.ai/activity.")
    elif Decimal(str(cost)) > job["limit"]:
        warnings.append("The cost is above the approved limit. Tell the user.")
    if len(answer["data"]) > 1:
        warnings.append(
            "The answer held more than one picture. Only the first is saved."
        )
    receipt = {
        "status": "done",
        "image": str(image),
        "sha256": digest,
        "mime_type": kind[0] if kind else None,
        "requested_model": job["model"]["id"],
        "provider": headers["provider_name"],
        "generation_id": headers["generation_id"],
        "cost_usd": cost,
        "approved_limit_usd": str(job["limit"]),
        "prompt_sha256": hashlib.sha256(
            job["payload"]["prompt"].encode("utf-8")
        ).hexdigest(),
        "reference_sha256": job["reference_sha256"],
        "visual_review_status": "needs_review",
        "warnings": warnings,
    }
    try:
        path = write_new(
            image.parent, stem + ".json", json.dumps(receipt, indent=2).encode("utf-8")
        )
        receipt["receipt"] = str(path)
    except RenderError:
        warnings.append("The picture is saved, but its receipt is not.")
    return receipt


def check_prices(only: str | None = None) -> dict[str, Any]:
    """Compare the catalog with OpenRouter's public list. Free, needs no key."""
    models, checked = load_models()
    if only:
        models = {only: models[only]}
    differences = []
    for alias, model in models.items():
        try:
            with open_url(urllib.request.Request(model["source"])) as response:
                record = json.loads(response.read(1_000_000))
            endpoint = next(
                item
                for item in record["endpoints"]
                if item["provider_tag"] == model["provider_slug"]
            )
            live = {
                item.get("variant") or item["billable"]: Decimal(str(item["cost_usd"]))
                for item in endpoint["pricing"]
            }
        except (OSError, http.client.HTTPException, LookupError, ValueError) as exc:
            raise RenderError("check_failed", f"Cannot check {alias}.") from exc
        except (StopIteration, TypeError) as exc:
            raise RenderError(
                "check_failed", f"{alias} is not offered as the catalog says."
            ) from exc
        if model["pricing"] == "per_image":
            ours = {
                f"{quality}_{size.lower()}".removeprefix("standard_"): Decimal(value)
                for quality, sizes in model["price_usd"].items()
                for size, value in sizes.items()
            }
        else:
            ours = {k: Decimal(v) for k, v in model["token_price_usd"].items()}
        for name in sorted(ours.keys() | live.keys()):
            if ours.get(name) != live.get(name):
                differences.append(
                    f"{alias} {name}: catalog {ours.get(name)}, live {live.get(name)}"
                )
    return {
        "status": "different" if differences else "current",
        "catalog_checked": checked,
        "differences": differences,
        "new_models": [] if only else new_models(),
    }


def new_models() -> list[str]:
    """Models of the same vendors that came out after the catalog was checked."""
    models, checked = load_models()
    vendors = {model["id"].split("/")[0] for model in models.values()}
    since = calendar.timegm(time.strptime(checked, "%Y-%m-%d"))
    try:
        with open_url(urllib.request.Request(IMAGES_URL + "/models")) as response:
            listed = json.loads(response.read(20_000_000))["data"]
        return sorted(
            item["id"]
            for item in listed
            if item["id"].split("/")[0] in vendors and item["created"] >= since
        )
    except (
        OSError,
        http.client.HTTPException,
        LookupError,
        TypeError,
        ValueError,
    ) as exc:
        raise RenderError("check_failed", "Cannot read the model list.") from exc


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Plan or run one paid image request through OpenRouter",
        epilog="Exit codes: 0 done, 1 error, 2 usage, 3 needs approval, "
        "4 plan unknown, expired, used or changed.",
        allow_abbrev=False,
    )
    what = result.add_mutually_exclusive_group(required=True)
    what.add_argument("--prompt")
    what.add_argument(
        "--check-prices",
        action="store_true",
        help="compare the stored prices with OpenRouter; free, needs no key",
    )
    result.add_argument("--model", type=model_name, help="see providers.json")
    result.add_argument("--aspect-ratio", default="1:1")
    result.add_argument("--resolution", default="1K")
    result.add_argument("--quality")
    result.add_argument("--format", choices=["png", "jpeg"])
    result.add_argument("--reference", action="append", default=[], metavar="FILE")
    result.add_argument(
        "--data-policy",
        choices=["deny", "zdr", "allow"],
        default="deny",
        help="deny: no training on the data (default); zdr: no storage either",
    )
    result.add_argument("--output-dir", default="banana-output")
    how = result.add_mutually_exclusive_group()
    approval_gate.add_plan_argument(how)
    how.add_argument(
        "--unattended",
        action="store_true",
        help="send now if it fits the budget that a person set with budget.py",
    )
    return result


def run_unattended(job: dict[str, Any], references: int) -> dict[str, Any]:
    """Send within the budget. Anything unclear counts as spent."""
    if job["payload"]["provider"].keys().isdisjoint({"data_collection", "zdr"}):
        raise RenderError("budget", "An unattended run cannot use --data-policy allow.")
    key = read_key()
    prepare_output(job["output"])
    # Nobody looks at the price now, so a changed one stops the run.
    prices = check_prices(job["alias"])
    if prices["differences"]:
        raise RenderError(
            "price_changed",
            "The stored prices are out of date. Nothing was sent.",
            differences=prices["differences"],
        )
    run = budget.reserve(job["alias"], job["limit"], references)
    try:
        result = finish(job, key)
    except RenderError as exc:
        if exc.code == "provider_error":
            with contextlib.suppress(budget.BudgetError):  # Then it stays reserved.
                budget.settle(run, Decimal(0))
        raise
    cost = result["cost_usd"]
    try:
        result["budget_left_usd"] = budget.settle(
            run, job["limit"] if cost is None else Decimal(str(cost))
        )
    except budget.BudgetError as exc:
        result["warnings"].append(f"The budget was not updated: {exc}")
    return result


def finish(job: dict[str, Any], key: str) -> dict[str, Any]:
    answer, headers = send(job["payload"], key)
    for stop in (signal.SIGINT, signal.SIGTERM):  # The picture is paid for.
        signal.signal(stop, signal.SIG_IGN)
    return save(job, answer, headers)


def _stop(_signal: int, _frame: object) -> NoReturn:
    raise KeyboardInterrupt


def main() -> int:
    signal.signal(signal.SIGTERM, _stop)
    cli = parser()
    args = cli.parse_args()
    if not args.check_prices and not args.model:
        cli.error("--model is required with --prompt")
    try:
        if args.check_prices:
            result = check_prices()
        elif args.unattended:
            result = run_unattended(build(args), len(args.reference))
        else:
            job = build(args)
            key = ""
            if args.plan:  # Both before the gate, which uses up the approval.
                key = read_key()
                prepare_output(job["output"])
            approval_gate.gate_or_exit(args.plan, **job["gate"])
            result = finish(job, key)
        print(json.dumps(result, indent=2))
        return 0
    except budget.BudgetError as exc:
        document = {"error": "budget", "message": f"{exc} Nothing was sent."}
        print(json.dumps(document, indent=2), file=sys.stderr)
        return 1
    except RenderError as exc:
        document = {"error": exc.code, "message": str(exc), **exc.details}
        print(json.dumps(document, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
