import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { assertValidVersion } from './version-utils.mjs';

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const packagePath = path.join(rootDir, 'package.json');
const packageLockPath = path.join(rootDir, 'package-lock.json');
const tauriPath = path.join(rootDir, 'src-tauri/tauri.conf.json');
const cargoPath = path.join(rootDir, 'src-tauri/Cargo.toml');
const cargoLockPath = path.join(rootDir, 'src-tauri/Cargo.lock');

const packageJson = JSON.parse(fs.readFileSync(packagePath, 'utf8'));
const version = packageJson.version;
assertValidVersion(version);

const packageLock = JSON.parse(fs.readFileSync(packageLockPath, 'utf8'));
packageLock.version = version;
if (packageLock.packages?.['']) {
  packageLock.packages[''].version = version;
}
fs.writeFileSync(packageLockPath, `${JSON.stringify(packageLock, null, 2)}\n`);

const tauriConfig = JSON.parse(fs.readFileSync(tauriPath, 'utf8'));
tauriConfig.version = version;
fs.writeFileSync(tauriPath, `${JSON.stringify(tauriConfig, null, 2)}\n`);

let cargoToml = fs.readFileSync(cargoPath, 'utf8');
const packageSection = cargoToml
  .split(/(?=^\[)/m)
  .find((section) => section.startsWith('[package]'));
if (!packageSection || !/^version\s*=\s*"[^"]+"/m.test(packageSection)) {
  throw new Error('Could not locate [package].version in src-tauri/Cargo.toml');
}
cargoToml = cargoToml.replace(
  /(^\[package\][\s\S]*?^version\s*=\s*")[^"]+(".*$)/m,
  `$1${version}$2`,
);
fs.writeFileSync(cargoPath, cargoToml);

let cargoLock = fs.readFileSync(cargoLockPath, 'utf8');
const lockPattern = /(^\[\[package\]\]\nname = "ahs-mediadl"\nversion = ")[^"]+("$)/m;
if (!lockPattern.test(cargoLock)) {
  throw new Error('Could not locate the ahs-mediadl package version in Cargo.lock');
}
cargoLock = cargoLock.replace(lockPattern, `$1${version}$2`);
fs.writeFileSync(cargoLockPath, cargoLock);

console.log(`Synchronized Tauri and Cargo metadata to package.json version ${version}.`);
