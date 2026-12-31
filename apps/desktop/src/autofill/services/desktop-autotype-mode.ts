import { combineLatest, distinctUntilChanged, map, Observable, of } from "rxjs";

import { AutotypeFeatureFlagState } from "@bitwarden/common/desktop-native/enums/autotype-feature-flag-state.enum";
import { DeviceType } from "@bitwarden/common/enums";
import { FeatureFlag } from "@bitwarden/common/enums/feature-flag.enum";
import { ConfigService } from "@bitwarden/common/platform/abstractions/config/config.service";

// Application pairing is Windows-only. Other desktop builds use explicit apptitle:// entries.
export function desktopAutotypeMode$(
  config: ConfigService,
  device: DeviceType,
): Observable<AutotypeFeatureFlagState> {
  if (device === DeviceType.MacOsDesktop || device === DeviceType.LinuxDesktop) {
    return of(AutotypeFeatureFlagState.Mvp);
  }
  if (device !== DeviceType.WindowsDesktop) {
    return of(AutotypeFeatureFlagState.Off);
  }

  return combineLatest([
    config.getFeatureFlag$(FeatureFlag.WindowsDesktopAutotype),
    config.getFeatureFlag$(FeatureFlag.WindowsDesktopAutotypeGA),
  ]).pipe(
    map(([mvp, ga]) => {
      if (!ga) {
        return AutotypeFeatureFlagState.Mvp;
      }
      // Keep the upstream fail-closed behavior for conflicting flags.
      return mvp ? AutotypeFeatureFlagState.Off : AutotypeFeatureFlagState.Ga;
    }),
    distinctUntilChanged(),
  );
}
