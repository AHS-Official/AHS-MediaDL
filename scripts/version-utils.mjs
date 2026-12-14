import fs from 'node:fs';
import path from 'node:path';

export function readVersionMetadata(rootDir) {
  const packageJson = JSON.parse(
    fs.readFileSync(path.join(rootDir, 'package.json'), 'utf8'),
  );
  const packageLock = JSON.parse(
    fs.readFileSync(path.join(rootDir, 'package-lock.json'), 'utf8'),
  );
  const tauriConfig = JSON.parse(
    fs.readFileSync(path.join(rootDir, 'src-tauri/tauri.conf.json'), 'utf8'),
  );
  const cargoToml = fs.readFileSync(
    path.join(rootDir, 'src-tauri/Cargo.toml'),
    'utf8',
  );
  const cargoLock = fs.readFileSync(
    path.join(rootDir, 'src-tauri/Cargo.lock'),
    'utf8',
  );

  const packageSection = cargoToml
    .split(/(?=^\[)/m)
    .find((section) => section.startsWith('[package]'));
  const cargoVersion = packageSection?.match(/^version\s*=\s*"([^"]+)"/m)?.[1];
  const cargoLockPackage = cargoLock.match(
    /^\[\[package\]\]\nname = "ahs-mediadl"\nversion = "([^"]+)"/m,
  );

  return {
    packageJson: packageJson.version,
    packageLock: packageLock.version,
    packageLockRoot: packageLock.packages?.['']?.version,
    tauri: tauriConfig.version,
    cargo: cargoVersion,
    cargoLock: cargoLockPackage?.[1],
  };
}

export function findVersionMismatches(versions) {
  const entries = Object.entries(versions);
  const canonical = versions.packageJson;
  return entries
    .filter(([, version]) => version !== canonical)
    .map(([source, version]) => ({ source, version, expected: canonical }));
}

export function assertValidVersion(version) {
  if (
    typeof version !== 'string' ||
    !/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/.test(version)
  ) {
    throw new Error(`Invalid semantic version in package.json: ${String(version)}`);
  }
}
