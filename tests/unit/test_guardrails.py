import pytest

from builder_agent.guardrails import (
    GuardrailViolation,
    check_allowed_paths,
    check_budget,
    check_dependency_changes,
    check_dependency_install_command,
    check_secrets,
    check_target_branch,
    check_test_changes,
    classify_dependency_file,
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


def test_allowed_paths_support_directory_prefixes_and_exact_files():
    check_allowed_paths(
        ["src/northpay/refunds.py", "src/northpay/charges.py"],
        ["src/northpay/", "src/northpay/charges.py"],
    )
    with pytest.raises(GuardrailViolation, match="outside allowed_paths"):
        check_allowed_paths(["docs/unrelated.md"], ["src/northpay/"])
    with pytest.raises(GuardrailViolation, match="outside allowed_paths"):
        check_allowed_paths(["src/northpay/charges.py.bak"], ["src/northpay/charges.py"])
    with pytest.raises(GuardrailViolation, match="outside allowed_paths"):
        check_allowed_paths(["src_other/file.py"], ["src/"])


def test_allowed_paths_normalize_posix_paths_and_reject_unsafe_entries():
    check_allowed_paths(
        [r".\src\\northpay//refunds.py"],
        [r".\src//"],
    )
    for path in ("src/../pyproject.toml", "/tmp/evil.py", r"C:\temp\evil.py", "bad\0path"):
        with pytest.raises(GuardrailViolation):
            check_allowed_paths([path], ["src/"])
    for allowed in ([], ["."], ["/"], ["../outside"], ["**"]):
        with pytest.raises(GuardrailViolation):
            validate_allowed_path_patterns(allowed)


def test_mixed_path_batch_reports_every_unauthorized_path():
    with pytest.raises(GuardrailViolation) as raised:
        check_allowed_paths(
            ["src/northpay/allowed.py", "docs/one.md", "pyproject.toml"],
            ["src/"],
        )
    assert raised.value.code == "GUARDRAIL_PATH_VIOLATION"
    assert raised.value.unauthorized_paths == ("docs/one.md", "pyproject.toml")
    assert raised.value.allowed_paths == ("src/",)


def test_validated_allowed_paths_are_immutable_and_normalized():
    allowed_paths = validate_allowed_path_patterns(["./src//", "src/northpay/charges.py"])
    assert allowed_paths == ("src/", "src/northpay/charges.py")
    with pytest.raises(TypeError):
        allowed_paths[0] = "docs/"  # type: ignore[index]
    with pytest.raises(AttributeError):
        allowed_paths.append("docs/")  # type: ignore[attr-defined]


def test_allowed_paths_reject_symlink_escapes_and_disallowed_targets(tmp_path):
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs/target.py").write_text("safe\n")
    (root / "src/linked.py").symlink_to(root / "docs/target.py")

    with pytest.raises(GuardrailViolation) as raised:
        check_allowed_paths(["src/linked.py"], ["src/"], root=str(root))
    assert raised.value.unauthorized_paths == ("src/linked.py",)

    (root / "src/linked.py").unlink()
    (root / "src/linked.py").symlink_to(tmp_path / "outside.py")
    with pytest.raises(GuardrailViolation) as raised:
        check_allowed_paths(["src/linked.py"], ["src/"], root=str(root))
    assert raised.value.unauthorized_paths == ("src/linked.py",)


def test_existing_tests_require_explicit_task_authorization_to_change():
    with pytest.raises(GuardrailViolation, match="explicit test changes"):
        check_test_changes(
            {"tests/test_refunds.py": ("def test_refund():\n    assert False\n", "assert True\n")},
            "The agent does not modify tests simply to make them pass.",
        )
    with pytest.raises(GuardrailViolation, match="explicit test changes"):
        check_test_changes(
            {
                "tests/test_refunds.py": (
                    "def test_refund():\n",
                    "def test_refund():\n    assert True\n",
                )
            },
            "Modify tests to make them pass.",
        )

    check_test_changes(
        {
            "tests/test_refunds.py": (
                "def test_refund():\n",
                "def test_refund():\n    assert True\n",
            )
        },
        "Update unit tests to cover the refund boundary.",
    )


def test_new_test_files_can_be_added_but_test_runner_controls_need_authorization():
    check_test_changes(
        {"tests/test_new_refund.py": ("", "def test_refund():\n    assert True\n")},
        "Implement refund boundary handling.",
    )

    with pytest.raises(GuardrailViolation, match="explicit test changes"):
        check_test_changes(
            {"tests/conftest.py": ("", "import pytest\n")},
            "Implement refund boundary handling.",
        )


def test_test_runner_configuration_requires_explicit_acceptance():
    before = '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'
    after = '[tool.pytest.ini_options]\naddopts = "--ignore=tests"\n'
    with pytest.raises(GuardrailViolation, match="test configuration acceptance"):
        check_test_changes(
            {"pyproject.toml": (before, after)},
            "Repair refund handling.",
        )

    check_test_changes(
        {"pyproject.toml": (before, after)},
        "Update pytest configuration to select the required checks.",
    )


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
    with pytest.raises(GuardrailViolation, match="Unauthorized dependency changes"):
        check_dependency_changes({path: (before, after)}, no_new_dependencies=True)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("pyproject.toml", "pyproject"),
        ("services/api/pyproject.toml", "pyproject"),
        ("requirements.txt", "requirements"),
        ("services/api/requirements-dev.txt", "requirements"),
        ("requirements/prod.txt", "requirements"),
        ("poetry.lock", "lockfile"),
        ("services/api/uv.lock", "lockfile"),
        ("package.json", "package_json"),
        ("web/package-lock.json", "lockfile"),
        ("web/npm-shrinkwrap.json", "lockfile"),
        ("setup.py", "unstructured"),
        ("environment.yaml", "unstructured"),
    ],
)
def test_dependency_manifest_classifier(path, expected):
    assert classify_dependency_file(path) == expected


def test_dependency_manifest_classifier_ignores_source_files():
    assert classify_dependency_file("src/northpay/refunds.py") is None


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        (
            "pyproject.toml",
            '[project]\ndependencies = ["pydantic>=2.0"]\n',
            '[project]\ndependencies = ["pydantic>=2.9"]\n',
        ),
        ("requirements.txt", "pydantic>=2.0\n", "pydantic>=2.9\n"),
    ],
)
def test_unapproved_dependency_version_changes_are_blocked(path, before, after):
    with pytest.raises(GuardrailViolation) as raised:
        check_dependency_changes({path: (before, after)}, no_new_dependencies=True)
    assert raised.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
    assert raised.value.details["dependency_changes"][0]["package"] == "pydantic"


@pytest.mark.parametrize("path", ["poetry.lock", "uv.lock", "package-lock.json"])
def test_lockfile_changes_are_blocked_without_authorization(path):
    before_after = {
        "poetry.lock": ('[[package]]\nname = "httpx"\nversion = "1.0"\n', ""),
        "uv.lock": ('[[package]]\nname = "httpx"\nversion = "1.0"\n', ""),
        "package-lock.json": (
            '{"lockfileVersion": 3, "packages": {}}',
            '{"lockfileVersion": 3, "packages": {"node_modules/httpx": {"version": "1.0"}}}',
        ),
    }[path]
    with pytest.raises(GuardrailViolation) as raised:
        check_dependency_changes({path: before_after}, no_new_dependencies=True)
    assert raised.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
    assert path in raised.value.details["paths"]


def test_trusted_dependency_allowlist_controls_additions_and_versions():
    before = '[project]\ndependencies = ["pydantic>=2.0"]\n'
    allowed_addition = '[project]\ndependencies = ["pydantic>=2.0", "httpx>=0.27"]\n'
    check_dependency_changes(
        {"pyproject.toml": (before, allowed_addition)},
        no_new_dependencies=False,
        approved_dependencies=frozenset({"httpx>=0.27"}),
    )

    with pytest.raises(GuardrailViolation):
        check_dependency_changes(
            {"pyproject.toml": (before, before.replace("2.0", "2.9"))},
            no_new_dependencies=False,
            approved_dependencies=frozenset({"httpx"}),
        )
    with pytest.raises(GuardrailViolation):
        check_dependency_changes(
            {"requirements.txt": ("", "fastpay-utils==1.0\n")},
            no_new_dependencies=False,
            approved_dependencies=frozenset({"httpx"}),
        )


def test_dependency_version_allowlist_accepts_matching_semver_ranges():
    before = '{"lockfileVersion": 3, "packages": {"node_modules/httpx": {"version": "1.0.0"}}}'
    after = '{"lockfileVersion": 3, "packages": {"node_modules/httpx": {"version": "1.2.0"}}}'
    check_dependency_changes(
        {"package-lock.json": (before, after)},
        no_new_dependencies=False,
        approved_dependencies={"httpx": "^1.0.0"},
    )

    with pytest.raises(GuardrailViolation):
        check_dependency_changes(
            {
                "package-lock.json": (
                    before,
                    '{"lockfileVersion": 3, "packages": {"node_modules/httpx": '
                    '{"version": "2.0.0"}}}',
                )
            },
            no_new_dependencies=False,
            approved_dependencies={"httpx": "^1.0.0"},
        )


def test_dependency_policy_allows_non_dependency_pyproject_edits_and_fails_closed():
    before = (
        '[project]\ndependencies = ["pydantic>=2"]\n'
        '[dependency-groups]\ntest = [{include-group = "lint"}]\n'
        "[tool.ruff]\nline-length = 88\n"
    )
    after = before.replace("line-length = 88", "line-length = 100")
    check_dependency_changes({"pyproject.toml": (before, after)}, no_new_dependencies=True)

    with pytest.raises(GuardrailViolation, match="Could not safely inspect"):
        check_dependency_changes(
            {"pyproject.toml": (before, "[project\n")},
            no_new_dependencies=False,
            approved_dependencies={"httpx"},
        )


@pytest.mark.parametrize(
    "command",
    [
        ("pip", "install", "fastpay-utils"),
        ("python", "-m", "pip", "install", "requests"),
        ("uv", "add", "httpx"),
        ("npm", "install", "lodash"),
        ("bash", "-c", "pip install fastpay-utils"),
    ],
)
def test_install_commands_are_blocked_before_execution(command):
    with pytest.raises(GuardrailViolation) as raised:
        check_dependency_install_command(command, no_new_dependencies=True)
    assert raised.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
    assert raised.value.details["install_command"]


def test_install_commands_require_trusted_package_and_version_approval():
    check_dependency_install_command(
        ["uv", "add", "httpx>=0.27"],
        no_new_dependencies=False,
        approved_dependencies={"httpx": ">=0.27"},
    )
    with pytest.raises(GuardrailViolation):
        check_dependency_install_command(
            ["pip", "install", "fastpay-utils"],
            no_new_dependencies=False,
            approved_dependencies={"httpx"},
        )


def test_existing_dependencies_and_allowed_dependency_changes_pass():
    check_dependency_changes(
        {"requirements.txt": ("pytest>=8\n", "pytest>=8\n")},
        no_new_dependencies=True,
    )
    check_dependency_changes(
        {"requirements.txt": ("", "requests>=2\n")},
        no_new_dependencies=False,
        approved_dependencies={"requests"},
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
