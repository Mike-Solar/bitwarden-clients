import { TestBed } from "@angular/core/testing";

import { DeviceType } from "@bitwarden/common/enums";
import { I18nService } from "@bitwarden/common/platform/abstractions/i18n.service";
import { PlatformUtilsService } from "@bitwarden/common/platform/abstractions/platform-utils.service";

import { LinuxProviderComponent } from "./linux-provider.component";

describe("LinuxProviderComponent", () => {
  const original = Reflect.get(globalThis, "ipc");
  const linuxProvider = jest.fn();
  const kde = { ok: true, walletAllowed: true, wallet: "kde", secret: "kde" };
  beforeEach(() => {
    Object.assign(globalThis, { ipc: { autofill: { desktopAutofill: { linuxProvider } } } });
    TestBed.configureTestingModule({
      imports: [LinuxProviderComponent],
      providers: [
        { provide: PlatformUtilsService, useValue: { getDevice: () => DeviceType.LinuxDesktop } },
        { provide: I18nService, useValue: { t: (key: string) => key } },
      ],
    });
  });
  afterEach(() => {
    Object.assign(globalThis, { ipc: original });
    linuxProvider.mockReset();
  });

  async function render() {
    const fixture = TestBed.createComponent(LinuxProviderComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture;
  }
  it("switches both services and offers restoration", async () => {
    linuxProvider
      .mockResolvedValueOnce(kde)
      .mockResolvedValueOnce({
        ...kde,
        wallet: "bitwarden",
        secret: "bitwarden",
        autoTakeover: true,
      })
      .mockResolvedValueOnce(kde);
    const fixture = await render();
    for (const action of ["replace", "restore"]) {
      fixture.nativeElement.querySelector(`[data-testid="linux-${action}"]`).click();
      await fixture.whenStable();
      fixture.detectChanges();
      expect(linuxProvider).toHaveBeenLastCalledWith(action);
    }
    expect(fixture.nativeElement.querySelector('[data-testid="linux-replace"]')).toBeTruthy();
  });
  it("allows opting out even when KDE still owns both names", async () => {
    linuxProvider.mockResolvedValueOnce({ ...kde, autoTakeover: true }).mockResolvedValueOnce(kde);
    const fixture = await render();
    fixture.nativeElement.querySelector('[data-testid="linux-restore"]').click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(linuxProvider).toHaveBeenLastCalledWith("restore");
    expect(fixture.nativeElement.querySelector('[data-testid="linux-restore"]')).toBeNull();
  });

  it("blocks takeover of a different manager", async () => {
    linuxProvider.mockResolvedValueOnce({ ...kde, secret: "other" });
    const fixture = await render();
    expect(
      fixture.nativeElement
        .querySelector('[data-testid="linux-replace"]')
        .getAttribute("aria-disabled"),
    ).toBe("true");
  });
});
