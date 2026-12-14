import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const defaultBundleRoot = path.join(rootDir, 'src-tauri', 'target', 'release', 'bundle');

const targets = {
  deb: { extension: '.deb', label: 'Debian package' },
  rpm: { extension: '.rpm', label: 'RPM package' },
  appimage: { extension: '.appimage', label: 'AppImage' },
};

export function verifyLinuxBundles(bundleRoot, requestedTargets, quiet = false) {
  const failures = [];

  for (const target of requestedTargets) {
    const definition = targets[target];
    if (!definition) {
      failures.push(`Unsupported Linux bundle target: ${target}`);
      continue;
    }

    const targetDirectory = path.join(bundleRoot, target);
    let files;
    try {
      files = fs.readdirSync(targetDirectory, { withFileTypes: true });
    } catch (error) {
      failures.push(`Missing ${definition.label} directory: ${targetDirectory} (${error.message})`);
      continue;
    }

    const artifacts = files
      .filter((entry) => entry.isFile() && entry.name.toLowerCase().endsWith(definition.extension))
      .map((entry) => path.join(targetDirectory, entry.name));

    if (artifacts.length === 0) {
      failures.push(`No ${definition.label} artifact found in ${targetDirectory}`);
      continue;
    }

    for (const artifact of artifacts) {
      const stat = fs.statSync(artifact);
      if (stat.size <= 0) {
        failures.push(`Artifact is empty: ${artifact}`);
        continue;
      }
      if (target === 'appimage' && process.platform !== 'win32' && (stat.mode & 0o111) === 0) {
        failures.push(`AppImage is not executable: ${artifact} (run chmod +x on it)`);
        continue;
      }
      if (!quiet) {
        console.log(`Verified ${definition.label}: ${path.relative(rootDir, artifact)} (${stat.size} bytes)`);
      }
    }
  }

  if (failures.length > 0) {
    if (!quiet) {
      for (const failure of failures) console.error(`ERROR: ${failure}`);
    }
    return false;
  }

  return true;
}

function main(args) {
  const requestedTargets = args.length > 0 ? args.map((target) => target.toLowerCase()) : Object.keys(targets);
  const bundleRoot = process.env.AHS_BUNDLE_OUTPUT_ROOT || defaultBundleRoot;
  return verifyLinuxBundles(bundleRoot, requestedTargets) ? 0 : 1;
}

const invokedPath = process.argv[1] ? path.resolve(process.argv[1]) : '';
if (invokedPath === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
