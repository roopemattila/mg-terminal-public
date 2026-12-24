import { useEffect, useMemo, useState } from "react";

import { bridge } from "@/api/client";

import { CommandBar, openCommandBar } from "@/workspace/CommandBar";
import { HelpOverlay, SettingsDialog, useWorkspaceShortcuts } from "@/workspace/Overlays";
import { TopBar } from "@/workspace/TopBar";
import { Workspace } from "@/workspace/Workspace";

export function App() {
  const [overlay, setOverlay] = useState<"help" | "settings" | null>(null);
  const open = useMemo(
    () => ({ help: () => setOverlay("help"), settings: () => setOverlay("settings") }),
    [],
  );
  useWorkspaceShortcuts(open);

  // Update: Electron notifies when the project's build, Python or database changed.
  const [update, setUpdate] = useState<"idle" | "available" | "applying">("idle");
  useEffect(() => bridge?.onUpdateAvailable?.(() => setUpdate("available")), []);
  const applyUpdate = async () => {
    setUpdate("applying");
    await bridge?.applyUpdate?.();
  };

  return (
    <div className="flex h-full flex-col">
      <TopBar
        onSearch={() => openCommandBar("")}
        onHelp={open.help}
        onSettings={open.settings}
        update={update}
        onUpdate={applyUpdate}
      />
      <main className="min-h-0 flex-1 p-1.5">
        <Workspace />
      </main>
      <CommandBar />
      {overlay === "help" && <HelpOverlay onClose={() => setOverlay(null)} />}
      {overlay === "settings" && <SettingsDialog onClose={() => setOverlay(null)} />}
    </div>
  );
}
