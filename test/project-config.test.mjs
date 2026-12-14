import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { verifyLinuxBundles } from '../scripts/verify-linux-bundles.mjs';
import {
  assertValidVersion,
  findVersionMismatches,
  readVersionMetadata,
} from '../scripts/version-utils.mjs';

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

test('all application version metadata uses package.json as the canonical value', () => {
  const versions = readVersionMetadata(rootDir);
  assertValidVersion(versions.packageJson);
  assert.deepEqual(findVersionMismatches(versions), []);
  assert.ok(Object.values(versions).every(Boolean));
});

test('the root gitignore excludes generated frontend, Rust, secrets, and runtime data', () => {
  const gitignore = fs.readFileSync(path.join(rootDir, '.gitignore'), 'utf8');
  for (const pattern of [
    'node_modules/',
    '.svelte-kit/',
    '.vite/',
    'build/',
    'dist/',
    '/src-tauri/target/',
    '/src-tauri/gen/schemas/',
    '.env',
    'data/',
    'logs/',
  ]) {
    assert.ok(gitignore.includes(pattern), `Missing .gitignore pattern: ${pattern}`);
  }
});

test('package scripts expose the release quality gates', () => {
  const packageJson = JSON.parse(fs.readFileSync(path.join(rootDir, 'package.json'), 'utf8'));
  assert.equal(packageJson.scripts.test, 'node --test');
  assert.equal(packageJson.scripts['check:version'], 'node scripts/check-version.mjs');
  assert.equal(packageJson.scripts['version:sync'], 'node scripts/sync-version.mjs');
});

test('CI runs the Rust and frontend quality gates', () => {
  const workflow = fs.readFileSync(
    path.join(rootDir, '.github/workflows/ci.yml'),
    'utf8',
  );
  for (const command of [
    'cargo fmt',
    'cargo clippy',
    'cargo test',
    'cargo check',
    'npm run check',
    'npm test',
    'npm run build',
  ]) {
    assert.ok(workflow.includes(command), `CI is missing: ${command}`);
  }
});

// These helpers are deliberately dependency-free so the project checks can run
// with Node.js alone, before native Tauri development packages are installed.


test('Linux bundle scripts expose Fedora, Debian, and all-format build targets', () => {
  const packageJson = JSON.parse(fs.readFileSync(path.join(rootDir, 'package.json'), 'utf8'));
  assert.match(packageJson.scripts['bundle:linux:fedora'], /--bundles rpm,appimage/);
  assert.match(packageJson.scripts['bundle:linux:debian'], /--bundles deb,appimage/);
  assert.match(packageJson.scripts['bundle:linux:all'], /--bundles deb,rpm,appimage/);
  assert.match(packageJson.scripts['verify:linux:fedora'], /rpm appimage/);
  assert.match(packageJson.scripts['verify:linux:debian'], /deb appimage/);

  const tauriConfig = JSON.parse(
    fs.readFileSync(path.join(rootDir, 'src-tauri/tauri.conf.json'), 'utf8'),
  );
  assert.equal(tauriConfig.bundle.active, true);
  assert.equal(tauriConfig.bundle.targets, 'all');
  assert.equal(tauriConfig.bundle.license, 'MIT');
  assert.ok(tauriConfig.bundle.icon.some((icon) => icon.endsWith('.png')));
});

test('Linux bundle verifier accepts non-empty RPM and executable AppImage artifacts', () => {
  const bundleRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'ahs-mediadl-bundles-'));
  const rpmDir = path.join(bundleRoot, 'rpm');
  const appImageDir = path.join(bundleRoot, 'appimage');
  fs.mkdirSync(rpmDir, { recursive: true });
  fs.mkdirSync(appImageDir, { recursive: true });
  fs.writeFileSync(path.join(rpmDir, 'ahs-mediadl-test.rpm'), 'rpm-package');
  const appImage = path.join(appImageDir, 'ahs-mediadl-test.AppImage');
  fs.writeFileSync(appImage, 'appimage-package');
  if (process.platform !== 'win32') {
    fs.chmodSync(appImage, 0o755);
  }

  try {
    assert.equal(verifyLinuxBundles(bundleRoot, ['rpm', 'appimage'], true), true);
  } finally {
    fs.rmSync(bundleRoot, { recursive: true, force: true });
  }
});

test('Linux bundle verifier rejects an AppImage without executable permissions', (t) => {
  if (process.platform === 'win32') {
    t.skip('POSIX executable bits are not available on Windows');
    return;
  }
  const bundleRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'ahs-mediadl-bundles-'));
  const appImageDir = path.join(bundleRoot, 'appimage');
  fs.mkdirSync(appImageDir, { recursive: true });
  const appImage = path.join(appImageDir, 'ahs-mediadl-test.AppImage');
  fs.writeFileSync(appImage, 'appimage-package');
  fs.chmodSync(appImage, 0o644);

  try {
    assert.equal(verifyLinuxBundles(bundleRoot, ['appimage'], true), false);
  } finally {
    fs.rmSync(bundleRoot, { recursive: true, force: true });
  }
});


test('Linux package workflow builds portable DEB and AppImage artifacts on Ubuntu 22.04', () => {
  const workflow = fs.readFileSync(
    path.join(rootDir, '.github/workflows/linux-packages.yml'),
    'utf8',
  );
  assert.ok(workflow.includes('runs-on: ubuntu-22.04'));
  assert.ok(workflow.includes('npm run bundle:linux:debian'));
  assert.ok(workflow.includes('npm run verify:linux:debian'));
  assert.ok(workflow.includes('src-tauri/target/release/bundle/deb/*'));
  assert.ok(workflow.includes('src-tauri/target/release/bundle/appimage/*'));
});
