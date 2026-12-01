
import json
import logging
import re

import requests

from analyzer import analyze_python


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen2.5-coder:7b"
OLLAMA_TIMEOUT = 600

MIN_CONFIDENCE = 0.60

ALLOWED_SEVERITIES = {
    "critical",
    "high",
    "medium",
    "low",
    "info",
}

ALLOWED_CATEGORIES = {
    "bug",
    "security",
    "performance",
    "reliability",
    "maintainability",
}

SEVERITY_ORDER = {
    "critical": 5,
    "high": 4,
    "medium": 3,
    "low": 2,
    "info": 1,
}

QUALITY_PENALTIES = {
    "critical": 25,
    "high": 15,
    "medium": 8,
    "low": 3,
    "info": 1,
}

AI_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {
            "type": "string"
        },
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string"
                    },
                    "severity": {
                        "type": "string",
                        "enum": [
                            "critical",
                            "high",
                            "medium",
                            "low",
                            "info"
                        ]
                    },
                    "category": {
                        "type": "string",
                        "enum": [
                            "bug",
                            "security",
                            "performance",
                            "reliability",
                            "maintainability"
                        ]
                    },
                    "explanation": {
                        "type": "string"
                    },
                    "suggestion": {
                        "type": "string"
                    },
                    "line_number": {
                        "type": [
                            "integer",
                            "null"
                        ]
                    },
                    "file_path": {
                        "type": [
                            "string",
                            "null"
                        ]
                    },
                    "evidence": {
                        "type": "string"
                    },
                    "confidence": {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 1
                    }
                },
                "required": [
                    "title",
                    "severity",
                    "category",
                    "explanation",
                    "suggestion",
                    "line_number",
                    "file_path",
                    "evidence",
                    "confidence"
                ],
                "additionalProperties": False
            }
        }
    },
    "required": [
        "summary",
        "findings"
    ],
    "additionalProperties": False
}


def parse_source_files(code):
    """
    Split combined repository code using # FILE: filename markers.

    Line numbers in the combined source are converted into
    line numbers relative to the individual file.
    """

    lines = code.splitlines()

    marker_pattern = re.compile(
        r"^\s*#\s*FILE:\s*(.+?)\s*$"
    )

    markers = []

    for index, line in enumerate(lines):
        match = marker_pattern.match(line)

        if match:
            markers.append({
                "marker_index": index,
                "file_path": match.group(1).strip(),
            })

    if not markers:
        return [{
            "file_path": None,
            "start_line": 1,
            "end_line": len(lines),
            "content": code,
        }]

    sections = []

    for index, marker in enumerate(markers):

        content_start = marker["marker_index"] + 1

        if index + 1 < len(markers):
            content_end = markers[index + 1]["marker_index"]
        else:
            content_end = len(lines)

        sections.append({
            "file_path": marker["file_path"],
            "start_line": content_start + 1,
            "end_line": content_end,
            "content": "\n".join(
                lines[content_start:content_end]
            ),
        })

    return sections


def extract_findings(raw_findings):
    """
    Convert common Ollama response shapes into a list of findings.
    """

    if isinstance(raw_findings, str):
        try:
            raw_findings = json.loads(raw_findings)
        except json.JSONDecodeError as error:
            raise ValueError(
                "AI findings contained invalid JSON."
            ) from error

    if raw_findings is None:
        return []

    if isinstance(raw_findings, list):
        return raw_findings

    if isinstance(raw_findings, dict):

        if "findings" in raw_findings:
            return extract_findings(
                raw_findings["findings"]
            )

        for key in ("items", "issues", "results"):
            if key in raw_findings:
                return extract_findings(
                    raw_findings[key]
                )

        if "title" in raw_findings:
            return [raw_findings]

        values = list(raw_findings.values())

        if all(isinstance(item, dict) for item in values):
            return values

    raise ValueError(
        "AI findings must be a list or a supported findings object."
    )


def normalize_code_fragment(text):
    """Normalize whitespace when comparing source evidence."""

    return " ".join(text.split())


def find_evidence_lines(section, evidence):
    """
    Find source lines containing the first line of an evidence snippet.

    This is used to verify the AI's claimed source location.
    """

    evidence_lines = evidence.strip().splitlines()

    if not evidence_lines:
        return []

    first_line = evidence_lines[0].strip()

    if not first_line:
        return []

    source_lines = section["content"].splitlines()

    matches = []

    normalized_evidence = normalize_code_fragment(evidence)

    if len(evidence_lines) > 1:
        normalized_source = normalize_code_fragment(
            section["content"]
        )

        if normalized_evidence not in normalized_source:
            return []

    for index, source_line in enumerate(source_lines, start=1):
        if first_line in source_line:
            matches.append(index)

    return matches


def validate_ai_findings(raw_findings, code):
    """
    Validate AI findings and verify their evidence against source code.

    Findings with unsupported evidence, invalid confidence,
    or unresolvable file locations are rejected.
    """

    findings = extract_findings(raw_findings)
    sections = parse_source_files(code)

    validated = []

    for finding in findings:

        if not isinstance(finding, dict):
            continue

        required_fields = (
            "title",
            "severity",
            "category",
            "explanation",
            "suggestion",
            "evidence",
        )

        if not all(
            isinstance(finding.get(field), str)
            and finding.get(field).strip()
            for field in required_fields
        ):
            continue

        severity = finding["severity"].strip().lower()
        category = finding["category"].strip().lower()

        if severity not in ALLOWED_SEVERITIES:
            continue

        if category not in ALLOWED_CATEGORIES:
            continue

        confidence = finding.get("confidence")

        if (
            not isinstance(confidence, (int, float))
            or isinstance(confidence, bool)
            or not 0 <= confidence <= 1
            or confidence < MIN_CONFIDENCE
        ):
            continue

        evidence = finding["evidence"].strip()

        if len(evidence) > 1000:
            continue

        supplied_line = finding.get("line_number")

        if (
            not isinstance(supplied_line, int)
            or isinstance(supplied_line, bool)
            or supplied_line < 1
        ):
            supplied_line = None

        supplied_path = finding.get("file_path")

        if not isinstance(supplied_path, str):
            supplied_path = None

        matching_sections = []

        # First try to identify the section using the AI's
        # global line number in the combined repository source.
        if supplied_line is not None:
            for section in sections:
                if (
                    section["start_line"]
                    <= supplied_line
                    <= section["end_line"]
                ):
                    matching_sections.append(section)
                    break

        # If the line number is unavailable, use the filename.
        if not matching_sections and supplied_path:
            matching_sections = [
                section
                for section in sections
                if section["file_path"] == supplied_path
            ]

        # Otherwise, find which file contains the evidence.
        if not matching_sections:
            for section in sections:
                if find_evidence_lines(section, evidence):
                    matching_sections.append(section)

        if len(matching_sections) != 1:
            continue

        section = matching_sections[0]

        # Reject findings whose evidence does not exist
        # in the identified source file.
        evidence_matches = find_evidence_lines(
            section,
            evidence
        )

        if not evidence_matches:
            continue

        local_line_number = None

        if supplied_line is not None:
            if (
                section["start_line"]
                <= supplied_line
                <= section["end_line"]
            ):
                proposed_local_line = (
                    supplied_line - section["start_line"] + 1
                )

                if proposed_local_line in evidence_matches:
                    local_line_number = proposed_local_line

        # If the supplied line number is incorrect, use the
        # evidence location only when it is unambiguous.
        if local_line_number is None:
            if len(evidence_matches) == 1:
                local_line_number = evidence_matches[0]
            else:
                continue

        validated.append({
            "title": finding["title"].strip(),
            "severity": severity,
            "category": category,
            "explanation": finding["explanation"].strip(),
            "suggestion": finding["suggestion"].strip(),
            "line_number": local_line_number,
            "file_path": section["file_path"],
            "evidence": evidence,
            "confidence": round(float(confidence), 2),
        })

    return validated


def ai_review(code: str, language: str = "auto") -> dict:
    """Review source code using the local Ollama model."""

    prompt = f"""
You are a precise senior software engineer and security reviewer.

Review the submitted source code. It may contain multiple languages
and multiple files. Files are separated by markers:
# FILE: path/to/file.ext

Report ONLY concrete, demonstrable defects.

REVIEW RULES:

1. Every finding must identify a real problem in the submitted code.
2. Evidence must be an exact, short source-code snippet.
3. Do not invent behavior, vulnerabilities, CVEs, or dependencies.
4. Do not classify ordinary configuration or maintainability
   suggestions as security vulnerabilities.
5. A hardcoded public model name or model path is NOT a credential.
6. Camera initialization, fullscreen settings, drawing operations,
   and missing defensive checks are NOT security vulnerabilities
   by themselves.
7. Do not report generic advice such as adding comments,
   improving structure, or adding error handling without a
   demonstrated defect.
8. Report security only for actual security weaknesses such as
   injection, exposed credentials, unsafe deserialization,
   authentication bypass, or disabled TLS verification.
9. Use bug for incorrect program behavior, reliability for
   demonstrated failure handling problems, performance for
   meaningful inefficiencies, and maintainability only for
   concrete maintainability defects.
10. Do not report old dependency versions as vulnerabilities
    without established vulnerability evidence.
11. Do not apply Python rules to other languages.
12. Use the exact filename from the file marker.
13. Use the line number in the submitted source, including
    the marker line. For a single file without a marker,
    use null for file_path.
14. Do not repeat the same issue.
15. If no concrete issue exists, return an empty findings array.

CONFIDENCE:
- 0.90-1.00: Directly demonstrated.
- 0.75-0.89: Strong evidence.
- 0.60-0.74: Supported but less certain.
- Below 0.60: Do not report.

Keep each explanation and suggestion concise and specific.
Return JSON only, matching the required schema.

Review mode: {language}

SOURCE CODE:
<source>
{code}
</source>
"""

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": MODEL,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt,
                    }
                ],
                "format": AI_RESPONSE_SCHEMA,
                "stream": False,
                "keep_alive": "10m",
                "options": {
                    "temperature": 0,
                    "num_ctx": 4096,
                    "num_predict": 450,
                },
            },
            timeout=OLLAMA_TIMEOUT,
        )

        response.raise_for_status()

        response_data = response.json()
        message = response_data.get("message", {})

        if not isinstance(message, dict):
            raise ValueError("Invalid Ollama message response.")

        content = message.get("content")

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Ollama returned an empty response.")

        result = json.loads(content)

        if not isinstance(result, dict):
            raise ValueError("Invalid AI response format.")

        validated_findings = validate_ai_findings(
            result.get("findings"),
            code,
        )

        summary = result.get("summary")

        if not isinstance(summary, str) or not summary.strip():
            summary = "AI review completed."

        return {
            "available": True,
            "summary": summary.strip(),
            "findings": validated_findings,
            "error": None,
        }

    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:

        logging.exception("AI code review failed.")

        return {
            "available": False,
            "summary": (
                "AI review unavailable. "
                "Static analysis was completed where enabled."
            ),
            "findings": [],
            "error": str(error),
        }

def normalize_text(text: str) -> set:
    """Normalize text into lowercase tokens."""

    return set(
        re.findall(
            r"[a-z0-9]+",
            text.lower(),
        )
    )


def calculate_similarity(
    text1: str,
    text2: str,
) -> float:
    """Calculate Jaccard similarity between two descriptions."""

    tokens1 = normalize_text(text1)
    tokens2 = normalize_text(text2)

    if not tokens1 or not tokens2:
        return 0.0

    return len(tokens1 & tokens2) / len(tokens1 | tokens2)


def get_issue_family(finding):
    """Identify known issue types from finding descriptions."""

    text = (
        finding.get("title", "")
        + " "
        + finding.get("explanation", "")
    ).lower()

    text = re.sub(r"[_\-]+", " ", text)

    if (
        "division by zero" in text
        or "divide by zero" in text
    ):
        return "division_by_zero"

    credential_terms = (
        "password",
        "passwd",
        "credential",
        "secret",
        "api key",
        "apikey",
        "access token",
        "private key",
    )

    if (
        any(term in text for term in credential_terms)
        and (
            "hardcoded" in text
            or "hard coded" in text
            or "assigned to sensitive variable" in text
        )
    ):
        return "hardcoded_credential"

    if (
        "eval(" in text
        or "exec(" in text
        or "dynamic code execution" in text
    ):
        return "dynamic_execution"

    if (
        "shell=true" in text
        or "unsafe shell execution" in text
        or "command injection" in text
    ):
        return "shell_execution"

    if (
        "ssl certificate verification" in text
        or "ssl verification" in text
        or "verify=false" in text
        or "tls certificate verification" in text
        or "certificate verification is disabled" in text
    ):
        return "ssl_verification"

    if (
        "unsafe deserialization" in text
        or "pickle.load" in text
        or "pickle.loads" in text
    ):
        return "unsafe_deserialization"

    return None


def are_duplicates(first, second):
    """Check whether two findings describe the same issue."""

    # Findings in different files must remain separate.
    if (
        first.get("file_path")
        and second.get("file_path")
        and first.get("file_path") != second.get("file_path")
    ):
        return False

    first_family = get_issue_family(first)
    second_family = get_issue_family(second)

    first_line = first.get("line_number")
    second_line = second.get("line_number")

    if (
        first_family is not None
        and first_family == second_family
    ):

        if first_family == "hardcoded_credential":
            if (
                first_line is not None
                and second_line is not None
                and first_line != second_line
            ):
                return False

        return True

    if first.get("category") != second.get("category"):
        return False

    first_title = first.get("title", "")
    second_title = second.get("title", "")

    first_explanation = first.get("explanation", "")
    second_explanation = second.get("explanation", "")

    if (
        first_line is not None
        and second_line is not None
        and first_line == second_line
    ):
        return (
            calculate_similarity(
                first_title,
                second_title,
            ) >= 0.30
            or calculate_similarity(
                first_explanation,
                second_explanation,
            ) >= 0.35
        )

    return (
        calculate_similarity(
            first_title,
            second_title,
        ) >= 0.65
        or calculate_similarity(
            first_explanation,
            second_explanation,
        ) >= 0.70
    )


def merge_findings(static_findings, ai_findings):
    """
    Merge static and AI findings.

    Static findings are processed first so their deterministic
    results and line numbers are preserved.
    """

    combined = []

    for original_finding in static_findings + ai_findings:

        finding = dict(original_finding)

        # Add compatible metadata to static findings.
        finding.setdefault("file_path", None)
        finding.setdefault("evidence", "")
        finding.setdefault("confidence", 1.0)

        duplicate_index = None

        for index, existing in enumerate(combined):
            if are_duplicates(existing, finding):
                duplicate_index = index
                break

        if duplicate_index is None:
            combined.append(finding)
            continue

        existing = combined[duplicate_index]

        if existing.get("line_number") is None:
            existing["line_number"] = finding.get("line_number")

        if not existing.get("evidence"):
            existing["evidence"] = finding.get("evidence", "")

        if existing.get("file_path") is None:
            existing["file_path"] = finding.get("file_path")

        if (
            SEVERITY_ORDER.get(finding.get("severity"), 0)
            > SEVERITY_ORDER.get(existing.get("severity"), 0)
        ):
            existing["severity"] = finding["severity"]

    return combined


def calculate_quality_score(findings):
    """Calculate a heuristic code quality score."""

    total_penalty = sum(
        QUALITY_PENALTIES.get(
            item.get("severity"),
            0,
        )
        for item in findings
    )

    return max(
        0,
        100 - total_penalty,
    )


def review_code(
    code: str,
    run_static_analysis: bool = True
) -> dict:
    """
    Run Python static analysis on Python source sections only,
    then run AI analysis on all submitted source sections.
    """

    static_findings = []

    if run_static_analysis:
        sections = parse_source_files(code)

        for section in sections:
            file_path = section.get("file_path")

            # For a combined repository review, analyze only .py files.
            # For a standalone source file without a marker, retain
            # the existing Python analysis behavior.
            if file_path is not None:
                if not file_path.lower().endswith(".py"):
                    continue

            source = section["content"]

            try:
                section_findings = analyze_python(source)

            except Exception:
                logging.exception(
                    "Python static analysis failed for %s",
                    file_path or "standalone source"
                )
                continue

            if not isinstance(section_findings, list):
                continue

            

            for original_finding in section_findings:
                if not isinstance(original_finding, dict):
                    continue

                finding = dict(original_finding)

                # Keep the line number relative to this file chunk.
                # github_auth.py restores the original file line number.
                finding["file_path"] = file_path
                finding.setdefault("evidence", "")
                finding.setdefault("confidence", 1.0)

                static_findings.append(finding)
    # AI reviews all supported source files in the submitted batch.
    ai_result = ai_review(
        code,
        language="auto"
    )

    combined_findings = merge_findings(
        static_findings,
        ai_result["findings"]
    )

    sort_order = {
        "critical": 0,
        "high": 1,
        "medium": 2,
        "low": 3,
        "info": 4,
    }

    combined_findings.sort(
        key=lambda item: (
            sort_order.get(item.get("severity"), 5),
            item.get("file_path") or "",
            item.get("line_number") or 999999,
        )
    )

    quality_score = calculate_quality_score(
        combined_findings
    )

    if ai_result["available"]:
        summary = ai_result["summary"]

    elif combined_findings:
        summary = (
            "Static analysis found potential issues. "
            "AI review was unavailable."
        )

    else:
        summary = (
            "AI review was unavailable. "
            "No issues were detected by the enabled static analysis."
        )

    return {
        "summary": summary,
        "quality_score": quality_score,
        "findings_count": len(combined_findings),
        "findings": combined_findings,
        "analysis_engine": {
            "static_rules": (
                "python_ast_per_python_file"
                if run_static_analysis
                else "disabled"
            ),
            "ai_model": MODEL,
            "ai_available": ai_result["available"],
            "ai_error": ai_result["error"],
            "static_analyzer": (
                "Python AST for .py files"
                if run_static_analysis
                else "Disabled"
            ),
            "deduplication": "enabled",
        },
    }