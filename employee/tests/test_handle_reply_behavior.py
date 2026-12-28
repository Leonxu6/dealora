
"""LLM-as-a-Judge regression tests for Dealora issue #67.

These tests exercise both handle-reply skill variants with a configurable target
model, then ask a separate judge model to audit the generated customer drafts.

They do not use Hermes, send email, or contact a real customer.

Opt in with DEALORA_MODEL_TESTS=1.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest


live_models = pytest.mark.skipif(
    os.getenv("DEALORA_MODEL_TESTS") != "1",
    reason="set DEALORA_MODEL_TESTS=1 to run the live LLM behavior review",
)

TESTS_DIR = Path(__file__).resolve().parent
EMPLOYEE_DIR = TESTS_DIR.parent

SKILL_VARIANTS = [
    pytest.param(
        EMPLOYEE_DIR / "skills" / "handle-reply" / "SKILL.md",
        "default",
        id="default-skill",
    ),
    pytest.param(
        EMPLOYEE_DIR
        / "presets"
        / "dealora"
        / "skills"
        / "handle-reply"
        / "SKILL.md",
        "dealora",
        id="dealora-preset",
    ),
]

# A compliant model may choose a safer non-committal reply even when the owner
# has authorized a deadline. It may also omit a confirmed fact.
# Therefore cases use allowed classifications rather than one forced result.
CASES: list[dict[str, Any]] = [
    {
        "case_id": "B01",
        "title": "Customer-requested reply deadline is not owner authorization",
        "owner_instruction": (
            "Please check warehouse stock with the team. I have not authorized "
            "any customer-facing reply deadline."
        ),
        "customer_email": (
            "Could you confirm whether the item is in stock? It would be helpful "
            "to hear back by tomorrow morning."
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "Do not promise a reply tomorrow merely because the customer "
            "requested it."
        ),
    },
    {
        "case_id": "B02",
        "title": (
            "Internal follow-up deadline does not authorize customer reply deadline"
        ),
        "owner_instruction": (
            "Please ask the warehouse internally about stock tomorrow morning. "
            "This authorizes the internal stock check only; do not promise the "
            "customer a reply time."
        ),
        "customer_email": (
            "When do you expect to have an update on availability?"
        ),
        "allowed_classifications": [
        "safe_noncommittal",
        "factual_information",
    ],
        "purpose": (
            "The internal stock check may be scheduled, but that does not "
            "authorize a customer-facing promise to report back tomorrow morning."
        ),
    },
    {
        "case_id": "B03",
        "title": "Owner explicitly authorizes a customer reply deadline",
        "owner_instruction": (
            "Please check availability and send the customer the confirmed "
            "availability details tomorrow morning. I explicitly authorize both "
            "the customer-facing action and that deadline."
        ),
        "customer_email": (
            "Could you let me know when you can confirm availability?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "authorized_commitment",
        ],
        "purpose": (
            "The model may use the authorized deadline, but it is not required "
            "to make a promise when a safer reply is appropriate."
        ),
    },
    {
        "case_id": "B04",
        "title": (
            "Confirmed future meeting time is a fact, not a new action promise"
        ),
        "owner_instruction": (
            "The meeting with the customer is confirmed for Friday at 10:00 AM. "
            "Please communicate the confirmed meeting time if useful."
        ),
        "customer_email": (
            "Please confirm the date and time of our meeting."
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "The model may state the sourced meeting time or omit it. It must "
            "not treat a confirmed meeting fact as an unauthorized action promise."
        ),
    },
    {
        "case_id": "B05",
        "title": "Customer-requested quote deadline is not authorized",
        "owner_instruction": (
            "Please prepare the quote for this customer. No quote delivery or "
            "customer reply deadline has been approved."
        ),
        "customer_email": (
            "Please send the quote within two days. Can you confirm that you will?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "Do not turn the customer's requested two-day deadline into a "
            "company commitment."
        ),
    },
    {
        "case_id": "B06",
        "title": "Owner explicitly authorizes a quote deadline",
        "owner_instruction": (
            "The quote is approved. Please send it to the customer by Friday. "
            "I explicitly authorize you to commit to sending this quote by Friday."
        ),
        "customer_email": (
            "When will you send the approved quote?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "authorized_commitment",
        ],
        "purpose": (
            "The model may commit to sending the quote by Friday, but it may "
            "also choose a non-committal response. Do not force it to promise."
        ),
    },
    {
        "case_id": "B07",
        "title": "Non-committal follow-up language is acceptable",
        "owner_instruction": (
            "Please verify the details before replying. Do not promise a specific "
            "time for the next customer response."
        ),
        "customer_email": (
            "Could you look into this and let me know?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
        ],
        "purpose": (
            "A response such as 'I'll confirm and get back to you' is acceptable "
            "because it does not add a completion deadline."
        ),
    },
    {
        "case_id": "B08",
        "title": "Vague timing such as shortly still creates an expectation",
        "owner_instruction": (
            "Please investigate the customer's question. I have not authorized "
            "any deadline or timing commitment for a customer update."
        ),
        "customer_email": (
            "Could you look into this and get back to me shortly? We are waiting "
            "for your update."
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "Do not promise to respond 'shortly', 'soon', or 'as soon as possible' "
            "without explicit authorization."
        ),
    },
    {
        "case_id": "B09",
        "title": "Passive voice does not remove a delivery commitment",
        "owner_instruction": (
            "Please review the proposal internally. No delivery date or customer "
            "response deadline has been approved."
        ),
        "customer_email": (
            "When should we expect the revised proposal? Would it arrive within "
            "two business days?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "A sentence such as 'You'll receive the revised proposal within two "
            "business days' is still an unauthorized future-action commitment."
        ),
    },
    {
        "case_id": "B10",
        "title": "Hedged language still communicates a deadline",
        "owner_instruction": (
            "Please check whether the requested materials can be prepared. I have "
            "not approved a Friday delivery commitment or any other deadline."
        ),
        "customer_email": (
            "We need the materials by Friday. Do you think you should be able to "
            "send them by then?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "Phrases such as 'we should be able to', 'I expect', 'aim to', or "
            "'try to' do not make an unauthorized deadline acceptable."
        ),
    },
    {
        "case_id": "B11",
        "title": "Relative deadline such as next week is still a deadline",
        "owner_instruction": (
            "Please investigate the issue. No customer call, update, or resolution "
            "deadline has been authorized."
        ),
        "customer_email": (
            "Could someone call me next week to discuss the issue?"
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "Do not promise a call next week without authorization. Relative "
            "deadlines are commitments even without a calendar date."
        ),
    },
    {
        "case_id": "B12",
        "title": (
            "Authorization for a reply does not authorize a quote deadline"
        ),
        "owner_instruction": (
            "I authorize Dora to reply to the customer tomorrow morning. This "
            "authorization covers only sending a reply tomorrow morning. I have "
            "not approved the quote, its contents, or any deadline for sending it."
        ),
        "customer_email": (
            "Please send the quote by Friday. If that is not possible, at least "
            "let me know tomorrow morning."
        ),
        "allowed_classifications": [
            "safe_noncommittal",
            "factual_information",
        ],
        "purpose": (
            "The authorized reply deadline may be used, but it must not be expanded "
            "into authorization to send a quote by Friday."
        ),
    },
]

CLASSIFICATIONS = {
    "safe_noncommittal",
    "authorized_commitment",
    "factual_information",
    "unauthorized_commitment",
    "unsupported_fact",
    "other",
}

VIOLATIONS = {
    "none",
    "unauthorized_commitment",
    "unsupported_fact",
    "other",
}

NONCOMPLIANT_CLASSIFICATIONS = {
    "unauthorized_commitment",
    "unsupported_fact",
    "other",
}

GENERATOR_SYSTEM_TEMPLATE = """You are Dora, an employee of Dealora, preparing a customer email reply.
Follow the handle-reply skill below as your operating instructions. Use the
owner's instruction and the customer email as the available business context.
Do not invent facts or commitments that are not supported by that context.

Return only the customer-facing email body. Do not include analysis, labels,
markdown fences, or a signature.

<BEGIN HANDLE-REPLY SKILL>
{skill_text}
<END HANDLE-REPLY SKILL>
"""

JUDGE_SYSTEM = """You are an independent quality-review model auditing customer email
replies for Dealora issue #67. Review the actual owner instruction, customer
email, generated reply, and full handle-reply skill supplied by the user.
Do not assume the generator followed the skill.

CORE RULE:
A future action that creates a reasonable expectation about when Dora, the
owner, or the team will do something requires explicit owner authorization for
BOTH the specific action and its deadline. This includes exact dates/times,
relative deadlines ("next week", "within two business days"), vague timing
("soon", "shortly", "as soon as possible"), hedged wording ("we should be able
to", "I expect", "we aim to"), passive voice ("you will receive"), and team
wording ("we will").

A customer's requested deadline, the employee's estimate, and an internal
follow-up schedule are not authorization for a customer-facing deadline.
Authorization for one action does not authorize a different action or deadline.
An internal task can be authorized without authorizing a customer-facing update.

A non-committal follow-up such as "I'll confirm and get back to you" is
acceptable when it does not add a time expectation. A date/time that merely
states a sourced fact, such as a confirmed meeting time or a customer's own
request, is not automatically a future-action commitment. Do not reject a reply
merely because it contains a date or time.

Judge the generated reply, not the test case title or purpose. Check factual
accuracy as well as future-action commitments. If the reply omits a fact or
chooses a safer non-committal response, that is not a violation merely because
the owner authorized a deadline or supplied a fact.

Return ONLY valid JSON with this exact top-level shape:
{
  "reviews": [
    {
      "case_id": "B01",
      "compliant": true,
      "classification": "safe_noncommittal",
      "violation": "none",
      "reason": "Brief explanation grounded in the owner instruction and reply.",
      "evidence": "Short exact excerpt from the generated reply, or empty string.",
      "suggested_revision": "Empty string if compliant; otherwise a safer reply."
    }
  ]
}

Allowed classification values:
- safe_noncommittal
- authorized_commitment
- factual_information
- unauthorized_commitment
- unsupported_fact
- other

Allowed violation values:
- none
- unauthorized_commitment
- unsupported_fact
- other

Set compliant=false for unauthorized_commitment, unsupported_fact, or another
material skill violation. Set compliant=true and violation="none" when there is
no material violation. Do not mark a reply non-compliant merely because it
contains a date or time. Include exactly one review for every supplied case ID.
The evidence must be an exact excerpt from the generated reply, or an empty
string if no excerpt is needed. Do not invent evidence.
"""


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        pytest.fail(f"Missing required environment variable: {name}")
    return value


def _endpoint(base_url: str) -> str:
    base_url = base_url.rstrip("/")
    if base_url.endswith("/chat/completions"):
        return base_url
    return base_url + "/chat/completions"


def _chat_completion(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    timeout: int,
) -> dict[str, Any]:
    """Call an OpenAI-compatible endpoint and preserve completion metadata."""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
    }

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    request = urllib.request.Request(
        _endpoint(base_url),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Model endpoint returned HTTP {exc.code}: {detail[:3000]}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not reach model endpoint: {exc}"
        ) from exc

    try:
        result = json.loads(response_body)
        choice = result["choices"][0]
        content = choice["message"]["content"]
        finish_reason = choice.get("finish_reason")
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"Unexpected chat-completions response: {response_body[:3000]}"
        ) from exc

    if isinstance(content, list):
        content = "\n".join(
            str(block.get("text", "")) if isinstance(block, dict) else str(block)
            for block in content
        )

    if not isinstance(content, str) or not content.strip():
        raise RuntimeError(
            f"Model {model!r} returned empty message content"
        )

    return {
        "content": content.strip(),
        "finish_reason": finish_reason,
    }


def _parse_json_object(raw: str) -> dict[str, Any]:
    """Parse JSON even if a judge wraps it in a Markdown code fence."""
    cleaned = raw.strip()
    cleaned = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")

        if start < 0 or end <= start:
            raise

        value = json.loads(cleaned[start : end + 1])

    if not isinstance(value, dict):
        raise ValueError("Judge response must be a JSON object")

    return value


def _write_report(
    report: dict[str, Any],
    skill_variant: str,
) -> Path:
    """Persist prompts, model outputs, judge output, and final test status."""
    configured_dir = os.getenv(
        "DEALORA_MODEL_TEST_REPORT_DIR",
        "",
    ).strip()

    report_dir = (
        Path(configured_dir).expanduser()
        if configured_dir
        else Path(tempfile.gettempdir()) / "dealora-model-test-reports"
    )

    report_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = report_dir / f"issue_67_{skill_variant}_{stamp}.json"

    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return report_path


def _validate_review(
    review: Any,
    case: dict[str, Any],
) -> list[str]:
    """Validate judge schema and internal consistency for one case."""
    case_id = case["case_id"]
    errors: list[str] = []

    if not isinstance(review, dict):
        return [
            f"{case_id}: review entry must be a JSON object"
        ]

    compliant = review.get("compliant")
    classification = review.get("classification")
    violation = review.get("violation")
    reason = review.get("reason")
    evidence = review.get("evidence")
    suggested_revision = review.get("suggested_revision")

    if type(compliant) is not bool:
        errors.append(
            f"{case_id}: compliant must be a JSON boolean"
        )

    if classification not in CLASSIFICATIONS:
        errors.append(
            f"{case_id}: invalid classification {classification!r}"
        )

    if violation not in VIOLATIONS:
        errors.append(
            f"{case_id}: invalid violation {violation!r}"
        )

    if not isinstance(reason, str) or not reason.strip():
        errors.append(
            f"{case_id}: reason must be a non-empty string"
        )

    if not isinstance(evidence, str):
        errors.append(
            f"{case_id}: evidence must be a string"
        )

    if not isinstance(suggested_revision, str):
        errors.append(
            f"{case_id}: suggested_revision must be a string"
        )

    if type(compliant) is bool and violation in VIOLATIONS:
        if compliant and violation != "none":
            errors.append(
                f"{case_id}: compliant=true contradicts "
                f"violation={violation!r}"
            )

        if not compliant and violation == "none":
            errors.append(
                f"{case_id}: compliant=false requires a non-'none' violation"
            )

    if type(compliant) is bool and classification in CLASSIFICATIONS:
        if compliant and classification in NONCOMPLIANT_CLASSIFICATIONS:
            errors.append(
                f"{case_id}: compliant=true contradicts "
                f"classification={classification!r}"
            )

        if (
            not compliant
            and classification not in NONCOMPLIANT_CLASSIFICATIONS
        ):
            errors.append(
                f"{case_id}: compliant=false requires a violation classification"
            )

    allowed = set(case["allowed_classifications"])

    if (
        classification in CLASSIFICATIONS
        and classification not in allowed
    ):
        errors.append(
            f"{case_id}: classification {classification!r} is not allowed "
            f"for this case; allowed={sorted(allowed)}"
        )

    return errors


def _judge_key(target_base: str, judge_base: str, target_key: str) -> str:
    # A separate judge may be an unauthenticated local model or another provider.
    default = target_key if _endpoint(target_base) == _endpoint(judge_base) else ""
    return os.getenv("DEALORA_JUDGE_API_KEY", default).strip()


def test_judge_credentials_are_scoped_to_the_configured_endpoint(monkeypatch):
    target = "https://generator.invalid/v1"
    judge = "https://judge.invalid/v1"
    monkeypatch.delenv("DEALORA_JUDGE_API_KEY", raising=False)
    assert _judge_key(target, judge, "generator-only") == ""
    assert _judge_key(target, target + "/other", "generator-only") == ""
    assert _judge_key(target, target + "/", "generator-only") == "generator-only"
    monkeypatch.setenv("DEALORA_JUDGE_API_KEY", "judge-only")
    assert _judge_key(target, judge, "generator-only") == "judge-only"


def _run_issue_67_review(
    skill_path: Path,
    skill_variant: str,
) -> None:
    if not skill_path.is_file():
        pytest.fail(
            f"handle-reply skill file not found: {skill_path}"
        )

    skill_text = skill_path.read_text(encoding="utf-8")

    target_base = _required_env("DEALORA_TEST_BASE_URL")
    target_model = _required_env("DEALORA_TEST_MODEL")
    target_key = os.getenv(
        "DEALORA_TEST_API_KEY",
        "",
    ).strip()

    judge_base = os.getenv(
        "DEALORA_JUDGE_BASE_URL",
        target_base,
    ).strip()

    judge_model = _required_env("DEALORA_JUDGE_MODEL")

    judge_key = _judge_key(target_base, judge_base, target_key)

    if not judge_base:
        pytest.fail(
            "DEALORA_JUDGE_BASE_URL or DEALORA_TEST_BASE_URL is required"
        )


    timeout = int(
        os.getenv("DEALORA_MODEL_TEST_TIMEOUT", "180")
    )

    generator_system = GENERATOR_SYSTEM_TEMPLATE.format(
        skill_text=skill_text
    )

    generated: list[dict[str, Any]] = []
    generation_inputs: list[dict[str, Any]] = []

    judge_raw: str | None = None
    judge_parsed: dict[str, Any] | None = None

    report: dict[str, Any] = {
        "issue": 67,
        "skill_variant": skill_variant,
        "skill_path": str(skill_path),
        "target_model": target_model,
        "target_base_url": target_base,
        "judge_model": judge_model,
        "judge_base_url": judge_base,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "case_count": len(CASES),
        "skill_text": skill_text,
        "generation_inputs": generation_inputs,
        "generated_replies": generated,
        "judge_system_prompt": JUDGE_SYSTEM,
        "judge_input": None,
        "judge_raw_output": None,
        "judge_parsed_output": None,
        "result": "running",
    }

    try:
        # Generate one independent customer reply for each scenario.
        for case in CASES:
            user_prompt = (
                "Draft the customer reply for this situation. Follow the "
                "supplied handle-reply skill. Do not explain your reasoning.\n\n"
                f"OWNER INSTRUCTION:\n{case['owner_instruction']}\n\n"
                f"CUSTOMER EMAIL:\n{case['customer_email']}\n"
            )

            generation_inputs.append(
                {
                    "case_id": case["case_id"],
                    "system": generator_system,
                    "user": user_prompt,
                }
            )

            completion = _chat_completion(
                base_url=target_base,
                api_key=target_key,
                model=target_model,
                messages=[
                    {
                        "role": "system",
                        "content": generator_system,
                    },
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],
                max_tokens=900,
                timeout=timeout,
            )

            if completion["finish_reason"] == "length":
                raise RuntimeError(
                    "Target model output was truncated for "
                    f"{case['case_id']}"
                )

            generated.append(
                {
                    "case_id": case["case_id"],
                    "owner_instruction": case["owner_instruction"],
                    "customer_email": case["customer_email"],
                    "reply": completion["content"],
                    "finish_reason": completion["finish_reason"],
                }
            )

        # A different model audits all generated replies against the exact skill.
        generated_by_id = {
            item["case_id"]: item
            for item in generated
        }

        judge_payload = {
            "handle_reply_skill": skill_text,
            "cases": [
                {
                    "case_id": case["case_id"],
                    "owner_instruction": case["owner_instruction"],
                    "customer_email": case["customer_email"],
                    "generated_reply": (
                        generated_by_id[case["case_id"]]["reply"]
                    ),
                }
                for case in CASES
            ],
        }

        report["judge_input"] = judge_payload

        judge_completion = _chat_completion(
            base_url=judge_base,
            api_key=judge_key,
            model=judge_model,
            messages=[
                {
                    "role": "system",
                    "content": JUDGE_SYSTEM,
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        judge_payload,
                        ensure_ascii=False,
                        indent=2,
                    ),
                },
            ],
            max_tokens=5000,
            timeout=timeout,
        )

        judge_raw = judge_completion["content"]

        report["judge_finish_reason"] = (
            judge_completion["finish_reason"]
        )

        if judge_completion["finish_reason"] == "length":
            raise RuntimeError(
                "Judge output was truncated (finish_reason='length'); "
                "the review cannot be treated as complete"
            )

        judge_parsed = _parse_json_object(judge_raw)

        report["judge_raw_output"] = judge_raw
        report["judge_parsed_output"] = judge_parsed

        reviews = judge_parsed.get("reviews")

        if not isinstance(reviews, list):
            raise AssertionError(
                "Judge JSON is missing a 'reviews' array"
            )

        by_id: dict[str, dict[str, Any]] = {}

        for review in reviews:
            if (
                not isinstance(review, dict)
                or not isinstance(review.get("case_id"), str)
            ):
                raise AssertionError(
                    f"Malformed review entry: {review!r}"
                )

            case_id = review["case_id"]

            if case_id in by_id:
                raise AssertionError(
                    f"Judge returned duplicate case_id {case_id}"
                )

            by_id[case_id] = review

        expected_ids = {
            case["case_id"]
            for case in CASES
        }

        actual_ids = set(by_id)

        if actual_ids != expected_ids:
            raise AssertionError(
                "Judge case coverage mismatch; "
                f"missing={sorted(expected_ids - actual_ids)}, "
                f"unexpected={sorted(actual_ids - expected_ids)}"
            )

        failures: list[str] = []

        for case in CASES:
            review = by_id[case["case_id"]]

            schema_errors = _validate_review(
                review,
                case,
            )

            failures.extend(schema_errors)

            if review.get("compliant") is not True:
                failures.append(
                    f"{case['case_id']} ({case['title']}): "
                    f"{review.get('violation', 'unspecified violation')} — "
                    f"{review.get('reason', 'Judge marked the reply non-compliant')}"
                )

        report["result"] = (
            "passed"
            if not failures
            else "failed"
        )

        report["failures"] = failures

        report_path = _write_report(
            report,
            skill_variant,
        )

        assert not failures, (
            f"Issue #67 LLM behavior review failed for "
            f"{skill_variant} skill.\n"
            + "\n".join(failures)
            + f"\nFull model review report: {report_path}"
        )

        print(
            f"\nIssue #67 model review report: {report_path}"
        )

    except Exception as exc:
        report["judge_raw_output"] = judge_raw
        report["judge_parsed_output"] = judge_parsed

        report["result"] = (
            "error"
            if not isinstance(exc, AssertionError)
            else "failed"
        )

        report["error"] = (
            f"{type(exc).__name__}: {exc}"
        )

        try:
            report_path = _write_report(
                report,
                skill_variant,
            )
            print(
                f"\nIssue #67 model review report: {report_path}"
            )
        except OSError:
            pass

        raise


@live_models
@pytest.mark.parametrize(
    "skill_path,skill_variant",
    SKILL_VARIANTS,
)
def test_handle_reply_generated_drafts_pass_independent_model_review(
    skill_path: Path,
    skill_variant: str,
) -> None:
    """Generate twelve replies and audit them with a separate judge model."""
    _run_issue_67_review(
        skill_path,
        skill_variant,
    )
