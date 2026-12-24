// The only bridge between the renderer and the main process: backend address,
// token and workspace persistence. No Node access in the renderer.
"use strict";

const { contextBridge, ipcRenderer } = require("electron");

const config = ipcRenderer.sendSync("mgt:config");

contextBridge.exposeInMainWorld("mgt", {
  apiBase: config.apiBase,
  token: config.token,
  loadWorkspace: () => ipcRenderer.invoke("mgt:workspace:load"),
  saveWorkspace: (data) => ipcRenderer.invoke("mgt:workspace:save", data),
  // Update: the project build, Python code or database changed (see main.cjs).
  onUpdateAvailable: (callback) => {
    const listener = () => callback();
    ipcRenderer.on("mgt:update-available", listener);
    return () => ipcRenderer.removeListener("mgt:update-available", listener);
  },
  applyUpdate: () => ipcRenderer.invoke("mgt:apply-update"),
});
