import { spawn } from "node:child_process";
import { join } from "node:path";
import { createInterface } from "node:readline";

import { app } from "electron";

import { LogService } from "@bitwarden/common/platform/abstractions/log.service";

import { SystemRequest, SystemResult } from "../models/system-credential";

import { SystemCredentialBroker } from "./system-credential";

export function startLinuxProvider(broker: SystemCredentialBroker, log: LogService, fido: boolean) {
  const script = fido ? "fido.py" : "provider.py";
  const directory = app.isPackaged ? process.resourcesPath : join(app.getAppPath(), "..", "resources");
  const child = spawn("/usr/bin/python3", ["-I", join(directory, "linux-provider", script)], {
    stdio: ["pipe", "pipe", "pipe"],
  });
  const requests = new Map<string, AbortController>();
  const fail = () => log.error("Linux credential helper unavailable: " + script);
  child.on("error", fail);
  child.stdin.on("error", fail);
  child.stderr.on("data", fail);
  child.on("exit", () => {
    for (const controller of requests.values()) {
      controller.abort();
    }
    requests.clear();
  });
  app.once("will-quit", () => child.kill());
  const lines = createInterface({ input: child.stdout });
  lines.on("line", (line) => {
    let data: { id: string; request: SystemRequest; cancel?: string };
    try {
      data = JSON.parse(line);
    } catch {
      fail();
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
}
