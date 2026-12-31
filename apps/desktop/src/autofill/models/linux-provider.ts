export type LinuxProviderAction = "status" | "replace" | "restore" | "startFido" | "stopFido";
export type ProviderOwner = "bitwarden" | "kde" | "other" | "unknown" | "free";
export type WalletState = {
  wallet: ProviderOwner;
  secret: ProviderOwner;
  ok: boolean;
  autoTakeover?: boolean;
};
export type LinuxProviderState = WalletState & {
  fido: boolean;
  walletAllowed: boolean;
  fidoAllowed: boolean;
};
