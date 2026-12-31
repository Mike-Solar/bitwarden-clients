import { UriMatchStrategy } from "@bitwarden/common/models/domain/domain-service";
import { CipherRepromptType, CipherType } from "@bitwarden/common/vault/enums";
import { CipherView } from "@bitwarden/common/vault/models/view/cipher.view";

import { PasswordQuery } from "../models/system-credential";

export function matchesPassword(item: CipherView, query: PasswordQuery): boolean {
  if (
    item.type !== CipherType.Login ||
    item.isDeleted ||
    !item.viewPassword ||
    item.reprompt !== CipherRepromptType.None ||
    !item.login?.password
  ) {
    return false;
  }
  if (query.kind === "password") {
    return (
      (query.record == null || query.record === item.id) &&
      !!item.login.username &&
      !!item.login.uris?.some(({ uri, match }) => {
        if (
          !uri ||
          (match != null && match !== UriMatchStrategy.Domain && match !== UriMatchStrategy.Host)
        ) {
          return false;
        }
        try {
          const url = new URL(uri);
          return (
            url.protocol === "https:" &&
            !url.username &&
            !url.password &&
            url.origin === query.origin
          );
        } catch {
          return false;
        }
      })
    );
  }
  // Local programs may only request logins explicitly mapped by the vault owner.
  return !!item.fields?.some(({ name, value }) => {
    if (!value) {
      return false;
    }
    if (query.kind === "wallet" || query.kind === "probe") {
      if (name !== "KWallet") {
        return false;
      }
      try {
        const pair = JSON.parse(value);
        return (
          Array.isArray(pair) &&
          pair.length === 2 &&
          pair[0] === query.folder &&
          typeof pair[1] === "string" &&
          (query.key === undefined || pair[1] === query.key)
        );
      } catch {
        return false;
      }
    }
    if (name !== "Secret Service") {
      return false;
    }
    try {
      const attributes = JSON.parse(value);
      const keys = Object.keys(query.attributes);
      return (
        keys.length > 0 &&
        Object.keys(attributes).length === keys.length &&
        keys.every(
          (key) =>
            Object.prototype.hasOwnProperty.call(attributes, key) &&
            attributes[key] === query.attributes[key],
        )
      );
    } catch {
      return false;
    }
  });
}
