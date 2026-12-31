# Desktop autotype in this fork

Enable the autotype shortcut in desktop settings with an eligible Premium account and an unlocked vault. For title matching, add a URI such as `apptitle://Example Login` to one login. Focus the username field and press the configured shortcut. The sequence is username, Tab, password. Test with dummy data first.

Titles are case-insensitive substring matches and can be spoofed. Only trigger the shortcut in a trusted window. A title match cannot verify a website origin or the focused field. Use the browser extension for websites. Multiple matches, hidden passwords, and entries requiring reprompt are excluded from title-based filling.

| Desktop | Requirements |
| --- | --- |
| Windows | Built-in native input. When upstream application pairing is active, configure the paired app instead. |
| macOS | Allow Accessibility and Automation for System Events. Secure input and some keyboard layouts may prevent typing. |
| Linux X11 | Install `/usr/bin/xdotool`. |
| KDE Plasma 6 Wayland | Use the KDE global shortcut portal, `/usr/bin/kdotool` and `/usr/bin/ydotool` with a user-restricted ydotoold socket. The helper has system-wide input privileges. Use a US keyboard layout and printable ASCII. |

No helper is installed automatically. Sandboxed packages may block helper execution. Other Wayland compositors are unsupported.

## Native credential providers

Autotype does not register a password manager with the operating system. Windows and macOS keep the upstream Passkey provider and require supported, properly packaged builds. Apple's extension and containing app need matching App Group and AutoFill entitlements and signing. The macOS extension does not return ordinary passwords. Linux has no native provider in this build. Browser extension Passkeys remain independent.
