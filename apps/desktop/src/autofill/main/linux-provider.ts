import type { Writable } from "node:stream";
import { spawn } from "node:child_process";
import { join } from "node:path";
import { createInterface } from "node:readline";

import { app } from "electron";

import { LogService } from "@bitwarden/common/platform/abstractions/log.service";

import { WalletState } from "../models/linux-provider";
import { SystemRequest, SystemResult } from "../models/system-credential";

import { SystemCredentialBroker } from "./system-credential";

export function startLinuxProvider(broker: SystemCredentialBroker, log: LogService, fido: boolean) {
  const script = fido ? "fido.py" : "provider.py";
  const directory = app.isPackaged
    ? process.resourcesPath
    : join(app.getAppPath(), "..", "resources");
  const child = spawn(
    "/usr/bin/python3",
    [
      "-I",
      join(directory, "linux-provider", script),
      "--managed",
      ...(fido ? [] : ["--preference", join(app.getPath("userData"), "linux-wallet-provider")]),
    ],
    {
      stdio: ["pipe", "pipe", "pipe", "pipe"],
    },
  );
  const controlPipe = child.stdio[3] as Writable;
  let ready = false;
  let complete: ((state: WalletState | null) => void) | undefined;
  const stop = () => {
    child.kill();
  };
  const requests = new Map<string, AbortController>();
  const fail = () => log.error("Linux credential helper unavailable: " + script);
  controlPipe.on("error", fail);
  child.on("error", fail);
  child.stdin.on("error", fail);
  child.stderr.on("data", fail);
  child.on("close", () => {
    app.removeListener("will-quit", stop);
    ready = false;
    complete?.(null);
    for (const controller of requests.values()) {
      controller.abort();
    }
    requests.clear();
  });
  app.once("will-quit", stop);
  const lines = createInterface({ input: child.stdout });
  lines.on("line", (line) => {
    let data: {
      id: string;
      request: SystemRequest;
      cancel?: string;
      status?: WalletState;
      deviceReady?: boolean;
    };
    try {
      data = JSON.parse(line);
    } catch {
      fail();
      return;
    }
    if (data.deviceReady && fido) {
      ready = true;
      return;
    }
    if (data.status && !fido) {
      complete?.(data.status);
      return;
    }
    if (data.cancel) {
      requests.get(data.cancel)?.abort();
      return;
    }
    const { id, request } = data;
    if (
      !/^[a-f0-9]{32}$/.test(id) ||
      !(fido ? ["create", "get"] : ["wallet", "secret", "lookup", "probe"]).includes(request?.kind)
    ) {
      fail();
      return;
    }
    const controller = new AbortController();
    requests.set(id, controller);
    const reply = (result: SystemResult | null) => {
      requests.delete(id);
      if (child.stdin.writable && !controller.signal.aborted) {
        child.stdin.write(JSON.stringify({ id, result }) + "\n");
      }
    };
    void broker.request(request, controller.signal).then(reply, () => reply(null));
  });

  return {
    stop,
    get ready() {
      return ready && child.exitCode === null && !child.killed;
    },
    async control(action: "status" | "replace" | "restore"): Promise<WalletState | null> {
      if (fido || complete || child.exitCode !== null || !controlPipe.writable || requests.size) {
        return null;
      }
      return new Promise((resolve) => {
        const timer = setTimeout(() => {
          complete?.(null);
          stop();
        }, 16000);
        complete = (state) => {
          clearTimeout(timer);
          complete = undefined;
          resolve(state);
        };
        controlPipe.write({ status: "?", replace: "B", restore: "K" }[action]);
      });
    },
  };
}
