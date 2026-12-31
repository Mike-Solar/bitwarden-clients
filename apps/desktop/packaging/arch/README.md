# Arch Linux x86_64

Use a clean checkout with the repository's Node and Rust toolchains, Electron build prerequisites, base-devel and the dependencies listed in PKGBUILD. From the repository root run

```sh
npm ci
cd apps/desktop
node desktop_native/build.js --release
npm run build
../../node_modules/.bin/electron-builder --linux --dir --x64 -p never -c.npmRebuild=false
cd packaging/arch
PKGDEST="$(realpath ../../dist)" makepkg --clean
```

The recipe packages the local production build and bundles its Electron runtime. Install the resulting file with `pacman -U`. It conflicts with the distribution's bitwarden desktop package. Updates are managed externally. The ordinary password and virtual security key services start by default. See [provider setup](../../AUTOTYPE.md) for access requirements and opt-out switches.
