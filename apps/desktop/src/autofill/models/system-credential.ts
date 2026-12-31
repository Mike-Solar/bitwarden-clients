import type { autofill } from "@bitwarden/desktop-napi";

export type PasswordQuery =
  | { kind: "password"; origin: string; code: string; record?: string }
  | { kind: "probe"; folder: string; key?: string }
  | { kind: "wallet"; folder: string; key: string; caller: string }
  | { kind: "secret"; attributes: Record<string, string>; caller: string };

export type SystemRequest =
  | PasswordQuery
  | { kind: "lookup"; attributes: Record<string, string> }
  | { kind: "create"; request: autofill.PasskeyRegistrationRequest }
  | { kind: "get"; request: autofill.PasskeyAssertionRequest };

export type SystemResult =
  | { found: boolean }
  | autofill.PasswordResponse
  | autofill.PasskeyRegistrationResponse
  | autofill.PasskeyAssertionResponse;
