import { app, BrowserWindow, dialog, ipcMain } from "electron";
import { spawn, type ChildProcess } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

let coreProcess: ChildProcess | null = null;
let coreBaseUrl: string | null = null;
let coreAuthToken: string | null = null;

function resolvePythonExecutable(): string {
  if (process.env.AVFS_PYTHON) return process.env.AVFS_PYTHON;
  const repoVenv = path.resolve(__dirname, "..", "..", ".venv", "Scripts", "python.exe");
  return repoVenv;
}

function resolveProjectsRoot(): string {
  if (process.env.AVFS_PROJECTS) return process.env.AVFS_PROJECTS;
  return path.join(app.getPath("userData"), "projects");
}

function startPythonCore(): Promise<{ baseUrl: string; authToken: string }> {
  return new Promise((resolve, reject) => {
    if (coreProcess && coreBaseUrl && coreAuthToken) {
      resolve({ baseUrl: coreBaseUrl, authToken: coreAuthToken });
      return;
    }

    const token = crypto.randomBytes(24).toString("hex");
    const pythonExe = resolvePythonExecutable();
    const projectsRoot = resolveProjectsRoot();
    const srcRoot = path.resolve(__dirname, "..", "..", "src");

    const proc = spawn(
      pythonExe,
      [
        "-m",
        "avfs.server",
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--projects-root",
        projectsRoot,
        "--auth-token",
        token,
      ],
      {
        env: {
          ...process.env,
          PYTHONPATH: srcRoot,
          PYTHONUNBUFFERED: "1",
        },
        stdio: ["ignore", "pipe", "pipe"],
      }
    );

    coreProcess = proc;
    coreAuthToken = token;

    let resolved = false;
    const timeout = setTimeout(() => {
      if (!resolved) {
        reject(new Error("Timed out waiting for AVFS Python Core to start."));
      }
    }, 15000);

    proc.stdout?.on("data", (chunk: Buffer) => {
      const lines = chunk.toString("utf-8").split(/\r?\n/);
      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          const msg = JSON.parse(line) as { status?: string; host?: string; port?: number };
          if (msg.status === "listening" && msg.port) {
            coreBaseUrl = `http://127.0.0.1:${msg.port}`;
            resolved = true;
            clearTimeout(timeout);
            resolve({ baseUrl: coreBaseUrl, authToken: token });
          }
        } catch {
          // Ignore non-JSON log lines.
        }
      }
    });

    proc.on("exit", () => {
      coreProcess = null;
      coreBaseUrl = null;
    });

    proc.on("error", (err) => {
      if (!resolved) {
        clearTimeout(timeout);
        reject(err);
      }
    });
  });
}

function stopPythonCore(): void {
  if (coreProcess) {
    coreProcess.kill();
    coreProcess = null;
    coreBaseUrl = null;
    coreAuthToken = null;
  }
}

async function createMainWindow(): Promise<void> {
  await startPythonCore();

  const win = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 960,
    minHeight: 640,
    title: "AVFS 创作工作台 — 3D Cel Studio",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });

  const devUrl = process.env.AVFS_DEV_URL;
  if (devUrl) {
    await win.loadURL(devUrl);
  } else {
    const distHtml = path.resolve(__dirname, "..", "..", "app", "dist", "index.html");
    await win.loadFile(distHtml);
  }

  if (process.env.AVFS_SMOKE_TEST === "1") {
    const bridgeOk = await win.webContents.executeJavaScript(
      "Boolean(window.avfsDesktop && typeof window.avfsDesktop.getConnectionInfo === 'function')"
    );
    const nodeExposed = await win.webContents.executeJavaScript("typeof process !== 'undefined' && Boolean(process?.versions?.node)");
    const title = await win.webContents.executeJavaScript("document.title");
    const smokePayload = JSON.stringify({
      smoke: "ok",
      baseUrl: coreBaseUrl,
      hasToken: Boolean(coreAuthToken),
      bridgeOk,
      nodeExposed,
      title,
    });
    if (process.env.AVFS_SMOKE_OUT) {
      fs.writeFileSync(process.env.AVFS_SMOKE_OUT, smokePayload, "utf-8");
    }
    console.log(smokePayload);
    stopPythonCore();
    app.quit();
  }
}

ipcMain.handle("avfs:get-connection-info", async () => {
  const info = await startPythonCore();
  return { ...info, mode: "local" as const };
});

ipcMain.handle("avfs:restart-core", async () => {
  stopPythonCore();
  return startPythonCore();
});

ipcMain.handle("avfs:get-core-status", async () => {
  return { running: Boolean(coreProcess && coreBaseUrl), baseUrl: coreBaseUrl };
});

ipcMain.handle("avfs:pick-media-file", async () => {
  const res = await dialog.showOpenDialog({
    properties: ["openFile"],
    filters: [{ name: "Media Files", extensions: ["mp4", "mov", "png", "jpg"] }],
  });
  return res.canceled || res.filePaths.length === 0 ? null : res.filePaths[0];
});

app.whenReady().then(() => {
  void createMainWindow();
});

app.on("before-quit", () => {
  stopPythonCore();
});

app.on("window-all-closed", () => {
  stopPythonCore();
  if (process.platform !== "darwin") {
    app.quit();
  }
});
