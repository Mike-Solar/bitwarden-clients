# Desktop autotype in this fork

Enable the autotype shortcut in desktop settings with an eligible Premium account and an unlocked vault. For title matching, add a URI such as `apptitle://Example Login` to one login. Focus the username field and press the configured shortcut. The sequence is username, Tab, password. Test with dummy data first.

Titles are case-insensitive substring matches and can be spoofed. Only trigger the shortcut in a trusted window. A title match cannot verify a website origin or the focused field. Use the browser extension for websites. Multiple matches, hidden passwords, and entries requiring reprompt are excluded from title-based filling.

| Desktop | Requirements |
| --- | --- |
| Windows | Built-in native input. When upstream application pairing is active, configure the paired app instead. |
| macOS | Allow Accessibility and Automation for System Events. Secure input and some keyboard layouts may prevent typing. |
| Linux X11 | Install `/usr/bin/xdotool`. |
| KDE Plasma 6 Wayland | Use KGlobalAccel (triggered on key release), KWin scripting over the session bus (system Python with dbus-python and PyGObject), and `/usr/bin/ydotool` with a user-restricted ydotoold socket. The helper has system-wide input privileges. Use a US keyboard layout and printable ASCII. |

On Plasma 6, the embedded Python helper loads a temporary KWin script for each focus check and unloads it before returning. Only the current KWin D-Bus owner can report the window ID and caption. To test recognition without sending keystrokes, run `cargo test -p autotype kwin_snapshot -- --ignored` from `desktop_native` with a window focused.

No helper is installed automatically. Sandboxed packages may block helper execution. Other Wayland compositors are unsupported.

## System credential providers

The following features are experimental. Use a disposable test account first. No HTTP endpoints or server changes are required. These integrations are separate from the title-based shortcut.

### Linux security key

Linux enables this provider by default. Use `--disable-bitwarden-fido2` to turn it off for one launch. Select the security-key option in the requesting app. The virtual key exists only while the helper runs.

The helper uses the kernel UHID interface and Python 3 with cbor2 6.3 or newer available to `/usr/bin/python3 -I`. The user needs access to `/dev/uhid` and the resulting FIDO hidraw device. UHID access is powerful. Do not make it world-writable or run the password manager as root. This path requires no credentialsd, daemon from this project, or browser extension.

The device speaks CTAPHID and CTAP 2.0 for ES256 registration and assertion. It reports an external authenticator. Platform-only clients will not discover it. Confirm the RP ID in Bitwarden only for requests you started. A security key receives the client data hash and RP ID from the client and cannot authenticate a browser origin independently. Verification uses Bitwarden’s vault unlock during the operation or its master password prompt. Accounts without a configured master password may need to lock the vault first. Silent operations, hardware attestation, PIN management, and authenticator extensions are unsupported.

### KDE Plasma 6 and Secret Service

Open **File → Settings → App settings (all accounts)** or **Settings → General** in the new layout. Under **System password manager**, check both service owners, switch to Bitwarden after confirmation, restore KDE Wallet or toggle FIDO2. The desktop profile remembers your choice. After confirmation, Bitwarden retries takeover at every launch, even while locked. Restore KDE Wallet to stop future attempts. The disable flag overrides the saved choice for one launch. On normal exit Bitwarden attempts to restart the KDE services it displaced. Other providers are never asked to quit.

On Linux the desktop app requests the session bus names `org.kde.kwalletd6` and `org.freedesktop.secrets` independently. This requires Python 3 with dbus-python and PyGObject available to the system interpreter. Use `--disable-bitwarden-kwallet` to skip both password services. The two disable flags can be combined. Existing name owners keep their names. Check ownership with `busctl --user status org.kde.kwalletd6` and `busctl --user status org.freedesktop.secrets`. To test without competing with an existing provider, use a separate login session or the isolated test below.

This is a read-only password provider. It cannot store new secrets, migrate existing wallets or replace every KWallet API. Avoid disabling the existing wallet for applications that need writes, binary secrets, or encrypted D-Bus sessions. Secret Service supports only the plain session algorithm on the local user bus. Closing the app releases its names.

Add a text custom field to a login in the unlocked vault. Only explicitly mapped items are discoverable. Applications can check for the existence of a mapping. Each password read requires selection in Bitwarden. Verify the executable path and the requested key before approving. An executable path does not identify a particular script hosted by an interpreter.

| Client | Custom field name | Example field value |
| --- | --- | --- |
| KWallet 6, wallet named Bitwarden | KWallet | `["Folder","Key"]` |
| libsecret | Secret Service | `{"application":"example","account":"alice"}` |

The key pair or attribute set must match exactly. Items with hidden passwords or a master-password reprompt are excluded. Locked vaults return no password.

### macOS

Build the native module and regenerate the Swift bindings via the existing macOS extension build. Sign the app and extension with your own matching App Group, bundle IDs and AutoFill entitlements. Enable the signed app in System Settings under AutoFill & Passwords. The extension accepts interactive requests from the system list or a selected password identity. It matches HTTPS origins and checks the selected record ID when supplied. Only default, domain and host URI rules are eligible, with exact origin matching even for domain rules. Check the code in the system sheet against the Bitwarden prompt before approving. No silent password release is supported.

Windows retains the upstream native Passkey provider.

### Integration tests

From `apps/desktop`, run `/usr/bin/python3 scripts/linux-provider/test_wallet.py` with dbus-run-session, kwallet-query and secret-tool installed. It starts its own private bus. Run `python3 scripts/linux-provider/test_fido.py` with cbor2 and python-fido2 installed. It creates and closes a temporary FIDO UHID device. Both tests simulate the vault and use fixture credentials. They do not test a live account or the macOS system sheet.
