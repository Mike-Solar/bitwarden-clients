import { PasswordRepromptService } from "@bitwarden/vault";

import {
  DesktopFido2UserVerificationService,
  Fido2UserVerificationRequest,
  UserVerificationCanceled,
} from "./desktop-fido2-user-verification.service.abstraction";

export class DesktopFido2LinuxUserVerificationService implements DesktopFido2UserVerificationService {
  constructor(private readonly reprompt: PasswordRepromptService) {}

  async verify(_request: Fido2UserVerificationRequest, { signal }: { signal: AbortSignal }) {
    signal.throwIfAborted();
    // showPasswordPrompt alone can resolve true when there is no master password.
    if (!(await this.reprompt.enabled())) {
      return false;
    }
    signal.throwIfAborted();
    if (!(await this.reprompt.showPasswordPrompt())) {
      throw new UserVerificationCanceled();
    }
    signal.throwIfAborted();
    return true;
  }
}
