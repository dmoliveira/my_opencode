# Shell instructions and standalone tool contracts

The [V2 setup](../docs/quickstart.md#native-v2-profile) copies
[`shell_strategy.md`](shell_strategy.md) to `~/.config/opencode/lean-shell.md`.
The [native profile](../opencode.json) loads that file. The other documents
here describe individual Python tools and their design history.

Older contracts and usage messages use labels such as `/pr-review` or `/bg`.
They are not additional OpenCode commands. Use the [command handbook](../docs/command-handbook.md)
for the four shortcuts, [standalone settings](../docs/command-handbook.md#standalone-settings)
and [background restrictions](../docs/command-handbook.md#background-restrictions).

| Area | Reference |
| --- | --- |
| Plans and execution | [Plan format](plan_artifact_contract.md) · [Execution](plan_execution_workflows.md) · [Autoflow](autoflow_command_contract.md) · [Autopilot](autopilot_command_contract.md) |
| Recovery and limits | [Checkpoints](checkpoint_snapshot_lifecycle.md) · [Resume](resume_policy_model.md) · [Budgets](execution_budget_model.md) · [Background jobs](background_task_model.md) |
| Rules and models | [Conditional rules](conditional_rules_schema.md) · [Team examples](rules_team_pack_examples.md) · [Routing](model_routing_resolution_engine.md) · [Fallback](model_fallback_explanation_model.md) |
| Review and delivery | [Review rubric](pr_review_rubric.md) · [Health](health_score_policy_contract.md) · [Hotfixes](hotfix_mode_policy_contract.md) · [Releases](release_train_policy_contract.md) |
