import { randomUUID } from "node:crypto";

import { dialog, ipcMain } from "electron";

import { WindowMain } from "../../main/window.main";
import { SystemRequest, SystemResult } from "../models/system-credential";

export class SystemCredentialBroker {
  private busy = false;
  constructor(private window: WindowMain) {}

  async request(request: SystemRequest, signal?: AbortSignal): Promise<SystemResult> {
    const contents = this.window.win?.webContents;
    if (!contents || contents.isDestroyed() || this.busy) {
      throw new Error("Credential provider unavailable");
    }
    this.busy = true;
    const id = randomUUID();
    const channel = "system-credential:" + id;
    const password =
      request.kind !== "probe" &&
      request.kind !== "lookup" &&
      request.kind !== "get" &&
      request.kind !== "create";
    let approved = !password;
    const controller = new AbortController();
    const cancel = () => controller.abort();
    const timer = setTimeout(cancel, 90000);
    signal?.addEventListener("abort", cancel, { once: true });
    try {
      if (request.kind === "get" || request.kind === "create") {
        const result = await dialog.showMessageBox({
          signal: controller.signal,
          type: "question",
          message: request.kind === "create" ? "Create a passkey?" : "Sign in with a passkey?",
          detail:
            "Security key request for " +
            request.request.rpId +
            "\nOnly continue if you initiated this request.",
          buttons: ["Cancel", "Continue"],
          defaultId: 0,
          cancelId: 0,
          noLink: true,
        });
        if (result.response !== 1 || controller.signal.aborted) {
          throw new Error("Passkey request declined");
        }
      }
      return await new Promise<SystemResult>((resolve, reject) => {
        controller.signal.addEventListener(
          "abort",
          () => {
            if (!contents.isDestroyed()) {
              contents.send("system-credential-cancel", id);
            }
            reject(new Error("Credential request expired"));
          },
          { once: true },
        );
        const fail = () => {
          clearTimeout(timer);
          reject(new Error("Credential request declined"));
        };
        ipcMain.handle(channel, async (event, names: string[]) => {
          if (!password || event.sender !== contents || !names.length || names.length > 10) {
            return -1;
          }
          const detail =
            request.kind === "password"
              ? "macOS AutoFill: " +
                request.origin +
                "\nOnly approve if the code in the extension matches: " +
                request.code
              : request.caller +
                "\n" +
                (request.kind === "wallet"
                  ? JSON.stringify([request.folder, request.key])
                  : JSON.stringify(request.attributes));
          const result = await dialog.showMessageBox({
            signal: controller.signal,
            type: "warning",
            message: "Share one password with this requester?",
            detail: detail.replace(/[\u202a-\u202e\u2066-\u2069]/gu, ""),
            buttons: [
              "Cancel",
              ...names.map(
                (n, i) =>
                  String(i + 1) +
                  ". " +
                  n.replace(/[\r\n\u202a-\u202e\u2066-\u2069]/gu, " ").slice(0, 80),
              ),
            ],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
          });
          approved = result.response > 0;
          return result.response - 1;
        });
        ipcMain.on(channel, (event, result: SystemResult | null) => {
          if (event.sender !== contents) {
            return;
          }
          if (!approved || !result) {
            fail();
            return;
          }
          clearTimeout(timer);
          resolve(result);
        });
        contents.send("system-credential", id, request);
      });
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", cancel);
      ipcMain.removeHandler(channel);
      ipcMain.removeAllListeners(channel);
      this.busy = false;
    }
  }
}
