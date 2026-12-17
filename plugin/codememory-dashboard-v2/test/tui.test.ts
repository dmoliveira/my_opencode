import { expect, test } from "bun:test"
import dashboard from "../src/tui.tsx"

function createContext(version = "2.4.3", openPanel = true) {
  const commands: unknown[] = []
  const slots: unknown[] = []
  const toasts: unknown[] = []
  const openedPanels: string[] = []
  const closedPanels: string[] = []
  const dispose = () => {}
  let currentPanel: string | undefined
  const context = {
    app: { version },
    keymap: { layer: (factory: () => unknown) => commands.push(factory()) },
    ui: {
      panel: {
        open: (name: string) => {
          openedPanels.push(name)
          if (openPanel) currentPanel = name
          return openPanel
        },
        close: () => {
          if (currentPanel) closedPanels.push(currentPanel)
          currentPanel = undefined
        },
        current: () => (currentPanel ? { name: currentPanel, sessionID: "ses_test" } : undefined),
      },
      slot: (claim: unknown) => {
        slots.push(claim)
        return dispose
      },
      toast: { show: (toast: unknown) => toasts.push(toast) },
    },
  }
  return { context, commands, slots, toasts, openedPanels, closedPanels, dispose }
}

test.each(["2.4.3", "2.5.1"])("registers the session panel and palette/slash command on OpenCode %s", (version) => {
  const fixture = createContext(version)
  const cleanup = dashboard.setup(fixture.context as never)

  expect(cleanup).toBe(fixture.dispose)
  expect(fixture.slots).toHaveLength(1)
  expect((fixture.slots[0] as { append: string }).append).toBe("session.panel")
  expect(fixture.commands).toHaveLength(1)

  const registered = (fixture.commands[0] as { commands: Array<Record<string, unknown>> }).commands
  const command = registered[0]!
  expect(command.id).toBe("my_opencode.codememory-dashboard.open")
  expect(command.palette).toBe(true)
  expect(command.slash).toEqual({ name: "codememory", aliases: ["cm"] })
  expect(command.bind).toBe(false)

  ;(command.run as () => void)()
  expect(fixture.openedPanels).toEqual(["my_opencode.codememory-dashboard"])
  expect(fixture.toasts).toHaveLength(0)

  const closeCommand = registered[1]!
  expect(closeCommand.id).toBe("my_opencode.codememory-dashboard.close")
  expect(closeCommand.palette).toBe(true)
  ;(closeCommand.run as () => void)()
  expect(fixture.closedPanels).toEqual(["my_opencode.codememory-dashboard"])
})

test("explains when the panel cannot open outside a session", () => {
  const fixture = createContext("2.4.3", false)
  dashboard.setup(fixture.context as never)

  const command = (fixture.commands[0] as { commands: Array<Record<string, unknown>> }).commands[0]!
  ;(command.run as () => void)()
  expect(fixture.toasts).toEqual([
    {
      variant: "info",
      message: "Open the Codememory dashboard from an active session.",
    },
  ])
})

test("does not register panel APIs on an unqualified host", () => {
  const fixture = createContext("2.3.2")

  expect(dashboard.setup(fixture.context as never)).toBeUndefined()
  expect(fixture.commands).toHaveLength(0)
  expect(fixture.slots).toHaveLength(0)
  expect(fixture.toasts).toEqual([
    {
      variant: "warning",
      message: "Codememory dashboard requires OpenCode 2.4.3 or 2.5.1; found 2.3.2.",
    },
  ])
})
