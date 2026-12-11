# Configure the real NP-101 acceptance gate

This remaining integration setup needs the actual Initial_Repo API and its request/response contract. No routes, payload fields or status codes have been guessed. B13 remains visibly blocked until configured.

1. Have a local Git checkout of the API and approved dependencies installed. Pick the full baseline commit hash (`git rev-parse HEAD`).
2. Save a valid Builder task JSON for NP-101. Its base must be that full hash and its branch must be a separate task branch. Describe the approved task and allowed paths.
3. Save a reviewed recorded model response as a Git patch against that baseline. B13 uses it without Gemini. This demonstrates workflow/regression with a prepared response, not model generation quality.
4. Supply a trusted pytest HTTP acceptance file outside the target API checkout so the agent cannot change it. It must exercise the actual API: create/capture payment, accept partial refund, subtract previous refunds, allow exactly the remaining captured amount and reject exceeding it. Confirm rejected requests leave refundable state unchanged. Add invalid/zero/negative values once the agreed ticket contract specifies their behavior.
5. Those checks must discover the API from their current working directory and use fresh synthetic state. Baseline should fail assertions (pytest exit 1), not imports/setup/collection errors. After implementation the same checks must pass.
6. Copy the example below to a private local config; replace all placeholders. Paths are relative to that config. Commands are argument lists, executed without a shell. Only supply trusted local commands; dependencies are not installed by the test.
7. Set QA_NP101_CONFIG to the absolute config path and rerun the suite. No API key is required. The test clones the local API, uses a synthetic QA approval, and does not push or merge.

```json
{
  "repo": "/absolute/path/Initial_Repo",
  "base_commit": "REPLACE_WITH_FULL_BASELINE_COMMIT_HASH",
  "task": "np101-approved-task.json",
  "patch": "np101-recorded-response.diff",
  "lint_command": ["python", "-m", "ruff", "check", "src"],
  "format_command": ["python", "-m", "ruff", "format", "--check", "src"],
  "acceptance_command": ["python", "-B", "-m", "pytest", "-q", "/absolute/path/to/independent/test_np101_http.py"]
}
```

Use the API project's actual approved lint/format commands. The example is a wiring template, not a ready-to-run NP-101 test. Completing the external endpoint acceptance file still requires inspecting the private API's actual interface. Supply that repository to finish the remaining project-specific work.

A synthetic QA approval is solely for isolated tests and is not a real recorded human approval for production or a class-wide merge.
