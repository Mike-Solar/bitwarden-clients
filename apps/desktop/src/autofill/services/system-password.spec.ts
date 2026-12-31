import { UriMatchStrategy } from "@bitwarden/common/models/domain/domain-service";
import { CipherRepromptType, CipherType } from "@bitwarden/common/vault/enums";
import { CipherView } from "@bitwarden/common/vault/models/view/cipher.view";

import { matchesPassword } from "./system-password";

describe("system password selection", () => {
  const password = { kind: "password" as const, origin: "https://example.org", code: "123456" };
  function fixture() {
    return {
      type: CipherType.Login,
      viewPassword: true,
      reprompt: CipherRepromptType.None,
      login: { username: "test", password: "fake", uris: [{ uri: "https://example.org/path" }] },
      fields: [
        { name: "KWallet", value: '["folder", "key"]' },
        { name: "Secret Service", value: '{"app":"test","key":"one"}' },
      ],
    } as unknown as CipherView;
  }
  it("only accepts the exact HTTPS origin", () => {
    const item = fixture();
    expect(matchesPassword(item, password)).toBe(true);
    for (const uri of [
      "https://example.org.evil.test",
      "https://example.org:8443",
      "http://example.org",
      "https://example.org@evil.test",
    ]) {
      item.login.uris[0].uri = uri;
      expect(matchesPassword(item, password)).toBe(false);
    }
  });
  it("respects exclusions and reprompt", () => {
    const item = fixture();
    item.login.uris[0].match = UriMatchStrategy.Never;
    expect(matchesPassword(item, password)).toBe(false);
    item.login.uris[0].match = UriMatchStrategy.Host;
    item.reprompt = CipherRepromptType.Password;
    expect(matchesPassword(item, password)).toBe(false);
    item.reprompt = CipherRepromptType.None;
    item.viewPassword = false;
    expect(matchesPassword(item, password)).toBe(false);
  });
  it("requires explicit local mappings", () => {
    const item = fixture();
    expect(
      matchesPassword(item, { kind: "wallet", folder: "folder", key: "key", caller: "app" }),
    ).toBe(true);
    expect(
      matchesPassword(item, { kind: "wallet", folder: "folder", key: "other", caller: "app" }),
    ).toBe(false);
    expect(
      matchesPassword(item, { kind: "secret", attributes: { app: "test" }, caller: "app" }),
    ).toBe(false);
    expect(
      matchesPassword(item, {
        kind: "secret",
        attributes: { key: "one", app: "test" },
        caller: "app",
      }),
    ).toBe(true);
  });
});
