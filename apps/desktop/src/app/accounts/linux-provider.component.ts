import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from "@angular/core";

import { DeviceType } from "@bitwarden/common/enums";
import { PlatformUtilsService } from "@bitwarden/common/platform/abstractions/platform-utils.service";
import { BadgeComponent, ButtonModule, LinkModule } from "@bitwarden/components";
import { I18nPipe } from "@bitwarden/ui-common";

import {
  LinuxProviderAction,
  LinuxProviderState,
  ProviderOwner,
} from "../../autofill/models/linux-provider";

@Component({
  selector: "app-linux-provider",
  templateUrl: "./linux-provider.component.html",
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [BadgeComponent, ButtonModule, LinkModule, I18nPipe],
})
export class LinuxProviderComponent implements OnInit {
  protected readonly linux = inject(PlatformUtilsService).getDevice() === DeviceType.LinuxDesktop;
  protected readonly state = signal<LinuxProviderState | null>(null);
  protected readonly busy = signal(false);
  protected readonly error = signal(false);
  protected readonly active = computed(
    () => this.state()?.wallet === "bitwarden" && this.state()?.secret === "bitwarden",
  );
  protected readonly labels: Record<ProviderOwner, string> = {
    bitwarden: "bitwarden",
    kde: "linuxKde",
    other: "linuxOther",
    free: "linuxFree",
    unknown: "linuxUnknown",
  };
  ngOnInit() {
    if (this.linux) {
      void this.run("status");
    }
  }
  protected async run(action: LinuxProviderAction) {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set(false);
    try {
      const state = await ipc.autofill.desktopAutofill.linuxProvider(action);
      this.state.set(state);
      this.error.set(!state.ok || (action === "startFido" && !state.fido));
    } catch {
      this.state.set(null);
      this.error.set(true);
    } finally {
      this.busy.set(false);
    }
  }
}
