import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("avfsDesktop", {
  getConnectionInfo: () => ipcRenderer.invoke("avfs:get-connection-info"),
  restartCore: () => ipcRenderer.invoke("avfs:restart-core"),
  getCoreStatus: () => ipcRenderer.invoke("avfs:get-core-status"),
  pickMediaFile: () => ipcRenderer.invoke("avfs:pick-media-file"),
});
