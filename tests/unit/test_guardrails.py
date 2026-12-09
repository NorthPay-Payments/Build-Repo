import pytest

from builder_agent.guardrails import (
    GuardrailViolation,
    check_allowed_paths,
    check_budget,
    check_dependency_changes,
    check_secrets,
    check_target_branch,
    validate_allowed_path_patterns,
)


def test_protected_branch_is_blocked():
    with pytest.raises(GuardrailViolation, match="protected"):
        check_target_branch("main")
    with pytest.raises(GuardrailViolation, match="protected"):
        check_target_branch("MASTER")


def test_feature_branch_is_allowed():
    check_target_branch("feature/refund-validation")


def test_task_path_scope_rejects_empty_and_escaping_patterns():
    with pytest.raises(GuardrailViolation, match="must not be empty"):
        validate_allowed_path_patterns([])
    with pytest.raises(GuardrailViolation, match="Unsafe"):
        validate_allowed_path_patterns(["src/", "../outside/"])
    validate_allowed_path_patterns(["src/", "tests/**/*.py"])


def test_allowed_paths_support_directory_prefixes_and_globs():
    check_allowed_paths(
        ["src/northpay/refunds.py", "tests/unit/test_refunds.py"],
        ["src/northpay/", "tests/**/*.py"],
    )
    with pytest.raises(GuardrailViolation, match="outside allowed_paths"):
        check_allowed_paths(["docs/unrelated.md"], ["src/northpay/"])
    with pytest.raises(GuardrailViolation, match="Unsafe"):
        check_allowed_paths(["../outside.py"], ["**"])


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("requirements.txt", "pytest>=8\n", "pytest>=8\nrequests>=2\n"),
        (
            "pyproject.toml",
            '[project]\ndependencies = ["pydantic>=2"]\n',
            '[project]\ndependencies = ["pydantic>=2", "requests>=2"]\n',
        ),
        (
            "package.json",
            '{"dependencies": {"safe-lib": "1"}}',
            '{"dependencies": {"safe-lib": "1", "added-lib": "2"}}',
        ),
    ],
)
def test_new_dependencies_are_blocked(path, before, after):
    with pytest.raises(GuardrailViolation, match="New dependencies"):
        check_dependency_changes({path: (before, after)}, no_new_dependencies=True)


def test_existing_dependencies_and_allowed_dependency_changes_pass():
    check_dependency_changes(
        {"requirements.txt": ("pytest>=8\n", "pytest>=8\n")},
        no_new_dependencies=True,
    )
    check_dependency_changes(
        {"requirements.txt": ("", "requests>=2\n")},
        no_new_dependencies=False,
    )


def test_secret_scan_blocks_credentials_and_allows_clean_content():
    with pytest.raises(GuardrailViolation, match="Potential secret"):
        synthetic_secret = "sk_test_" + "1234567890123456"
        check_secrets({"src/payments.py": f'key = "{synthetic_secret}"'})
    check_secrets({"src/payments.py": "def refund():\n    return True\n"})


@pytest.mark.parametrize(
    ("tokens", "seconds", "iterations", "max_tokens", "max_seconds", "max_iterations"),
    [
        (11, 1, 1, 10, 5, 3),
        (1, 6, 1, 10, 5, 3),
        (1, 1, 4, 10, 5, 3),
    ],
)
def test_budget_breaches_are_blocked(
    tokens, seconds, iterations, max_tokens, max_seconds, max_iterations
):
    with pytest.raises(GuardrailViolation, match="budget exceeded"):
        check_budget(tokens, seconds, iterations, max_tokens, max_seconds, max_iterations)


def test_budget_within_limits_passes():
    check_budget(10, 5, 3, 10, 5, 3)
