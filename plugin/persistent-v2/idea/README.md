# OpenCode V2 · Ideas and Codememory

This optional plugin provides `/idea`, `/tasks` and the foldable **Codememory**
sidebar. [Enable it from a stable checkout](../../../docs/ideas.md#enable).
The [full guide](../../../docs/ideas.md) covers setup, permissions and recovery.

| Goal | Command |
| --- | --- |
| Save a follow-up while the agent is busy | `/idea Add CSV export for filtered orders` |
| See why an idea is waiting | `/idea pending` → select a task → **Enter** |
| See completed ideas or this session's work | `/tasks ideas done` or `/tasks session all` |
| Ask an idle agent to take a ready idea | `/idea pickup task_123` |
| Recover a saved intake | `/tasks log`, then `/idea retry <ref>` using the reference from `/idea pending` |

New tasks default to **P2**. Continuous mode can offer one at a verified
milestone. Use **P3** for manual pickup. Seeing **Offered** means the agent
received a hint or prompt; **Doing** comes from Codememory.

Click **▼ Codememory** to fold the [sidebar](../../../docs/ideas.md#codememory-sidebar),
or use **Ctrl+P → Toggle Codememory details**. The **Ideas** column is a
subset of **Tasks**. A faint `·` means zero.

To inspect a task without requesting work, use the [task browser](../../../docs/ideas.md#browse-tasks)
or [read-only `/pickup task_123`](../../../docs/codememory-workflow.md#choose-one-read).
For a missing store or failed delivery, see [failures and recovery](../../../docs/ideas.md#failures-and-recovery).

## Find the project records

In the `dmoliveira/my_opencode` Codememory store, look up the guide and the
decisions behind the plugin by title:

```sh
oc find "OpenCode /idea plugin" --type doc
oc find "OpenCode /idea plugin" --type memory
```

Use `oc get <returned_id> --view links` to see the related implementation
tasks. These records belong to the development repo, not each project's inbox.
