
import ast
import re


class SecurityAnalyzer(ast.NodeVisitor):
    """Detect selected Python bugs and security risks."""

    def __init__(self):
        self.findings = []

    def add_finding(
        self, title, severity, category,
        explanation, suggestion, line
    ):
        self.findings.append({
            "title": title,
            "severity": severity,
            "category": category,
            "explanation": explanation,
            "suggestion": suggestion,
            "line_number": line
        })

    def visit_BinOp(self, node):
        # Detect division, floor division, or modulo by literal zero.
        if (
            isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod))
            and isinstance(node.right, ast.Constant)
            and isinstance(node.right.value, (int, float, complex))
            and not isinstance(node.right.value, bool)
            and node.right.value == 0
        ):
            self.add_finding(
                "Division by zero",
                "high",
                "bug",
                "The expression uses a literal zero as its denominator.",
                "Check the denominator before performing this operation.",
                node.lineno
            )

        self.generic_visit(node)

    def visit_Assign(self, node):
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.check_secret(target.id, node.value, node.lineno)

        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name) and node.value is not None:
            self.check_secret(
                node.target.id,
                node.value,
                node.lineno
            )

        self.generic_visit(node)

    def check_secret(self, name, value, line):
        normalized_name = re.sub(
            r"([a-z0-9])([A-Z])",
            r"\1_\2",
            name
        ).lower()

        sensitive_names = (
            "password",
            "passwd",
            "passphrase",
            "secret",
            "api_key",
            "apikey",
            "access_token",
            "auth_token",
            "private_key",
            "client_secret"
        )

        if (
            any(word in normalized_name for word in sensitive_names)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
            and value.value.strip()
        ):
            self.add_finding(
                "Possible hardcoded credential",
                "high",
                "security",
                f"A string value is assigned to sensitive variable '{name}'.",
                "Use environment variables or a secrets manager.",
                line
            )

    def visit_Call(self, node):
        # Dynamic code execution.
        if isinstance(node.func, ast.Name):
            if node.func.id in ("eval", "exec"):
                self.add_finding(
                    f"Use of {node.func.id}()",
                    "high",
                    "security",
                    "Dynamic code execution can execute untrusted input.",
                    "Avoid dynamic execution or strictly validate the input.",
                    node.lineno
                )

        if isinstance(node.func, ast.Attribute):
            # Unsafe pickle deserialization.
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "pickle"
                and node.func.attr in ("load", "loads")
            ):
                self.add_finding(
                    "Unsafe deserialization",
                    "high",
                    "security",
                    "Deserializing untrusted pickle data can execute code.",
                    "Never load untrusted pickle data. Prefer safer formats.",
                    node.lineno
                )

            # subprocess calls with shell=True.
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "subprocess"
                and node.func.attr in ("run", "call", "Popen")
            ):
                for keyword in node.keywords:
                    if (
                        keyword.arg == "shell"
                        and isinstance(keyword.value, ast.Constant)
                        and keyword.value.value is True
                    ):
                        self.add_finding(
                            "Potentially unsafe shell execution",
                            "high",
                            "security",
                            "Shell execution can create command injection risks.",
                            "Pass arguments as a list and avoid shell=True.",
                            node.lineno
                        )

            # requests.get(..., verify=False)
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "requests"
            ):
                for keyword in node.keywords:
                    if (
                        keyword.arg == "verify"
                        and isinstance(keyword.value, ast.Constant)
                        and keyword.value.value is False
                    ):
                        self.add_finding(
                            "SSL certificate verification disabled",
                            "medium",
                            "security",
                            "TLS certificate verification is disabled.",
                            "Enable certificate verification.",
                            node.lineno
                        )

        self.generic_visit(node)


def analyze_python(code: str) -> list:
    """Run Python AST-based static analysis."""

    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return [{
            "title": "Python syntax error",
            "severity": "high",
            "category": "bug",
            "explanation": error.msg,
            "suggestion": "Fix the syntax error before executing the code.",
            "line_number": error.lineno
        }]

    analyzer = SecurityAnalyzer()
    analyzer.visit(tree)

    return analyzer.findings
