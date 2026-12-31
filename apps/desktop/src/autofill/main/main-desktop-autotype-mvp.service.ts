// MVP, delete with PM-41067

import { spawn } from "node:child_process";
import { join } from "node:path";
import { createInterface } from "node:readline";

import { app, ipcMain, globalShortcut, Notification } from "electron";

import { autotype_mvp } from "@bitwarden/desktop-napi";
import { LogService } from "@bitwarden/logging";

import { WindowMain } from "../../main/window.main";
import { stringIsNotUndefinedNullAndEmpty } from "../../utils";
import { AutotypeConfig } from "../models/autotype-config";
import { AutotypeMatchError } from "../models/autotype-errors";
import { AutotypeVaultData } from "../models/autotype-vault-data";
import { AUTOTYPE_MVP_IPC_CHANNELS } from "../models/ipc-channels";
import { AutotypeKeyboardShortcut } from "../models/main-autotype-keyboard-shortcut";

export class MainDesktopAutotypeMvpService {
  private readonly kde =
    process.platform === "linux" &&
    process.env.XDG_CURRENT_DESKTOP?.split(":").includes("KDE") &&
    !!(process.env.WAYLAND_DISPLAY || process.env.XDG_SESSION_TYPE === "wayland");
  private shortcutProcess?: ReturnType<typeof spawn>;
  private kdeEnabled = false;
  private requestId = 0;
  private pendingRequest?: number;
  private autotypeKeyboardShortcut: AutotypeKeyboardShortcut;

  constructor(
    private logService: LogService,
    private windowMain: WindowMain,
  ) {
    this.autotypeKeyboardShortcut = new AutotypeKeyboardShortcut();

    this.registerIpcListeners();
  }

  registerIpcListeners() {
    ipcMain.on(AUTOTYPE_MVP_IPC_CHANNELS.TOGGLE, (_event, enable: boolean) => {
      if (enable) {
        this.enableAutotype();
      } else {
        this.disableAutotype();
      }
    });

    ipcMain.on(AUTOTYPE_MVP_IPC_CHANNELS.CONFIGURE, (_event, config: AutotypeConfig) => {
      const newKeyboardShortcut = new AutotypeKeyboardShortcut();
      const newKeyboardShortcutIsValid = newKeyboardShortcut.set(config.keyboardShortcut);

      if (!newKeyboardShortcutIsValid) {
        this.logService.error("Configure autotype failed: the keyboard shortcut is invalid.");
        return;
      }

      this.setKeyboardShortcut(newKeyboardShortcut);
    });

    ipcMain.on(
      AUTOTYPE_MVP_IPC_CHANNELS.EXECUTE,
      (event, vaultData: AutotypeVaultData, requestId: number) => {
        if (
          this.pendingRequest === undefined ||
          requestId !== this.pendingRequest ||
          event.sender !== this.windowMain.win?.webContents
        ) {
          return;
        }
        this.pendingRequest = undefined;
        if (
          stringIsNotUndefinedNullAndEmpty(vaultData.username) &&
          stringIsNotUndefinedNullAndEmpty(vaultData.password)
        ) {
          try {
            this.doAutotype(vaultData, this.autotypeKeyboardShortcut.getArrayFormat());
          } catch {
            this.logService.error("Autotype failed or the target window changed.");
            this.notify(
              "输入失败。请检查窗口焦点、ydotoold 和字符支持。",
              "Check window focus, ydotoold and keyboard support.",
            );
          }
        }
      },
    );

    ipcMain.on(
      AUTOTYPE_MVP_IPC_CHANNELS.EXECUTION_ERROR,
      (_event, matchError: AutotypeMatchError) => {
        this.notify(
          "未找到唯一可用的登录项。请检查 apptitle:// 窗口标题匹配。",
          "No unique eligible login. Check the apptitle:// window title match.",
        );
        this.logService.error(AUTOTYPE_MVP_IPC_CHANNELS.EXECUTION_ERROR, matchError.errorMessage);
      },
    );
  }

  private notify(zh: string, en: string) {
    if (this.kde && Notification.isSupported()) {
      new Notification({
        title: "Bitwarden",
        body: app.getLocale().startsWith("zh") ? zh : en,
      }).show();
    }
  }

  private startKdeShortcut() {
    if (this.shortcutProcess) {
      return;
    }
    const directory = app.isPackaged
      ? process.resourcesPath
      : join(app.getAppPath(), "..", "resources");
    const child = spawn("/usr/bin/python3", [
      "-I",
      join(directory, "linux-provider", "shortcut.py"),
      ...this.autotypeKeyboardShortcut.getArrayFormat(),
    ]);
    this.shortcutProcess = child;
    child.stderr.resume();
    child.on("error", () => this.logService.error("KDE shortcut helper unavailable."));
    child.stdin.on("error", () => this.logService.error("KDE shortcut pipe closed."));
    createInterface({ input: child.stdout }).on("line", (line) => {
      if (line === "activate" && this.kdeEnabled && child.stdin.writable) {
        this.activate();
      }
    });
    child.once("close", () => {
      this.shortcutProcess = undefined;
      if (!this.kdeEnabled) {
        return;
      }
      if (child.stdin.writableEnded) {
        // A reconfiguration must wait for the old KDE action to be removed.
        this.startKdeShortcut();
      } else {
        this.kdeEnabled = false;
        this.notify(
          "KDE 快捷键注册失败。请检查快捷键冲突或更换组合键。",
          "KDE shortcut registration failed. Check for conflicts or choose another shortcut.",
        );
      }
    });
  }

  // Deregister the keyboard shortcut if registered.
  disableAutotype() {
    this.pendingRequest = undefined;
    if (this.kde) {
      this.kdeEnabled = false;
      this.shortcutProcess?.stdin?.end();
      return;
    }
    const formattedKeyboardShortcut = this.autotypeKeyboardShortcut.getElectronFormat();

    if (globalShortcut.isRegistered(formattedKeyboardShortcut)) {
      globalShortcut.unregister(formattedKeyboardShortcut);
      this.logService.debug("Autotype disabled.");
    } else {
      this.logService.debug("Autotype is not registered, implicitly disabled.");
    }
  }

  dispose() {
    ipcMain.removeAllListeners(AUTOTYPE_MVP_IPC_CHANNELS.TOGGLE);
    ipcMain.removeAllListeners(AUTOTYPE_MVP_IPC_CHANNELS.CONFIGURE);
    ipcMain.removeAllListeners(AUTOTYPE_MVP_IPC_CHANNELS.EXECUTE);
    ipcMain.removeAllListeners(AUTOTYPE_MVP_IPC_CHANNELS.EXECUTION_ERROR);

    // Also unregister the global shortcut
    this.disableAutotype();
  }

  // Register the current keyboard shortcut if not already registered.
  private enableAutotype() {
    if (this.kde) {
      this.kdeEnabled = true;
      this.startKdeShortcut();
      return;
    }
    const formattedKeyboardShortcut = this.autotypeKeyboardShortcut.getElectronFormat();
    if (globalShortcut.isRegistered(formattedKeyboardShortcut)) {
      this.logService.debug(
        "Autotype is already enabled with this keyboard shortcut: " + formattedKeyboardShortcut,
      );
      return;
    }

    const result = globalShortcut.register(formattedKeyboardShortcut, () => this.activate());
    result
      ? this.logService.debug("Autotype enabled.")
      : this.logService.error("Failed to enable Autotype.");
  }

  private activate() {
    if (this.windowMain.win != null && !this.windowMain.win.isDestroyed()) {
      this.pendingRequest = undefined;
      let windowTitle: string;
      try {
        windowTitle = autotype_mvp.getForegroundWindowTitle();
      } catch {
        this.logService.error("Autotype could not read the active window.");
        this.notify(
          "无法通过 KWin 读取活动窗口。",
          "Could not read the active window through KWin.",
        );
        return;
      }

      this.pendingRequest = ++this.requestId;
      this.windowMain.win.webContents.send(AUTOTYPE_MVP_IPC_CHANNELS.LISTEN, {
        windowTitle,
        requestId: this.pendingRequest,
      });
    } else {
      this.logService.debug(
        "Autotype keyboard shortcut activated, but the main window does not exist.",
      );
    }
  }

  // Set the keyboard shortcut if it differs from the present one. If
  // the keyboard shortcut is set, de-register the old shortcut first.
  private setKeyboardShortcut(keyboardShortcut: AutotypeKeyboardShortcut) {
    if (
      keyboardShortcut.getElectronFormat() !== this.autotypeKeyboardShortcut.getElectronFormat()
    ) {
      const registered = this.kde
        ? this.kdeEnabled
        : globalShortcut.isRegistered(this.autotypeKeyboardShortcut.getElectronFormat());
      if (registered) {
        this.disableAutotype();
      }
      this.autotypeKeyboardShortcut = keyboardShortcut;
      if (registered) {
        this.enableAutotype();
      }
    } else {
      this.logService.debug(
        "setKeyboardShortcut() called but shortcut is not different from current.",
      );
    }
  }

  private doAutotype(vaultData: AutotypeVaultData, keyboardShortcut: string[]) {
    const TAB = "\t";
    const inputPattern = vaultData.username + TAB + vaultData.password;
    const inputArray = new Array<number>(inputPattern.length);

    for (let i = 0; i < inputPattern.length; i++) {
      inputArray[i] = inputPattern.charCodeAt(i);
    }

    autotype_mvp.typeInput(inputArray, keyboardShortcut);
  }
}
