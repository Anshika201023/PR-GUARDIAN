
import json
import subprocess
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parent
ESLINT_EXECUTABLE = BACKEND_DIR / "node_modules" / ".bin" / "eslint.cmd"


def analyze_javascript(code: str, file_path: str = "review.js") -> list[dict]:
    """
    Analyze JavaScript/JSX code using the project's local ESLint installation.
    Returns findings in PR Guardian's common finding format.
    """

    if not ESLINT_EXECUTABLE.exists():
      raise RuntimeError(
        "ESLint is not installed in the backend directory."
      )

    safe_name = Path(file_path).name

    # ESLint needs a real file to analyze.
    temp_file = BACKEND_DIR / f"_pr_guardian_{safe_name}"

    try:
        temp_file.write_text(code, encoding="utf-8")

        result = subprocess.run(
            [
                str(ESLINT_EXECUTABLE),
                str(temp_file),
                "--format",
                "json"
            ],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(BACKEND_DIR)
        )

        try:
            eslint_results = json.loads(result.stdout or "[]")
        except json.JSONDecodeError as error:
          raise RuntimeError(
           "ESLint returned invalid JSON."
          ) from error

        findings = []

        for file_result in eslint_results:
            for message in file_result.get("messages", []):
                severity = (
                    "high" if message.get("severity") == 2
                    else "medium"
                )

                rule_id = message.get("ruleId") or "eslint"

                findings.append({
                    "title": message.get("message", "ESLint issue"),
                    "severity": severity,
                    "category": "bug",
                    "file_path": file_path,
                    "line_number": message.get("line") or 1,
                    "explanation": message.get("message", ""),
                    "suggestion": (
                        f"Review and fix the ESLint rule: {rule_id}"
                    ),
                    "evidence": message.get("message", ""),
                    "confidence": 1.0,
                    "source": "eslint",
                    "rule_id": rule_id
                })

        return findings

    except (subprocess.TimeoutExpired, OSError) as error:
       raise RuntimeError(
          f"ESLint execution failed: {error}"
       ) from error

    finally:
        if temp_file.exists():
            temp_file.unlink()
