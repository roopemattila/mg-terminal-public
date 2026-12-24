import { useCallback, useEffect } from "react";
import { DockviewReact, type DockviewReadyEvent, type DockviewTheme } from "dockview-react";

import { PANEL_COMPONENTS } from "@/panels/registry";
import { links } from "./links";
import { PanelTab } from "./PanelTab";
import { defaultLayout, loadSaved, scheduleSave, setDockApi } from "./actions";


const theme: DockviewTheme = {
  name: "mgt",
  className: "dockview-theme-mgt",
  colorScheme: "dark",
  gap: 6,
};

export function Workspace() {
  const onReady = useCallback(async (event: DockviewReadyEvent) => {
    const api = event.api;
    setDockApi(api);
    const saved = await loadSaved();
    try {
      if (saved) {
        links.setGroups(saved.groups);
        api.fromJSON(saved.layout as Parameters<typeof api.fromJSON>[0]);
      }
      if (api.panels.length === 0) defaultLayout(api);
    } catch {
      // Outdated or broken saved state: start from the default layout.
      defaultLayout(api);
    }
    links.setActivePanel(api.activePanel?.id ?? null);
    api.onDidActivePanelChange((e) => links.setActivePanel(e.panel?.id ?? null));
    api.onDidLayoutChange(scheduleSave);
  }, []);

  useEffect(() => links.subscribe(scheduleSave), []);

  return (
    <DockviewReact
      className="h-full w-full"
      theme={theme}
      components={PANEL_COMPONENTS}
      defaultTabComponent={PanelTab}
      onReady={onReady}
    />
  );
}
