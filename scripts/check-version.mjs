import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  assertValidVersion,
  findVersionMismatches,
  readVersionMetadata,
} from './version-utils.mjs';

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const versions = readVersionMetadata(rootDir);
assertValidVersion(versions.packageJson);

const missing = Object.entries(versions).filter(([, version]) => !version);
if (missing.length > 0) {
  console.error(`Missing version metadata: ${missing.map(([key]) => key).join(', ')}`);
  process.exitCode = 1;
} else {
  const mismatches = findVersionMismatches(versions);
  if (mismatches.length > 0) {
    console.error('Version mismatch detected. package.json is the canonical version source:');
    for (const mismatch of mismatches) {
      console.error(`- ${mismatch.source}: ${mismatch.version} (expected ${mismatch.expected})`);
    }
    console.error('Run `npm run version:sync` after updating package.json.');
    process.exitCode = 1;
  } else {
    console.log(`Version metadata is synchronized: ${versions.packageJson}`);
  }
}
