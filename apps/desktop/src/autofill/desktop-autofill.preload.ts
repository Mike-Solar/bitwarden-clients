import { ipcRenderer } from "electron";

import type { passkey_authenticator } from "@bitwarden/desktop-napi";

import { RunCommandParams, RunCommandResult } from "./main/main-desktop-autofill.service";
import { AutofillCommand } from "./models/autofill-command";
import {
  AutofillIpcChannelControl,
  AutofillIpcChannelIncoming,
  AutofillIpcChannelOutgoing,
  AutofillIpcDefinitionMap,
  AutofillIpcErrorKind,
  AutofillIpcRequest,
  AutofillIpcResponse,
} from "./models/autofill-ipc-channels";
import { CompletionCallback, IpcListener } from "./models/ipc-handler.type";
import type { LinuxProviderAction, LinuxProviderState } from "./models/linux-provider";
import type { SystemRequest, SystemResult } from "./models/system-credential";

export const DesktopAutofillPreload = {
  linuxProvider: (action: LinuxProviderAction): Promise<LinuxProviderState> =>
    ipcRenderer.invoke("linux-provider", action),
  listenSystemCredential: (
    fn: (
      request: SystemRequest,
      choose: (names: string[]) => Promise<number>,
      onCancel: (cancel: () => void) => void,
    ) => Promise<SystemResult>,
  ) => {
    ipcRenderer.on("system-credential", async (_event, id: string, request: SystemRequest) => {
      const channel = "system-credential:" + id;
      const controller = new AbortController();
      const cancel = (_event: Electron.IpcRendererEvent, token: string) => {
        if (token === id) {
          controller.abort();
        }
      };
      ipcRenderer.on("system-credential-cancel", cancel);
      try {
        const result = await fn(
          request,
          (names) => ipcRenderer.invoke(channel, names),
          (callback) => controller.signal.addEventListener("abort", callback, { once: true }),
        );
        ipcRenderer.send(channel, result);
      } catch {
        ipcRenderer.send(channel, null);
      } finally {
        ipcRenderer.removeListener("system-credential-cancel", cancel);
      }
    });
  },
  runCommand: <C extends AutofillCommand>(
    params: RunCommandParams<C>,
  ): Promise<RunCommandResult<C>> =>
    ipcRenderer.invoke(AutofillIpcChannelControl.RunCommand, params),

  listenerReady: () => ipcRenderer.send("autofill.listenerReady"),

  /**
   * Returns the native handle of the Bitwarden app window, for native prompts
   * that must attach themselves to a window. Resolves to null when there is no
   * window, e.g. while the app is starting up.
   */
  getAppWindowHandle: (): Promise<Uint8Array | null> =>
    ipcRenderer.invoke(AutofillIpcChannelControl.GetAppWindowHandle),

  /**
   * Asks the main process to enable native credential sync. The main process only registers the
   * native OS credential provider and starts the autofill IPC server once this is called, which
   * the renderer does on platforms that support a native credential provider. Each call
   * re-submits the registration. Resolves to whether registration succeeded and native autofill
   * is running in the main process.
   */
  enable: (): Promise<boolean> => ipcRenderer.invoke(AutofillIpcChannelControl.Enable),

  /** Resolves to the app's status as a passkey provider with the OS. */
  getPasskeyProviderState: (): Promise<passkey_authenticator.PasskeyProviderState> =>
    ipcRenderer.invoke(AutofillIpcChannelControl.GetPasskeyProviderState),

  listenCancelRequest: makeListener(AutofillIpcChannelIncoming.CancelRequest),

  listenLockStatus: makeListener(
    AutofillIpcChannelIncoming.LockStatus,
    AutofillIpcChannelOutgoing.LockStatus,
  ),

  listenNativeStatus: makeListener(AutofillIpcChannelIncoming.NativeStatus),

  listenPasskeyRegistration: makeListener(
    AutofillIpcChannelIncoming.PasskeyRegistration,
    AutofillIpcChannelOutgoing.PasskeyRegistration,
  ),
  listenPasskeyAssertion: makeListener(
    AutofillIpcChannelIncoming.PasskeyAssertion,
    AutofillIpcChannelOutgoing.PasskeyAssertion,
  ),

  listenPasskeyAssertionWithoutUserInterface: makeListener(
    AutofillIpcChannelIncoming.PasskeyAssertionWithoutUserInterface,
    AutofillIpcChannelOutgoing.PasskeyAssertion,
  ),
};

function makeListener<K extends AutofillIpcChannelIncoming>(
  incomingChannel: K,
  outgoingChannel?: AutofillIpcDefinitionMap[K]["outgoing"],
) {
  return (fn: IpcListener<AutofillIpcRequest<K>, AutofillIpcResponse<K>>) => {
    ipcRenderer.on(
      incomingChannel,
      (
        _event,
        data: {
          clientId: number;
          sequenceNumber: number;
          request: AutofillIpcRequest<K>;
        },
      ) => {
        const { clientId, sequenceNumber, request } = data;
        const completeCallback: CompletionCallback<AutofillIpcResponse<K>> | undefined =
          outgoingChannel
            ? (error, response, kind?: AutofillIpcErrorKind) => {
                if (error) {
                  ipcRenderer.send(AutofillIpcChannelOutgoing.Error, {
                    clientId,
                    sequenceNumber,
                    error: error.message,
                    kind,
                  });
                  return;
                }

                ipcRenderer.send(outgoingChannel, {
                  clientId,
                  sequenceNumber,
                  response,
                });
              }
            : undefined;
        fn(clientId, sequenceNumber, request, completeCallback);
      },
    );
  };
}
